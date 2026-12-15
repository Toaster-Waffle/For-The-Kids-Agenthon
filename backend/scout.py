"""Scout: finds holiday toy drives. MOCK_MODE sample data or live xAI web search.

Secrets: XAI_API_KEY is read from the process environment only (populated by
`op run` or a 1Password-Environments-mounted .env loaded in main.py). It is never
hardcoded, logged, returned to clients, or written to disk.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import re
from typing import Any, Dict, List, Optional

import httpx

from .models import (
    LOCATION_HELP,
    BAY_BBOX,
    SF_BBOX,
    SF_PROPER_ZIPS,
    LocationError,
    ResolvedLocation,
    SearchResponse,
    SocialLink,
    ToyDriveCard,
    age_focus_label,
    ages_match,
    is_bay_area_zip,
    normalize_zip,
    parse_ages,
    program_has_ended,
    resolve_location_input,
)  # noqa: F401  (resolve_location_input is re-exported for main.py)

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
    "Thank you for reaching out! Our local listings cover the nine-county San Francisco Bay Area "
    "(San Francisco, San Mateo, Santa Clara, Alameda, Contra Costa, Marin, Napa, Solano, and Sonoma), "
    "so we can't show drives for {zip} directly. Here are some Bay Area programs, plus verified online "
    "and mail-in programs that help families anywhere. If you need a hand, use the "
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
_STREET_AFTER = (
    r"(?:ave|avenue|st|street|blvd|boulevard|way|rd|road|dr|drive|pl|place|ct|court|ln|lane|terr|terrace)"
)
_EXCLUDED_PLACES = re.compile(
    # Cities outside the nine-county Bay Area. A following street suffix means an SF street
    # (Sacramento St, Stockton St), not the city.
    r"\b(?:sacramento|stockton|modesto|fresno|monterey|tracy)\b(?!\s+" + _STREET_AFTER + r"\b)|"
    r"\blos\s+angeles\b|\bsan\s+diego\b|\bsanta\s+cruz\b",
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
def _c(program, org, zip_code, address, dates, elig, link, social=None, note=None, ll=None) -> Dict[str, Any]:
    return {
        "lat": ll[0] if ll else None,
        "lng": ll[1] if ll else None,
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
    # ---- 94102 / 94103 / 94108 / 94133 : Civic Center, Tenderloin, SoMa, Chinatown, North Beach
    _c("Holiday Toy & Gift Giveaway", "Glide", "94102",
       "330 Ellis St, San Francisco, CA 94102", "Sat Dec 19, 2026, 9am\u201312pm (while supplies last)",
       "Children and families in the Tenderloin / Civic Center area; walk-ins welcome", "https://www.glide.org/",
       [("instagram", "https://www.instagram.com/glidesf/")], ll=(37.7852, -122.4129)),
    _c("Angel Tree \u2013 San Francisco", "The Salvation Army Kroc Center SF", "94102",
       "240 Turk St, San Francisco, CA 94102", "Registration closed for 2026 in some areas; call to check late openings",
       "Low-income families with children 0\u201312", "https://angeltree.salvationarmyusa.org/",
       [("facebook", "https://www.facebook.com/SalvationArmyUSA")], ll=(37.7826, -122.4133)),
    _c("SoMa Holiday Toy Distribution", "Toys for Tots (SF Chapter)", "94103",
       "South of Market community partner site; address sent after registration", "Request by Dec 14, 2026",
       "SF families in need; registration required", "https://www.toysfortots.org/",
       [("facebook", "https://www.facebook.com/toysfortots")], ll=(37.7785, -122.4056)),
    _c("SoMa Family Gift Night", "SoMa Community Stabilization Fund (sample)", "94103",
       "1 Dore St, San Francisco, CA 94103", "Fri Dec 18, 2026, 5\u20138pm",
       "SoMa families with kids 0\u201314; light dinner provided", "https://www.sfgov.org/",
       ll=(37.7744, -122.4125)),
    _c("Chinatown Holiday Gift Program", "Chinatown YMCA", "94108",
       "855 Sacramento St, San Francisco, CA 94108", "Gift pickup Dec 17\u201319, 2026, 3\u20137pm",
       "Chinatown and North Beach families; multilingual volunteers (Cantonese, Mandarin, English)",
       "https://www.ymcasf.org/", [("facebook", "https://www.facebook.com/YMCASF")], ll=(37.7934, -122.4084)),
    _c("Chinatown Branch Giving Tree", "San Francisco Public Library \u2013 Chinatown Branch", "94108",
       "1135 Powell St, San Francisco, CA 94108", "Gift tags through Dec 17, 2026",
       "Open to all", "https://sfpl.org/", [("instagram", "https://www.instagram.com/sfpubliclibrary/")],
       ll=(37.7948, -122.4106)),
    _c("North Beach Toy & Book Drive", "San Francisco Public Library \u2013 North Beach Branch", "94133",
       "2000 Mason St, San Francisco, CA 94133", "Collection through Dec 16, 2026",
       "Families in North Beach / Telegraph Hill / Fisherman's Wharf", "https://sfpl.org/", ll=(37.8057, -122.4153)),
    # ---- 94107 / 94158 : Potrero, Dogpatch, Mission Bay
    _c("Potrero Holiday Toy Table", "San Francisco Public Library \u2013 Potrero Branch", "94107",
       "1616 20th St, San Francisco, CA 94107", "Through Dec 18, 2026 during library hours",
       "Open to Potrero Hill and Dogpatch families", "https://sfpl.org/", ll=(37.7589, -122.3975)),
    _c("Mission Bay Toy & Book Drive", "San Francisco Public Library \u2013 Mission Bay Branch", "94158",
       "960 4th St, San Francisco, CA 94158", "Collection through Dec 15, 2026; gifts distributed Dec 18",
       "Families in Mission Bay / Dogpatch / SoMa", "https://sfpl.org/", ll=(37.7717, -122.3935)),
    # ---- 94110 / 94112 / 94131 / 94114 : Mission, Bernal, Excelsior, Glen Park, Noe
    _c("Mission Holiday Toy Giveaway", "Mission Neighborhood Centers", "94110",
       "362 Capp St, San Francisco, CA 94110", "Sign up by Dec 16, 2026; pickup Sat Dec 19, 10am\u20132pm",
       "SF families with children 0\u201312; bring ID and proof of SF address", "https://www.sfmnc.org/",
       [("facebook", "https://www.facebook.com/MissionNeighborhoodCenters")], ll=(37.7641, -122.4177)),
    _c("Mission Branch Giving Tree", "San Francisco Public Library \u2013 Mission Branch", "94110",
       "300 Bartlett St, San Francisco, CA 94110", "Gift tags available through Dec 18, 2026",
       "Open to all SF families; no ID required", "https://sfpl.org/",
       [("instagram", "https://www.instagram.com/sfpubliclibrary/")], ll=(37.7494, -122.4195)),
    _c("Bernal Heights Neighborhood Toy Drive", "San Francisco Public Library \u2013 Bernal Heights Branch", "94110",
       "500 Cortland Ave, San Francisco, CA 94110", "Drop-off and pickup through Dec 19, 2026",
       "Open to Bernal Heights families", "https://sfpl.org/", ll=(37.7389, -122.4167)),
    _c("Excelsior Giving Tree", "San Francisco Public Library \u2013 Excelsior Branch", "94112",
       "4400 Mission St, San Francisco, CA 94112", "Gift tags through Dec 17, 2026; pickup Dec 19",
       "Open to Excelsior and OMI families", "https://sfpl.org/",
       [("instagram", "https://www.instagram.com/sfpubliclibrary/")], ll=(37.7273, -122.4343)),
    _c("Glen Park Holiday Toy Collection", "San Francisco Public Library \u2013 Glen Park Branch", "94131",
       "2825 Diamond St, San Francisco, CA 94131", "Through Dec 18, 2026 during library hours",
       "Open to all", "https://sfpl.org/", ll=(37.7340, -122.4333)),
    _c("Noe Valley Holiday Giving Tree", "San Francisco Public Library \u2013 Noe Valley Branch", "94114",
       "451 Jersey St, San Francisco, CA 94114", "Gift tags through Dec 17, 2026",
       "Open to all", "https://sfpl.org/", ll=(37.7503, -122.4337)),
    # ---- 94117 / 94115 / 94123 : Haight, Western Addition, Presidio, Marina
    _c("Western Addition Toy Drive", "San Francisco Public Library \u2013 Western Addition Branch", "94115",
       "1550 Scott St, San Francisco, CA 94115", "Through Dec 18, 2026 during library hours",
       "Families in the Western Addition / Fillmore", "https://sfpl.org/", ll=(37.7824, -122.4381)),
    _c("Presidio Branch Giving Tree", "San Francisco Public Library \u2013 Presidio Branch", "94115",
       "3150 Sacramento St, San Francisco, CA 94115", "Gift tags through Dec 16, 2026",
       "Open to all", "https://sfpl.org/", ll=(37.7889, -122.4472)),
    _c("Haight-Ashbury Holiday Toy Drive", "San Francisco Public Library \u2013 Park Branch", "94117",
       "1833 Page St, San Francisco, CA 94117", "Collection through Dec 17, 2026",
       "Open to Haight / Panhandle families", "https://sfpl.org/", ll=(37.7716, -122.4515)),
    _c("Marina Neighbors Toy Drive", "San Francisco Public Library \u2013 Marina Branch", "94123",
       "1890 Chestnut St, San Francisco, CA 94123", "Collection through Dec 16, 2026",
       "Open to all; donations also welcome", "https://sfpl.org/", ll=(37.8002, -122.4375)),
    # ---- 94118 / 94121 / 94122 / 94116 / 94127 / 94132 : Richmond, Sunset, Parkside, West Portal
    _c("Richmond Holiday Toy Drive", "San Francisco Public Library \u2013 Richmond Branch", "94118",
       "351 9th Ave, San Francisco, CA 94118", "Through Dec 18, 2026 during library hours",
       "Open to all", "https://sfpl.org/", ll=(37.7810, -122.4672)),
    _c("Outer Richmond Toy Collection", "San Francisco Public Library \u2013 Anza Branch", "94121",
       "550 37th Ave, San Francisco, CA 94121", "Through Dec 17, 2026",
       "Open to all", "https://sfpl.org/", ll=(37.7787, -122.4975)),
    _c("Sunset Neighborhood Toy Drive", "St. Anne of the Sunset Parish", "94122",
       "850 Judah St, San Francisco, CA 94122", "Drop-off & pickup weekends through Dec 20, 2026",
       "Open to all Sunset families", "https://www.stanneofthesunset.org/", ll=(37.7618, -122.4673)),
    _c("Sunset Branch Holiday Toy Table", "San Francisco Public Library \u2013 Sunset Branch", "94122",
       "1305 18th Ave, San Francisco, CA 94122", "Through Dec 18, 2026 during library hours",
       "Open to all", "https://sfpl.org/", ll=(37.7637, -122.4768)),
    _c("Parkside Holiday Giving Tree", "San Francisco Public Library \u2013 Parkside Branch", "94116",
       "1200 Taraval St, San Francisco, CA 94116", "Gift tags through Dec 17, 2026",
       "Open to Parkside and Outer Sunset families", "https://sfpl.org/", ll=(37.7428, -122.4795)),
    _c("West Portal Toy Drive", "San Francisco Public Library \u2013 West Portal Branch", "94127",
       "190 Lenox Way, San Francisco, CA 94127", "Through Dec 18, 2026",
       "Open to all", "https://sfpl.org/", ll=(37.7407, -122.4659)),
    _c("Stonestown Family Toy Drive", "San Francisco Public Library \u2013 Merced Branch", "94132",
       "155 Winston Dr, San Francisco, CA 94132", "Collection through Dec 16, 2026",
       "Open to Lakeshore / Merced Heights families", "https://sfpl.org/", ll=(37.7270, -122.4747)),
    # ---- 94124 / 94134 : Bayview, Hunters Point, Visitacion Valley, Portola
    _c("Bayview Holiday Toy Drive", "Bayview YMCA", "94124",
       "1601 Lane St, San Francisco, CA 94124", "Toy pickup Dec 14\u201318, 2026, 3\u20136pm",
       "Bayview\u2013Hunters Point families; children up to 14", "https://www.ymcasf.org/",
       [("facebook", "https://www.facebook.com/YMCASF")], ll=(37.7358, -122.3890)),
    _c("Toys for Tots \u2013 Bayview Distribution", "Toys for Tots (SF Chapter)", "94124",
       "Distribution site announced by phone/text after registration", "Request by Dec 14, 2026",
       "SF families in need; registration required", "https://www.toysfortots.org/",
       [("facebook", "https://www.facebook.com/toysfortots")], ll=(37.7316, -122.3925)),
    _c("Visitacion Valley Giving Tree", "San Francisco Public Library \u2013 Visitacion Valley Branch", "94134",
       "45 Leland Ave, San Francisco, CA 94134", "Gift tags through Dec 17, 2026",
       "Open to Visitacion Valley families", "https://sfpl.org/", ll=(37.7127, -122.4046)),
    _c("Portola Holiday Toy Drive", "San Francisco Public Library \u2013 Portola Branch", "94134",
       "380 Bacon St, San Francisco, CA 94134", "Through Dec 18, 2026",
       "Open to Portola and Excelsior families", "https://sfpl.org/", ll=(37.7288, -122.4080)),
]

# ---------------------------------------------------------------------------
# Age fit (sample data): which kids each drive suits best. Inclusive (min, max) in years.
# Live-mode cards get the same fields from the model's answer or from infer_age_range().
# ---------------------------------------------------------------------------
_AGE_PROFILES: Dict[str, Any] = {
    "Holiday Toy & Gift Giveaway": (0, 17),
    "Angel Tree \u2013 San Francisco": (0, 12),
    "SoMa Holiday Toy Distribution": (0, 12),
    "SoMa Family Gift Night": (0, 14),
    "Chinatown Holiday Gift Program": (0, 17),
    "Chinatown Branch Giving Tree": (5, 11),
    "North Beach Toy & Book Drive": (5, 11),
    "Potrero Holiday Toy Table": (0, 8),
    "Mission Bay Toy & Book Drive": (5, 11),
    "Mission Holiday Toy Giveaway": (0, 12),
    "Mission Branch Giving Tree": (0, 17),
    "Bernal Heights Neighborhood Toy Drive": (0, 8),
    "Excelsior Giving Tree": (0, 17),
    "Glen Park Holiday Toy Collection": (12, 17),
    "Noe Valley Holiday Giving Tree": (0, 4),
    "Western Addition Toy Drive": (12, 17),
    "Presidio Branch Giving Tree": (5, 11),
    "Haight-Ashbury Holiday Toy Drive": (12, 17),
    "Marina Neighbors Toy Drive": (5, 11),
    "Richmond Holiday Toy Drive": (0, 8),
    "Outer Richmond Toy Collection": (12, 17),
    "Sunset Neighborhood Toy Drive": (0, 17),
    "Sunset Branch Holiday Toy Table": (5, 11),
    "Parkside Holiday Giving Tree": (0, 4),
    "West Portal Toy Drive": (0, 8),
    "Stonestown Family Toy Drive": (12, 17),
    "Bayview Holiday Toy Drive": (8, 14),
    "Toys for Tots \u2013 Bayview Distribution": (0, 12),
    "Visitacion Valley Giving Tree": (0, 4),
    "Portola Holiday Toy Drive": (5, 11),
    # online / mail-in
    "USPS Operation Santa": (5, 12),
    "Toys for Tots \u2013 Request Toys": (0, 12),
    "Salvation Army Angel Tree": (0, 12),
    "211 Gift & Holiday Assistance Search": (0, 17),
}


def _with_age_profile(card: Dict[str, Any]) -> Dict[str, Any]:
    rng = _AGE_PROFILES.get(card["program_name"])
    if rng:
        card["age_min"], card["age_max"] = rng
        card["age_focus"] = age_focus_label(*rng)
    return card


_SF_DRIVES = [_with_age_profile(d) for d in _SF_DRIVES]


# Approximate centroids of the mainland SF-proper ZIPs (used for distance notes and as a map fallback).
SF_ZIP_CENTERS: Dict[str, Any] = {
    "94102": (37.7799, -122.4189), "94103": (37.7727, -122.4119), "94104": (37.7916, -122.4020),
    "94105": (37.7894, -122.3949), "94107": (37.7620, -122.3971), "94108": (37.7919, -122.4086),
    "94109": (37.7930, -122.4220), "94110": (37.7486, -122.4156), "94111": (37.7977, -122.3987),
    "94112": (37.7203, -122.4429), "94114": (37.7587, -122.4351), "94115": (37.7861, -122.4376),
    "94116": (37.7433, -122.4862), "94117": (37.7704, -122.4413), "94118": (37.7807, -122.4611),
    "94121": (37.7771, -122.4936), "94122": (37.7580, -122.4837), "94123": (37.8005, -122.4368),
    "94124": (37.7326, -122.3906), "94127": (37.7396, -122.4577), "94129": (37.7983, -122.4662),
    "94131": (37.7418, -122.4417), "94132": (37.7217, -122.4824), "94133": (37.8009, -122.4091),
    "94134": (37.7188, -122.4101), "94158": (37.7706, -122.3911),
}
SF_DEFAULT_CENTER = (37.76, -122.44)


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

_ONLINE_PROGRAMS = [_with_age_profile(d) for d in _ONLINE_PROGRAMS]


def _miles(a, b) -> float:
    """Great-circle distance in miles between two (lat, lng) points."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def zip_center(zip_code: Optional[str]) -> Optional[List[float]]:
    c = SF_ZIP_CENTERS.get(zip_code or "")
    return list(c) if c else None


