"""Area 3 - 1Password .env compliance: no hardcoded/exposed keys, no .env, clean 503 when the key is missing."""
import ast
import importlib.metadata
import json
import os
import re
import subprocess
import sys

import httpx
import pytest

from backend import scout
from conftest import FAKE_KEY, ROOT, live_card

KEY_PATTERNS = [
    re.compile(r"xai-[A-Za-z0-9]{16,}"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9_\-]{24,}"),
    re.compile(r"""(?i)(api[_-]?key|secret|token|password)["']?\s*[:=]\s*["'](?!op://)[A-Za-z0-9_\-]{16,}["']"""),
]
TEXT_EXT = {".py", ".js", ".html", ".css", ".md", ".txt", ".example", ".json", ".toml", ".cfg", ".ini", ".yml", ".yaml"}


def git(*args):
    return subprocess.run(["git", *args], cwd=str(ROOT), capture_output=True, text=True)


def project_text_files():
    out = git("ls-files", "--cached", "--others", "--exclude-standard")
    assert out.returncode == 0, out.stderr
    for rel in out.stdout.splitlines():
        p = ROOT / rel
        if p.is_file() and (p.suffix in TEXT_EXT or p.name.startswith(".env")):
            yield rel, p.read_text(encoding="utf-8", errors="ignore")


# ------------------------------------------------------------------ static scan
def test_no_hardcoded_key_patterns_in_project_files():
    hits = []
    for rel, text in project_text_files():
        for pat in KEY_PATTERNS:
            for m in pat.finditer(text):
                hits.append("%s: %s..." % (rel, m.group(0)[:12]))
    assert not hits, "possible hardcoded secret(s): %s" % hits


def test_no_key_patterns_anywhere_in_git_history():
    log = git("log", "--all", "-p", "--no-color")
    assert log.returncode == 0
    for pat in KEY_PATTERNS[:3]:
        assert not pat.search(log.stdout), "secret-looking string in git history: " + pat.pattern


def test_no_dotenv_file_present_or_tracked():
    assert not (ROOT / ".env").exists(), "a plaintext .env file exists in the project"
    tracked = git("ls-files").stdout.splitlines()
    assert not [f for f in tracked if os.path.basename(f) == ".env" or (f.startswith(".env.") and f != ".env.example")]
    assert not [f for f in tracked if f.endswith(".db") or f.startswith("data/")], "SQLite db is tracked"
    status = git("status", "--porcelain", "--ignored=no").stdout.splitlines()
    assert not [s for s in status if re.search(r"(^|/)\.env($|\.(?!example))", s)], status


def test_gitignore_blocks_secrets_and_data():
    for path in (".env", ".env.local", ".env.production", "data/toy_drives.db", "x.db", ".venv/bin/python"):
        assert git("check-ignore", "-q", path).returncode == 0, path + " is not gitignored"
    assert git("check-ignore", "-q", ".env.example").returncode == 1, ".env.example must stay trackable"


def test_env_example_is_a_safe_template():
    text = (ROOT / ".env.example").read_text()
    assert git("ls-files", "--error-unmatch", ".env.example").returncode == 0, ".env.example must be committed"
    lines = [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]
    assigns = dict(l.split("=", 1) for l in lines)
    assert "XAI_API_KEY" in assigns
    assert assigns["XAI_API_KEY"].strip().strip('"').startswith("op://"), "must be a 1Password secret reference, not a key"
    for pat in KEY_PATTERNS:
        assert not pat.search(text)


def test_requirements_pin_python_dotenv_1_2_1_plus():
    reqs = (ROOT / "requirements.txt").read_text().lower().splitlines()
    assert "python-dotenv>=1.2.1" in [r.strip() for r in reqs]
    for needed in ("fastapi", "uvicorn", "httpx", "pydantic", "jinja2"):
        assert any(r.startswith(needed) for r in reqs), needed
    v = tuple(int(x) for x in importlib.metadata.version("python-dotenv").split(".")[:3])
    assert v >= (1, 2, 1), "installed python-dotenv too old: %s" % (v,)


