"""Scout: finds holiday toy drives. MOCK_MODE sample data or live xAI web search.

Secrets: XAI_API_KEY is read from the process environment only (populated by
`op run` or a 1Password-Environments-mounted .env loaded in main.py). It is never
hardcoded, logged, returned to clients, or written to disk.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional

import httpx

from .models import (
    SF_PROPER_ZIPS,
    SearchResponse,
    SocialLink,
    ToyDriveCard,
    is_sf_proper_zip,
    normalize_zip,
    parse_ages,
)

XAI_RESPONSES_URL = "https://api.x.ai/v1/responses"
DEFAULT_MODEL = "grok-4-fast"
_TRUTHY = {"true", "1", "yes", "on"}

MISSING_KEY_MESSAGE = (
    "XAI_API_KEY is not set, so live search is unavailable. Mount your 1Password "
    "Environment (so a .env file appears in the project folder), or run the app with "
    "`op run --env-file=.env.example -- uvicorn main:app`, or set MOCK_MODE=true to use "
    "sample data. This app never writes a .env file for you."
)

OUTSIDE_SF_NOTICE = (
    "Thank you for reaching out! Our local listings cover San Francisco proper "
    "(ZIP codes 94102\u201394129, 94131\u201394134 and 94158), so we can't show drives for "
    "{zip} directly. Here are some programs in San Francisco, plus verified online and "
    "mail-in programs that help families anywhere. If you need a hand, use the "
    "\"Need Human Help?\" tab and a real person will follow up."
)

MOCK_DISCLAIMER = (
    "Sample data for demo/UI development (MOCK_MODE). Dates, addresses and details are "
    "illustrative; always confirm with the organization before visiting."
)
LIVE_DISCLAIMER = (
    "Results come from a live web search and may be incomplete or out of date. Please "
    "confirm details with the organization, and use \"Flag listing\" if something looks wrong."
)

# Places that must never appear in the SF-proper tiers.
_EXCLUDED_PLACES = re.compile(
    r"south san francisco|daly city|brisbane|treasure island|yerba buena island|oakland|berkeley|"
    r"alameda|emeryville|richmond,? ca|san rafael|sausalito|mill valley|tiburon|marin|"
    r"san mateo|pacifica|colma|san bruno|millbrae|burlingame|redwood city|palo alto|san jose",
    re.I,
)


class ScoutError(Exception):
    pass


class ScoutConfigError(ScoutError):
    """Live mode without XAI_API_KEY."""


class ScoutUpstreamError(ScoutError):
    """xAI call failed or returned something unusable."""


def is_mock_mode() -> bool:
    return os.getenv("MOCK_MODE", "").strip().lower() in _TRUTHY


def api_key_configured() -> bool:
    return bool(os.getenv("XAI_API_KEY", "").strip())


def _api_key() -> str:
    key = os.getenv("XAI_API_KEY", "").strip()
    if not key:
        raise ScoutConfigError(MISSING_KEY_MESSAGE)
    return key


def assert_ready() -> None:
    """Raise ScoutConfigError early if live mode is selected without a key."""
    if not is_mock_mode():
        _api_key()


# ---------------------------------------------------------------------------
# Sample data (MOCK_MODE) -- illustrative, clearly labelled as sample in the UI
# ---------------------------------------------------------------------------
def _c(program, org, zip_code, address, dates, elig, link, social=None, note=None) -> Dict[str, Any]:
    return {
        "program_name": program,
        "organization": org,
        "zip_code": zip_code,
        "address": address,
        "distance_note": note,
        "dates_or_deadline": dates,
        "eligibility": elig,
        "direct_link": link,
        "social_links": [{"platform": p, "url": u} for p, u in (social or [])],
    }


_SF_DRIVES: List[Dict[str, Any]] = [
    _c("Mission Holiday Toy Giveaway", "Mission Neighborhood Centers", "94110",
       "362 Capp St, San Francisco, CA 94110", "Sign up by Dec 16, 2026; pickup Sat Dec 19, 10am\u20132pm",
       "SF families with children 0\u201312; bring ID and proof of SF address", "https://www.sfmnc.org/",
       [("facebook", "https://www.facebook.com/MissionNeighborhoodCenters")]),
    _c("Mission Branch Giving Tree", "San Francisco Public Library \u2013 Mission Branch", "94110",
       "300 Bartlett St, San Francisco, CA 94110", "Gift tags available through Dec 18, 2026",
       "Open to all SF families; no ID required", "https://sfpl.org/",
       [("instagram", "https://www.instagram.com/sfpubliclibrary/")]),
    _c("Holiday Toy & Gift Giveaway", "Glide", "94102",
       "330 Ellis St, San Francisco, CA 94102", "Sat Dec 19, 2026, 9am\u201312pm (while supplies last)",
       "Children and families in the Tenderloin / Civic Center area; walk-ins welcome", "https://www.glide.org/",
       [("instagram", "https://www.instagram.com/glidesf/")]),
    _c("Angel Tree \u2013 San Francisco", "The Salvation Army Kroc Center SF", "94102",
       "240 Turk St, San Francisco, CA 94102", "Registration closed for 2026 in some areas; call to check late openings",
       "Low-income families with children 0\u201312", "https://angeltree.salvationarmyusa.org/",
       [("facebook", "https://www.facebook.com/SalvationArmyUSA")]),
    _c("Bayview Holiday Toy Drive", "Bayview YMCA", "94124",
       "1601 Lane St, San Francisco, CA 94124", "Toy pickup Dec 14\u201318, 2026, 3\u20136pm",
       "Bayview\u2013Hunters Point families; children up to 14", "https://www.ymcasf.org/",
       [("facebook", "https://www.facebook.com/YMCASF")]),
    _c("Toys for Tots \u2013 Bayview Distribution", "Toys for Tots (SF Chapter)", "94124",
       "Distribution site announced by phone/text after registration", "Request by Dec 14, 2026",
       "SF families in need; registration required", "https://www.toysfortots.org/",
       [("facebook", "https://www.facebook.com/toysfortots")]),
    _c("Excelsior Giving Tree", "San Francisco Public Library \u2013 Excelsior Branch", "94112",
       "4400 Mission St, San Francisco, CA 94112", "Gift tags through Dec 17, 2026; pickup Dec 19",
       "Open to Excelsior and OMI families", "https://sfpl.org/",
       [("instagram", "https://www.instagram.com/sfpubliclibrary/")]),
    _c("Sunset Neighborhood Toy Drive", "St. Anne of the Sunset Parish", "94122",
       "850 Judah St, San Francisco, CA 94122", "Drop-off & pickup weekends through Dec 20, 2026",
       "Open to all Sunset families", "https://www.stanneofthesunset.org/"),
    _c("Sunset Branch Holiday Toy Table", "San Francisco Public Library \u2013 Sunset Branch", "94122",
       "1305 18th Ave, San Francisco, CA 94122", "Through Dec 18, 2026 during library hours",
       "Open to all", "https://sfpl.org/"),
    _c("Mission Bay Toy & Book Drive", "San Francisco Public Library \u2013 Mission Bay Branch", "94158",
       "960 4th St, San Francisco, CA 94158", "Collection through Dec 15, 2026; gifts distributed Dec 18",
       "Families in Mission Bay / Dogpatch / SoMa", "https://sfpl.org/"),
    _c("SoMa Holiday Toy Distribution", "Toys for Tots (SF Chapter)", "94103",
       "South of Market community partner site; address sent after registration", "Request by Dec 14, 2026",
       "SF families in need; registration required", "https://www.toysfortots.org/"),
    _c("Visitacion Valley Giving Tree", "San Francisco Public Library \u2013 Visitacion Valley Branch", "94134",
       "45 Leland Ave, San Francisco, CA 94134", "Gift tags through Dec 17, 2026",
       "Open to Visitacion Valley families", "https://sfpl.org/"),
    _c("Richmond Holiday Toy Drive", "San Francisco Public Library \u2013 Richmond Branch", "94118",
       "351 9th Ave, San Francisco, CA 94118", "Through Dec 18, 2026 during library hours",
       "Open to all", "https://sfpl.org/"),
]

_ONLINE_PROGRAMS: List[Dict[str, Any]] = [
    _c("USPS Operation Santa", "United States Postal Service", None, None,
       "Letters adopted through mid-December; check site for the 2026 deadline",
       "Children and families in need can write letters to Santa; donors adopt letters online",
       "https://operationsanta.usps.com/", [("facebook", "https://www.facebook.com/USPS")], "Online / by mail"),
    _c("Toys for Tots \u2013 Request Toys", "Toys for Tots Literacy Foundation", None, None,
       "Requests are typically due early-to-mid December; see your local chapter",
       "Families in need; registration through your local chapter",
       "https://www.toysfortots.org/", [("facebook", "https://www.facebook.com/toysfortots")], "Online application"),
    _c("Salvation Army Angel Tree", "The Salvation Army", None, None,
       "Registration deadlines vary by location; check the site",
       "Low-income families with children; registered through a local Salvation Army",
       "https://angeltree.salvationarmyusa.org/", [("facebook", "https://www.facebook.com/SalvationArmyUSA")],
       "Online / local registration"),
    _c("211 Gift & Holiday Assistance Search", "United Way / 211", None, None,
       "Year-round; holiday programs vary", "Anyone \u2013 dial 211 or text your ZIP to 898211 for local help",
       "https://www.211.org/", [], "Phone / online"),
]


def _nearby_note(sf_zip: str, target: Optional[str]) -> str:
    if target and is_sf_proper_zip(target):
        if sf_zip == target:
            return "In your ZIP code"
        return "Nearby in San Francisco (ZIP %s)" % sf_zip
    return "In San Francisco (ZIP %s)" % sf_zip


def _mock_search(zip_code: str, ages: List[int]) -> SearchResponse:
    outside = not is_sf_proper_zip(zip_code)
    in_zip, others = [], []
    for d in _SF_DRIVES:
        d = dict(d)
        if not outside and d["zip_code"] == zip_code:
            d["distance_note"] = _nearby_note(d["zip_code"], zip_code)
            in_zip.append(d)
        else:
            d["distance_note"] = _nearby_note(d["zip_code"], None if outside else zip_code)
            others.append(d)
    if not outside:
        base = int(zip_code)
        others.sort(key=lambda d: abs(int(d["zip_code"]) - base))
    nearby = others[:5]
    online = [dict(p) for p in _ONLINE_PROGRAMS]
    return SearchResponse(
        zip_code=zip_code,
        outside_sf=outside,
        notice=OUTSIDE_SF_NOTICE.format(zip=zip_code) if outside else (
            None if in_zip else
            "We don't have a listing in %s yet, but these nearby San Francisco programs and online options may help." % zip_code
        ),
        mode="mock",
        kids_ages=ages,
        in_zip=[ToyDriveCard(**d) for d in in_zip],
        nearby_sf=[ToyDriveCard(**d) for d in nearby],
        online=[ToyDriveCard(**d) for d in online],
        disclaimer=MOCK_DISCLAIMER,
    )


# ---------------------------------------------------------------------------
# Live mode: xAI Responses API + web_search
# ---------------------------------------------------------------------------
_SYSTEM_PROMPT = (
    "You help San Francisco families find REAL, CURRENT holiday toy drives and gift assistance "
    "programs for the 2026 holiday season. Use web search; only include programs you found evidence "
    "for, and give each one's real direct_link. Never invent programs, addresses or dates. "
    "Geographic rule: only mainland San Francisco proper (ZIPs 94102-94129, 94131-94134, 94158). "
    "NEVER include South San Francisco, Daly City, Brisbane, Treasure Island, the East Bay, Marin, or "
    "anything across a bridge in in_zip or nearby_sf. Respond with ONLY a JSON object of the form "
    '{"in_zip":[...],"nearby_sf":[...],"online":[...]} where every item has the keys: program_name, '
    "organization, zip_code, address, distance_note, dates_or_deadline, eligibility, direct_link, "
    'social_links (array of {"platform","url"}). Use null for unknown values. online items are verified '
    "nationwide online / mail-in programs and have zip_code null."
)


def _user_prompt(zip_code: str, ages: List[int], outside: bool) -> str:
    ages_txt = ", ".join(map(str, ages)) if ages else "not specified"
    if outside:
        return (
            "The family entered ZIP %s, which is outside San Francisco proper. Return in_zip as an empty "
            "list, up to 6 nearby_sf programs anywhere in SF proper, and up to 5 online/mail-in programs. "
            "Kids' ages: %s." % (zip_code, ages_txt)
        )
    return (
        "Family ZIP: %s (San Francisco). Kids' ages: %s. Return in_zip (drives located in %s), nearby_sf "
        "(up to 6 more in SF proper, closest first, only if in_zip is sparse) and online (up to 5 verified "
        "nationwide online/mail-in programs). Focus on 2026 holiday season." % (zip_code, ages_txt, zip_code)
    )


def _extract_json(text: str) -> Dict[str, Any]:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ScoutUpstreamError("The search service returned an unexpected response.")
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ScoutUpstreamError("The search service returned malformed data.") from exc
    if not isinstance(data, dict):
        raise ScoutUpstreamError("The search service returned an unexpected response.")
    return data


def _response_text(payload: Dict[str, Any]) -> str:
    if isinstance(payload.get("output_text"), str):
        return payload["output_text"]
    parts: List[str] = []
    for item in payload.get("output") or []:
        if isinstance(item, dict) and item.get("type") == "message":
            for c in item.get("content") or []:
                if isinstance(c, dict) and isinstance(c.get("text"), str):
                    parts.append(c["text"])
    return "\n".join(parts)


def _cards(items: Any) -> List[ToyDriveCard]:
    out: List[ToyDriveCard] = []
    for raw in items if isinstance(items, list) else []:
        if not isinstance(raw, dict):
            continue
        try:
            data = {k: (None if v == "" else v) for k, v in raw.items() if k in ToyDriveCard.model_fields}
            links = []
            for s in data.get("social_links") or []:
                try:
                    links.append(SocialLink.model_validate(s))
                except Exception:
                    continue
            data["social_links"] = links
            if data.get("zip_code") is not None:
                data["zip_code"] = normalize_zip(str(data["zip_code"]))
            out.append(ToyDriveCard.model_validate(data))
        except Exception:
            continue
    return out


def _is_sf_proper_card(card: ToyDriveCard) -> bool:
    if not is_sf_proper_zip(card.zip_code):
        return False
    return not _EXCLUDED_PLACES.search(" ".join(filter(None, [card.address, card.organization, card.program_name])))


def filter_tiers(zip_code: str, in_zip: List[ToyDriveCard], nearby: List[ToyDriveCard], online: List[ToyDriveCard]):
    """Strict SF-proper enforcement on the model's output."""
    clean_in: List[ToyDriveCard] = []
    clean_near: List[ToyDriveCard] = []
    seen = set()

    def add(bucket: List[ToyDriveCard], card: ToyDriveCard) -> None:
        key = (card.program_name.lower(), (card.address or "").lower())
        if key not in seen:
            seen.add(key)
            bucket.append(card)

    for c in in_zip:
        if not _is_sf_proper_card(c):
            continue
        add(clean_in if c.zip_code == zip_code and is_sf_proper_zip(zip_code) else clean_near, c)
    for c in nearby:
        if _is_sf_proper_card(c):
            add(clean_near, c)
    clean_online = [c for c in online if not _EXCLUDED_PLACES.search(c.address or "")]
    for c in clean_online:
        c.zip_code = None
    return clean_in, clean_near, clean_online


