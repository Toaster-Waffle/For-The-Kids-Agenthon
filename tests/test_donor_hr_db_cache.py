"""Area 4 - donor preview, HR escalation/flags, SQLite persistence and the search cache."""
import json
import sqlite3
import time

import httpx
import pytest

from backend import cache, db
from backend.models import SearchResponse
from conftest import FAKE_KEY, live_card, table_rows

FENCE = "\x60\x60\x60"


# =================================================================== donor: /api/donor/assist
SUNSET = ("We are Sunset Community Church. We are collecting new toys for kids 0-12 at 850 Judah St, 94122 "
          "from Dec 1-18. Contact toys@example.org https://sunset.example.org/toys")


def test_assist_mock_extracts_fields(mock_client):
    r = mock_client.post("/api/donor/assist", json={"description": SUNSET})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["mode"] == "mock"
    d = b["draft"]
    assert d["kind"] == "toy_drive_event"
    assert d["organization"] == "Sunset Community Church"
    assert d["zip_code"] == "94122"
    assert "850 Judah" in d["address"]
    assert d["contact_email"] == "toys@example.org"
    assert d["direct_link"] == "https://sunset.example.org/toys"
    assert d["dates_or_deadline"].startswith("Dec 1")
    assert any("preview draft" in n for n in b["notes"])
    assert not any("Heads up" in n for n in b["notes"]), "94122 is inside SF proper"


def test_assist_draft_round_trips_into_a_saved_submission(mock_client, db_file):
    draft = mock_client.post("/api/donor/assist", json={"description": SUNSET}).json()["draft"]
    r = mock_client.post("/api/donor/submissions", json={k: v for k, v in draft.items() if v is not None})
    assert r.status_code == 201, r.text
    assert r.json()["in_sf_proper"] is True
    assert len(table_rows(db_file, "donor_submissions")) == 1


def test_assist_toy_donation_kind_and_zip_hint(mock_client):
    d = mock_client.post("/api/donor/assist", json={"description": "I'd like to donate 20 teddy bears.", "zip_code": "94110"}).json()["draft"]
    assert d["kind"] == "toy_donation" and d["zip_code"] == "94110"


@pytest.mark.parametrize("z", ["94130", "94080", "94014", "94607"])
def test_assist_flags_non_sf_zip_but_still_returns_draft(mock_client, z):
    b = mock_client.post("/api/donor/assist", json={"description": "Toy drive at 1 Main St, %s Dec 5-10." % z}).json()
    assert b["draft"]["zip_code"] == z
    assert any("Heads up" in n and "94102" in n for n in b["notes"])


@pytest.mark.parametrize("payload", [{}, {"description": ""}, {"description": "ab"}, {"description": "x" * 3001}, {"description": None}, {"description": 5}])
def test_assist_validation_errors(mock_client, payload):
    assert mock_client.post("/api/donor/assist", json=payload).status_code == 422


@pytest.mark.parametrize("text", ["     ", "!!!", "<script>alert(1)</scr" "ipt>", "\u2603 \U0001F381 gift", "9" * 500])
def test_assist_never_500s_on_odd_input(mock_client, text):
    r = mock_client.post("/api/donor/assist", json={"description": text})
    assert r.status_code < 500, (text, r.text)
    if r.status_code == 200:
        d = r.json()["draft"]
        assert len(d["program_name"]) >= 2 and len(d["organization"]) >= 2


def test_assist_bad_zip_hint_ignored_or_rejected_cleanly(mock_client):
    r = mock_client.post("/api/donor/assist", json={"description": "A toy drive for kids", "zip_code": "nope"})
    assert r.status_code < 500


def test_assist_unsafe_link_is_dropped(mock_client):
    d = mock_client.post("/api/donor/assist", json={"description": "Toy drive, see javascript:alert(1) and ftp://x"}).json()["draft"]
    assert d["direct_link"] is None


