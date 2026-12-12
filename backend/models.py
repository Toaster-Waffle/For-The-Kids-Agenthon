"""Pydantic v2 schemas + the strict mainland-SF-proper ZIP helper."""
from __future__ import annotations

import math
import re
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

# ---------------------------------------------------------------------------
# SF proper ZIP bubble
# ---------------------------------------------------------------------------
# Mainland San Francisco proper: 94102-94129, 94131-94134 and 94158.
# 94130 (Treasure Island) is deliberately excluded, as are South San Francisco
# (94080), Daly City (94014/94015), Brisbane (94005), the East Bay, Marin, and
# anything else across a bridge.
SF_PROPER_ZIPS = frozenset(
    [str(z) for z in range(94102, 94130)]
    + [str(z) for z in range(94131, 94135)]
    + ["94158"]
)

# Rough (min_lat, max_lat, min_lng, max_lng) box around mainland SF proper. Treasure Island (lat ~37.82),
# Daly City / Brisbane (south of 37.708), Yerba Buena Island (lng -122.362) and everything across the bridges fall outside it.
SF_BBOX = (37.708, 37.812, -122.515, -122.380)

_ZIP_RE = re.compile(r"^\s*([0-9]{5})(?:-[0-9]{4})?\s*$", re.ASCII)


def normalize_zip(value: Optional[str]) -> Optional[str]:
    """Return a clean 5-digit ZIP string, or None if the input isn't a ZIP."""
    if value is None:
        return None
    m = _ZIP_RE.match(str(value))
    return m.group(1) if m else None


def is_sf_proper_zip(value: Optional[str]) -> bool:
    z = normalize_zip(value)
    return z is not None and z in SF_PROPER_ZIPS


def parse_ages(value) -> List[int]:
    """Parse '3, 7 and 12' / [3, 7] into a sorted list of ages 0-18."""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        raw = [str(v) for v in value]
    else:
        raw = re.findall(r"\d{1,2}", str(value))
    ages = []
    for r in raw:
        try:
            n = int(r)
        except ValueError:
            continue
        if 0 <= n <= 18 and n not in ages:
            ages.append(n)
    return sorted(ages)


def safe_http_url(value: Optional[str]) -> Optional[str]:
    """Only allow http(s) links so we never hand a javascript: URL to the UI."""
    if not value:
        return None
    v = str(value).strip()
    return v if re.match(r"^https?://", v, re.I) and len(v) <= 2000 else None


# ---------------------------------------------------------------------------
# Drive cards + search
# ---------------------------------------------------------------------------
class SocialLink(BaseModel):
    platform: str = Field(max_length=40)
    url: str = Field(max_length=2000)

    @field_validator("url")
    @classmethod
    def _url_ok(cls, v: str) -> str:
        safe = safe_http_url(v)
        if not safe:
            raise ValueError("social link must be an http(s) URL")
        return safe


class ToyDriveCard(BaseModel):
    program_name: str
    organization: str
    zip_code: Optional[str] = None  # null for online / mail-in programs
    address: Optional[str] = None
    distance_note: Optional[str] = None
    dates_or_deadline: Optional[str] = None
    eligibility: Optional[str] = None
    direct_link: Optional[str] = None
    social_links: List[SocialLink] = Field(default_factory=list)
    # Map coordinates; None for online / mail-in programs and for anything outside mainland SF proper.
    lat: Optional[float] = None
    lng: Optional[float] = None

    @field_validator("direct_link", mode="before")
    @classmethod
    def _link_ok(cls, v):
        return safe_http_url(v)

    @field_validator("lat", "lng", mode="before")
    @classmethod
    def _coord_num(cls, v):
        if v in (None, ""):
            return None
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return f if math.isfinite(f) else None

    @model_validator(mode="after")
    def _coords_in_sf(self):
        # Both or neither, and only inside the mainland-SF bounding box (excludes Treasure Island, Daly City, bridges).
        if self.lat is None or self.lng is None or not (
            SF_BBOX[0] <= self.lat <= SF_BBOX[1] and SF_BBOX[2] <= self.lng <= SF_BBOX[3]
        ):
            self.lat = None
            self.lng = None
        return self


