"""Pydantic v2 schemas + the strict mainland-SF-proper ZIP helper."""
from __future__ import annotations

import math
import re
from datetime import date
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from .bay_area_zips import BAY_AREA_ZIPS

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
# Nine-county Bay Area. East edge stops before Sacramento; south edge stops before Monterey.
BAY_BBOX = (36.90, 38.90, -123.55, -121.60)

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


def is_bay_area_zip(value: Optional[str]) -> bool:
    """True for a ZIP in the nine-county Bay Area service area."""
    z = normalize_zip(value)
    return z is not None and z in BAY_AREA_ZIPS


_MONTH_NUMBER = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_MONTH_RE = (
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
)


def program_has_ended(text: Optional[str], today: Optional[date] = None) -> bool:
    """True when a listing's last mentioned date is before today.

    Dates with no year use this year, except January/February written during
    November/December, which are treated as next year. Unparseable text and
    phrases like "ongoing" stay visible.
    """
    if text is None or not str(text).strip():
        return False
    today = today or date.today()
    low = str(text).lower()
    if re.search(r"\b(ongoing|year[-\s]?round|no deadline)\b", low):
        return False
    found: List[date] = []
    for match in re.finditer(
        r"\b(" + _MONTH_RE + r")\.?\s+(\d{1,2})(?:\s*(?:-|–|—|to|through)\s*(\d{1,2}))?(?:,?\s*(20\d{2}))?",
        low,
    ):
        month = _MONTH_NUMBER[match.group(1)[:3]]
        day = int(match.group(3) or match.group(2))
        if match.group(4):
            year = int(match.group(4))
        elif month <= 2 and today.month >= 11:
            year = today.year + 1
        else:
            year = today.year
        try:
            found.append(date(year, month, day))
        except ValueError:
            continue
    if found:
        return max(found) < today
    years = [int(y) for y in re.findall(r"\b(20\d{2})\b", low)]
    return bool(years) and max(years) < today.year


_AGE_WORDS = [
    # (regex, ages it stands for)
    (r"\b(?:newborns?|infants?|babies|baby)\b", [0, 1]),
    (r"\btoddlers?\b", [1, 2, 3]),
    (r"\bpre-?school(?:ers?)?\b|\bpre-?k\b", [3, 4, 5]),
    (r"\bkindergart(?:en|ner)s?\b", [5]),
    (r"\b(?:elementary|grade[- ]?schoolers?)\b", [6, 7, 8, 9, 10, 11]),
    (r"\btweens?\b", [10, 11, 12]),
    (r"\b(?:teens?|teenagers?|high[- ]?schoolers?)\b", [13, 14, 15, 16, 17]),
]


def parse_ages(value) -> List[int]:
    """Parse kids' ages into a sorted list of unique ages 0-18.

    Understands numbers ('3, 7 and 12'), ranges ('5-8', '5 to 8') and words
    ('baby', 'toddler', 'preschool', 'tween', 'teen'). Lists are accepted too.
    """
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        text = ", ".join(str(v) for v in value)
    else:
        text = str(value)
    text = text.lower()
    found: List[int] = []

    def add(n: int) -> None:
        if 0 <= n <= 18 and n not in found:
            found.append(n)

    def take_range(m) -> str:
        a, b = int(m.group(1)), int(m.group(2))
        if a > b:
            a, b = b, a
        if b - a <= 18:
            for n in range(a, b + 1):
                add(n)
        return " "

    text = re.sub(r"(?<![0-9])([0-9]{1,2})\s*(?:-|\u2013|\u2014|to)\s*([0-9]{1,2})(?![0-9])", take_range, text, flags=re.ASCII)
    for pat, ages in _AGE_WORDS:
        if re.search(pat, text):
            for n in ages:
                add(n)
            text = re.sub(pat, " ", text)
    for tok in re.findall(r"[0-9]{1,2}", text, flags=re.ASCII):
        add(int(tok))
    return sorted(found)