def test_assist_live_uses_xai_and_filters_fields(live_client, xai):
    content = FENCE + "json\n" + json.dumps({
        "kind": "toy_drive_event", "program_name": "AI Drive", "organization": "AI Org", "zip_code": "94110",
        "direct_link": "javascript:alert(1)", "evil_extra": "x", "address": None}) + "\n" + FENCE
    xai.respond({"choices": [{"message": {"content": content}}]})
    b = live_client.post("/api/donor/assist", json={"description": "something about toys"}).json()
    assert b["mode"] == "live"
    assert b["draft"]["program_name"] == "AI Drive" and b["draft"]["direct_link"] is None
    assert "evil_extra" not in b["draft"]
    req = xai.calls[0]
    assert str(req.url) == "https://api.x.ai/v1/chat/completions" and req.headers["authorization"] == "Bearer " + FAKE_KEY


@pytest.mark.parametrize("mode", ["http500", "garbage", "neterr"])
def test_assist_live_failure_falls_back_to_offline_draft(live_client, xai, mode):
    if mode == "http500":
        xai.respond({"e": 1}, status=500)
    elif mode == "garbage":
        xai.respond({"choices": [{"message": {"content": "no json here"}}]})
    else:
        xai.raise_error(httpx.ConnectError("down"))
    r = live_client.post("/api/donor/assist", json={"description": SUNSET})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["mode"] == "mock" and any("unavailable" in n for n in b["notes"])
    assert FAKE_KEY not in r.text and "Traceback" not in r.text


# =================================================================== donor: /api/donor/submissions
def test_submission_create_minimal_and_persisted(mock_client, db_file):
    r = mock_client.post("/api/donor/submissions", json={"program_name": "Toy Drive", "organization": "Org Inc"})
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["id"] == 1 and b["status"] == "preview" and b["kind"] == "toy_drive_event"
    assert b["in_sf_proper"] is False and b["zip_code"] is None
    assert b["created_at"].endswith("Z") and len(b["created_at"]) == 20
    rows = table_rows(db_file, "donor_submissions")
    assert len(rows) == 1 and rows[0]["program_name"] == "Toy Drive" and rows[0]["status"] == "preview"


def test_submission_full_roundtrip_and_sf_flag(mock_client, db_file):
    full = {"kind": "program_listing", "program_name": "Mission Giveaway", "organization": "MNC", "contact_name": "Ann",
            "contact_email": "a@example.org", "zip_code": " 94110 ", "address": "362 Capp St", "dates_or_deadline": "Dec 19",
            "description": "Free toys \u2603", "direct_link": "https://example.org/x"}
    b = mock_client.post("/api/donor/submissions", json=full).json()
    assert b["zip_code"] == "94110" and b["in_sf_proper"] is True and b["description"] == "Free toys \u2603"
    listing = mock_client.get("/api/donor/submissions").json()
    assert listing[0] == b


@pytest.mark.parametrize("z,flag", [("94130", False), ("94080", False), ("94014", False), ("94607", False), ("94158", True), ("94134", True)])
def test_submission_in_sf_proper_flag(mock_client, z, flag):
    b = mock_client.post("/api/donor/submissions", json={"program_name": "Drive", "organization": "Org", "zip_code": z}).json()
    assert b["in_sf_proper"] is flag


@pytest.mark.parametrize("payload", [
    {}, {"program_name": "Drive"}, {"organization": "Org"},
    {"program_name": "A", "organization": "Org"}, {"program_name": "Drive", "organization": "O"},
    {"program_name": "x" * 201, "organization": "Org"},
    {"program_name": "Drive", "organization": "Org", "kind": "bogus"},
    {"program_name": "Drive", "organization": "Org", "zip_code": "abc"},
    {"program_name": "Drive", "organization": "Org", "zip_code": "9411"},
    {"program_name": "Drive", "organization": "Org", "description": "x" * 3001},
    {"program_name": "Drive", "organization": "Org", "address": "x" * 301},
])
def test_submission_validation_errors(mock_client, db_file, payload):
    r = mock_client.post("/api/donor/submissions", json=payload)
    assert r.status_code == 422, r.text
    assert table_rows(db_file, "donor_submissions") == []