def _spread(center: List[float], index: int) -> List[float]:
    """Nudge stacked pins so each number stays clickable. The first pin stays on the ZIP centre."""
    if index <= 0:
        return [center[0], center[1]]
    ring = 1 + (index - 1) // 6
    angle = (index * 0.9)
    miles = 0.35 * ring
    return [
        center[0] + (miles / 69.0) * math.cos(angle),
        center[1] + (miles / (69.0 * max(0.2, math.cos(math.radians(center[0]))))) * math.sin(angle),
    ]


async def _center_for_zip(zip_code: str, known: Dict[str, Optional[List[float]]], looked_up: List[bool]) -> Optional[List[float]]:
    if zip_code in known:
        return known[zip_code]
    saved = zip_center(zip_code)
    if saved:
        known[zip_code] = saved
        return saved
    if looked_up[0]:
        await asyncio.sleep(1.0)
    looked_up[0] = True
    geo = await geocode_address("%s, California" % zip_code)
    known[zip_code] = [geo["lat"], geo["lng"]] if geo and geo.get("lat") is not None and geo.get("lng") is not None else None
    return known[zip_code]


async def pin_cards_without_coordinates(
    cards: List[ToyDriveCard], known: Dict[str, Optional[List[float]]], looked_up: Optional[List[bool]] = None
) -> None:
    """A real street pin wins. Otherwise drop the pin on that program's ZIP so it still shows on the map."""
    if looked_up is None:
        looked_up = [False]
    per_zip: Dict[str, int] = {}
    for card in cards:
        if card.lat is not None or not card.zip_code or not is_bay_area_zip(card.zip_code):
            continue
        center = await _center_for_zip(card.zip_code, known, looked_up)
        if not center:
            continue
        n = per_zip.get(card.zip_code, 0)
        per_zip[card.zip_code] = n + 1
        card.lat, card.lng = _spread(center, n)