def test_main_loads_dotenv_without_override():
    src = (ROOT / "main.py").read_text()
    assert "from dotenv import load_dotenv" in src
    assert re.search(r"load_dotenv\(\s*override\s*=\s*False\s*\)", src)


def test_app_code_never_writes_env_or_prints_the_key():
    for path in list((ROOT / "backend").glob("*.py")) + [ROOT / "main.py"]:
        src = path.read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = node.func
                name = fn.id if isinstance(fn, ast.Name) else getattr(fn, "attr", "")
                assert name not in ("print", "pprint"), "%s:%s uses %s()" % (path.name, node.lineno, name)
        assert "logging" not in src and "logger" not in src, path.name + " logs"
        assert not re.search(r"""open\([^)]*\.env""", src), path.name + " opens .env"
        assert "set_key(" not in src and "dotenv_values" not in src


def test_python39_syntax_compat():
    for path in list((ROOT / "backend").glob("*.py")) + [ROOT / "main.py"]:
        ast.parse(path.read_text(), filename=str(path), feature_version=(3, 9))


def test_no_secrets_reach_frontend_files():
    for rel, text in project_text_files():
        if rel.startswith(("static/", "templates/")):
            assert "XAI_API_KEY" not in text and "api.x.ai" not in text and "Authorization" not in text, rel


# ------------------------------------------------------------------ missing-key behaviour
@pytest.fixture
def live_no_key(client, monkeypatch):
    monkeypatch.setenv("MOCK_MODE", "false")
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    return client


def assert_safe_error_body(resp):
    text = resp.text
    assert "Traceback" not in text and "File \"" not in text and ".py" not in text
    assert FAKE_KEY not in text
    for secret_env in ("HOME", "PATH", "PWD"):
        assert os.environ.get(secret_env, "\0") not in text


@pytest.mark.parametrize("mock_val", [None, "false", "0", "no", "off", ""])
def test_missing_key_search_returns_clean_503(live_no_key, monkeypatch, mock_val):
    if mock_val is None:
        monkeypatch.delenv("MOCK_MODE", raising=False)
    else:
        monkeypatch.setenv("MOCK_MODE", mock_val)
    for resp in (live_no_key.post("/api/search", json={"zip_code": "94110"}),
                 live_no_key.get("/api/search", params={"zip_code": "94110"})):
        assert resp.status_code == 503, resp.text
        detail = resp.json()["detail"]
        assert detail["error"] == "missing_api_key"
        assert "XAI_API_KEY" in detail["message"] and "1Password" in detail["message"] and "MOCK_MODE" in detail["message"]
        assert_safe_error_body(resp)


@pytest.mark.parametrize("blank", ["", "   ", "\t"])
def test_blank_key_counts_as_missing(live_no_key, monkeypatch, blank):
    monkeypatch.setenv("XAI_API_KEY", blank)
    assert live_no_key.post("/api/search", json={"zip_code": "94110"}).status_code == 503
    assert live_no_key.get("/api/health").json()["live_key_configured"] is False


def test_missing_key_422_still_wins_for_bad_zip_and_mock_mode_unaffected(live_no_key, monkeypatch):
    assert live_no_key.post("/api/search", json={"zip_code": "bad"}).status_code == 422
    monkeypatch.setenv("MOCK_MODE", "true")
    assert live_no_key.post("/api/search", json={"zip_code": "94110"}).status_code == 200


def test_health_never_exposes_key(live_client):
    r = live_client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "mode": "live", "live_key_configured": True}
    assert FAKE_KEY not in r.text


def test_donor_assist_without_key_degrades_to_offline_draft_not_error(live_no_key):
    """Contract: the donor helper never 5xx's on a missing key; it falls back to the offline heuristic."""
    r = live_no_key.post("/api/donor/assist", json={"description": "We are Mission Helpers. Toy drive at 362 Capp St, 94110."})
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "mock"
    assert_safe_error_body(r)


def test_missing_key_never_calls_the_network(live_no_key, xai):
    live_no_key.post("/api/search", json={"zip_code": "94110"})
    assert xai.calls == []


