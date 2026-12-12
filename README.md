# SF Holiday Toy Drive Finder

A warm, mobile-first web app that helps San Francisco families find free holiday toy drives and gift programs.
Built for the 1Password x Grok hackathon (FastAPI + a modular HTML / Tailwind / vanilla-JS frontend).

A parent or guardian enters their SF ZIP (and optionally kids' ages). The backend asks xAI (Responses API with live
web search) for current 2026 programs and returns three tiers: `in_zip`, `nearby_sf`, and `online`.
Two more tabs: **Donate Toys**, a 1Password-ready donor account (create account / sign in) with toy pledges plus an AI-assisted donor/nonprofit listing preview, and **Need Human Help?**,
an escalation form that logs requests for human review.

## Zillow-style SF Map View

Search results use a split-screen layout inspired by Zillow's San Francisco page. On desktop the left ~54% is a sticky
interactive map of mainland SF (**Leaflet + OpenStreetMap tiles, no API key needed**; CARTO's Voyager raster URL now returns watermarked "API KEY REQUIRED" tiles to keyless clients, so it is a one-line swap in `static/recipient.js` if you have a CARTO key) with
crimson "In your ZIP" and emerald "Nearby SF" pill pins, a legend and a **Reset SF View** button. The right pane scrolls
on its own with the drive cards, and online / mail-in programs sit full-width below. On phones a **List | Map** toggle
switches views. Pins and cards are synced: hover a card to highlight its pin, click a card or **View on map** to fly to the
pin and open its popup, and click a pin to highlight and scroll to its card. Each pin is a festive wrapped-present box printed with
the same 1-based number as its card (in-ZIP drives first, then nearby SF), and the searched ZIP's area is shaded faint green from
`static/sf_zips.geojson` (Census ZCTA boundaries for the mainland SF ZIPs, simplified to ~4 decimals; the few PO-box-only ZIPs without a
polygon fall back to a soft 750 m circle). The map auto-fits to the returned pins
(max zoom 14; default view is centred on SF at `[37.76, -122.44]`, zoom 12).

Cards carry optional `lat` / `lng` (online programs have `null`; coordinates outside mainland SF are dropped).
`MOCK_MODE=true` ships 30 sample drives across 21 SF ZIPs, so the demo works with no API key. The live xAI search
and 1Password Environments / `op run` support (`.env.example` placeholders, the 503 missing-key message) are unchanged.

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
  "zip_center": [37.7486, -122.4156], "in_zip": [ToyDriveCard], "nearby_sf": [ToyDriveCard], "online": [ToyDriveCard], "disclaimer": "..."
}
```

`ToyDriveCard`: `program_name`, `organization`, `zip_code` (null for online), `address`, `distance_note`, `dates_or_deadline`,
`eligibility`, `direct_link`, `social_links: [{platform, url}]`, `lat`, `lng` (map coordinates, null for online programs). Everything except `program_name` / `organization` may be null.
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

## For the Kids: address search, age fit, festive UI (uiFix2)

- **Address or ZIP search.** The search box takes a 5-digit ZIP, an SF neighborhood (e.g. "Mission District", "Castro", "Noe Valley") or a street address (e.g. "362 Capp St"). `POST /api/search` still accepts `{"zip_code": "94110"}`; it also accepts `{"address": "..."}` or `{"query": "..."}`. `GET /api/search` takes `zip_code`, `address` or `query`. Street addresses are looked up with keyless OpenStreetMap Nominatim (2.5 s timeout, `User-Agent: ForTheKidsSF/1.0`); if that fails the API returns a friendly 422 asking for a ZIP or SF address. Outside-SF places (Daly City, Oakland, Treasure Island, ...) get the warm outside-SF fallback. The response adds `searched_address` and `search_point`.
- **Kids' age fit.** Every card has `age_min`, `age_max`, `age_focus` and `age_match`. `kids_ages` understands numbers ("3, 14"), ranges ("5-8") and words ("toddler", "baby", "teen"). Drives that cover an entered age are flagged and listed first (distance order is kept within each group). The UI also has quick-tap 0-4 / 5-11 / 12-17 buttons.
- **Roomier map popups** (270-340 px, wrapped text, nothing truncated) and a festive "For the Kids" header.
