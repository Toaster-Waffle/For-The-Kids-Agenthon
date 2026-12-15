"""HR / human-help flow: escalations, listing flags and warm guidance."""
from __future__ import annotations

import hmac
import os
from typing import Any, Dict, List, Optional

import httpx
from fastapi import APIRouter, Header, HTTPException

from . import db
from .models import EscalationCreate, EscalationTicket, ListingFlagCreate, is_bay_area_zip

router = APIRouter(prefix="/api/hr", tags=["hr"])


def guidance_for(zip_code: Optional[str], category: str = "general", urgent: bool = False) -> List[str]:
    tips: List[str] = []
    if urgent or category == "urgent_need":
        tips.append("If anyone is in immediate danger, call 911.")
        tips.append("For food, shelter or urgent family help right now, dial 211 (or text your ZIP to 898211).")
    if zip_code and not is_bay_area_zip(zip_code):
        tips.append(
            "Our local listings cover the nine-county Bay Area, so %s is outside them. We'll still have a person look at "
            "your request, and the online / mail-in programs on the Find Toy Drives tab are open to families everywhere." % zip_code
        )
    if category == "listing_problem":
        tips.append("Thank you for helping keep listings accurate \u2013 we'll review it and update or remove it if needed.")
    tips.append("A real person reads every note and will follow up if you left a way to reach you.")
    return tips


def notify_slack(text: str) -> bool:
    """Post one message to the help channel. The webhook URL stays on the server."""
    url = os.getenv("SLACK_WEBHOOK_URL", "").strip()
    if not url.startswith("https://hooks.slack.com/"):
        return False
    try:
        resp = httpx.post(url, json={"text": text}, timeout=10.0)
    except httpx.HTTPError:
        return False
    return resp.status_code < 300


def _line(label: str, value: Optional[str]) -> Optional[str]:
    value = (value or "").strip()
    return "%s: %s" % (label, value) if value else None


def _escalation_slack_text(row: Dict[str, Any]) -> str:
    head = "Help request #%s" % row["id"]
    if row.get("urgent"):
        head += " (urgent)"
    lines = [head, "About: %s" % row.get("category", "general")]
    for extra in (
        _line("Name", row.get("name")),
        _line("Reach them", row.get("contact")),
        _line("ZIP", row.get("zip_code")),
        _line("Kids' ages", row.get("kids_ages")),
    ):
        if extra:
            lines.append(extra)
    lines.extend(["", row.get("message") or ""])
    return "\n".join(lines)


def _flag_slack_text(row: Dict[str, Any]) -> str:
    lines = ["Listing flag #%s" % row["id"], "Program: %s" % row.get("program_name", "")]
    for extra in (
        _line("Organization", row.get("organization")),
        _line("Reason", row.get("reason")),
        _line("ZIP", row.get("zip_code")),
        _line("Link", row.get("direct_link")),
        _line("Details", row.get("details")),
    ):
        if extra:
            lines.append(extra)
    return "\n".join(lines)


def _require_admin(token: Optional[str]) -> None:
    expected = os.getenv("HR_ADMIN_TOKEN", "")
    if expected and not hmac.compare_digest(token or "", expected):
        raise HTTPException(status_code=401, detail="Admin token required.")


def _ticket(row: Dict[str, Any]) -> EscalationTicket:
    row = dict(row)
    row["urgent"] = bool(row.get("urgent"))
    row["guidance"] = guidance_for(row.get("zip_code"), row.get("category", "general"), row["urgent"])
    return EscalationTicket(**row)


@router.get("/guidance")
def guidance(zip_code: Optional[str] = None, category: str = "general", urgent: bool = False) -> Dict[str, Any]:
    return {"guidance": guidance_for(zip_code, category, urgent)}


@router.post("/escalations", response_model=EscalationTicket, status_code=201)
def create_escalation(body: EscalationCreate) -> EscalationTicket:
    data = body.model_dump()
    if data["urgent"] and data["category"] == "general":
        data["category"] = "urgent_need"
    ticket = _ticket(db.add_escalation(data))
    posted = notify_slack(_escalation_slack_text(ticket.model_dump()))
    return ticket.model_copy(update={"slack_posted": posted})


@router.get("/escalations", response_model=List[EscalationTicket])
def list_escalations(limit: int = 50, x_admin_token: Optional[str] = Header(default=None)) -> List[EscalationTicket]:
    _require_admin(x_admin_token)  # contains contact details; set HR_ADMIN_TOKEN to lock down
    return [_ticket(r) for r in db.list_escalations(max(1, min(limit, 200)))]


@router.post("/flags", status_code=201)
def create_flag(body: ListingFlagCreate) -> Dict[str, Any]:
    row = db.add_flag(body.model_dump())
    posted = notify_slack(_flag_slack_text(row))
    return {
        "id": row["id"],
        "status": row["status"],
        "slack_posted": posted,
        "message": "Thank you! We've flagged this listing for a human to double-check.",
    }


@router.get("/flags")
def list_flags(limit: int = 50, x_admin_token: Optional[str] = Header(default=None)) -> List[Dict[str, Any]]:
    _require_admin(x_admin_token)
    return db.list_flags(max(1, min(limit, 200)))