async def _live_search(zip_code: str, ages: List[int]) -> SearchResponse:
    key = _api_key()
    outside = not is_sf_proper_zip(zip_code)
    body = {
        "model": os.getenv("XAI_MODEL", DEFAULT_MODEL),
        "input": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": _user_prompt(zip_code, ages, outside)},
        ],
        "tools": [{"type": "web_search"}],
    }
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=10.0)) as client:
            resp = await client.post(XAI_RESPONSES_URL, json=body, headers=headers)
    except httpx.HTTPError as exc:
        raise ScoutUpstreamError("Couldn't reach the search service (%s). Please try again." % type(exc).__name__) from exc
    if resp.status_code in (401, 403):
        raise ScoutUpstreamError("The search service rejected the API key. Check XAI_API_KEY in your 1Password Environment.")
    if resp.status_code >= 400:
        raise ScoutUpstreamError("The search service returned an error (HTTP %d). Please try again." % resp.status_code)
    try:
        data = _extract_json(_response_text(resp.json()))
    except ValueError as exc:
        raise ScoutUpstreamError("The search service returned an unexpected response.") from exc

    in_zip, nearby, online = filter_tiers(
        zip_code, _cards(data.get("in_zip")), _cards(data.get("nearby_sf")), _cards(data.get("online"))
    )
    if outside:
        nearby = nearby + in_zip
        in_zip = []
    if not online:
        online = [ToyDriveCard(**p) for p in _ONLINE_PROGRAMS]
    notice = OUTSIDE_SF_NOTICE.format(zip=zip_code) if outside else (
        None if in_zip else
        "We couldn't confirm a drive in %s yet, but these nearby San Francisco programs and online options may help." % zip_code
    )
    return SearchResponse(
        zip_code=zip_code, outside_sf=outside, notice=notice, mode="live", kids_ages=ages,
        in_zip=in_zip, nearby_sf=nearby[:8], online=online[:8], disclaimer=LIVE_DISCLAIMER,
    )


async def search(zip_code: str, kids_ages: Optional[str] = None) -> SearchResponse:
    z = normalize_zip(zip_code)
    if not z:
        raise ValueError("Please enter a 5-digit ZIP code.")
    ages = parse_ages(kids_ages)
    if is_mock_mode():
        return _mock_search(z, ages)
    return await _live_search(z, ages)