def test_submission_unsafe_link_nulled_and_sql_injection_is_inert(mock_client, db_file):
    evil = "x'); DROP TABLE donor_submissions;--"
    b = mock_client.post("/api/donor/submissions", json={"program_name": evil, "organization": "Org", "direct_link": "javascript:alert(1)"}).json()
    assert b["direct_link"] is None and b["program_name"] == evil
    assert table_rows(db_file, "donor_submissions")[0]["program_name"] == evil


def test_submission_list_order_limit_and_clamp(mock_client):
    for i in range(5):
        mock_client.post("/api/donor/submissions", json={"program_name": "Drive %d" % i, "organization": "Org"})
    names = [s["program_name"] for s in mock_client.get("/api/donor/submissions").json()]
    assert names == ["Drive 4", "Drive 3", "Drive 2", "Drive 1", "Drive 0"], "newest first"
    assert len(mock_client.get("/api/donor/submissions", params={"limit": 2}).json()) == 2
    assert len(mock_client.get("/api/donor/submissions", params={"limit": 0}).json()) == 1   # clamped to 1
    assert len(mock_client.get("/api/donor/submissions", params={"limit": -5}).json()) == 1
    assert len(mock_client.get("/api/donor/submissions", params={"limit": 100000}).json()) == 5
    assert mock_client.get("/api/donor/submissions", params={"limit": "abc"}).status_code == 422


def test_submission_empty_list_ok(mock_client):
    assert mock_client.get("/api/donor/submissions").json() == []


