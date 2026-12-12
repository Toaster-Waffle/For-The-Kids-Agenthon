"""SQLite storage (stdlib sqlite3). Default file: data/toy_drives.db (gitignored)."""
from __future__ import annotations

import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

ROOT = Path(__file__).resolve().parent.parent


def db_path() -> Path:
    p = Path(os.getenv("TOY_DRIVE_DB", "data/toy_drives.db"))
    return p if p.is_absolute() else ROOT / p


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)  # auto-create data/
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


SCHEMA = """
CREATE TABLE IF NOT EXISTS drive_cache (
    cache_key TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS donor_submissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    program_name TEXT NOT NULL,
    organization TEXT NOT NULL,
    contact_name TEXT, contact_email TEXT,
    zip_code TEXT, address TEXT, dates_or_deadline TEXT,
    description TEXT, direct_link TEXT,
    status TEXT NOT NULL DEFAULT 'preview',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS flagged_listings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    program_name TEXT NOT NULL, organization TEXT, zip_code TEXT,
    direct_link TEXT, reason TEXT NOT NULL, details TEXT, contact TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS escalations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL, message TEXT NOT NULL,
    name TEXT, contact TEXT, zip_code TEXT, kids_ages TEXT,
    urgent INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL
);
"""


def init_db() -> None:
    with connect() as c:
        c.executescript(SCHEMA)


def _insert(table: str, values: Dict[str, Any]) -> int:
    cols = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    with connect() as c:
        c.executescript(SCHEMA)  # cheap + idempotent; keeps tests/imports simple
        cur = c.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", list(values.values()))
        return int(cur.lastrowid)


def _rows(table: str, limit: int) -> List[Dict[str, Any]]:
    with connect() as c:
        c.executescript(SCHEMA)
        cur = c.execute(f"SELECT * FROM {table} ORDER BY id DESC LIMIT ?", (int(limit),))
        return [dict(r) for r in cur.fetchall()]


def _row(table: str, row_id: int) -> Optional[Dict[str, Any]]:
    with connect() as c:
        r = c.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
        return dict(r) if r else None


# --- drive cache ------------------------------------------------------------
def cache_get(key: str) -> Optional[str]:
    with connect() as c:
        c.executescript(SCHEMA)
        r = c.execute("SELECT payload, expires_at FROM drive_cache WHERE cache_key = ?", (key,)).fetchone()
        if not r:
            return None
        if r["expires_at"] < time.time():
            c.execute("DELETE FROM drive_cache WHERE cache_key = ?", (key,))
            return None
        return r["payload"]


def cache_put(key: str, payload: str, expires_at: float) -> None:
    with connect() as c:
        c.executescript(SCHEMA)
        c.execute(
            "INSERT OR REPLACE INTO drive_cache (cache_key, payload, expires_at) VALUES (?, ?, ?)",
            (key, payload, expires_at),
        )


def cache_purge() -> int:
    with connect() as c:
        c.executescript(SCHEMA)
        return c.execute("DELETE FROM drive_cache WHERE expires_at < ?", (time.time(),)).rowcount


# --- donor submissions ------------------------------------------------------
def add_donor_submission(data: Dict[str, Any]) -> Dict[str, Any]:
    row = dict(data, status="preview", created_at=now_iso())
    row_id = _insert("donor_submissions", row)
    return _row("donor_submissions", row_id)  # type: ignore[return-value]


def list_donor_submissions(limit: int = 50) -> List[Dict[str, Any]]:
    return _rows("donor_submissions", limit)


# --- flagged listings -------------------------------------------------------
def add_flag(data: Dict[str, Any]) -> Dict[str, Any]:
    row_id = _insert("flagged_listings", dict(data, created_at=now_iso()))
    return _row("flagged_listings", row_id)  # type: ignore[return-value]


def list_flags(limit: int = 100) -> List[Dict[str, Any]]:
    return _rows("flagged_listings", limit)


# --- escalations ------------------------------------------------------------
def add_escalation(data: Dict[str, Any]) -> Dict[str, Any]:
    row = dict(data, urgent=1 if data.get("urgent") else 0, created_at=now_iso())
    row_id = _insert("escalations", row)
    return _row("escalations", row_id)  # type: ignore[return-value]


def list_escalations(limit: int = 100) -> List[Dict[str, Any]]:
    return _rows("escalations", limit)