# ---------------------------------------------------------------------------
# Age fit helpers
# ---------------------------------------------------------------------------
_AGE_RANGE_RE = re.compile(r"(?<![0-9$])([0-9]{1,2})\s*(?:-|\u2013|\u2014|to|through|thru)\s*([0-9]{1,2})(?![0-9])", re.ASCII)


def infer_age_range(card: ToyDriveCard):
    """Best-effort (min, max) from a card's text when the source gave no explicit ages."""
    text = " ".join(filter(None, [card.eligibility, card.program_name])).lower()
    m = _AGE_RANGE_RE.search(text)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if 0 <= a <= b <= 18:
            return a, b
    m = re.search(r"(?:up to|under|through|ages?\s+up to)\s+(?:age\s+)?([0-9]{1,2})\b", text, re.ASCII)
    if m and 0 < int(m.group(1)) <= 18:
        return 0, int(m.group(1))
    if re.search(r"\b(?:teens?|teenagers?|tweens?|high[- ]school)\b", text):
        return 12, 17
    if re.search(r"\b(?:babies|baby|infants?|toddlers?|preschool)\b", text):
        return 0, 4
    return 0, 17  # "children and families" / open to all


def apply_ages(cards: List[ToyDriveCard], ages: List[int]) -> List[ToyDriveCard]:
    """Fill in missing age info, flag drives that cover an entered age, and put matches first.

    The sort is stable, so the existing (distance) order is preserved within matches and within non-matches.
    """
    for c in cards:
        if c.age_min is None or c.age_max is None:
            c.age_min, c.age_max = infer_age_range(c)
        c.age_focus = c.age_focus or age_focus_label(c.age_min, c.age_max)
        c.age_match = ages_match(c.age_min, c.age_max, ages)
    if ages:
        cards.sort(key=lambda c: not c.age_match)
    return cards


