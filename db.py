#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
抖音运营工作台 · 数据库层

多账号设计：
- account 表存账号信息，所有业务表通过 account_id 隔离
- 未登录时用一个默认 account（id=1）占位，登录后绑定 open_uid
- 所有查询默认带 account_id 过滤，避免串号

只用标准库 sqlite3，零依赖。
"""
import sqlite3
import os
from datetime import datetime

from config import load_config

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_cfg = load_config()
DB_PATH = os.path.join(BASE_DIR, "data", "douyin.db")

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

-- ============ 账号 ============
CREATE TABLE IF NOT EXISTS account (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    open_uid        TEXT UNIQUE,            -- 抖音 open_uid，登录后回填
    nickname        TEXT,
    signature       TEXT,
    avatar_url      TEXT,
    is_active       INTEGER DEFAULT 0,      -- 当前选中的账号
    created_at      TEXT,
    last_login_at   TEXT
);

-- ============ 账号快照（每账号每天一条）============
CREATE TABLE IF NOT EXISTS account_snapshot (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id      INTEGER NOT NULL DEFAULT 1,
    captured_at     TEXT NOT NULL,
    captured_date   TEXT NOT NULL,
    nickname        TEXT,
    follower_count  INTEGER,
    following_count INTEGER,
    aweme_count     INTEGER,
    total_favorited INTEGER,
    signature       TEXT,
    raw_json        TEXT,
    UNIQUE(account_id, captured_date),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);

-- ============ 作品 ============
CREATE TABLE IF NOT EXISTS aweme (
    account_id      INTEGER NOT NULL DEFAULT 1,
    aweme_id        TEXT NOT NULL,
    title           TEXT,
    description     TEXT,
    caption         TEXT,
    create_time     TEXT,
    create_ts       INTEGER,
    cover_url       TEXT,
    share_url       TEXT,
    is_hidden       INTEGER DEFAULT 0,
    duration_ms     INTEGER,
    first_seen_at   TEXT,
    last_seen_at    TEXT,
    raw_json        TEXT,
    PRIMARY KEY (account_id, aweme_id),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_aweme_create ON aweme(account_id, create_ts DESC);

-- ============ 作品数据快照 ============
CREATE TABLE IF NOT EXISTS aweme_stat (
    account_id      INTEGER NOT NULL DEFAULT 1,
    aweme_id        TEXT NOT NULL,
    captured_at     TEXT NOT NULL,
    captured_date   TEXT NOT NULL,
    digg            INTEGER DEFAULT 0,
    comment         INTEGER DEFAULT 0,
    collect         INTEGER DEFAULT 0,
    share           INTEGER DEFAULT 0,
    PRIMARY KEY (account_id, aweme_id, captured_date),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_stat_date ON aweme_stat(account_id, captured_date);

-- ============ 评论 ============
CREATE TABLE IF NOT EXISTS comment (
    account_id      INTEGER NOT NULL DEFAULT 1,
    cid             TEXT NOT NULL,
    aweme_id        TEXT NOT NULL,
    text            TEXT,
    nick_name       TEXT,
    open_uid        TEXT,
    unique_id       TEXT,
    avatar_url      TEXT,
    create_ts       INTEGER,
    create_time     TEXT,
    digg_count      INTEGER DEFAULT 0,
    reply_id        TEXT,
    reply_to_reply  TEXT,
    text_extra      TEXT,
    first_seen_at   TEXT,
    raw_json        TEXT,
    PRIMARY KEY (account_id, cid),
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_comment_aweme ON comment(account_id, aweme_id);
CREATE INDEX IF NOT EXISTS idx_comment_time ON comment(account_id, create_ts DESC);

-- ============ 采集覆盖度 ============
CREATE TABLE IF NOT EXISTS collect_coverage (
    account_id      INTEGER NOT NULL DEFAULT 1,
    aweme_id        TEXT NOT NULL,
    checked_at      TEXT NOT NULL,
    reported_total  INTEGER,
    fetched_count   INTEGER,
    coverage_pct    REAL,
    PRIMARY KEY (account_id, aweme_id, checked_at)
);

-- ============ 客户 ============
CREATE TABLE IF NOT EXISTS customer (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id      INTEGER NOT NULL DEFAULT 1,
    display_name    TEXT NOT NULL,
    open_uid        TEXT,
    unique_id       TEXT,
    phone           TEXT,
    wechat          TEXT,
    city            TEXT,
    source          TEXT,
    source_aweme_id TEXT,
    source_desc     TEXT,
    first_contact   TEXT,
    last_contact    TEXT,
    notes           TEXT,
    created_at      TEXT,
    updated_at      TEXT,
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_customer_acct ON customer(account_id);
CREATE INDEX IF NOT EXISTS idx_customer_uid ON customer(account_id, open_uid);
CREATE INDEX IF NOT EXISTS idx_customer_name ON customer(account_id, display_name);

-- ============ 线索 ============
CREATE TABLE IF NOT EXISTS lead (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id      INTEGER NOT NULL DEFAULT 1,
    customer_id     INTEGER,
    channel         TEXT NOT NULL,
    aweme_id        TEXT,
    comment_cid     TEXT,
    raw_text        TEXT,
    category        TEXT,
    category_score  INTEGER DEFAULT 0,
    status          TEXT DEFAULT 'new',
    priority        INTEGER DEFAULT 0,
    quoted_price    TEXT,
    quoted_at       TEXT,
    handled_at      TEXT,
    created_at      TEXT,
    updated_at      TEXT,
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE,
    FOREIGN KEY (customer_id) REFERENCES customer(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_lead_status ON lead(account_id, status);
CREATE INDEX IF NOT EXISTS idx_lead_cat ON lead(account_id, category);
CREATE INDEX IF NOT EXISTS idx_lead_customer ON lead(customer_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_lead_comment
    ON lead(account_id, comment_cid) WHERE comment_cid IS NOT NULL;

-- ============ 跟进记录 ============
CREATE TABLE IF NOT EXISTS follow_up (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id      INTEGER NOT NULL DEFAULT 1,
    customer_id     INTEGER NOT NULL,
    lead_id         INTEGER,
    action          TEXT,
    content         TEXT,
    result          TEXT,
    created_at      TEXT,
    FOREIGN KEY (account_id) REFERENCES account(id) ON DELETE CASCADE,
    FOREIGN KEY (customer_id) REFERENCES customer(id) ON DELETE CASCADE,
    FOREIGN KEY (lead_id) REFERENCES lead(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_followup_customer ON follow_up(customer_id);

-- ============ 我发出的回复 ============
CREATE TABLE IF NOT EXISTS my_reply (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id      INTEGER NOT NULL DEFAULT 1,
    lead_id         INTEGER,
    aweme_id        TEXT,
    target_cid      TEXT,
    content         TEXT,
    log_id          TEXT,
    sent_at         TEXT,
    ok              INTEGER DEFAULT 0
);

-- ============ 竞品 ============
CREATE TABLE IF NOT EXISTS competitor (
    account_id      INTEGER NOT NULL DEFAULT 1,
    aweme_id        TEXT NOT NULL,
    keyword         TEXT,
    title           TEXT,
    author_name     TEXT,
    create_time     TEXT,
    digg            INTEGER,
    cover_url       TEXT,
    captured_at     TEXT,
    raw_json        TEXT,
    PRIMARY KEY (account_id, aweme_id)
);
CREATE INDEX IF NOT EXISTS idx_comp_kw ON competitor(account_id, keyword);

-- ============ 采集日志 ============
CREATE TABLE IF NOT EXISTS collect_run (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id      INTEGER NOT NULL DEFAULT 1,
    started_at      TEXT,
    finished_at     TEXT,
    status          TEXT,
    stage           TEXT,
    aweme_total     INTEGER,
    aweme_fetched   INTEGER,
    comment_total   INTEGER,
    comment_fetched INTEGER,
    error           TEXT,
    dry_run         INTEGER DEFAULT 0
);

-- ============ 发布草稿 ============
CREATE TABLE IF NOT EXISTS publish_draft (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id      INTEGER NOT NULL DEFAULT 1,
    video_path      TEXT,
    title           TEXT,
    hashtags        TEXT,
    cover_ts        REAL,
    privacy         INTEGER DEFAULT 0,
    download_type   INTEGER DEFAULT 0,
    poi_id          TEXT,
    status          TEXT DEFAULT 'draft',
    aweme_id        TEXT,
    video_id        TEXT,
    created_at      TEXT,
    published_at    TEXT,
    error           TEXT
);

-- ============ 发布计划 ============
CREATE TABLE IF NOT EXISTS publish_schedule (
    account_id      INTEGER NOT NULL DEFAULT 1,
    plan_date       TEXT NOT NULL,
    planned         INTEGER DEFAULT 0,
    published       INTEGER DEFAULT 0,
    note            TEXT,
    PRIMARY KEY (account_id, plan_date)
);
"""


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = get_conn()
    conn.executescript(SCHEMA)
    # 确保至少有一个账号
    row = conn.execute("SELECT COUNT(*) FROM account").fetchone()
    if row[0] == 0:
        conn.execute("""
            INSERT INTO account (open_uid, nickname, is_active, created_at)
            VALUES (NULL, '默认账号', 1, ?)
        """, (now_iso(),))
    conn.commit()
    conn.close()
    return DB_PATH


