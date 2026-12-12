"""Donor preview flow: AI-assisted (or mock-assisted) listing drafts + saved demo submissions."""
from __future__ import annotations

import json
import os
import re
from typing import List

import httpx
from fastapi import APIRouter

from . import db
from .models import (
    DonorAssistRequest,
    DonorAssistResponse,
    DonorSubmission,
    DonorSubmissionCreate,
    is_sf_proper_zip,
    normalize_zip,
    safe_http_url,
)
from . import scout

router = APIRouter(prefix="/api/donor", tags=["donor"])

XAI_CHAT_URL = "https://api.x.ai/v1/chat/completions"


def _heuristic_draft(text: str, zip_hint) -> DonorSubmissionCreate:
    """Offline 'assist': pull obvious details out of free text."""
    zips = re.findall(r"\b9\d{4}\b", text)
    zip_code = normalize_zip(zip_hint) or (zips[0] if zips else None)
    addr = re.search(r"\b\d{1,5}\s+[A-Z][\w .]+?\s(?:St|Street|Ave|Avenue|Blvd|Way|Rd|Road|Dr|Drive)\b[^.,;\n]*", text)
    date = re.search(
        r"((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}(?:\s*[-\u2013]\s*\d{1,2})?(?:,\s*\d{4})?)", text)
    email = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)
    link = re.search(r"https?://\S+", text)
    org = re.search(r"(?i:we are|we're|from|at)\s+(?:the\s+)?([A-Z][\w&' ]{2,60}?)(?:[.,;]|\s+(?:is|are|will|has|have|and)\b)", text)
    lowered = text.lower()
    kind = "toy_drive_event" if any(w in lowered for w in ("drive", "event", "collect", "giveaway", "drop-off")) else "toy_donation"
    org_name = org.group(1).strip() if org else None
    first = (org_name + " Toy Drive") if org_name else (text.strip().split(".")[0][:80].strip() or "Holiday Toy Drive")
    return DonorSubmissionCreate(
        kind=kind,
        program_name=(first if len(first) >= 2 else "Holiday Toy Drive"),
        organization=(org.group(1).strip() if org else "Your organization"),
        zip_code=zip_code,
        address=addr.group(0).strip() if addr else None,
        dates_or_deadline=date.group(1) if date else None,
        description=text.strip()[:1000],
        contact_email=email.group(0) if email else None,
        direct_link=safe_http_url(link.group(0).rstrip(").,") if link else None),
    )


async def _live_draft(text: str, zip_hint) -> DonorSubmissionCreate:
    key = os.getenv("XAI_API_KEY", "").strip()
    system = (
        "Turn a donor's or nonprofit's free-text description into a San Francisco toy drive listing. "
        "Reply with ONLY JSON with keys: kind (toy_drive_event|toy_donation|program_listing), program_name, "
        "organization, contact_name, contact_email, zip_code, address, dates_or_deadline, description, "
        "direct_link. Use null for anything not stated. Never invent facts."
    )
    body = {
        "model": os.getenv("XAI_MODEL", scout.DEFAULT_MODEL),
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}],
    }
    async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=10.0)) as client:
        r = await client.post(XAI_CHAT_URL, json=body, headers={"Authorization": "Bearer " + key})
    r.raise_for_status()
    content = r.json()["choices"][0]["message"]["content"]
    data = json.loads(content[content.find("{") : content.rfind("}") + 1])
    data = {k: v for k, v in data.items() if v not in (None, "") and k in DonorSubmissionCreate.model_fields}
    if zip_hint and "zip_code" not in data:
        data["zip_code"] = zip_hint
    data.setdefault("program_name", "Holiday Toy Drive")
    data.setdefault("organization", "Your organization")
    return DonorSubmissionCreate(**data)


@router.post("/assist", response_model=DonorAssistResponse)
async def assist(req: DonorAssistRequest) -> DonorAssistResponse:
    notes: List[str] = []
    mode = "mock"
    draft = None
    if not scout.is_mock_mode() and scout.api_key_configured():
        try:
            draft = await _live_draft(req.description, req.zip_code)
            mode = "live"
        except Exception:
            notes.append("The AI helper was unavailable, so we used a simple offline draft instead.")
    if draft is None:
        draft = _heuristic_draft(req.description, req.zip_code)
    if draft.zip_code and not is_sf_proper_zip(draft.zip_code):
        notes.append("Heads up: listings currently cover San Francisco proper (94102\u201394129, 94131\u201394134, 94158).")
    notes.append("This is a preview draft \u2013 please review and edit before saving.")
    return DonorAssistResponse(mode=mode, draft=draft, notes=notes)


def _to_model(row: dict) -> DonorSubmission:
    row = dict(row)
    row["in_sf_proper"] = is_sf_proper_zip(row.get("zip_code"))
    return DonorSubmission(**row)


@router.post("/submissions", response_model=DonorSubmission, status_code=201)
def create_submission(sub: DonorSubmissionCreate) -> DonorSubmission:
    return _to_model(db.add_donor_submission(sub.model_dump()))


@router.get("/submissions", response_model=List[DonorSubmission])
def list_submissions(limit: int = 25) -> List[DonorSubmission]:
    return [_to_model(r) for r in db.list_donor_submissions(max(1, min(limit, 100)))]
