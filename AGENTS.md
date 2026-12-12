# Shared Project Brief: SF Holiday Toy Drive Finder (1Password × Grok Hackathon)

## Goal
Build a clean, mobile-friendly holiday toy drive finder web app for families in San Francisco using Python 3.9+ (FastAPI + uvicorn + python-dotenv>=1.2.1) and a modular HTML/Tailwind/JS frontend served by FastAPI.

## Security & 1Password Rules (Mandatory for ALL agents)
- All secrets (including XAI_API_KEY) live in a locally mounted `.env` file managed by 1Password Environments.
- Load secrets with `python-dotenv>=1.2.1`. NEVER hardcode, commit, print, or expose any API key in code, logs, or frontend files.
- Never write a plaintext `.env` file—if `.env` is missing, fail cleanly with a message telling the developer to mount their 1Password Environment.

## Geographic Scope (SF Proper Bubble)
- Exclusively mainland San Francisco proper ZIP codes: 94102–94134 and 94158.
- STRICTLY EXCLUDE South San Francisco, Daly City, Brisbane, Treasure Island, East Bay, Marin, and anything across a bridge.
- If a user enters a ZIP outside SF proper, show a warm notice that local listings cover SF proper, then offer nearby SF options plus verified online/mail-in programs.

## Core User Flow
1. A parent or guardian enters their SF ZIP code (and optionally kids' ages).
2. The backend calls the xAI API (with live web search) to find real, current 2026 holiday toy drives and gift assistance programs.
3. Return structured JSON grouped into three tiers: `in_zip`, `nearby_sf`, and `online`.
4. Each result card includes: `program_name`, `organization`, `zip_code`, `address`, `distance_note`, `dates_or_deadline`, `eligibility`, `direct_link`, and `social_links` (array of `{platform, url}`).
5. Include a clean "Donate Toys (Coming Soon)" tab previewing an AI-assisted donor/nonprofit listing form for the future roadmap.
6. Keep the UI warm, reassuring, and easy to read on a phone.

## Team Roles & File Ownership (DO NOT edit files outside your ownership)
1. **ManagerBot**: `main.py`, `templates/index.html`, `requirements.txt`, `README.md`, integration/master branch
2. **DB Bot**: `backend/db.py`, `backend/models.py`, `backend/cache.py`
3. **Scout Bot**: `backend/scout.py` (xAI live web search + strict SF-proper ZIP filter)
4. **Recipient Bot**: `static/recipient.js`, `static/recipient.css`
5. **Donor Bot**: `static/donor.js`, `backend/donor.py`
6. **HR Bot**: `backend/hr.py`, `static/hr.js` (edge cases + human escalation)
7. **Triage Bot**: bug triage & hotfixes
8. **QC Bot**: end-to-end verification & testing