class SearchRequest(BaseModel):
    zip_code: str
    kids_ages: Optional[str] = Field(default=None, max_length=100)

    @field_validator("zip_code", mode="before")
    @classmethod
    def _zip_ok(cls, v):
        z = normalize_zip(v)
        if not z:
            raise ValueError("Please enter a 5-digit ZIP code.")
        return z

    @field_validator("kids_ages", mode="before")
    @classmethod
    def _ages_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return ", ".join(str(x) for x in v)
        return v


class SearchResponse(BaseModel):
    zip_code: str
    outside_sf: bool = False
    zip_center: Optional[List[float]] = None  # [lat, lng] of the searched SF ZIP, for the map
    notice: Optional[str] = None
    mode: str = "live"  # "mock" | "live"
    kids_ages: List[int] = Field(default_factory=list)
    in_zip: List[ToyDriveCard] = Field(default_factory=list)
    nearby_sf: List[ToyDriveCard] = Field(default_factory=list)
    online: List[ToyDriveCard] = Field(default_factory=list)
    disclaimer: Optional[str] = None


# ---------------------------------------------------------------------------
# Donor preview
# ---------------------------------------------------------------------------
class DonorSubmissionCreate(BaseModel):
    kind: str = Field(default="toy_drive_event", pattern="^(toy_drive_event|toy_donation|program_listing)$")
    program_name: str = Field(min_length=2, max_length=200)
    organization: str = Field(min_length=2, max_length=200)
    contact_name: Optional[str] = Field(default=None, max_length=200)
    contact_email: Optional[str] = Field(default=None, max_length=200)
    zip_code: Optional[str] = None
    address: Optional[str] = Field(default=None, max_length=300)
    dates_or_deadline: Optional[str] = Field(default=None, max_length=300)
    description: Optional[str] = Field(default=None, max_length=3000)
    direct_link: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("zip_code", mode="before")
    @classmethod
    def _zip(cls, v):
        if v in (None, ""):
            return None
        z = normalize_zip(v)
        if not z:
            raise ValueError("ZIP must be 5 digits")
        return z

    @field_validator("direct_link", mode="before")
    @classmethod
    def _link(cls, v):
        return safe_http_url(v)


class DonorSubmission(DonorSubmissionCreate):
    id: int
    created_at: str
    status: str = "preview"
    in_sf_proper: bool = False


class DonorAssistRequest(BaseModel):
    description: str = Field(min_length=3, max_length=3000)
    zip_code: Optional[str] = None


class DonorAssistResponse(BaseModel):
    mode: str  # "mock" | "live"
    draft: DonorSubmissionCreate
    notes: List[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# HR escalation + flags
# ---------------------------------------------------------------------------
class EscalationCreate(BaseModel):
    category: str = Field(default="general", pattern="^(urgent_need|out_of_area|listing_problem|general)$")
    message: str = Field(min_length=3, max_length=3000)
    name: Optional[str] = Field(default=None, max_length=200)
    contact: Optional[str] = Field(default=None, max_length=200)  # email or phone
    zip_code: Optional[str] = None
    kids_ages: Optional[str] = Field(default=None, max_length=100)
    urgent: bool = False

    @field_validator("zip_code", mode="before")
    @classmethod
    def _zip(cls, v):
        if v in (None, ""):
            return None
        z = normalize_zip(v)
        if not z:
            raise ValueError("ZIP must be 5 digits")
        return z


class EscalationTicket(EscalationCreate):
    id: int
    status: str = "open"
    created_at: str
    guidance: List[str] = Field(default_factory=list)


class ListingFlagCreate(BaseModel):
    program_name: str = Field(min_length=1, max_length=200)
    organization: Optional[str] = Field(default=None, max_length=200)
    zip_code: Optional[str] = None
    direct_link: Optional[str] = Field(default=None, max_length=2000)
    reason: str = Field(default="unverified", pattern="^(unverified|outdated|wrong_info|closed|other)$")
    details: Optional[str] = Field(default=None, max_length=2000)
    contact: Optional[str] = Field(default=None, max_length=200)

    @field_validator("zip_code", mode="before")
    @classmethod
    def _zip(cls, v):
        if v in (None, ""):
            return None
        return normalize_zip(v)  # lenient: a bad ZIP on a flag shouldn't block it