# ---------------------------------------------------------------------------
# Address / ZIP / neighborhood -> SF ZIP (keyless OpenStreetMap Nominatim for street addresses)
# ---------------------------------------------------------------------------
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_UA = "ForTheKidsSF/1.0"
NOMINATIM_TIMEOUT = 2.5


def _nearest_zip(lat: float, lng: float) -> Optional[str]:
    best, best_d = None, 1e9
    for z, c in SF_ZIP_CENTERS.items():
        d = _miles(c, (lat, lng))
        if d < best_d:
            best, best_d = z, d
    return best


async def geocode_address(text: str) -> Optional[Dict[str, Any]]:
    """Look an address up on OpenStreetMap Nominatim (no API key). Returns {zip_code, lat, lng} or None on any failure."""
    q = text if re.search(r"\b(?:ca|california)\b", text, re.I) else text + ", California"
    params = {
        "q": q, "format": "jsonv2", "addressdetails": 1, "limit": 1, "countrycodes": "us",
        "viewbox": "%s,%s,%s,%s" % (BAY_BBOX[2], BAY_BBOX[1], BAY_BBOX[3], BAY_BBOX[0]), "bounded": 0,
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(NOMINATIM_TIMEOUT), headers={"User-Agent": NOMINATIM_UA}) as client:
            resp = await client.get(NOMINATIM_URL, params=params)
        if resp.status_code != 200:
            return None
        hits = resp.json()
        if not isinstance(hits, list) or not hits:
            return None
        hit = hits[0]
        lat, lng = float(hit["lat"]), float(hit["lon"])
        if not (math.isfinite(lat) and math.isfinite(lng)):
            return None
    except Exception:  # timeouts, DNS, bad JSON... a failed lookup must never break search
        return None
    addr = hit.get("address") or {}
    post = normalize_zip(str(addr.get("postcode", "")).split("-")[0]) if addr.get("postcode") else None
    inside = BAY_BBOX[0] <= lat <= BAY_BBOX[1] and BAY_BBOX[2] <= lng <= BAY_BBOX[3]
    if not post and inside:
        post = _nearest_zip(lat, lng)
    if not post:
        return None
    return {"zip_code": post, "lat": lat if inside else None, "lng": lng if inside else None}