def age_focus_label(age_min: Optional[int], age_max: Optional[int]) -> Optional[str]:
    """Friendly 'who is this best for' label for an age range."""
    if age_min is None or age_max is None:
        return None
    rng = "%d\u2013%d" % (age_min, age_max)
    if age_max - age_min >= 16:
        return "All ages welcome (%s)" % rng
    if age_max <= 5:
        return "Great for babies & toddlers (%s)" % rng
    if age_min >= 12:
        return "Great for tweens & teens (%s)" % rng
    if age_min <= 1 and age_max <= 9:
        return "Great for younger kids (%s)" % rng
    if age_min >= 5 and age_max <= 12:
        return "Great for elementary kids (%s)" % rng
    if age_min >= 8:
        return "Great for older kids (%s)" % rng
    return "Great for kids (%s)" % rng


def ages_match(age_min: Optional[int], age_max: Optional[int], ages: List[int]) -> bool:
    """True when [age_min, age_max] covers at least one of the entered ages."""
    if age_min is None or age_max is None or not ages:
        return False
    return any(age_min <= a <= age_max for a in ages)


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
    # Who the drive suits best (ages in years). age_match is True when it covers an age the family entered.
    age_min: Optional[int] = None
    age_max: Optional[int] = None
    age_focus: Optional[str] = None
    age_match: bool = False
    expired: bool = False

    @field_validator("age_min", "age_max", mode="before")
    @classmethod
    def _age_num(cls, v):
        if v in (None, "") or isinstance(v, bool):
            return None
        try:
            n = int(float(v))
        except (TypeError, ValueError):
            return None
        return n if 0 <= n <= 18 else None

    @field_validator("age_focus", mode="before")
    @classmethod
    def _age_text(cls, v):
        if v in (None, "") or not isinstance(v, str):
            return None
        return v.strip()[:80] or None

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
    def _ages_consistent(self):
        if self.age_min is None or self.age_max is None:
            self.age_min = self.age_max = None
        elif self.age_min > self.age_max:
            self.age_min, self.age_max = self.age_max, self.age_min
        return self

    @model_validator(mode="after")
    def _coords_in_sf(self):
        # Both or neither, and only inside the nine-county Bay Area.
        if self.lat is None or self.lng is None or not (
            BAY_BBOX[0] <= self.lat <= BAY_BBOX[1] and BAY_BBOX[2] <= self.lng <= BAY_BBOX[3]
        ):
            self.lat = None
            self.lng = None
        return self


LOCATION_HELP = "Please enter a 5-digit Bay Area ZIP code, a neighborhood (like Mission District or Oakland), or a street address (like 362 Capp St)."


class SearchRequest(BaseModel):
    """Search by ZIP (zip_code) OR free text (address / query): a street address, neighborhood or ZIP."""

    zip_code: Optional[str] = None
    address: Optional[str] = Field(default=None, max_length=200)
    query: Optional[str] = Field(default=None, max_length=200)
    kids_ages: Optional[str] = Field(default=None, max_length=100)

    @field_validator("zip_code", mode="before")
    @classmethod
    def _zip_ok(cls, v):
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        z = normalize_zip(v)
        if not z:
            raise ValueError("Please enter a 5-digit ZIP code.")
        return z

    @field_validator("address", "query", mode="before")
    @classmethod
    def _text_ok(cls, v):
        if v is None:
            return None
        if not isinstance(v, str):
            raise ValueError("Expected text.")
        v = re.sub(r"\s+", " ", v).strip()
        return v or None

    @field_validator("kids_ages", mode="before")
    @classmethod
    def _ages_to_str(cls, v):
        if isinstance(v, (list, tuple)):
            return ", ".join(str(x) for x in v)
        return v

    @model_validator(mode="after")
    def _need_a_location(self):
        if not (self.zip_code or self.address or self.query):
            raise ValueError(LOCATION_HELP)
        return self

    @property
    def location_text(self) -> str:
        """The text the family typed (address/query win over a bare ZIP for display purposes)."""
        return self.address or self.query or self.zip_code or ""


class SearchResponse(BaseModel):
    zip_code: str
    outside_sf: bool = False
    zip_center: Optional[List[float]] = None  # [lat, lng] of the searched SF ZIP, for the map
    searched_address: Optional[str] = None  # what the family typed when it wasn't a bare ZIP (e.g. "362 Capp St")
    search_point: Optional[List[float]] = None  # [lat, lng] of a geocoded street address (None for ZIP/neighborhood)
    notice: Optional[str] = None
    mode: str = "live"  # "mock" | "live"
    kids_ages: List[int] = Field(default_factory=list)
    in_zip: List[ToyDriveCard] = Field(default_factory=list)
    nearby_sf: List[ToyDriveCard] = Field(default_factory=list)
    online: List[ToyDriveCard] = Field(default_factory=list)
    ended: List[ToyDriveCard] = Field(default_factory=list)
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
    slack_posted: bool = False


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
# Location input: ZIP, neighborhood, or street address
# ---------------------------------------------------------------------------
class LocationError(ValueError):
    """The text isn't a ZIP, a known place, or something that looks like an SF street address."""