def test_submissions_survive_app_restart(db_file, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    monkeypatch.setenv("MOCK_MODE", "true")
    with TestClient(main.app) as c1:
        c1.post("/api/donor/submissions", json={"program_name": "Persist me", "organization": "Org"})
    with TestClient(main.app) as c2:
        assert [s["program_name"] for s in c2.get("/api/donor/submissions").json()] == ["Persist me"]


def test_donor_submission_does_not_pollute_repo_db(mock_client, db_file):
    from conftest import ROOT
    repo_db = ROOT / "data" / "toy_drives.db"
    before = repo_db.stat().st_mtime_ns if repo_db.exists() else None
    mock_client.post("/api/donor/submissions", json={"program_name": "Isolated", "organization": "Org"})
    assert (repo_db.stat().st_mtime_ns if repo_db.exists() else None) == before
    assert db_file.exists()


# =================================================================== HR: /api/hr/escalations
def test_escalation_posts_the_note_to_slack_without_returning_the_webhook(client, monkeypatch):
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/T/B/secret-value")
    captured = {}

    class _Resp:
        status_code = 200

    def fake_post(url, json=None, timeout=None):
        captured["url"] = url
        captured["json"] = json
        return _Resp()

    monkeypatch.setattr("backend.hr.httpx.post", fake_post)
    r = client.post("/api/hr/escalations", json={"message": "Need a drive near 94607", "name": "Sam", "zip_code": "94607"})
    assert r.status_code == 201, r.text
    assert r.json()["slack_posted"] is True
    assert "secret-value" not in r.text
    assert captured["url"].startswith("https://hooks.slack.com/")
    assert "Need a drive near 94607" in captured["json"]["text"] and "Sam" in captured["json"]["text"]


def test_escalation_minimal(client, db_file):
    r = client.post("/api/hr/escalations", json={"message": "I need help finding toys"})
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["id"] == 1 and b["status"] == "open" and b["category"] == "general" and b["urgent"] is False
    assert any("real person" in g for g in b["guidance"])
    assert not any("911" in g for g in b["guidance"])
    row = table_rows(db_file, "escalations")[0]
    assert row["message"] == "I need help finding toys" and row["urgent"] == 0 and row["status"] == "open"


def test_escalation_urgent_upgrades_category_and_shows_911_211(client, db_file):
    b = client.post("/api/hr/escalations", json={"message": "no food or toys this year", "urgent": True, "contact": "555-0100", "zip_code": "94110"}).json()
    assert b["category"] == "urgent_need" and b["urgent"] is True
    text = " ".join(b["guidance"])
    assert "911" in text and "211" in text
    assert table_rows(db_file, "escalations")[0]["urgent"] == 1


def test_escalation_urgent_need_category_without_flag_still_shows_emergency_guidance(client):
    b = client.post("/api/hr/escalations", json={"message": "need urgent help", "category": "urgent_need"}).json()
    assert any("911" in g for g in b["guidance"])


@pytest.mark.parametrize("z", ["95814", "90001", "93940"])
def test_escalation_out_of_area_zip_gets_outside_sf_guidance_but_is_accepted(client, z):
    b = client.post("/api/hr/escalations", json={"message": "I live outside SF", "category": "out_of_area", "zip_code": z}).json()
    assert b["zip_code"] == z and any("outside" in g and z in g for g in b["guidance"])


def test_escalation_urgent_with_explicit_category_keeps_category(client):
    b = client.post("/api/hr/escalations", json={"message": "listing is wrong and urgent", "category": "listing_problem", "urgent": True}).json()
    assert b["category"] == "listing_problem" and any("911" in g for g in b["guidance"])
    assert any("Thank you for helping keep listings accurate" in g for g in b["guidance"])


@pytest.mark.parametrize("payload", [
    {}, {"message": ""}, {"message": "ab"}, {"message": "x" * 3001}, {"message": "hello there", "category": "bogus"},
    {"message": "hello there", "zip_code": "9411"}, {"message": "hello there", "zip_code": "abcde"},
    {"message": "hello there", "kids_ages": "x" * 101}, {"message": "hello there", "name": "n" * 201},
    {"message": "hello there", "urgent": "maybe"},
])
def test_escalation_validation_errors(client, db_file, payload):
    assert client.post("/api/hr/escalations", json=payload).status_code == 422
    assert table_rows(db_file, "escalations") == []


def test_escalation_rejects_non_json(client):
    assert client.post("/api/hr/escalations", content="not json", headers={"content-type": "application/json"}).status_code == 422


def test_escalation_list_newest_first_and_persisted(client, db_file):
    for i in range(3):
        client.post("/api/hr/escalations", json={"message": "msg number %d" % i, "contact": "c%d@example.org" % i})
    rows = client.get("/api/hr/escalations").json()
    assert [r["message"] for r in rows] == ["msg number 2", "msg number 1", "msg number 0"]
    assert len(client.get("/api/hr/escalations", params={"limit": 1}).json()) == 1
    assert len(client.get("/api/hr/escalations", params={"limit": 0}).json()) == 1
    assert client.get("/api/hr/escalations", params={"limit": "z"}).status_code == 422
    assert len(table_rows(db_file, "escalations")) == 3


def test_escalation_stored_xss_text_is_stored_inert_as_json(client):
    msg = "<img src=x onerror=alert(1)>"
    b = client.post("/api/hr/escalations", json={"message": msg}).json()
    assert b["message"] == msg


# =================================================================== HR: admin token
@pytest.mark.parametrize("path", ["/api/hr/escalations", "/api/hr/flags"])
def test_hr_lists_require_admin_token_when_configured(client, monkeypatch, path):
    client.post("/api/hr/escalations", json={"message": "private contact", "contact": "secret@example.org"})
    client.post("/api/hr/flags", json={"program_name": "Some drive", "contact": "secret@example.org"})
    monkeypatch.setenv("HR_ADMIN_TOKEN", "s3cret-admin")
    for headers in ({}, {"X-Admin-Token": ""}, {"X-Admin-Token": "wrong"}, {"X-Admin-Token": "s3cret-admin "}):
        r = client.get(path, headers=headers)
        assert r.status_code == 401, (path, headers)
        assert "secret@example.org" not in r.text and "s3cret-admin" not in r.text
    ok = client.get(path, headers={"X-Admin-Token": "s3cret-admin"})
    assert ok.status_code == 200 and "secret@example.org" in ok.text


def test_hr_post_endpoints_stay_public_with_admin_token_set(client, monkeypatch):
    monkeypatch.setenv("HR_ADMIN_TOKEN", "tok")
    assert client.post("/api/hr/escalations", json={"message": "help please"}).status_code == 201
    assert client.post("/api/hr/flags", json={"program_name": "Drive"}).status_code == 201
    assert client.get("/api/hr/guidance").status_code == 200


def test_hr_lists_open_by_default_documented(client):
    """Documented behaviour (README): with HR_ADMIN_TOKEN unset the list endpoints, which return contact details, are public.
    Reported as an observation - consider failing closed outside MOCK_MODE."""
    client.post("/api/hr/escalations", json={"message": "private contact", "contact": "secret@example.org"})
    assert client.get("/api/hr/escalations").status_code == 200


# =================================================================== HR: flags + guidance
def test_flag_create_persisted_and_response_is_minimal(client, db_file):
    r = client.post("/api/hr/flags", json={"program_name": "Fake Toy Drive", "organization": "Org", "zip_code": "94110",
                                           "direct_link": "https://example.org", "reason": "outdated", "details": "dates passed", "contact": "me@example.org"})
    assert r.status_code == 201, r.text
    b = r.json()
    assert set(b) == {"id", "status", "message"} and b["status"] == "open" and "flagged" in b["message"]
    row = table_rows(db_file, "flagged_listings")[0]
    assert row["reason"] == "outdated" and row["zip_code"] == "94110" and row["status"] == "open" and row["created_at"].endswith("Z")


def test_flag_defaults_and_lenient_zip(client, db_file):
    assert client.post("/api/hr/flags", json={"program_name": "Drive", "zip_code": "garbage"}).status_code == 201
    row = table_rows(db_file, "flagged_listings")[0]
    assert row["reason"] == "unverified" and row["zip_code"] is None


@pytest.mark.parametrize("payload", [{}, {"program_name": ""}, {"program_name": "x" * 201}, {"program_name": "D", "reason": "bogus"}, {"program_name": "D", "details": "x" * 2001}])
def test_flag_validation_errors(client, db_file, payload):
    assert client.post("/api/hr/flags", json=payload).status_code == 422
    assert table_rows(db_file, "flagged_listings") == []


def test_flag_list_order_and_limit(client):
    for i in range(3):
        client.post("/api/hr/flags", json={"program_name": "Drive %d" % i})
    assert [f["program_name"] for f in client.get("/api/hr/flags").json()] == ["Drive 2", "Drive 1", "Drive 0"]
    assert len(client.get("/api/hr/flags", params={"limit": 2}).json()) == 2


def test_flag_from_a_real_search_card_round_trips(mock_client, db_file):
    card = mock_client.post("/api/search", json={"zip_code": "94110"}).json()["in_zip"][0]
    payload = {"program_name": card["program_name"], "organization": card["organization"], "zip_code": card["zip_code"],
               "direct_link": card["direct_link"], "reason": "closed"}
    assert mock_client.post("/api/hr/flags", json=payload).status_code == 201
    assert table_rows(db_file, "flagged_listings")[0]["program_name"] == card["program_name"]


def test_guidance_endpoint_matrix(client):
    g = lambda **p: " ".join(client.get("/api/hr/guidance", params=p).json()["guidance"])
    assert "911" in g(urgent="true") and "211" in g(urgent="true")
    assert "911" in g(category="urgent_need")
    assert "outside" in g(zip_code="95814") and "outside" not in g(zip_code="94110")
    assert "Thank you for helping" in g(category="listing_problem")
    assert "real person" in g()
    assert client.get("/api/hr/guidance", params={"urgent": "maybe"}).status_code == 422


# =================================================================== DB layer
def test_init_db_creates_all_tables_and_is_idempotent(db_file):
    db.init_db(); db.init_db()
    conn = sqlite3.connect(str(db_file))
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.close()
    assert {"drive_cache", "donor_submissions", "flagged_listings", "escalations"} <= names


def test_db_path_relative_and_auto_creates_parent(monkeypatch, tmp_path):
    from conftest import ROOT
    monkeypatch.setenv("TOY_DRIVE_DB", str(tmp_path / "nested" / "dir" / "x.db"))
    db.init_db()
    assert (tmp_path / "nested" / "dir" / "x.db").exists()
    monkeypatch.setenv("TOY_DRIVE_DB", "data/other.db")
    assert db.db_path() == ROOT / "data" / "other.db"


# =================================================================== cache + persistence of recipient search
def count_cache_rows(db_file):
    conn = sqlite3.connect(str(db_file))
    try:
        return conn.execute("SELECT COUNT(*) FROM drive_cache").fetchone()[0]
    finally:
        conn.close()


def test_mock_mode_is_never_cached(mock_client, db_file):
    mock_client.post("/api/search", json={"zip_code": "94110"})
    assert count_cache_rows(db_file) == 0


def test_live_search_cache_miss_then_memory_hit(live_client, xai, db_file):
    xai.respond_tiers(in_zip=[live_card()])
    a = live_client.post("/api/search", json={"zip_code": "94110", "kids_ages": "3, 7"}).json()
    b = live_client.post("/api/search", json={"zip_code": "94110", "kids_ages": "7 3"}).json()   # same normalized key
    assert len(xai.calls) == 1, "second identical search should be served from cache"
    assert a == b and a["mode"] == "live"
    assert count_cache_rows(db_file) == 1


def test_live_search_cache_survives_memory_loss_via_sqlite(live_client, xai):
    xai.respond_tiers(in_zip=[live_card()])
    first = live_client.get("/api/search", params={"zip_code": "94110"}).json()
    cache.clear()  # simulate process restart (memory layer gone)
    second = live_client.get("/api/search", params={"zip_code": "94110"}).json()
    assert len(xai.calls) == 1 and first == second


def test_cache_key_varies_by_zip_and_ages(live_client, xai):
    xai.respond_tiers(in_zip=[live_card()])
    live_client.post("/api/search", json={"zip_code": "94110"})
    live_client.post("/api/search", json={"zip_code": "94122"})
    live_client.post("/api/search", json={"zip_code": "94110", "kids_ages": "5"})
    assert len(xai.calls) == 3


def test_ttl_zero_disables_caching(live_client, xai, monkeypatch, db_file):
    monkeypatch.setenv("CACHE_TTL_SECONDS", "0")
    live_client.post("/api/search", json={"zip_code": "94110"})
    live_client.post("/api/search", json={"zip_code": "94110"})
    assert len(xai.calls) == 2 and count_cache_rows(db_file) == 0


def test_cache_entries_expire(live_client, xai, monkeypatch, db_file):
    xai.respond_tiers(in_zip=[live_card()])
    live_client.post("/api/search", json={"zip_code": "94110"})
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 3600)  # beyond default 1800s TTL
    live_client.post("/api/search", json={"zip_code": "94110"})
    assert len(xai.calls) == 2