async def resolve_location(text: str) -> ResolvedLocation:
    """ZIP / neighborhood / street address -> ResolvedLocation. Raises LocationError (-> HTTP 422) if nothing works."""
    loc = resolve_location_input(text)
    if loc.street_address and not loc.outside_sf:
        geo = await geocode_address(text)
        if geo:
            loc.zip_code = geo["zip_code"]
            loc.outside_sf = not is_bay_area_zip(geo["zip_code"])
            loc.lat, loc.lng = geo["lat"], geo["lng"]
    if not loc.zip_code:
        raise LocationError(LOCATION_HELP)
    return loc


def _mock_search(zip_code: str, ages: List[int], place: Optional[str] = None, point=None) -> SearchResponse:
    outside = not is_bay_area_zip(zip_code)
    if zip_code in SF_ZIP_CENTERS:
        center = SF_ZIP_CENTERS[zip_code]
    elif zip_code in SF_PROPER_ZIPS:
        center = SF_DEFAULT_CENTER
    else:
        center = None
    origin = tuple(point) if (point and not outside) else center  # exact address if we have one, else the ZIP centre
    in_zip, others = [], []
    for d in _SF_DRIVES:
        d = dict(d)
        if not outside and d["zip_code"] == zip_code:
            d["distance_note"] = "In your ZIP code"
            in_zip.append(d)
        else:
            if origin:
                mi = _miles(origin, (d["lat"], d["lng"]))
                d["_mi"] = mi
                d["distance_note"] = "Nearby in San Francisco (ZIP %s, about %.1f mi away)" % (d["zip_code"], mi)
            else:
                d["distance_note"] = "In San Francisco (ZIP %s)" % d["zip_code"]
            others.append(d)
    # Age-matching drives first (when ages were entered), nearest first within each group.
    for d in in_zip + others:
        d["age_match"] = ages_match(d.get("age_min"), d.get("age_max"), ages)
    if ages:
        in_zip.sort(key=lambda d: not d["age_match"])
    if center:
        others.sort(key=lambda d: (not d["age_match"] if ages else False, d["_mi"]))
        nearby = others[:10]
    else:
        # Outside SF: show one drive per ZIP first so pins spread across the whole city.
        seen, spread, rest = set(), [], []
        for d in others:
            (rest if d["zip_code"] in seen else spread).append(d)
            seen.add(d["zip_code"])
        nearby = (spread + rest)[:12]
    for d in in_zip + nearby:
        d.pop("_mi", None)
    online = [dict(p, age_match=ages_match(p.get("age_min"), p.get("age_max"), ages)) for p in _ONLINE_PROGRAMS]
    if ages:
        online.sort(key=lambda d: not d["age_match"])
    in_cards = [ToyDriveCard(**d) for d in in_zip]
    near_cards = [ToyDriveCard(**d) for d in nearby]
    online_cards = [ToyDriveCard(**d) for d in online]
    in_cards, ended_in = split_ended(in_cards)
    near_cards, ended_near = split_ended(near_cards)
    online_cards, ended_online = split_ended(online_cards)
    return SearchResponse(
        zip_code=zip_code,
        outside_sf=outside,
        zip_center=list(center) if center else None,
        notice=OUTSIDE_SF_NOTICE.format(zip=place or zip_code) if outside else (
            None if in_zip else
            "We don't have a listing in %s yet, but these nearby San Francisco programs and online options may help." % zip_code
        ),
        mode="mock",
        kids_ages=ages,
        search_point=list(point) if (point and not outside) else None,
        in_zip=in_cards,
        nearby_sf=near_cards,
        online=online_cards,
        ended=ended_in + ended_near + ended_online,
        disclaimer=MOCK_DISCLAIMER,
    )