class ResolvedLocation(BaseModel):
    zip_code: Optional[str] = None      # None only while a street address still needs geocoding
    label: Optional[str] = None         # short friendly label shown in the UI ("362 Capp St", "Mission District")
    outside_sf: bool = False
    street_address: bool = False        # looks like "<number> <street> <suffix>" -> worth geocoding
    lat: Optional[float] = None
    lng: Optional[float] = None


# Neighborhood / landmark keyword -> (display name, mainland SF ZIP). Longest keyword wins ("mission bay" beats "mission").
SF_NEIGHBORHOODS = {
    "mission district": ("Mission District", "94110"), "the mission": ("Mission District", "94110"),
    "mission bay": ("Mission Bay", "94158"), "mission": ("Mission District", "94110"),
    "castro": ("Castro", "94114"), "noe valley": ("Noe Valley", "94114"),
    "outer sunset": ("Outer Sunset", "94122"), "sunset": ("Sunset", "94122"),
    "outer richmond": ("Outer Richmond", "94121"), "richmond": ("Richmond", "94118"),
    "chinatown": ("Chinatown", "94108"), "tenderloin": ("Tenderloin", "94102"),
    "civic center": ("Civic Center", "94102"), "hayes valley": ("Hayes Valley", "94102"),
    "soma": ("SoMa", "94103"), "south of market": ("SoMa", "94103"),
    "bayview": ("Bayview", "94124"), "hunters point": ("Hunters Point", "94124"),
    "excelsior": ("Excelsior", "94112"), "ocean view": ("Ocean View", "94112"),
    "marina": ("Marina", "94123"), "north beach": ("North Beach", "94133"),
    "fishermans wharf": ("Fisherman's Wharf", "94133"), "telegraph hill": ("Telegraph Hill", "94133"),
    "haight": ("Haight-Ashbury", "94117"), "haight ashbury": ("Haight-Ashbury", "94117"),
    "potrero hill": ("Potrero Hill", "94107"), "dogpatch": ("Dogpatch", "94107"),
    "visitacion valley": ("Visitacion Valley", "94134"), "portola": ("Portola", "94134"),
    "bernal heights": ("Bernal Heights", "94110"), "glen park": ("Glen Park", "94131"),
    "nob hill": ("Nob Hill", "94109"), "russian hill": ("Russian Hill", "94109"),
    "pacific heights": ("Pacific Heights", "94115"), "western addition": ("Western Addition", "94115"),
    "fillmore": ("Fillmore", "94115"), "japantown": ("Japantown", "94115"),
    "presidio": ("Presidio", "94129"), "west portal": ("West Portal", "94127"),
    "parkside": ("Parkside", "94116"), "lakeshore": ("Lakeshore", "94132"),
    "financial district": ("Financial District", "94111"), "embarcadero": ("Embarcadero", "94111"),
    "union square": ("Union Square", "94108"),
}

# Places that are NOT in mainland SF proper -> (display name, a representative outside ZIP).
# "san francisco" alone never matches; "south san francisco" is checked first.
_OUTSIDE_PLACES = [
    (r"\bsouth\s+san\s+francisco\b|\bssf\b", "South San Francisco", "94080"),
    (r"\bdaly\s+city\b", "Daly City", "94014"),
    (r"\bbrisbane\b(?!\s+(?:st|street|ave|avenue)\b)", "Brisbane", "94005"),
    (r"\btreasure\s+island\b", "Treasure Island", "94130"),
    (r"\byerba\s+buena\s+island\b", "Yerba Buena Island", "94130"),
    (r"\boakland\b", "Oakland", "94607"),
    (r"\bberkeley\b", "Berkeley", "94704"),
    (r"\bcastro\s+valley\b", "Castro Valley", "94546"),
    (r"\bsausalito\b", "Sausalito", "94965"),
    (r"\bsan\s+mateo\b", "San Mateo", "94401"),
    (r"\bpacifica\b", "Pacifica", "94044"),
    (r"\bmarin\b(?!\s+(?:st|street|blvd|boulevard|ave|avenue)\b)", "Marin", "94901"),
]

