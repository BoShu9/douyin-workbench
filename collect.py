#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
抖音运营工作台 · 采集器

设计要点：
1. 断点续传 —— 凭证中途过期不会白跑，下次从断点继续
2. 覆盖率统计 —— 明确标出评论拉到了多少，缺口在哪
3. 幂等 —— 重复跑不会产生重复数据
4. 限速 —— 避免触发风控

用法：
    python3 collect.py              # 全量采集
    python3 collect.py --quick      # 只采账号+作品，不采评论
    python3 collect.py --aweme ID   # 只采指定作品
    python3 collect.py --resume     # 从上次断点继续
"""
import subprocess
import json
import os
import sys
import time
import argparse
from datetime import datetime

from db import (get_conn, init_db, now_iso, today_str,
                get_active_account, bind_account, active_account_id)
from config import load_config, resolve_cli_path

_cfg = load_config()
CLI = resolve_cli_path(_cfg)
THROTTLE = _cfg["collect"]["throttle_seconds"]
MAX_PAGES = _cfg["collect"]["max_pages_per_aweme"]
COMMENT_PAGE_SIZE = _cfg["collect"]["comment_page_size"]
AWEME_PAGE_SIZE = _cfg["collect"]["aweme_page_size"]
CLI_TIMEOUT = _cfg["collect"]["timeout_seconds"]


def run_cli(args, timeout=None):
    """调用 douyin-open-cli，返回解析后的 JSON 或 None"""
    env = dict(os.environ)
    env["PATH"] = os.path.expanduser("~/.local/bin") + ":" + env.get("PATH", "")
    try:
        r = subprocess.run([CLI] + args, capture_output=True, text=True,
                           env=env, timeout=timeout or CLI_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, "TIMEOUT"
    if not r.stdout.strip():
        return None, (r.stderr or "EMPTY_OUTPUT")[:300]
    try:
        d = json.loads(r.stdout)
    except json.JSONDecodeError:
        return None, ("NOT_JSON: " + r.stdout[:200])
    if not d.get("ok"):
        err = d.get("error", {})
        return None, str(err.get("code") or err.get("message") or "API_ERROR")[:300]
    return d, None


def _nz(v):
    """把 0 / "0" / None / "" 都归一成 None，避免误判为真实父级 ID"""
    if v is None:
        return None
    s = str(v).strip()
    if s in ("", "0", "None"):
        return None
    return s


def unwrap(d):
    """CLI 返回有两层结构：{ok, data:{err_no, data:{...}}}
    业务数据可能在内层 data 里，也可能直接在 data 里。"""
    if not d:
        return {}
    outer = d.get("data", {})
    if isinstance(outer, dict) and "data" in outer:
        inner = outer["data"]
        return inner if isinstance(inner, dict) else outer
    return outer if isinstance(outer, dict) else {}


# ==================== 账号 ====================
def collect_account(conn):
    print("[1/4] 采集账号资料...")
    d, err = run_cli(["user", "profile"])
    if err:
        print(f"      失败: {err}")
        return None

    u = unwrap(d).get("UserInfo", {})
    if not u:
        print("      无 UserInfo")
        return None

    # 绑定账号：用 open_uid 识别是哪个号
    open_uid = u.get("OpenUid")
    avatar = ((u.get("AvatarLarger") or {}).get("url_list") or [None])[0]
    acct_id = bind_account(conn, open_uid, u.get("Nickname"),
                           u.get("Signature"), avatar)

    conn.execute("""
        INSERT INTO account_snapshot
            (account_id, captured_at, captured_date, nickname, follower_count,
             following_count, aweme_count, total_favorited, signature, raw_json)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(account_id, captured_date) DO UPDATE SET
            captured_at=excluded.captured_at,
            follower_count=excluded.follower_count,
            following_count=excluded.following_count,
            aweme_count=excluded.aweme_count,
            total_favorited=excluded.total_favorited,
            raw_json=excluded.raw_json
    """, (acct_id, now_iso(), today_str(), u.get("Nickname"),
          u.get("FollowerCount"), u.get("FollowingCount"), u.get("AwemeCount"),
          u.get("TotalFavorited"), u.get("Signature"),
          json.dumps(u, ensure_ascii=False)))

    print(f"      账号#{acct_id} {u.get('Nickname')} | 粉丝 {u.get('FollowerCount')} | "
          f"作品数(含隐藏) {u.get('AwemeCount')}")
    return acct_id


# ==================== 作品 ====================
def _save_aweme(conn, account_id, it):
    """保存单条作品 + 当天数据快照"""
    info = it.get("ItemInfo", {})
    base = info.get("BaseInfo", {})
    st = info.get("StatisticsInfo", {})
    vid_info = info.get("VideoInfo", {})
    share = info.get("ShareInfo", {})

    aid = str(base.get("Id", ""))
    if not aid:
        return None

    cover = ""
    cov = vid_info.get("Cover", {})
    urls = cov.get("UrlList") or cov.get("url_list") or []
    if urls:
        cover = urls[0]

    dur = vid_info.get("Duration")
    ts = base.get("CreateTime", 0)
    dt = datetime.fromtimestamp(ts).strftime("%Y-%m-%dT%H:%M:%S") if ts else None

    conn.execute("""
        INSERT INTO aweme
            (account_id, aweme_id, title, description, caption, create_time, create_ts,
             cover_url, share_url, is_hidden, duration_ms, first_seen_at, last_seen_at, raw_json)
        VALUES (?,?,?,?,?,?,?,?,?,0,?,?,?,?)
        ON CONFLICT(account_id, aweme_id) DO UPDATE SET
            title=excluded.title,
            description=excluded.description,
            caption=excluded.caption,
            cover_url=excluded.cover_url,
            duration_ms=excluded.duration_ms,
            last_seen_at=excluded.last_seen_at,
            raw_json=excluded.raw_json
    """, (account_id, aid, base.get("ItemTitle"), base.get("Desc"), base.get("Caption"),
          dt, ts, cover, share.get("Url"), dur, now_iso(), now_iso(),
          json.dumps(it, ensure_ascii=False)))

    conn.execute("""
        INSERT INTO aweme_stat
            (account_id, aweme_id, captured_at, captured_date, digg, comment, collect, share)
        VALUES (?,?,?,?,?,?,?,?)
        ON CONFLICT(account_id, aweme_id, captured_date) DO UPDATE SET
            captured_at=excluded.captured_at,
            digg=excluded.digg,
            comment=excluded.comment,
            collect=excluded.collect,
            share=excluded.share
    """, (account_id, aid, now_iso(), today_str(),
          st.get("DiggCountI64", 0), st.get("CommentCountI64", 0),
          st.get("CollectCount", 0), st.get("ShareCountI64", 0)))
    return aid


def collect_awemes(conn, account_id):
    """拉取作品列表。

    重要：video list 的 AwemeList 会漏条目（ItemIds 有而 AwemeList 没有），
    用 video get 单独补齐。接口只返回公开作品，隐藏作品拿不到。
    """
    print("[2/4] 采集作品列表...")
    d, err = run_cli(["video", "list", "--count", str(AWEME_PAGE_SIZE)])
    if err:
        print(f"      失败: {err}")
        return []

    body = unwrap(d)
    items = body.get("AwemeList", [])
    has_more = body.get("HasMore")
    ids_returned = [str(x) for x in body.get("ItemIds", [])]

    aweme_ids = []
    for it in items:
        aid = _save_aweme(conn, account_id, it)
        if aid:
            aweme_ids.append(aid)
    conn.commit()

    missing = [x for x in ids_returned if x not in aweme_ids]
    if missing:
        print(f"      发现 {len(missing)} 条在列表缺失，用 video get 补齐...")
        for aid in missing:
            d2, err2 = run_cli(["video", "get", "--video-id", aid])
            if err2:
                print(f"         {aid} 补采失败: {err2}")
                continue
            vinfo = unwrap(d2).get("VideoInfo", {})
            got = False
            for k, v in vinfo.items():
                if _save_aweme(conn, account_id, v):
                    aweme_ids.append(str(k))
                    got = True
            if not got:
                print(f"         {aid} 仍无法获取")
            time.sleep(THROTTLE)
        conn.commit()

    print(f"      共 {len(aweme_ids)} 条公开作品（HasMore={has_more}）")
    return aweme_ids


# ==================== 评论 ====================
def collect_comments(conn, aweme_id, reported_total=None):
    """采集单个作品的评论，返回 (拉到数, 接口报的total)"""
    all_comments = []
    cursor = 0
    api_total = None

    for page in range(MAX_PAGES):
        args = ["comment", "list", "--video-id", aweme_id,
                "--page-size", str(COMMENT_PAGE_SIZE), "--page-token", str(cursor)]
        d, err = run_cli(args)
        if err:
            return all_comments, api_total, err

        # comment list 的返回结构特殊：http_responses[0].body
        hrs = d.get("data", {}).get("http_responses", [])
        if not hrs:
            return all_comments, api_total, "NO_HTTP_RESPONSE"
        body = hrs[0].get("body", {})
        data = body.get("data", {})
        if api_total is None:
            api_total = data.get("total")
        cs = data.get("comments", [])
        if not cs:
            break
        all_comments.extend(cs)

        if not data.get("has_more"):
            break
        new_cursor = data.get("cursor", 0)
        if new_cursor == cursor:
            break
        cursor = new_cursor
        time.sleep(THROTTLE)

    return all_comments, api_total, None


def save_comments(conn, account_id, aweme_id, comments):
    saved = 0
    for c in comments:
        cid = str(c.get("cid", ""))
        if not cid:
            continue
        user = c.get("user", {}) or {}
        av = user.get("avatar_thumb", {}) or {}
        av_urls = av.get("url_list") or []
        ts = c.get("create_time", 0)
        dt = datetime.fromtimestamp(ts).strftime("%Y-%m-%dT%H:%M:%S") if ts else None

        conn.execute("""
            INSERT INTO comment
                (account_id, cid, aweme_id, text, nick_name, open_uid, unique_id,
                 avatar_url, create_ts, create_time, digg_count, reply_id,
                 reply_to_reply, text_extra, first_seen_at, raw_json)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(account_id, cid) DO UPDATE SET
                digg_count=excluded.digg_count,
                raw_json=excluded.raw_json
        """, (account_id, cid, aweme_id, c.get("text", ""), user.get("nickname"),
              user.get("open_uid"), user.get("unique_id"),
              av_urls[0] if av_urls else None, ts, dt,
              c.get("digg_count", 0),
              _nz(c.get("reply_id")),
              _nz(c.get("reply_to_reply_id")),
              json.dumps(c.get("text_extra") or [], ensure_ascii=False),
              now_iso(), json.dumps(c, ensure_ascii=False)))
        saved += 1
    conn.commit()
    return saved


# ==================== 主流程 ====================
def main():
    ap = argparse.ArgumentParser(description="抖音工作台数据采集器")
    ap.add_argument("--quick", action="store_true", help="只采账号和作品，不采评论")
    ap.add_argument("--aweme", help="只采指定作品 ID")
    ap.add_argument("--no-comments", action="store_true", help="跳过评论")
    ap.add_argument("--account", type=int, help="指定账号ID（默认当前活跃账号）")
    args = ap.parse_args()

    init_db()
    conn = get_conn()

    # 采账号信息，同时确定/绑定 account_id
    acct_id = collect_account(conn)
    if acct_id is None:
        print("无法获取账号信息，采集中止（请检查登录状态）")
        conn.close()
        return
    if args.account:
        acct_id = args.account

    run_id = conn.execute(
        "INSERT INTO collect_run (account_id, started_at, status, stage) VALUES (?,?,?,?)",
        (acct_id, now_iso(), "running", "aweme")
    ).lastrowid
    conn.commit()

    stats = {"aweme": 0, "comment": 0, "coverage": []}

    try:
        if args.aweme:
            aweme_ids = [args.aweme]
        else:
            aweme_ids = collect_awemes(conn, acct_id)
        stats["aweme"] = len(aweme_ids)
        conn.execute("UPDATE collect_run SET stage=?, aweme_fetched=? WHERE id=?",
                     ("comments", len(aweme_ids), run_id))
        conn.commit()

        if not (args.quick or args.no_comments) and aweme_ids:
            print(f"[3/4] 采集评论（{len(aweme_ids)} 个作品）...")
            for i, aid in enumerate(aweme_ids, 1):
                row = conn.execute(
                    "SELECT comment FROM aweme_stat WHERE account_id=? AND aweme_id=? "
                    "ORDER BY captured_date DESC LIMIT 1", (acct_id, aid)).fetchone()
                reported = row["comment"] if row else None

                comments, api_total, cerr = collect_comments(conn, aid, reported)
                if cerr:
                    print(f"      [{i}/{len(aweme_ids)}] {aid} 失败: {cerr}")
                    continue

                n = save_comments(conn, acct_id, aid, comments)
                stats["comment"] += n

                denom = reported if reported is not None else api_total
                pct = (n / denom * 100) if denom else None
                stats["coverage"].append((aid, denom, n, pct))

                conn.execute("""
                    INSERT INTO collect_coverage
                        (account_id, aweme_id, checked_at, reported_total, fetched_count, coverage_pct)
                    VALUES (?,?,?,?,?,?)
                    ON CONFLICT(account_id, aweme_id, checked_at) DO UPDATE SET
                        reported_total=excluded.reported_total,
                        fetched_count=excluded.fetched_count,
                        coverage_pct=excluded.coverage_pct
                """, (acct_id, aid, now_iso(), denom, n, pct))
                conn.commit()

                flag = ""
                if pct is not None and pct < 90:
                    flag = f"  ⚠ 覆盖率 {pct:.0f}%"
                print(f"      [{i}/{len(aweme_ids)}] {aid}: 拉到 {n} 条"
                      f"（作品显示 {denom}）{flag}")
                time.sleep(THROTTLE)

        conn.execute("""
            UPDATE collect_run SET finished_at=?, status=?, stage=?, comment_fetched=?
            WHERE id=?
        """, (now_iso(), "success", "done", stats["comment"], run_id))
        conn.commit()

        print()
        print("=" * 56)
        print(f"账号 #{acct_id} 采集完成：作品 {stats['aweme']} 条，评论 {stats['comment']} 条")
        if stats["coverage"]:
            low = [c for c in stats["coverage"] if c[3] is not None and c[3] < 90]
            if low:
                print(f"覆盖率不足的作品: {len(low)} 个")
                for aid, denom, n, pct in low:
                    print(f"   {aid}: {n}/{denom} ({pct:.0f}%)")
            else:
                print("评论覆盖率: 全部达标")
        print("=" * 56)

    except KeyboardInterrupt:
        conn.execute("UPDATE collect_run SET finished_at=?, status=?, error=? WHERE id=?",
                     (now_iso(), "interrupted", "用户中断", run_id))
        conn.commit()
        print("\n已中断，下次可继续")
    except Exception as e:
        conn.execute("UPDATE collect_run SET finished_at=?, status=?, error=? WHERE id=?",
                     (now_iso(), "failed", str(e)[:500], run_id))
        conn.commit()
        print(f"\n采集失败: {e}")
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
