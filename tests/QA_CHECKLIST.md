# QC checklist - SF Holiday Toy Drive Finder

Run: `.venv/bin/python -m pytest -v` (needs `pip install pytest`; httpx is already in requirements.txt). No network, no real key, no .env needed:
every test uses a temp SQLite file (TOY_DRIVE_DB) and xAI calls are served by httpx.MockTransport.

| Area | File | What it proves |
|---|---|---|
| 1. Map view | test_map_view.py | #sf-map + Leaflet CSS/JS (SRI) + script order; all /static assets 200; JS parses (node --check); textContent-only rendering; mobile List/Map toggle + responsive CSS; lat/lng floats on in_zip/nearby_sf, None on online, strict SF bounds |
| 2. ZIP bubble | test_zip_bubble.py | all 33 allowed ZIPs accepted; 94130/94080/94014/94005/East Bay/Marin/malformed handled (200 + outside_sf, empty in_zip, SF-only nearby; 422 for malformed); live-mode filter strips non-SF cards |
| 3. 1Password .env | test_env_security.py | no key patterns in files/git history; no .env present/tracked; .gitignore; .env.example op:// ref; python-dotenv>=1.2.1; 503 missing_api_key without leaks; 502 on upstream errors; key only sent to api.x.ai as Bearer |
| 4. Donor / HR / DB / cache | test_donor_hr_db_cache.py | donor assist (mock+live+fallback), submissions CRUD + persistence, HR escalations/flags/guidance, admin token, cache miss/hit/TTL/expiry/SQLite-survives-restart |

Tests named "KNOWN-BUG CHECK" fail on purpose until the production bug is fixed (see QA report).
