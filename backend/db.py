"""SQLite storage (stdlib sqlite3). Default file: data/toy_drives.db (gitignored)."""
from __future__ import annotations

import json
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


# --- donor accounts, sessions, pledges --------------------------------------
# Passwords are stored only as salted scrypt hashes (see backend/donor_accounts.py).
# Session cookies are random tokens; only their SHA-256 digest is stored here.
ACCOUNT_SCHEMA = """
CREATE TABLE IF NOT EXISTS donors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    address TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    auth_provider TEXT NOT NULL DEFAULT 'password',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS donor_sessions (
    token_hash TEXT PRIMARY KEY,
    donor_id INTEGER NOT NULL REFERENCES donors(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS donor_pledges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    donor_id INTEGER NOT NULL REFERENCES donors(id) ON DELETE CASCADE,
    toy_types TEXT NOT NULL,
    age_groups TEXT NOT NULL,
    estimated_value REAL NOT NULL,
    quantity INTEGER,
    dropoff_preference TEXT NOT NULL DEFAULT 'either',
    notes TEXT,
    status TEXT NOT NULL DEFAULT 'pledged',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_donor_pledges_donor ON donor_pledges(donor_id);
"""

_PUBLIC_DONOR_COLS = "id, full_name, address, email, username, auth_provider, created_at"


def _account_conn(c: sqlite3.Connection) -> None:
    c.executescript(ACCOUNT_SCHEMA)
    # Safe migration for databases created before demo social sign-in existed.
    cols = {r["name"] for r in c.execute("PRAGMA table_info(donors)").fetchall()}
    if "auth_provider" not in cols:
        try:
            c.execute("ALTER TABLE donors ADD COLUMN auth_provider TEXT NOT NULL DEFAULT 'password'")
        except sqlite3.OperationalError as exc:  # another request migrated it first
            if "duplicate column" not in str(exc).lower():
                raise
    c.execute("PRAGMA foreign_keys = ON")


def create_donor(data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Insert a donor. Returns None if the username or email is already taken."""
    with connect() as c:
        _account_conn(c)
        try:
            cur = c.execute(
                "INSERT INTO donors (full_name, address, email, username, password_hash, auth_provider, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (data["full_name"], data["address"], data["email"], data["username"], data["password_hash"],
                 data.get("auth_provider", "password"), now_iso()),
            )
        except sqlite3.IntegrityError:
            return None
        r = c.execute("SELECT %s FROM donors WHERE id = ?" % _PUBLIC_DONOR_COLS, (cur.lastrowid,)).fetchone()
        return dict(r)


def donor_by_email(email: str) -> Optional[Dict[str, Any]]:
    with connect() as c:
        _account_conn(c)
        r = c.execute("SELECT %s FROM donors WHERE email = ? LIMIT 1" % _PUBLIC_DONOR_COLS, (email,)).fetchone()
        return dict(r) if r else None


def donor_by_username(username: str) -> Optional[Dict[str, Any]]:
    with connect() as c:
        _account_conn(c)
        r = c.execute("SELECT %s FROM donors WHERE username = ? LIMIT 1" % _PUBLIC_DONOR_COLS, (username,)).fetchone()
        return dict(r) if r else None


def donor_exists(username: str, email: str) -> Dict[str, bool]:
    with connect() as c:
        _account_conn(c)
        u = c.execute("SELECT 1 FROM donors WHERE username = ?", (username,)).fetchone()
        e = c.execute("SELECT 1 FROM donors WHERE email = ?", (email,)).fetchone()
        return {"username": bool(u), "email": bool(e)}


def donor_for_login(identifier: str) -> Optional[Dict[str, Any]]:
    """Look up by username or email (case-insensitive). Includes password_hash: never return it to clients."""
    with connect() as c:
        _account_conn(c)
        r = c.execute("SELECT * FROM donors WHERE username = ? OR email = ? LIMIT 1", (identifier, identifier)).fetchone()
        return dict(r) if r else None


def create_donor_session(donor_id: int, token_hash: str, expires_at: float) -> None:
    with connect() as c:
        _account_conn(c)
        c.execute("DELETE FROM donor_sessions WHERE expires_at < ?", (time.time(),))
        c.execute(
            "INSERT INTO donor_sessions (token_hash, donor_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (token_hash, donor_id, now_iso(), expires_at),
        )


def donor_for_session(token_hash: str) -> Optional[Dict[str, Any]]:
    with connect() as c:
        _account_conn(c)
        r = c.execute(
            "SELECT d.id, d.full_name, d.address, d.email, d.username, d.auth_provider, d.created_at FROM donor_sessions s "
            "JOIN donors d ON d.id = s.donor_id WHERE s.token_hash = ? AND s.expires_at > ?",
            (token_hash, time.time()),
        ).fetchone()
        return dict(r) if r else None


def delete_donor_session(token_hash: str) -> None:
    with connect() as c:
        _account_conn(c)
        c.execute("DELETE FROM donor_sessions WHERE token_hash = ?", (token_hash,))


def add_pledge(donor_id: int, data: Dict[str, Any]) -> Dict[str, Any]:
    with connect() as c:
        _account_conn(c)
        cur = c.execute(
            "INSERT INTO donor_pledges (donor_id, toy_types, age_groups, estimated_value, quantity, dropoff_preference, notes, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'pledged', ?)",
            (donor_id, json.dumps(data["toy_types"]), json.dumps(data["age_groups"]), data["estimated_value"],
             data.get("quantity"), data.get("dropoff_preference", "either"), data.get("notes"), now_iso()),
        )
        return _pledge_dict(c.execute("SELECT * FROM donor_pledges WHERE id = ?", (cur.lastrowid,)).fetchone())


def list_pledges(donor_id: int, limit: int = 100) -> List[Dict[str, Any]]:
    with connect() as c:
        _account_conn(c)
        rows = c.execute(
            "SELECT * FROM donor_pledges WHERE donor_id = ? ORDER BY id DESC LIMIT ?", (donor_id, int(limit))
        ).fetchall()
        return [_pledge_dict(r) for r in rows]


def pledge_stats(donor_id: int) -> Dict[str, Any]:
    with connect() as c:
        _account_conn(c)
        r = c.execute(
            "SELECT COUNT(*) AS n, COALESCE(SUM(estimated_value), 0) AS total, COALESCE(SUM(quantity), 0) AS items "
            "FROM donor_pledges WHERE donor_id = ?", (donor_id,)
        ).fetchone()
        return {"pledge_count": r["n"], "total_value": round(float(r["total"]), 2), "total_items": int(r["items"])}


def _pledge_dict(r: sqlite3.Row) -> Dict[str, Any]:
    d = dict(r)
    d["toy_types"] = json.loads(d["toy_types"])
    d["age_groups"] = json.loads(d["age_groups"])
    d.pop("donor_id", None)
    return d