def test_expired_sqlite_row_is_purged_on_read(db_file, monkeypatch):
    db.init_db()
    cache.set("k", {"a": 1}, ttl=60)
    cache.clear()
    assert cache.get("k") == {"a": 1}
    cache.clear()
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 120)
    assert cache.get("k") is None
    assert count_cache_rows(db_file) == 0
    assert db.cache_purge() == 0


def test_failed_upstream_is_not_cached(live_client, xai, db_file):
    xai.respond({"e": 1}, status=500)
    assert live_client.post("/api/search", json={"zip_code": "94110"}).status_code == 502
    assert count_cache_rows(db_file) == 0
    xai.respond_tiers(in_zip=[live_card()])
    assert live_client.post("/api/search", json={"zip_code": "94110"}).status_code == 200
    assert len(xai.calls) == 2


def test_cached_payload_is_valid_schema_and_contains_no_key(live_client, xai, db_file):
    xai.respond_tiers(in_zip=[live_card()], online=[live_card(program_name="Web", zip_code=None, address=None, lat=None, lng=None)])
    live_client.post("/api/search", json={"zip_code": "94110"})
    conn = sqlite3.connect(str(db_file))
    payload = conn.execute("SELECT payload FROM drive_cache").fetchone()[0]
    conn.close()
    parsed = SearchResponse(**json.loads(payload))
    assert parsed.in_zip[0].program_name == "Test Toy Drive"
    assert FAKE_KEY not in payload


