"""Shared fixtures for the QC suite.

Rules enforced here:
  * every test uses its own temp SQLite file (TOY_DRIVE_DB) - the repo's data/ DB is never touched
  * no real network: xAI calls are served by httpx.MockTransport
  * no real secret anywhere: only an obviously fake key is ever set
  * no .env is ever created
"""
import json
import os
import sqlite3
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FAKE_KEY = "FAKE-TEST-KEY-not-a-real-secret-0000"

# --- the contract, spelled out independently of the production helper -----------------------------
SF_ALLOWED_ZIPS = (
    [str(z) for z in range(94102, 94130)] + [str(z) for z in range(94131, 94135)] + ["94158"]
)
# User-specified strict mainland-SF bounds (tighter than backend.models.SF_BBOX).
STRICT_LAT = (37.708, 37.812)
STRICT_LNG = (-122.515, -122.380)


@pytest.fixture(scope="session", autouse=True)
def _repo_guard():
    """The suite must not create .env / touch the repo DB."""
    repo_db = ROOT / "data" / "toy_drives.db"
    before = repo_db.stat().st_mtime_ns if repo_db.exists() else None
    env_before = (ROOT / ".env").exists()
    yield
    assert (ROOT / ".env").exists() == env_before, "test run created/removed a .env file"
    after = repo_db.stat().st_mtime_ns if repo_db.exists() else None
    assert before == after, "test run modified the repo's data/toy_drives.db"


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    from backend import cache

    db_file = tmp_path / "qc_test.db"
    monkeypatch.setenv("TOY_DRIVE_DB", str(db_file))
    for var in ("XAI_API_KEY", "MOCK_MODE", "HR_ADMIN_TOKEN", "CACHE_TTL_SECONDS", "XAI_MODEL"):
        monkeypatch.delenv(var, raising=False)
    cache.clear()
    yield db_file
    cache.clear()


@pytest.fixture
def db_file(_isolate):
    return _isolate


@pytest.fixture
def client():
    import main

    with TestClient(main.app) as c:  # context manager => lifespan => init_db()
        yield c


@pytest.fixture
def mock_client(client, monkeypatch):
    monkeypatch.setenv("MOCK_MODE", "true")
    return client


@pytest.fixture
def live_client(client, monkeypatch):
    """MOCK_MODE off + a FAKE key. All outbound xAI traffic must go through the `xai` fixture."""
    monkeypatch.setenv("MOCK_MODE", "false")
    monkeypatch.setenv("XAI_API_KEY", FAKE_KEY)
    return client


class FakeXAI:
    def __init__(self):
        self.calls = []
        self.handler = self._default

    @staticmethod
    def _default(request):
        return httpx.Response(200, json={"output_text": json.dumps({"in_zip": [], "nearby_sf": [], "online": []})})

    def respond(self, payload=None, status=200, text=None):
        def h(request):
            if text is not None:
                return httpx.Response(status, text=text)
            return httpx.Response(status, json=payload)
        self.handler = h

    def respond_tiers(self, in_zip=(), nearby_sf=(), online=()):
        body = {"in_zip": list(in_zip), "nearby_sf": list(nearby_sf), "online": list(online)}
        self.respond({"output_text": json.dumps(body)})

    def raise_error(self, exc):
        def h(request):
            raise exc
        self.handler = h


@pytest.fixture
def xai(monkeypatch):
    fake = FakeXAI()
    real = httpx.AsyncClient

    def handler(request):
        fake.calls.append(request)
        return fake.handler(request)

    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: real(transport=httpx.MockTransport(handler)))
    return fake


def live_card(**kw):
    base = {
        "program_name": "Test Toy Drive", "organization": "Test Org", "zip_code": "94110",
        "address": "100 Valencia St, San Francisco, CA 94110", "distance_note": None,
        "dates_or_deadline": "Dec 18", "eligibility": "All", "direct_link": "https://example.org/",
        "social_links": [], "lat": 37.7650, "lng": -122.4210,
    }
    base.update(kw)
    return base


def table_rows(db_path, table):
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM %s ORDER BY id" % table)]
    finally:
        conn.close()


# --- uiFix2: address searches must never hit the real OpenStreetMap Nominatim during tests -------------
from backend import scout as _scout_mod  # noqa: E402

REAL_GEOCODE_ADDRESS = _scout_mod.geocode_address


@pytest.fixture(autouse=True)
def _no_real_geocoding(monkeypatch):
    async def _none(text):
        return None

    monkeypatch.setattr(_scout_mod, "geocode_address", _none)