def test_key_is_only_sent_to_xai_as_bearer_header(live_client, xai):
    live_client.post("/api/search", json={"zip_code": "94110"})
    req = xai.calls[0]
    assert str(req.url) == "https://api.x.ai/v1/responses"
    assert req.headers["authorization"] == "Bearer " + FAKE_KEY
    assert FAKE_KEY not in req.content.decode()
    assert json.loads(req.content)["tools"] == [{"type": "web_search"}]


@pytest.mark.parametrize("status,expected", [(401, 502), (403, 502), (429, 502), (500, 502), (503, 502)])
def test_upstream_http_errors_become_clean_502_without_key_leak(live_client, xai, status, expected):
    xai.respond({"error": "boom " + FAKE_KEY}, status=status)
    r = live_client.post("/api/search", json={"zip_code": "94110"})
    assert r.status_code == expected
    assert r.json()["detail"]["error"] == "search_unavailable"
    assert FAKE_KEY not in r.text and "boom" not in r.text
    assert_safe_error_body(r)


def test_upstream_network_error_is_clean_502(live_client, xai):
    xai.raise_error(httpx.ConnectError("conn refused to " + FAKE_KEY))
    r = live_client.post("/api/search", json={"zip_code": "94110"})
    assert r.status_code == 502 and FAKE_KEY not in r.text
    assert "ConnectError" in r.json()["detail"]["message"]


@pytest.mark.parametrize("text", ["not json at all", "{broken", "[]", ""])
def test_upstream_garbage_is_clean_502(live_client, xai, text):
    xai.respond({"output_text": text})
    r = live_client.post("/api/search", json={"zip_code": "94110"})
    assert r.status_code == 502, r.text
    assert_safe_error_body(r)


def test_upstream_non_json_http_body_is_clean_502(live_client, xai):
    xai.respond(text="<html>gateway</html>", status=200)
    assert live_client.post("/api/search", json={"zip_code": "94110"}).status_code == 502


def test_upstream_responses_api_output_array_shape_is_parsed(live_client, xai):
    body = {"in_zip": [live_card(program_name="From output array")], "nearby_sf": [], "online": []}
    xai.respond({"output": [{"type": "web_search_call"}, {"type": "message", "content": [{"type": "output_text", "text": "Here: " + json.dumps(body) + " done"}]}]})
    r = live_client.post("/api/search", json={"zip_code": "94110"})
    assert r.status_code == 200 and r.json()["in_zip"][0]["program_name"] == "From output array"


# ------------------------------------------------------------------ real process: no .env at all
def test_fresh_process_without_env_file_fails_cleanly_and_creates_no_env():
    """Boots the real app in a subprocess with a scrubbed environment (no key, no MOCK_MODE) and no .env."""
    assert not (ROOT / ".env").exists()
    code = (
        "import json,os,tempfile\n"
        "os.environ['TOY_DRIVE_DB']=os.path.join(tempfile.mkdtemp(),'t.db')\n"
        "from fastapi.testclient import TestClient\n"
        "import main\n"
        "with TestClient(main.app) as c:\n"
        "    h=c.get('/api/health').json(); s=c.post('/api/search',json={'zip_code':'94110'})\n"
        "    print(json.dumps({'h':h,'status':s.status_code,'err':s.json()['detail']['error']}))\n"
    )
    env = {k: v for k, v in os.environ.items() if k not in ("XAI_API_KEY", "MOCK_MODE")}
    p = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout.strip().splitlines()[-1])
    assert out == {"h": {"status": "ok", "mode": "live", "live_key_configured": False}, "status": 503, "err": "missing_api_key"}
    assert "Traceback" not in p.stderr
    assert not (ROOT / ".env").exists()


def test_scout_helpers_truthy_values(monkeypatch):
    for v in ("true", "TRUE", "1", "yes", "on", " True "):
        monkeypatch.setenv("MOCK_MODE", v)
        assert scout.is_mock_mode(), v
    for v in ("false", "0", "no", "off", "", "maybe"):
        monkeypatch.setenv("MOCK_MODE", v)
        assert not scout.is_mock_mode(), v