_STREET_SUFFIX = (
    r"st|street|ave|avenue|blvd|boulevard|way|rd|road|dr|drive|ln|lane|ct|court|pl|place|ter|terr|terrace|"
    r"hwy|highway|sq|square|aly|alley|plz|plaza|row|walk|loop|cir|circle|pkwy|parkway|path|stairway"
)
_STREET_RE = re.compile(r"^\s*[0-9]{1,5}[a-z]?\s+(?:[^\s,]+\s+){0,4}?(?:" + _STREET_SUFFIX + r")\b\.?", re.I | re.ASCII)
_ZIP_IN_TEXT_RE = re.compile(r"(?<![0-9])([0-9]{5})(?:-[0-9]{4})?(?![0-9])", re.ASCII)


def _norm_words(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower().replace("'", "")).split())


_NEIGHBORHOOD_KEYS = sorted(SF_NEIGHBORHOODS, key=len, reverse=True)


def clean_address_label(text: str) -> str:
    """'362 Capp St, San Francisco, CA 94110' -> '362 Capp St'."""
    t = re.sub(r"(?<=.)(?<![0-9])[0-9]{5}(?:-[0-9]{4})?(?![0-9])", " ", text, flags=re.ASCII)
    t = re.sub(r",?\s*\b(?:san\s+francisco|sf)\b\.?", " ", t, flags=re.I)
    t = re.sub(r",?\s*\b(?:ca|calif|california)\b\.?", " ", t, flags=re.I)
    t = re.sub(r",?\s*\b(?:usa|us|united states)\b\.?", " ", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" ,.-")
    return t[:100]


def find_neighborhood(text: str):
    """(display, zip) when the text names a known SF neighborhood/landmark, else None."""
    words = " " + _norm_words(text) + " "
    for key in _NEIGHBORHOOD_KEYS:
        if " " + key + " " in words:
            return SF_NEIGHBORHOODS[key]
    return None


def find_outside_place(text: str):
    for pat, name, zip_code in _OUTSIDE_PLACES:
        if re.search(pat, text, re.I):
            return name, zip_code
    return None


def looks_like_street_address(text: str) -> bool:
    return bool(_STREET_RE.match(text or ""))


def resolve_location_input(text: Optional[str]) -> ResolvedLocation:
    """Turn what a family typed into an SF ZIP (no network). Raises LocationError if it can't.

    Order: (1) a 5-digit ZIP inside the text; (2) a known outside-SF city -> graceful outside-SF result;
    (3) a known SF neighborhood/landmark; (4) a street address, which the caller geocodes (zip_code stays None).
    A street address that also names a neighborhood resolves to that neighborhood's ZIP, and may be refined by geocoding.
    """
    raw = re.sub(r"\s+", " ", str(text or "")).strip()
    if not raw or len(raw) > 200:
        raise LocationError(LOCATION_HELP)
    street = looks_like_street_address(raw)
    only_zip = normalize_zip(raw)
    if only_zip:
        return ResolvedLocation(zip_code=only_zip, outside_sf=not is_bay_area_zip(only_zip))
    m = _ZIP_IN_TEXT_RE.search(raw)
    if m and not (m.start() == 0 and street):  # "12345 Foo St" is a street number, not a ZIP
        z = m.group(1)
        label = clean_address_label(raw) or None
        return ResolvedLocation(zip_code=z, label=label, outside_sf=not is_bay_area_zip(z), street_address=street)
    outside = find_outside_place(raw)
    if outside:
        return ResolvedLocation(zip_code=outside[1], label=outside[0], outside_sf=not is_bay_area_zip(outside[1]))
    hood = find_neighborhood(raw)
    if hood:
        label = hood[0] if not street else (clean_address_label(raw) or hood[0])
        return ResolvedLocation(zip_code=hood[1], label=label, street_address=street)
    if street:
        return ResolvedLocation(zip_code=None, label=clean_address_label(raw) or raw[:100], street_address=True)
    raise LocationError(LOCATION_HELP)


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
