#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
抖音运营工作台 · 本地服务

只监听 127.0.0.1，不对外暴露。
只用标准库 http.server，零依赖。

启动：
    python3 server.py
    然后打开 http://127.0.0.1:8848
"""
import json
import os
import sqlite3
import subprocess
import sys
import threading
import urllib.parse
from http.server import HTTPServer, SimpleHTTPRequestHandler
from datetime import datetime, timedelta

from db import (get_conn, init_db, now_iso, DB_PATH,
                get_active_account, active_account_id, switch_account, bind_account)
from classify import CATEGORY_NAMES, CATEGORY_ICONS, ACTIONABLE
from config import load_config, resolve_cli_path, save_config

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_cfg = load_config()
CLI = resolve_cli_path(_cfg)
PORT = _cfg["port"]
HOST = _cfg["host"]
UI = _cfg["ui"]
PEER_CFG = _cfg["peer_detect"]
TEMPLATES = _cfg["reply_templates"]

# 采集任务状态（内存，避免并发重复跑）
_collect_lock = threading.Lock()
_collect_state = {"running": False, "message": "", "started": None}


def rows_to_dicts(rows):
    return [dict(r) for r in rows]


# ===================== 数据查询 =====================
def api_overview(conn, acct_id):
    """总览数据"""
    acc = conn.execute(
        "SELECT * FROM account_snapshot WHERE account_id=? "
        "ORDER BY captured_date DESC LIMIT 1", (acct_id,)).fetchone()

    # 线索统计
    total_leads = conn.execute("SELECT COUNT(*) FROM lead WHERE account_id=?", (acct_id,)).fetchone()[0]
    pending = conn.execute(
        "SELECT COUNT(*) FROM lead WHERE account_id=? AND status='new'", (acct_id,)).fetchone()[0]
    won = conn.execute(
        "SELECT COUNT(*) FROM lead WHERE account_id=? AND status='won'", (acct_id,)).fetchone()[0]

    ph = ",".join("?" * len(ACTIONABLE))
    actionable = conn.execute(
        f"SELECT COUNT(*) FROM lead WHERE account_id=? AND category IN ({ph})",
        (acct_id, *ACTIONABLE)).fetchone()[0]

    by_cat = {}
    for r in conn.execute(
            "SELECT category, COUNT(*) n FROM lead WHERE account_id=? GROUP BY category",
            (acct_id,)):
        by_cat[r["category"]] = r["n"]

    # 待处理按分类
    pending_by_cat = {}
    for r in conn.execute(
            "SELECT category, COUNT(*) n FROM lead WHERE account_id=? AND status='new' GROUP BY category",
            (acct_id,)):
        pending_by_cat[r["category"]] = r["n"]

    # 作品数
    aweme_total = conn.execute("SELECT COUNT(*) FROM aweme WHERE account_id=?", (acct_id,)).fetchone()[0]
    comment_total = conn.execute("SELECT COUNT(*) FROM comment WHERE account_id=?", (acct_id,)).fetchone()[0]

    # 覆盖率
    cov = conn.execute("""
        SELECT AVG(coverage_pct) avg_cov, COUNT(*) n
        FROM collect_coverage WHERE account_id=? AND coverage_pct IS NOT NULL
    """, (acct_id,)).fetchone()

    # 最近一次采集
    run = conn.execute(
        "SELECT * FROM collect_run WHERE account_id=? ORDER BY id DESC LIMIT 1",
        (acct_id,)).fetchone()

    # 高优先级待处理
    top_leads = conn.execute("""
        SELECT l.*, c.display_name, a.title AS aweme_title
        FROM lead l
        LEFT JOIN customer c ON l.customer_id = c.id
        LEFT JOIN aweme a ON l.account_id = a.account_id AND l.aweme_id = a.aweme_id
        WHERE l.account_id = ? AND l.status = 'new'
        ORDER BY l.priority DESC, l.created_at DESC LIMIT 8
    """, (acct_id,)).fetchall()

    return {
        "account": dict(acc) if acc else None,
        "leads": {
            "total": total_leads,
            "pending": pending,
            "won": won,
            "actionable": actionable,
            "by_category": by_cat,
            "pending_by_category": pending_by_cat,
        },
        "content": {
            "aweme_count": aweme_total,
            "comment_count": comment_total,
            "reported_aweme_count": acc["aweme_count"] if acc else None,
        },
        "coverage": {
            "avg_pct": round(cov["avg_cov"], 1) if cov and cov["avg_cov"] is not None else None,
            "checked": cov["n"] if cov else 0,
        },
        "last_run": dict(run) if run else None,
        "top_leads": rows_to_dicts(top_leads),
        "category_names": CATEGORY_NAMES,
    }


def api_leads(conn, qs, acct_id):
    """线索列表，支持筛选"""
    where = ["l.account_id = ?"]
    params = [acct_id]

    cat = qs.get("category", [""])[0]
    if cat and cat != "all":
        where.append("l.category = ?")
        params.append(cat)

    status = qs.get("status", [""])[0]
    if status and status != "all":
        where.append("l.status = ?")
        params.append(status)

    search = qs.get("q", [""])[0]
    if search:
        where.append("(l.raw_text LIKE ? OR c.display_name LIKE ?)")
        params += [f"%{search}%", f"%{search}%"]

    w = ("WHERE " + " AND ".join(where)) if where else ""
    rows = conn.execute(f"""
        SELECT l.*, c.display_name, c.unique_id, c.phone, c.wechat, c.city,
               c.notes AS customer_notes,
               a.title AS aweme_title, a.description AS aweme_desc,
               a.create_time AS aweme_time,
               cm.create_time AS comment_time, cm.digg_count AS comment_digg,
               COALESCE(cm.create_time, l.created_at) AS happened_at
        FROM lead l
        LEFT JOIN customer c ON l.customer_id = c.id
        LEFT JOIN aweme a ON l.account_id = a.account_id AND l.aweme_id = a.aweme_id
        LEFT JOIN comment cm ON l.account_id = cm.account_id AND l.comment_cid = cm.cid
        {w}
        ORDER BY
            CASE l.status WHEN 'new' THEN 0 WHEN 'contacted' THEN 1
                          WHEN 'quoted' THEN 2 ELSE 3 END,
            l.priority DESC,
            l.created_at DESC
    """, params).fetchall()

    # 各分类计数（不带筛选条件，用于标签显示）
    counts = {}
    for r in conn.execute("SELECT category, COUNT(*) n FROM lead WHERE account_id=? GROUP BY category", (acct_id,)):
        counts[r["category"]] = r["n"]
    status_counts = {}
    for r in conn.execute("SELECT status, COUNT(*) n FROM lead WHERE account_id=? GROUP BY status", (acct_id,)):
        status_counts[r["status"]] = r["n"]

    return {
        "leads": rows_to_dicts(rows),
        "counts": counts,
        "status_counts": status_counts,
        "category_names": CATEGORY_NAMES,
    }


def api_awemes(conn, acct_id):
    rows = conn.execute("""
        SELECT a.*, s.digg, s.comment, s.collect, s.share,
               (COALESCE(s.digg,0)+COALESCE(s.comment,0)+COALESCE(s.collect,0)+COALESCE(s.share,0)) AS engagement,
               (SELECT COUNT(*) FROM comment c
                    WHERE c.account_id=a.account_id AND c.aweme_id = a.aweme_id) AS collected_comments,
               (SELECT COUNT(*) FROM lead l
                    WHERE l.account_id=a.account_id AND l.aweme_id = a.aweme_id
                    AND l.category IN ('price','coop','ship','ask')) AS lead_count,
               cov.reported_total, cov.coverage_pct
        FROM aweme a
        LEFT JOIN aweme_stat s ON a.account_id=s.account_id AND a.aweme_id = s.aweme_id
            AND s.captured_date = (SELECT MAX(captured_date) FROM aweme_stat
                                   WHERE account_id=a.account_id AND aweme_id = a.aweme_id)
        LEFT JOIN collect_coverage cov ON a.account_id=cov.account_id AND a.aweme_id = cov.aweme_id
            AND cov.checked_at = (SELECT MAX(checked_at) FROM collect_coverage
                                  WHERE account_id=a.account_id AND aweme_id = a.aweme_id)
        WHERE a.account_id = ?
        ORDER BY a.create_ts DESC
    """, (acct_id,)).fetchall()
    return {"awemes": rows_to_dicts(rows)}


def api_customers(conn, acct_id):
    rows = conn.execute("""
        SELECT c.*,
               (SELECT COUNT(*) FROM lead l WHERE l.customer_id = c.id) AS lead_count,
               (SELECT COUNT(*) FROM follow_up f WHERE f.customer_id = c.id) AS follow_count,
               (SELECT MAX(created_at) FROM follow_up f WHERE f.customer_id = c.id) AS last_follow
        FROM customer c
        WHERE c.account_id = ?
        ORDER BY (last_follow IS NULL) DESC, last_follow DESC, c.last_contact DESC
    """, (acct_id,)).fetchall()
    return {"customers": rows_to_dicts(rows)}


def api_customer_detail(conn, cid):
    c = conn.execute("SELECT * FROM customer WHERE id = ?", (cid,)).fetchone()
    if not c:
        return {"error": "not_found"}
    leads = conn.execute("""
        SELECT l.*, a.title AS aweme_title FROM lead l
        LEFT JOIN aweme a ON l.account_id = a.account_id AND l.aweme_id = a.aweme_id
        WHERE l.customer_id = ? ORDER BY l.created_at DESC
    """, (cid,)).fetchall()
    follows = conn.execute("""
        SELECT * FROM follow_up WHERE customer_id = ? ORDER BY created_at DESC
    """, (cid,)).fetchall()
    return {
        "customer": dict(c),
        "leads": rows_to_dicts(leads),
        "follow_ups": rows_to_dicts(follows),
        "category_names": CATEGORY_NAMES,
    }


def api_trend(conn, acct_id):
    """作品维度的时间序列（因为发布不规律，按日画没意义）"""
    rows = conn.execute("""
        SELECT a.aweme_id, a.title, a.create_time,
               s.captured_date, s.digg, s.comment, s.collect, s.share
        FROM aweme_stat s
        JOIN aweme a ON a.account_id=s.account_id AND a.aweme_id = s.aweme_id
        WHERE s.account_id = ?
        ORDER BY a.create_ts DESC, s.captured_date ASC
    """, (acct_id,)).fetchall()
    today = conn.execute("SELECT MAX(captured_date) d FROM aweme_stat").fetchone()
    hist = conn.execute("""
        SELECT captured_date,
               SUM(digg) d, SUM(comment) c, SUM(collect) co, SUM(share) s
        FROM aweme_stat WHERE account_id=? GROUP BY captured_date ORDER BY captured_date
    """, (acct_id,)).fetchall()
    return {
        "by_aweme": rows_to_dicts(rows),
        "daily": rows_to_dicts(hist),
        "has_history": len(hist) > 1,
    }


def api_publish_schedule(conn, acct_id):
    rows = conn.execute("""
        SELECT * FROM publish_schedule WHERE account_id=? ORDER BY plan_date DESC LIMIT 30
    """, (acct_id,)).fetchall()
    drafts = conn.execute("""
        SELECT * FROM publish_draft WHERE account_id=? AND status IN ('draft','failed')
        ORDER BY created_at DESC LIMIT 30
    """, (acct_id,)).fetchall()
    return {"schedule": rows_to_dicts(rows), "drafts": rows_to_dicts(drafts)}


def api_publish_do(conn, payload, acct_id):
    """真实发布：上传视频 → 投稿

    安全设计：
    - 必须显式传 confirm=true 才执行
    - 先验证文件存在且是视频
    - 分步记录，任何一步失败都保留已获得的 ID
    """
    if not payload.get("confirm"):
        return {"error": "缺少确认标记，拒绝执行"}

    path = (payload.get("path") or "").strip()
    title = (payload.get("title") or "").strip()
    if not path or not title:
        return {"error": "缺少视频路径或标题"}
    if not os.path.isfile(path):
        return {"error": f"文件不存在: {path}"}
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".mp4", ".mov", ".m4v"):
        return {"error": f"不支持的文件格式: {ext}"}

    env = dict(os.environ)
    env["PATH"] = os.path.expanduser("~/.local/bin") + ":" + env.get("PATH", "")

    # 创建草稿记录
    draft_id = conn.execute("""
        INSERT INTO publish_draft
            (account_id, video_path, title, cover_ts, privacy, status, created_at)
        VALUES (?,?,?,?,?,?,?)
    """, (acct_id, path, title, payload.get("cover", 0),
          payload.get("privacy", 0), "publishing", now_iso())).lastrowid
    conn.commit()

    # 第一步：上传视频
    try:
        r = subprocess.run(
            [CLI, "video", "upload", "--file", path, "--yes"],
            capture_output=True, text=True, env=env, timeout=600)
        d = json.loads(r.stdout) if r.stdout.strip() else {}
    except Exception as e:
        conn.execute("UPDATE publish_draft SET status='failed', error=? WHERE id=?",
                     (f"上传异常: {e}", draft_id))
        conn.commit()
        return {"error": f"上传失败: {e}", "draft_id": draft_id}

    if not d.get("ok"):
        err = str(d.get("error", {}))[:300]
        conn.execute("UPDATE publish_draft SET status='failed', error=? WHERE id=?",
                     (err, draft_id))
        conn.commit()
        return {"error": f"上传失败: {err}", "draft_id": draft_id}

    body = d.get("data", {})
    inner = body.get("data", body) if isinstance(body.get("data"), dict) else body
    video_id = inner.get("video_id") or inner.get("VideoID") or body.get("video_id")
    if not video_id:
        conn.execute("UPDATE publish_draft SET status='failed', error=? WHERE id=?",
                     ("上传成功但未取得 video_id", draft_id))
        conn.commit()
        return {"error": "上传成功但未取得媒体 ID", "raw": str(body)[:300],
                "draft_id": draft_id}

    conn.execute("UPDATE publish_draft SET video_id=? WHERE id=?", (video_id, draft_id))
    conn.commit()

    # 第二步：投稿
    req = {"video_id": video_id, "text": title,
           "private_status": int(payload.get("privacy", 0))}
    if payload.get("cover"):
        req["cover_tsp"] = float(payload["cover"])

    try:
        r2 = subprocess.run(
            [CLI, "video", "publish", "--data", json.dumps(req, ensure_ascii=False), "--yes"],
            capture_output=True, text=True, env=env, timeout=300)
        d2 = json.loads(r2.stdout) if r2.stdout.strip() else {}
    except Exception as e:
        conn.execute("UPDATE publish_draft SET status='failed', error=? WHERE id=?",
                     (f"投稿异常: {e}", draft_id))
        conn.commit()
        return {"error": f"投稿失败（视频已上传，媒体ID={video_id}）: {e}",
                "video_id": video_id, "draft_id": draft_id}

    if not d2.get("ok"):
        err = str(d2.get("error", {}))[:300]
        conn.execute("UPDATE publish_draft SET status='failed', error=? WHERE id=?",
                     (err, draft_id))
        conn.commit()
        return {"error": f"投稿失败（媒体ID={video_id}）: {err}",
                "video_id": video_id, "draft_id": draft_id}

    body2 = d2.get("data", {})
    inner2 = body2.get("data", body2) if isinstance(body2.get("data"), dict) else body2
    aweme_id = (inner2.get("item_id") or inner2.get("aweme_id")
                or body2.get("item_id") or body2.get("aweme_id"))

    conn.execute("""
        UPDATE publish_draft SET status='published', aweme_id=?, published_at=?
        WHERE id=?
    """, (str(aweme_id) if aweme_id else None, now_iso(), draft_id))

    today = today_str()
    conn.execute("""
        INSERT INTO publish_schedule (account_id, plan_date, planned, published)
        VALUES (?,?, 1, 1)
        ON CONFLICT(account_id, plan_date) DO UPDATE SET published = published + 1
    """, (acct_id, today))
    conn.commit()

    return {"ok": True, "aweme_id": aweme_id, "video_id": video_id,
            "draft_id": draft_id,
            "message": "投稿已提交" + (f"，作品ID {aweme_id}" if aweme_id else "")}


def _detect_peer(nickname, title=""):
    """判断是否同行供应商，规则来自 config.json"""
    name = nickname or ""
    t = title or ""

    for ex in PEER_CFG.get("exclude_signals", []):
        if ex in name:
            return False
    for sig in PEER_CFG.get("name_signals", []):
        if sig in name:
            return True
    for sig in PEER_CFG.get("title_signals", []):
        if sig in t:
            return True
    return False


def api_recon(conn, keyword, acct_id, sort="digg", period=""):
    """同行侦察 V2：按热度排序，带跳转链接，自动识别同行"""
    env = dict(os.environ)
    env["PATH"] = os.path.expanduser("~/.local/bin") + ":" + env.get("PATH", "")

    args = [CLI, "search", "all", "--keyword", keyword, "--count", "30"]
    # 0=相关 1=最多赞 2=最新
    if sort == "digg":
        args += ["--sort-type", "1"]
    elif sort == "new":
        args += ["--sort-type", "2"]
    if period in ("1", "7", "180"):
        args += ["--publish-time", period]

    r = subprocess.run(args, capture_output=True, text=True, env=env, timeout=120)
    try:
        d = json.loads(r.stdout)
    except Exception:
        return {"error": "搜索失败", "detail": (r.stderr or r.stdout)[:200]}
    if not d.get("ok"):
        return {"error": "接口返回错误", "detail": str(d.get("error", {}))[:200]}

    body = d.get("data", {}).get("data", {})
    results = body.get("result", [])

    out = []
    for item in results:
        aw = item.get("aweme_info") or item.get("aweme") or {}
        if not aw:
            continue
        aid = str(aw.get("aweme_id", ""))
        if not aid:
            continue
        stats = aw.get("statistics", {}) or {}
        author = (aw.get("author") or {}).get("nickname") or ""
        ct = aw.get("create_time")
        cts = datetime.fromtimestamp(ct).strftime("%Y-%m-%dT%H:%M:%S") if ct else None
        cover = ((aw.get("video") or {}).get("cover") or {}).get("url_list", [None])
        cover = cover[0] if cover else None
        desc = aw.get("desc") or ""

        # 拆话题标签
        tags = [t for t in desc.split() if t.startswith("#")]

        is_peer = _detect_peer(author, desc)

        conn.execute("""
            INSERT INTO competitor
                (account_id, aweme_id, keyword, title, author_name, create_time, digg,
                 cover_url, captured_at, raw_json)
            VALUES (?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(account_id, aweme_id) DO UPDATE SET
                keyword=excluded.keyword,
                title=excluded.title,
                digg=excluded.digg,
                cover_url=excluded.cover_url,
                captured_at=excluded.captured_at,
                raw_json=excluded.raw_json
        """, (acct_id, aid, keyword, desc, author, cts, stats.get("digg_count"),
              cover, now_iso(), json.dumps(aw, ensure_ascii=False)))

        out.append({
            "aweme_id": aid,
            "title": desc,
            "title_clean": desc.split("#")[0].strip(),
            "tags": tags,
            "tag_count": len(tags),
            "author": author,
            "is_peer": is_peer,
            "digg": stats.get("digg_count") or 0,
            "create_time": cts,
            "cover": cover,
            "url": f"https://www.douyin.com/video/{aid}",
        })
    conn.commit()

    # 按点赞降序（服务端排序可能不准，本地再排一次）
    out.sort(key=lambda x: x["digg"], reverse=True)
    return {"results": out, "keyword": keyword, "saved": len(out)}


def api_competitor_stored(conn, acct_id):
    """已入库的竞品，按关键词分组"""
    rows = conn.execute("""
        SELECT * FROM competitor WHERE account_id=? ORDER BY digg DESC LIMIT 200
    """, (acct_id,)).fetchall()
    by_kw = {}
    for r in rows:
        kw = r["keyword"] or "未分类"
        item = dict(r)
        item["is_peer"] = _detect_peer(r["author_name"] or "", r["title"] or "")
        by_kw.setdefault(kw, []).append(item)
    return {"by_keyword": by_kw,
            "keywords": list(by_kw.keys()),
            "total": len(rows)}


def api_peer_list(conn, acct_id):
    """从评论区识别出的同行"""
    rows = conn.execute("""
        SELECT DISTINCT c.nick_name, c.unique_id, c.open_uid,
               c.aweme_id, c.text, c.create_time
        FROM comment c
        WHERE c.account_id=? AND c.nick_name IS NOT NULL
        ORDER BY c.create_time DESC
    """, (acct_id,)).fetchall()

    peers = []
    seen = set()
    for r in rows:
        name = r["nick_name"] or ""
        if name in seen:
            continue
        # 有抖音号 + 昵称像同行 → 判定为同行
        looks_peer = _detect_peer(name, r['text'] or '')
        has_id = bool(r["unique_id"])
        if looks_peer or (has_id and len(name) > 4):
            seen.add(name)
            peers.append({
                "nick_name": name,
                "unique_id": r["unique_id"],
                "open_uid": r["open_uid"],
                "comment": r["text"],
                "create_time": r["create_time"],
                "aweme_id": r["aweme_id"],
                "confidence": "high" if looks_peer else "low",
                "profile_url": (f"https://www.douyin.com/user/{r['unique_id']}"
                                if r["unique_id"] else None),
            })
    return {"peers": peers}


def api_accounts(conn):
    """账号列表 + 当前活跃账号"""
    rows = conn.execute("""
        SELECT a.*,
               (SELECT COUNT(*) FROM aweme w WHERE w.account_id=a.id) AS aweme_count,
               (SELECT COUNT(*) FROM lead l WHERE l.account_id=a.id) AS lead_count,
               (SELECT follower_count FROM account_snapshot s
                WHERE s.account_id=a.id ORDER BY captured_date DESC LIMIT 1) AS follower_count
        FROM account a ORDER BY a.is_active DESC, a.id
    """).fetchall()
    return {"accounts": [dict(r) for r in rows],
            "active": next((r["id"] for r in rows if r["is_active"]), None)}


def api_config_get(conn):
    """返回当前配置（脱敏，不含敏感信息）"""
    cfg = load_config()
    return {"config": cfg}


def api_config_save(conn, payload):
    """保存用户自定义配置"""
    cfg = load_config()
    patch = payload.get("config") or {}
    if not isinstance(patch, dict):
        return {"error": "配置格式错误"}

    # 只允许改这些顶层键，避免误改坏
    allowed = {"classify", "peer_detect", "reply_templates", "collect", "ui"}
    for k, v in patch.items():
        if k in allowed:
            cfg[k] = v
    ok = save_config(cfg)
    return {"ok": ok}


def api_templates(conn):
    """话术模板"""
    return {"templates": TEMPLATES, "category_names": CATEGORY_NAMES,
            "category_icons": CATEGORY_ICONS}


def api_ui_meta(conn):
    """界面元信息，让前端可配置"""
    return {"ui": UI, "category_names": CATEGORY_NAMES,
            "category_icons": CATEGORY_ICONS}


def api_token_status(conn):
    """检查登录凭证状态"""
    env = dict(os.environ)
    env["PATH"] = os.path.expanduser("~/.local/bin") + ":" + env.get("PATH", "")
    try:
        r = subprocess.run([CLI, "auth", "status"], capture_output=True,
                           text=True, env=env, timeout=30)
        d = json.loads(r.stdout)
        dd = d.get("data", {})
        exp = dd.get("expires_at")
        remain = None
        if exp:
            try:
                dt = datetime.fromisoformat(exp)
                if dt.tzinfo is not None:
                    now = datetime.now(dt.tzinfo)
                else:
                    now = datetime.now()
                remain = int((dt - now).total_seconds() // 60)
            except Exception:
                pass
        return {
            "logged_in": dd.get("logged_in", False),
            "expires_at": exp,
            "remain_minutes": remain,
            "credential_status": dd.get("credential_status"),
        }
    except Exception as e:
        return {"logged_in": False, "error": str(e)[:200]}


# ===================== 写操作 =====================
VALID_STATUS = ("new", "contacted", "quoted", "won", "lost", "ignored")
VALID_CATEGORY = ("price", "coop", "ship", "ask", "like", "noise")


def api_lead_update(conn, payload):
    """更新线索状态 / 优先级 / 报价"""
    lid = payload.get("id")
    if not lid:
        return {"error": "missing id"}

    # 校验：拒绝非法状态值和分类值，避免脏数据写库
    if "status" in payload and payload["status"] not in VALID_STATUS:
        return {"error": f"非法状态值: {payload['status']}，可选 {VALID_STATUS}"}
    if "category" in payload and payload["category"] not in VALID_CATEGORY:
        return {"error": f"非法分类: {payload['category']}"}
    if "priority" in payload:
        try:
            pr = int(payload["priority"])
        except (TypeError, ValueError):
            return {"error": "优先级必须是数字"}
        if not (0 <= pr <= 100):
            return {"error": "优先级必须在 0-100 之间"}
        payload["priority"] = pr

    # 确认线索存在
    exist = conn.execute("SELECT id, account_id FROM lead WHERE id = ?", (lid,)).fetchone()
    if not exist:
        return {"error": f"线索 {lid} 不存在"}

    fields = []
    params = []
    for k in ("status", "priority", "quoted_price", "category"):
        if k in payload:
            fields.append(f"{k} = ?")
            params.append(payload[k])
    if payload.get("status") == "quoted":
        fields.append("quoted_at = ?")
        params.append(now_iso())
    if payload.get("status") in ("won", "lost"):
        fields.append("handled_at = ?")
        params.append(now_iso())
    if not fields:
        return {"error": "nothing to update"}
    fields.append("updated_at = ?")
    params.append(now_iso())
    params.append(lid)
    conn.execute(f"UPDATE lead SET {', '.join(fields)} WHERE id = ?", params)

    # 自动记一条跟进
    if payload.get("status") in ("contacted", "quoted", "won", "lost"):
        row = conn.execute(
            "SELECT customer_id, account_id FROM lead WHERE id=?", (lid,)).fetchone()
        if row and row["customer_id"]:
            action = {"contacted": "reply_comment", "quoted": "quote",
                      "won": "note", "lost": "note"}[payload["status"]]
            conn.execute("""
                INSERT INTO follow_up (account_id, customer_id, lead_id, action, content, created_at)
                VALUES (?,?,?,?,?,?)
            """, (row["account_id"], row["customer_id"], lid, action,
                  f"状态变更为 {payload['status']}", now_iso()))
    conn.commit()
    return {"ok": True}


def api_customer_update(conn, payload):
    cid = payload.get("id")
    if not cid:
        return {"error": "missing id"}
    fields, params = [], []
    for k in ("display_name", "phone", "wechat", "city", "notes", "unique_id"):
        if k in payload:
            fields.append(f"{k} = ?")
            params.append(payload[k])
    if not fields:
        return {"error": "nothing to update"}
    fields.append("updated_at = ?")
    params.append(now_iso())
    params.append(cid)
    conn.execute(f"UPDATE customer SET {', '.join(fields)} WHERE id = ?", params)
    conn.commit()
    return {"ok": True}


def api_customer_create(conn, payload, acct_id):
    name = (payload.get("display_name") or "").strip()
    if not name:
        return {"error": "请填写客户昵称"}
    now = now_iso()
    cid = conn.execute("""
        INSERT INTO customer
            (account_id, display_name, open_uid, unique_id, phone, wechat, city,
             source, source_desc, first_contact, last_contact, notes, created_at, updated_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (acct_id, name, payload.get("open_uid"), payload.get("unique_id"),
          payload.get("phone"), payload.get("wechat"), payload.get("city"),
          payload.get("source", "im"), payload.get("source_desc", "手动录入"),
          now, now, payload.get("notes"), now, now)).lastrowid
    conn.commit()
    return {"ok": True, "id": cid}


def api_followup_add(conn, payload, acct_id):
    cid = payload.get("customer_id")
    content = (payload.get("content") or "").strip()
    if not cid or not content:
        return {"error": "缺少客户或内容"}
    conn.execute("""
        INSERT INTO follow_up (account_id, customer_id, lead_id, action, content, result, created_at)
        VALUES (?,?,?,?,?,?,?)
    """, (acct_id, cid, payload.get("lead_id"), payload.get("action", "note"),
          content, payload.get("result"), now_iso()))
    conn.execute("UPDATE customer SET last_contact=?, updated_at=? WHERE id=?",
                 (now_iso(), now_iso(), cid))
    conn.commit()
    return {"ok": True}


def api_collect(conn):
    """触发后台采集（采集器自己会绑定/识别账号）"""
    global _collect_state
    with _collect_lock:
        if _collect_state["running"]:
            return {"ok": False, "message": "采集正在进行中"}
        _collect_state = {"running": True, "message": "启动中",
                          "started": now_iso()}

    def worker():
        global _collect_state
        try:
            _collect_state["message"] = "采集中"
            r = subprocess.run(
                [sys.executable, os.path.join(BASE_DIR, "collect.py")],
                capture_output=True, text=True, cwd=BASE_DIR, timeout=900)
            out = (r.stdout or "") + (r.stderr or "")
            subprocess.run(
                [sys.executable, os.path.join(BASE_DIR, "build_leads.py")],
                capture_output=True, text=True, cwd=BASE_DIR, timeout=300)
            _collect_state = {"running": False,
                              "message": "完成" if r.returncode == 0 else "有错误",
                              "started": _collect_state["started"],
                              "log": out[-3000:]}
        except Exception as e:
            _collect_state = {"running": False, "message": f"失败: {e}",
                              "started": _collect_state["started"]}
    threading.Thread(target=worker, daemon=True).start()
    return {"ok": True, "message": "已开始采集"}


# ===================== HTTP 处理 =====================
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=BASE_DIR, **kwargs)

    def log_message(self, fmt, *args):
        # 静默常规请求日志，只打错误
        if args and str(args[1] if len(args) > 1 else "").startswith(("4", "5")):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if not path.startswith("/api/"):
            return super().do_GET()

        conn = get_conn()
        try:
            acct_id = active_account_id(conn)
            if path == "/api/overview":
                return self._json(api_overview(conn, acct_id))
            if path == "/api/leads":
                return self._json(api_leads(conn, qs, acct_id))
            if path == "/api/awemes":
                return self._json(api_awemes(conn, acct_id))
            if path == "/api/customers":
                return self._json(api_customers(conn, acct_id))
            if path == "/api/customer":
                cid = qs.get("id", [""])[0]
                return self._json(api_customer_detail(conn, cid))
            if path == "/api/trend":
                return self._json(api_trend(conn, acct_id))
            if path == "/api/publish":
                return self._json(api_publish_schedule(conn, acct_id))
            if path == "/api/recon":
                kw = qs.get("kw", [""])[0]
                if not kw:
                    return self._json({"error": "缺少关键词"})
                return self._json(api_recon(
                    conn, kw, acct_id,
                    sort=qs.get("sort", ["digg"])[0],
                    period=qs.get("period", [""])[0]))
            if path == "/api/recon/stored":
                return self._json(api_competitor_stored(conn, acct_id))
            if path == "/api/peers":
                return self._json(api_peer_list(conn, acct_id))
            if path == "/api/token":
                return self._json(api_token_status(conn))
            if path == "/api/accounts":
                return self._json(api_accounts(conn))
            if path == "/api/config":
                return self._json(api_config_get(conn))
            if path == "/api/templates":
                return self._json(api_templates(conn))
            if path == "/api/ui":
                return self._json(api_ui_meta(conn))
            if path == "/api/collect/status":
                return self._json(_collect_state)
            return self._json({"error": "not found"}, 404)
        finally:
            conn.close()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            return self._json({"error": "bad json"}, 400)

        conn = get_conn()
        try:
            acct_id = active_account_id(conn)
            if path == "/api/lead/update":
                return self._json(api_lead_update(conn, payload))
            if path == "/api/customer/update":
                return self._json(api_customer_update(conn, payload))
            if path == "/api/customer/create":
                return self._json(api_customer_create(conn, payload, acct_id))
            if path == "/api/followup/add":
                return self._json(api_followup_add(conn, payload, acct_id))
            if path == "/api/publish/do":
                return self._json(api_publish_do(conn, payload, acct_id))
            if path == "/api/account/switch":
                ok = switch_account(conn, int(payload.get("id", 0)))
                return self._json({"ok": ok})
            if path == "/api/config/save":
                return self._json(api_config_save(conn, payload))
            if path == "/api/collect":
                conn.close()
                conn = get_conn()
                return self._json(api_collect(conn))
            return self._json({"error": "not found"}, 404)
        finally:
            conn.close()


def main():
    init_db()
    print("=" * 58)
    print("  抖音运营工作台")
    print(f"  打开: http://{HOST}:{PORT}")
    print(f"  数据库: {DB_PATH}")
    print("  按 Ctrl+C 停止")
    print("=" * 58)
    try:
        httpd = HTTPServer((HOST, PORT), Handler)
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    except OSError as e:
        print(f"\n启动失败: {e}")
        print(f"端口 {PORT} 可能已被占用")


if __name__ == "__main__":
    main()
