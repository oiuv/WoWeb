"""Site-side SQLite storage for the player portal.

Only WoWeb's own data lives here (sessions, recharge orders, audit trail).
The game databases are never restructured: we read them, and the only game
write this package ever performs is the ``account.dp`` increment on an
approved recharge (see ``portal.py``).
"""

from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path

LOG = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DATABASE = DATA_DIR / "woweb.sqlite3"

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS woweb_session (
    token_hash  TEXT    NOT NULL PRIMARY KEY,
    account_id  INTEGER NOT NULL,
    username    TEXT    NOT NULL,
    realm       TEXT    NOT NULL,
    ip          TEXT,
    created_at  INTEGER NOT NULL,
    last_seen   INTEGER NOT NULL,
    expires_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_session_account ON woweb_session(account_id);

CREATE TABLE IF NOT EXISTS woweb_order (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    order_no     TEXT    NOT NULL UNIQUE,
    account_id   INTEGER NOT NULL,
    username     TEXT    NOT NULL,
    realm        TEXT    NOT NULL,
    amount_yuan  INTEGER NOT NULL,
    points       INTEGER NOT NULL,
    dp_delta     INTEGER NOT NULL,
    tail6        TEXT    NOT NULL,
    trade_time   TEXT    NOT NULL,
    status       TEXT    NOT NULL DEFAULT 'pending',
    note         TEXT,
    reviewer     TEXT,
    reviewed_at  TEXT,
    dp_before    INTEGER,
    dp_after     INTEGER,
    created_at   TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);
-- 尾号可留空，只有填写了尾号才做「同一笔收款」去重
CREATE UNIQUE INDEX IF NOT EXISTS ux_order_receipt_v2
    ON woweb_order(realm, tail6, trade_time)
    WHERE tail6 <> '' AND status IN ('pending', 'approving', 'approved');
CREATE INDEX IF NOT EXISTS ix_order_account ON woweb_order(account_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_order_status ON woweb_order(status, created_at DESC);

CREATE TABLE IF NOT EXISTS woweb_login (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL,
    username   TEXT    NOT NULL,
    realm      TEXT    NOT NULL,
    ip         TEXT,
    agent      TEXT,
    ok         INTEGER NOT NULL DEFAULT 1,
    at         TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS ix_login_account ON woweb_login(account_id, at DESC);
CREATE TABLE IF NOT EXISTS woweb_bug (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id  INTEGER,
    username    TEXT,
    category    TEXT NOT NULL,
    title       TEXT NOT NULL,
    detail      TEXT NOT NULL,
    character   TEXT,
    contact     TEXT,
    status      TEXT NOT NULL DEFAULT 'pending',
    admin_note  TEXT,
    updated_by  TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at  TEXT
);
CREATE INDEX IF NOT EXISTS ix_bug_account ON woweb_bug(account_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_bug_status ON woweb_bug(status, created_at DESC);

CREATE TABLE IF NOT EXISTS woweb_bug_comment (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    bug_id     INTEGER NOT NULL,
    account_id INTEGER,
    username   TEXT,
    character  TEXT,
    body       TEXT NOT NULL,
    image      TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS ix_bug_comment ON woweb_bug_comment(bug_id, id);

CREATE TABLE IF NOT EXISTS woweb_audit (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    at         TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    actor      TEXT,
    ip         TEXT,
    action     TEXT    NOT NULL,
    target     TEXT,
    detail     TEXT
);
"""


MIGRATIONS = [
    # (column, definition) added to woweb_order after the first release
    ("items", "TEXT"),
]

BUG_MIGRATIONS = [
    # (column, definition) added to woweb_bug after the first release
    ("image", "TEXT"),
]

COMMENT_MIGRATIONS = [
    # (column, definition) added to woweb_bug_comment after the first release
    ("image", "TEXT"),
]


def initialise() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with connection() as db:
        db.executescript(SCHEMA)
        existing = {row["name"] for row in db.execute("PRAGMA table_info(woweb_order)")}
        db.execute("DROP INDEX IF EXISTS ux_order_receipt")
        for column, definition in MIGRATIONS:
            if column not in existing:
                db.execute(f"ALTER TABLE woweb_order ADD COLUMN {column} {definition}")
                LOG.info("Added woweb_order.%s", column)
        bug_columns = {row["name"] for row in db.execute("PRAGMA table_info(woweb_bug)")}
        for column, definition in BUG_MIGRATIONS:
            if column not in bug_columns:
                db.execute(f"ALTER TABLE woweb_bug ADD COLUMN {column} {definition}")
                LOG.info("Added woweb_bug.%s", column)
        comment_columns = {row["name"] for row in db.execute("PRAGMA table_info(woweb_bug_comment)")}
        for column, definition in COMMENT_MIGRATIONS:
            if column not in comment_columns:
                db.execute(f"ALTER TABLE woweb_bug_comment ADD COLUMN {column} {definition}")
                LOG.info("Added woweb_bug_comment.%s", column)
    LOG.info("Site database ready at %s", DATABASE)


@contextmanager
def connection():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATABASE, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA busy_timeout = 10000")
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def audit(action: str, actor: str | None = None, ip: str | None = None,
          target: str | None = None, detail: str | None = None) -> None:
    with connection() as db:
        db.execute(
            "INSERT INTO woweb_audit (actor, ip, action, target, detail) VALUES (?, ?, ?, ?, ?)",
            (actor, ip, action, target, detail),
        )
