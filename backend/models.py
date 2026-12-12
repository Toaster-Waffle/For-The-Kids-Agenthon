"""Pydantic v2 schemas + the strict mainland-SF-proper ZIP helper."""
from __future__ import annotations

import re
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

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

_ZIP_RE = re.compile(r"^\s*(\d{5})(?:-\d{4})?\s*$")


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

    @field_validator("direct_link", mode="before")
    @classmethod
    def _link_ok(cls, v):
        return safe_http_url(v)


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


# ---------------------------------------------------------------------------
# Donor accounts (1Password-ready sign-up / sign-in) + toy pledges
# ---------------------------------------------------------------------------
TOY_TYPES = {
    "educational_stem": "Educational / STEM",
    "books_reading": "Books & Reading",
    "games_puzzles": "Board Games & Puzzles",
    "plush_dolls": "Plush & Dolls",
    "action_vehicles": "Action Figures & Vehicles",
    "arts_crafts": "Arts & Crafts",
    "sports_outdoor": "Sports & Outdoor",
    "baby_toddler": "Baby & Toddler Toys",
}
AGE_GROUPS = {
    "0-2": "0-2 (Infants & Toddlers)",
    "3-5": "3-5 (Preschool)",
    "6-8": "6-8 (Early Elementary)",
    "9-12": "9-12 (Tweens)",
    "13-17": "13-17 (Teens)",
    "all": "All Ages",
}
DROPOFF_CHOICES = ("drop_off", "pickup", "either")

_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.@+-]{3,40}$")


class DonorRegister(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    address: str = Field(min_length=5, max_length=300)
    email: str = Field(max_length=200)
    username: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=8, max_length=200, repr=False)

    @field_validator("full_name", "address", "email", "username", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("email")
    @classmethod
    def _email_ok(cls, v: str) -> str:
        if not _EMAIL_RE.match(v):
            raise ValueError("Please enter a valid email address.")
        return v.lower()

    @field_validator("username")
    @classmethod
    def _username_ok(cls, v: str) -> str:
        if not _USERNAME_RE.match(v):
            raise ValueError("Username can use letters, numbers and . _ - + @ (3-40 characters).")
        return v


class DonorLogin(BaseModel):
    username: str = Field(min_length=1, max_length=200)  # username OR email
    password: str = Field(min_length=1, max_length=200, repr=False)

    @field_validator("username", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v


class DonorSocialLogin(BaseModel):
    """Demo 'Continue with Google / Gmail', 'Continue with X' or 'Sign in with 1Password' (local MVP, no real OAuth yet)."""
    provider: str = Field(max_length=20)
    email: str = Field(max_length=200)
    full_name: str = Field(min_length=2, max_length=200)
    address: str = Field(min_length=5, max_length=300)
    handle: Optional[str] = Field(default=None, max_length=40)

    @field_validator("provider", "email", "full_name", "address", "handle", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("provider")
    @classmethod
    def _provider_ok(cls, v: str) -> str:
        v = v.lower()
        if v not in ("google", "x", "1password"):
            raise ValueError("Provider must be 'google', 'x' or '1password'.")
        return v

    @field_validator("email")
    @classmethod
    def _email_ok(cls, v: str) -> str:
        if not _EMAIL_RE.match(v):
            raise ValueError("Please enter a valid email address.")
        return v.lower()

    @field_validator("handle")
    @classmethod
    def _handle_ok(cls, v):
        if not v:
            return None
        h = v.lstrip("@")
        if not re.match(r"^[A-Za-z0-9_]{1,30}$", h):
            raise ValueError("X handle can use letters, numbers and _ (up to 30 characters).")
        return h


class DonorProfile(BaseModel):
    id: int
    full_name: str
    address: str
    email: str
    username: str
    auth_provider: str = "password"  # 'password' | 'google' | 'x' | '1password' (demo 1Password session)
    created_at: str


class PledgeCreate(BaseModel):
    toy_types: List[str] = Field(min_length=1, max_length=len(TOY_TYPES))
    age_groups: List[str] = Field(min_length=1, max_length=len(AGE_GROUPS))
    estimated_value: float = Field(gt=0, le=1_000_000)
    quantity: Optional[int] = Field(default=None, ge=1, le=100_000)
    dropoff_preference: str = "either"
    notes: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("toy_types")
    @classmethod
    def _types_ok(cls, v: List[str]) -> List[str]:
        bad = [t for t in v if t not in TOY_TYPES]
        if bad:
            raise ValueError("Unknown toy type: " + ", ".join(bad))
        return list(dict.fromkeys(v))

    @field_validator("age_groups")
    @classmethod
    def _ages_ok(cls, v: List[str]) -> List[str]:
        bad = [a for a in v if a not in AGE_GROUPS]
        if bad:
            raise ValueError("Unknown age group: " + ", ".join(bad))
        return list(dict.fromkeys(v))

    @field_validator("dropoff_preference")
    @classmethod
    def _drop_ok(cls, v: str) -> str:
        if v not in DROPOFF_CHOICES:
            raise ValueError("Drop-off preference must be one of: " + ", ".join(DROPOFF_CHOICES))
        return v

    @field_validator("notes", mode="before")
    @classmethod
    def _notes(cls, v):
        if isinstance(v, str):
            v = v.strip()
        return v or None


class Pledge(BaseModel):
    id: int
    toy_types: List[str]
    age_groups: List[str]
    estimated_value: float
    quantity: Optional[int] = None
    dropoff_preference: str = "either"
    notes: Optional[str] = None
    status: str = "pledged"
    created_at: str


class PledgeStats(BaseModel):
    pledge_count: int = 0
    total_value: float = 0.0
    total_items: int = 0


class DonorSession(BaseModel):
    donor: DonorProfile
    stats: PledgeStats