def get_active_account(conn):
    """获取当前选中的账号，没有则创建默认"""
    row = conn.execute("SELECT * FROM account WHERE is_active=1 LIMIT 1").fetchone()
    if row:
        return row
    row = conn.execute("SELECT * FROM account ORDER BY id LIMIT 1").fetchone()
    if row:
        conn.execute("UPDATE account SET is_active=1 WHERE id=?", (row["id"],))
        conn.commit()
        return row
    cur = conn.execute("""
        INSERT INTO account (open_uid, nickname, is_active, created_at)
        VALUES (NULL, '默认账号', 1, ?)
    """, (now_iso(),))
    conn.commit()
    return conn.execute("SELECT * FROM account WHERE id=?", (cur.lastrowid,)).fetchone()


def active_account_id(conn):
    return get_active_account(conn)["id"]


def bind_account(conn, open_uid, nickname=None, signature=None, avatar_url=None):
    """登录后把账号信息绑定到当前活跃账号；若 open_uid 已存在则切换过去"""
    if open_uid:
        exist = conn.execute(
            "SELECT * FROM account WHERE open_uid=?", (open_uid,)).fetchone()
        if exist:
            conn.execute("UPDATE account SET is_active=0")
            conn.execute("""
                UPDATE account SET is_active=1, nickname=COALESCE(?, nickname),
                       signature=COALESCE(?, signature),
                       avatar_url=COALESCE(?, avatar_url),
                       last_login_at=?
                WHERE id=?
            """, (nickname, signature, avatar_url, now_iso(), exist["id"]))
            conn.commit()
            return exist["id"]

    # 绑定到当前活跃账号
    acct = get_active_account(conn)
    conn.execute("""
        UPDATE account SET open_uid=?, nickname=COALESCE(?, nickname),
               signature=COALESCE(?, signature),
               avatar_url=COALESCE(?, avatar_url),
               last_login_at=?
        WHERE id=?
    """, (open_uid, nickname, signature, avatar_url, now_iso(), acct["id"]))
    conn.commit()
    return acct["id"]


def switch_account(conn, account_id):
    """切换活跃账号"""
    row = conn.execute("SELECT id FROM account WHERE id=?", (account_id,)).fetchone()
    if not row:
        return False
    conn.execute("UPDATE account SET is_active=0")
    conn.execute("UPDATE account SET is_active=1 WHERE id=?", (account_id,))
    conn.commit()
    return True


def now_iso():
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def today_str():
    return datetime.now().strftime("%Y-%m-%d")


if __name__ == "__main__":
    p = init_db()
    print(f"数据库已初始化: {p}")
    conn = get_conn()
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    )]
    print(f"共 {len(tables)} 张表")
    acct = get_active_account(conn)
    print(f"活跃账号: id={acct['id']} nickname={acct['nickname']} uid={acct['open_uid']}")
    conn.close()
