# SF Holiday Toy Drive Finder

A warm, mobile-first web app that helps San Francisco families find free holiday toy drives and gift programs.
Built for the 1Password x Grok hackathon (FastAPI + a modular HTML / Tailwind / vanilla-JS frontend).

A parent or guardian enters their SF ZIP (and optionally kids' ages). The backend asks xAI (Responses API with live
web search) for current 2026 programs and returns three tiers: `in_zip`, `nearby_sf`, and `online`.
Two more tabs: **Donate Toys**, a 1Password-ready donor account (create account / sign in) with toy pledges plus an AI-assisted donor/nonprofit listing preview, and **Need Human Help?**,
an escalation form that logs requests for human review.

## Geographic scope (SF proper bubble)

Allowed ZIPs: **94102-94129, 94131-94134 and 94158**.

Treasure Island (**94130**), South San Francisco (94080), Daly City (94014/94015), Brisbane (94005), the East Bay, Marin,
and anything across a bridge are excluded. (`AGENTS.md` says "94102-94134"; this implementation deliberately drops 94130
because it is Treasure Island.) Any other ZIP gets a warm notice, an empty `in_zip`, nearby SF programs, and online/mail-in programs.
The helper lives in `backend/models.py` (`is_sf_proper_zip`).

## Quick start

Requires Python 3.9+.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### Partner / UI dev: sample data, no API key

```bash
MOCK_MODE=true uvicorn main:app --reload --port 8000
# open http://localhost:8000
```

`MOCK_MODE` accepts `true`, `1`, `yes`, `on` (case-insensitive). Sample drives are illustrative; the UI shows a "Demo mode" badge.
Try ZIP `94110` (in SF), or `94080` / `94130` / `94601` (outside SF proper).

### Live mode with 1Password

All secrets (`XAI_API_KEY`) live in 1Password. Nothing is hardcoded, printed, committed, or written to disk by this app.

**Option A: 1Password Environments (recommended).** Mount your 1Password Environment as a local `.env` file in the project
root (1Password app > Developer > Environments > your environment > Destinations > "Local .env file"). It is gitignored.
`python-dotenv>=1.2.1` loads it at startup.

```bash
uvicorn main:app --reload --port 8000
```

**Option B: `op run`.** Edit the `op://` secret reference in `.env.example` (it holds a reference, not a secret), then:

```bash
op run --env-file=.env.example -- uvicorn main:app --reload --port 8000
```

If `XAI_API_KEY` is missing in live mode, `/api/search` returns HTTP 503 with a message telling you to mount your 1Password
Environment, use `op run`, or set `MOCK_MODE=true`. The app never creates a `.env` file.

Optional env vars: `XAI_MODEL` (default `grok-4-fast`), `CACHE_TTL_SECONDS` (default 1800), `TOY_DRIVE_DB` (default `data/toy_drives.db`),
`HR_ADMIN_TOKEN` (if set, the `GET /api/hr/*` list endpoints require header `X-Admin-Token`; they contain contact details).

## API contract

| Method & path | Purpose |
|---|---|
| `GET /` | The web app |
| `GET /api/health` | `{status, mode: "mock"\|"live", live_key_configured}` (never the key) |
| `POST /api/search` | Body `{"zip_code": "94110", "kids_ages": "3, 7"}` (ages optional). Returns `SearchResponse` |
| `GET /api/search?zip_code=94110&kids_ages=3,7` | Same, for quick testing |
| `POST /api/donor/assist` | `{description, zip_code?}` returns `{mode, draft, notes}` (AI-assisted in live mode, offline heuristic otherwise) |
| `POST /api/donor/submissions` | Save a demo donor/nonprofit listing (returns 201) |
| `GET /api/donor/submissions` | List saved demo submissions |
| `GET /api/donor/options` | Toy types, age groups and drop-off choices used by the pledge form |
| `POST /api/donor/register` | Create a donor account `{full_name, address, email, username, password}` (JSON or form post). Returns 201 `{donor, stats}` and sets the HttpOnly `donor_session` cookie |
| `POST /api/donor/login` | `{username, password}` (username or email). Returns `{donor, stats}` and sets the session cookie |
| `POST /api/donor/social-login` | Demo quick sign-in `{provider: "google" \| "x" \| "1password", email, full_name, address, handle?}`. Signs in the donor with that email, or creates one (random unusable password hash, `auth_provider` = provider). Returns 201 when created, 200 when existing, and sets the session cookie. Donor responses include `auth_provider`. Local MVP only: no real OAuth token is verified yet |
| `POST /api/donor/logout` | Ends the session and clears the cookie |
| `GET /api/donor/me` | Current signed-in donor + pledge stats (401 if signed out) |
| `POST /api/donor/pledges` | Signed-in donors only: `{toy_types[], age_groups[], estimated_value, quantity?, dropoff_preference?, notes?}` (201) |
| `GET /api/donor/pledges` | The signed-in donor's pledges |
| `POST /api/hr/escalations` | "Need Human Help?" request; returns ticket + warm guidance (201) |
| `GET /api/hr/escalations` | List tickets (admin token if `HR_ADMIN_TOKEN` set) |
| `POST /api/hr/flags` | Flag an unverified/outdated listing (201) |
| `GET /api/hr/flags` | List flags (admin token if set) |
| `GET /api/hr/guidance` | Warm guidance for a ZIP / category / urgency |

`SearchResponse`:

```json
{
  "zip_code": "94110", "outside_sf": false, "notice": null, "mode": "mock", "kids_ages": [3, 7],
  "in_zip": [ToyDriveCard], "nearby_sf": [ToyDriveCard], "online": [ToyDriveCard], "disclaimer": "..."
}
```

`ToyDriveCard`: `program_name`, `organization`, `zip_code` (null for online), `address`, `distance_note`, `dates_or_deadline`,
`eligibility`, `direct_link`, `social_links: [{platform, url}]`. Everything except `program_name` / `organization` may be null.
Errors: 422 for an invalid ZIP format; 503 `{detail: {error: "missing_api_key", message}}` for live mode without a key; 502 if xAI fails.

## Project layout and ownership (from `AGENTS.md`)

| Path | Owner |
|---|---|
| `main.py`, `templates/index.html`, `requirements.txt`, `README.md` | ManagerBot |
| `backend/db.py`, `backend/models.py`, `backend/cache.py` | DB Bot |
| `backend/scout.py` | Scout Bot |
| `static/recipient.js`, `static/recipient.css` | Recipient Bot |
| `static/donor.js`, `static/donor-account.js`, `backend/donor.py`, `backend/donor_accounts.py` | Donor Bot |
| `backend/hr.py`, `static/hr.js` | HR Bot |
| Triage Bot / QC Bot | hotfixes / end-to-end verification |

Local data lives in `data/toy_drives.db` (SQLite, gitignored, auto-created).

## Security notes

- `.env`, `.env.*` (except `.env.example`), `data/`, `*.db` and `.venv/` are gitignored.
- The key is read from the environment only and used only server-side; the frontend never sees it.
- All UI text from the API is rendered with `textContent`; links must be `http(s)`.