# ---------------------------------------------------------------------------
# Live mode: xAI Responses API + web_search
# ---------------------------------------------------------------------------
_SYSTEM_PROMPT = (
    "You help San Francisco families find REAL, CURRENT holiday toy drives and gift assistance "
    "programs for the 2026 holiday season. Use web search; only include programs you found evidence "
    "for, and give each one's real direct_link. Never invent programs, addresses or dates. "
    "Geographic rule: the nine-county San Francisco Bay Area only "
    "(San Francisco, San Mateo, Santa Clara, Alameda, Contra Costa, Marin, Napa, Solano, Sonoma). "
    "NEVER include Sacramento, Stockton, Tracy, Monterey, Santa Cruz, or anywhere outside those counties "
    "in in_zip or nearby_sf. Respond with ONLY a JSON object of the form "
    '{"in_zip":[...],"nearby_sf":[...],"online":[...]} where every item has the keys: program_name, '
    "organization, zip_code, address, distance_note, dates_or_deadline, eligibility, direct_link, "
    'social_links (array of {"platform","url"}), age_min, age_max (integers 0-17: the youngest and oldest child the program is best suited for, e.g. 0 and 4 for a babies/toddlers drive, 12 and 17 for a teen gift-card drive, 0 and 17 when all ages are welcome), lat, lng (decimal-degree WGS84 coordinates of the street '
    "address, only if you are confident; they must fall inside the nine-county Bay Area). Use null for unknown values. online items are verified "
    "nationwide online / mail-in programs and have zip_code null."
)