def test_cache_backend_failure_never_breaks_search(live_client, xai, tmp_path, monkeypatch):
    xai.respond_tiers(in_zip=[live_card()])
    monkeypatch.setenv("TOY_DRIVE_DB", str(tmp_path))  # a directory, so every sqlite open fails
    r = live_client.post("/api/search", json={"zip_code": "94110"})
    assert r.status_code == 200, r.text
    assert r.json()["in_zip"][0]["program_name"] == "Test Toy Drive"


def test_corrupt_invalid_json_cache_row_does_not_break_search(live_client, xai, db_file):
    """KNOWN-BUG CHECK: backend/cache.py documents 'cache must never break a search', but json.loads() of a corrupt payload sits
    outside the try/except in cache.get(), so a damaged row -> HTTP 500 until it expires."""
    xai.respond_tiers(in_zip=[live_card()])
    live_client.post("/api/search", json={"zip_code": "94110"})
    cache.clear()
    conn = sqlite3.connect(str(db_file)); conn.execute("UPDATE drive_cache SET payload='{not json'"); conn.commit(); conn.close()
    r = live_client.post("/api/search", json={"zip_code": "94110"})
    assert r.status_code == 200, "corrupt cache row -> %s" % r.status_code


def test_schema_invalid_cache_row_does_not_break_search(live_client, xai, db_file):
    """KNOWN-BUG CHECK: a JSON-valid but schema-invalid cached payload makes SearchResponse(**hit) raise -> HTTP 500."""
    xai.respond_tiers(in_zip=[live_card()])
    live_client.post("/api/search", json={"zip_code": "94110"})
    cache.clear()
    conn = sqlite3.connect(str(db_file)); conn.execute("UPDATE drive_cache SET payload='{\"zip_code\": 5, \"in_zip\": \"oops\"}'"); conn.commit(); conn.close()
    r = live_client.post("/api/search", json={"zip_code": "94110"})
    assert r.status_code == 200, "schema-invalid cache row -> %s" % r.status_code


def test_search_response_schema_shape(mock_client):
    body = mock_client.post("/api/search", json={"zip_code": "94110", "kids_ages": "4"}).json()
    parsed = SearchResponse(**body)  # strict re-validation of the wire format
    assert set(body) == {"zip_code", "outside_sf", "zip_center", "notice", "mode", "kids_ages", "searched_address", "search_point", "in_zip", "nearby_sf", "online", "ended", "disclaimer"}
    for c in parsed.in_zip + parsed.nearby_sf + parsed.online:
        assert c.program_name and c.organization
        for s in c.social_links:
            assert s.url.startswith(("http://", "https://"))
        assert c.direct_link is None or c.direct_link.startswith(("http://", "https://"))


def test_openapi_lists_every_documented_route(client):
    paths = client.get("/openapi.json").json()["paths"]
    for p in ("/api/health", "/api/search", "/api/donor/assist", "/api/donor/submissions", "/api/hr/escalations", "/api/hr/flags", "/api/hr/guidance"):
        assert p in paths, p
