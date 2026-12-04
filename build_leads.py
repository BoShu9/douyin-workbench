#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
线索生成器 —— 把采集到的评论变成线索，并自动建立客户档案

每次运行都是幂等的：已有的线索不会重复创建，
但分类结果会更新（改了关键词规则后重跑即可生效）。

用法：
    python3 build_leads.py
"""
from datetime import datetime

from db import get_conn, init_db, now_iso, get_active_account
from classify import classify, CATEGORY_NAMES, ACTIONABLE, CATEGORY_ICONS


def main():
    init_db()
    conn = get_conn()
    acct = get_active_account(conn)
    acct_id = acct["id"]

    # ---- 1. 处理评论 → 线索 ----
    comments = conn.execute("""
        SELECT c.*, a.title AS aweme_title
        FROM comment c
        LEFT JOIN aweme a ON c.account_id = a.account_id AND c.aweme_id = a.aweme_id
        WHERE c.account_id = ?
          AND (c.reply_id IS NULL OR c.reply_id = '' OR c.reply_id = '0')
    """, (acct_id,)).fetchall()

    print(f"账号 #{acct_id}（{acct['nickname']}）扫描 {len(comments)} 条一级评论...")

    created = 0
    updated = 0

    for cm in comments:
        text = cm["text"] or ""
        cat, score, pri = classify(text)

        # 找或建客户
        uid = cm["open_uid"]
        nick = cm["nick_name"] or "未知用户"
        cust = None
        if uid:
            cust = conn.execute(
                "SELECT id FROM customer WHERE account_id=? AND open_uid = ?",
                (acct_id, uid)).fetchone()
        if not cust:
            cust = conn.execute(
                "SELECT id FROM customer WHERE account_id=? AND display_name = ?",
                (acct_id, nick)).fetchone()

        if cust:
            customer_id = cust["id"]
            conn.execute("""
                UPDATE customer SET last_contact = ?, updated_at = ?
                WHERE id = ?
            """, (cm["create_time"], now_iso(), customer_id))
        else:
            ct = cm["create_time"] or now_iso()
            customer_id = conn.execute("""
                INSERT INTO customer
                    (account_id, display_name, open_uid, unique_id, source,
                     source_aweme_id, source_desc, first_contact, last_contact,
                     created_at, updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """, (acct_id, nick, uid, cm["unique_id"], "comment", cm["aweme_id"],
                  (cm["aweme_title"] or "")[:100], ct, ct,
                  now_iso(), now_iso())).lastrowid

        # 找或建线索
        existing = conn.execute(
            "SELECT id FROM lead WHERE account_id=? AND comment_cid = ?",
            (acct_id, cm["cid"])).fetchone()

        if existing:
            conn.execute("""
                UPDATE lead SET category = ?, category_score = ?, priority = ?,
                                updated_at = ?
                WHERE id = ?
            """, (cat, score, pri, now_iso(), existing["id"]))
            updated += 1
        else:
            status = "ignored" if cat == "noise" else "new"
            conn.execute("""
                INSERT INTO lead
                    (account_id, customer_id, channel, aweme_id, comment_cid, raw_text,
                     category, category_score, status, priority, created_at, updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """, (acct_id, customer_id, "comment", cm["aweme_id"], cm["cid"], text,
                  cat, score, status, pri, now_iso(), now_iso()))
            created += 1

    conn.commit()

    # ---- 2. 统计 ----
    total = conn.execute("SELECT COUNT(*) FROM lead WHERE account_id=?", (acct_id,)).fetchone()[0]
    actionable = conn.execute(
        f"SELECT COUNT(*) FROM lead WHERE account_id=? AND category IN ({','.join('?'*len(ACTIONABLE))})",
        (acct_id, *ACTIONABLE)).fetchone()[0]
    pending = conn.execute(
        "SELECT COUNT(*) FROM lead WHERE account_id=? AND status = 'new'",
        (acct_id,)).fetchone()[0]

    print()
    print("=" * 60)
    print(f"线索生成完成")
    print(f"  新增 {created} 条，更新 {updated} 条，共 {total} 条")
    print(f"  有效商机 {actionable} 条（{actionable*100//total if total else 0}%）")
    print(f"  待处理 {pending} 条")
    print("=" * 60)
    print()

    print("按分类统计：")
    for r in conn.execute("""
        SELECT category, COUNT(*) n FROM lead WHERE account_id=?
        GROUP BY category ORDER BY n DESC
    """, (acct_id,)):
        name = CATEGORY_NAMES.get(r["category"], r["category"])
        print(f"  {name:6} {r['n']:>3} 条")

    print()
    print("待处理线索（按优先级排序）：")
    print("-" * 70)
    rows = conn.execute("""
        SELECT l.*, c.display_name, c.unique_id, a.title AS aweme_title
        FROM lead l
        LEFT JOIN customer c ON l.customer_id = c.id
        LEFT JOIN aweme a ON l.account_id = a.account_id AND l.aweme_id = a.aweme_id
        WHERE l.account_id = ? AND l.status = 'new'
        ORDER BY l.priority DESC, l.created_at DESC
    """, (acct_id,)).fetchall()

    for r in rows:
        name = CATEGORY_NAMES.get(r["category"], r["category"])
        print(f"[{name}] P{r['priority']:>3} | {r['display_name'][:14]:14} | {r['raw_text'][:40]}")

    conn.close()


if __name__ == "__main__":
    main()