def _user_prompt(zip_code: str, ages: List[int], outside: bool, place: Optional[str] = None) -> str:
    ages_txt = ", ".join(map(str, ages)) if ages else "not specified"
    if ages:
        ages_txt += " (prefer programs that suit these ages and fill age_min/age_max accurately)"
    if place and not outside:
        zip_code = "%s (near %s)" % (zip_code, place)
    if outside:
        return (
            "The family entered ZIP %s, which is outside the nine-county San Francisco Bay Area. Return in_zip as an empty "
            "list, up to 6 nearby_sf programs anywhere in the Bay Area, and up to 5 online/mail-in programs. "
            "Kids' ages: %s." % (zip_code, ages_txt)
        )
    return (
        "Family ZIP: %s (San Francisco Bay Area). Kids' ages: %s. Return in_zip (drives located in %s), nearby_sf "
        "(up to 6 more in the Bay Area, closest first, only if in_zip is sparse) and online (up to 5 verified "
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


def _is_service_card(card: ToyDriveCard) -> bool:
    if not is_bay_area_zip(card.zip_code):
        return False
    return not _EXCLUDED_PLACES.search(" ".join(filter(None, [card.address, card.organization, card.program_name])))


def split_ended(cards: List[ToyDriveCard]):
    """Move listings whose deadline is already past into a separate list."""
    current: List[ToyDriveCard] = []
    ended: List[ToyDriveCard] = []
    for card in cards:
        if program_has_ended(card.dates_or_deadline):
            ended.append(card.model_copy(update={"expired": True}))
        else:
            current.append(card)
    return current, ended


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
        if not _is_service_card(c):
            continue
        add(clean_in if c.zip_code == zip_code and is_bay_area_zip(zip_code) else clean_near, c)
    for c in nearby:
        if _is_service_card(c):
            add(clean_near, c)
    clean_online = [c for c in online if not _EXCLUDED_PLACES.search(c.address or "")]
    for c in clean_online:
        # Online/mail-in programs have no physical location: never let a model-supplied ZIP or pin leak through.
        c.zip_code = None
        c.lat = None
        c.lng = None
    return clean_in, clean_near, clean_online


async def _live_search(zip_code: str, ages: List[int], place: Optional[str] = None, point=None) -> SearchResponse:
    key = _api_key()
    outside = not is_bay_area_zip(zip_code)
    body = {
        "model": os.getenv("XAI_MODEL", DEFAULT_MODEL),
        "input": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": _user_prompt(zip_code, ages, outside, place)},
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
    nearby = nearby[:8]
    apply_ages(in_zip, ages)
    apply_ages(nearby, ages)
    apply_ages(online, ages)
    notice = OUTSIDE_SF_NOTICE.format(zip=place or zip_code) if outside else (
        None if in_zip else
        "We couldn't confirm a drive in %s yet, but these nearby San Francisco programs and online options may help." % zip_code
    )
    in_zip, ended_in = split_ended(in_zip)
    nearby, ended_near = split_ended(nearby)
    online, ended_online = split_ended(online)
    known: Dict[str, Optional[List[float]]] = {}
    looked_up = [False]
    center = None
    if not outside:
        center = await _center_for_zip(zip_code, known, looked_up)
        await pin_cards_without_coordinates(in_zip + nearby, known, looked_up)
    return SearchResponse(
        zip_code=zip_code, outside_sf=outside, notice=notice, mode="live", kids_ages=ages,
        zip_center=center,
        search_point=list(point) if (point and not outside) else None,
        in_zip=in_zip, nearby_sf=nearby, online=online[:8],
        ended=ended_in + ended_near + ended_online, disclaimer=LIVE_DISCLAIMER,
    )


async def search(
    zip_code: str,
    kids_ages: Optional[str] = None,
    place: Optional[str] = None,
    point: Optional[List[float]] = None,
) -> SearchResponse:
    """Search by an already-resolved ZIP (see resolve_location). place/point describe a typed address, if any."""
    z = normalize_zip(zip_code)
    if not z:
        raise ValueError("Please enter a 5-digit ZIP code.")
    ages = parse_ages(kids_ages)
    if is_mock_mode():
        return _mock_search(z, ages, place, point)
    return await _live_search(z, ages, place, point)
