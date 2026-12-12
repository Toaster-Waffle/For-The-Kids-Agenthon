"""Tiny TTL cache: in-memory first, SQLite second (survives restarts)."""
from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, Optional, Tuple

from . import db

_mem: Dict[str, Tuple[float, str]] = {}


def default_ttl() -> int:
    try:
        return max(0, int(os.getenv("CACHE_TTL_SECONDS", "1800")))
    except ValueError:
        return 1800


def get(key: str) -> Optional[Any]:
    hit = _mem.get(key)
    if hit and hit[0] > time.time():
        try:
            return json.loads(hit[1])
        except ValueError:
            pass
    _mem.pop(key, None)
    try:
        payload = db.cache_get(key)
    except Exception:  # cache must never break a search
        return None
    if payload is None:
        return None
    try:
        value = json.loads(payload)
    except (TypeError, ValueError):  # corrupt row -> treat as a cache miss
        return None
    _mem[key] = (time.time() + default_ttl(), payload)
    return value


def set(key: str, value: Any, ttl: Optional[int] = None) -> None:  # noqa: A001
    ttl = default_ttl() if ttl is None else ttl
    if ttl <= 0:
        return
    payload = json.dumps(value)
    expires = time.time() + ttl
    _mem[key] = (expires, payload)
    try:
        db.cache_put(key, payload, expires)
    except Exception:
        pass


def clear() -> None:
    _mem.clear()
