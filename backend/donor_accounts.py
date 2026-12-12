"""Donor accounts (1Password-ready sign-up / sign-in), cookie sessions, and toy pledges.

Security notes:
- Passwords are hashed with scrypt + a 16-byte random salt and compared in constant time.
  Plaintext passwords are never stored, logged or returned.
- The session cookie is a random token (HttpOnly, SameSite=Lax). Only its SHA-256 digest is stored in SQLite.
- Endpoints accept JSON or a plain browser form post (application/x-www-form-urlencoded).
"""
from __future__ import annotations

import base64
import hashlib
import re
import hmac
import json
import secrets
import time
from collections import defaultdict, deque
from typing import Any, Deque, Dict, List
from urllib.parse import parse_qs

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import ValidationError

from . import db
from .models import (
    AGE_GROUPS,
    DROPOFF_CHOICES,
    TOY_TYPES,
    DonorLogin,
    DonorProfile,
    DonorRegister,
    DonorSession,
    DonorSocialLogin,
    Pledge,
    PledgeCreate,
    PledgeStats,
)

router = APIRouter(prefix="/api/donor", tags=["donor-accounts"])

COOKIE_NAME = "donor_session"
SESSION_SECONDS = 14 * 24 * 3600

# scrypt parameters (N=2**14, r=8, p=1 -> ~16 MB, tens of ms)
_N, _R, _P = 2 ** 14, 8, 1


# --- password hashing -------------------------------------------------------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, maxmem=64 * 1024 * 1024)
    return "scrypt$%d$%d$%d$%s$%s" % (_N, _R, _P, base64.b64encode(salt).decode(), base64.b64encode(digest).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, digest_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt, expected = base64.b64decode(salt_b64), base64.b64decode(digest_b64)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=int(n), r=int(r), p=int(p),
                                maxmem=64 * 1024 * 1024, dklen=len(expected))
    except Exception:
        return False
    return hmac.compare_digest(actual, expected)


_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))  # equalises timing for unknown usernames


# --- sessions ---------------------------------------------------------------
def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _start_session(request: Request, response: Response, donor_id: int) -> None:
    token = secrets.token_urlsafe(32)
    db.create_donor_session(donor_id, _token_hash(token), time.time() + SESSION_SECONDS)
    response.set_cookie(
        COOKIE_NAME, token, max_age=SESSION_SECONDS, httponly=True, samesite="lax",
        secure=request.url.scheme == "https", path="/",
    )


def current_donor(request: Request) -> Dict[str, Any]:
    token = request.cookies.get(COOKIE_NAME)
    donor = db.donor_for_session(_token_hash(token)) if token else None
    if not donor:
        raise HTTPException(status_code=401, detail="Please sign in to continue.")
    return donor


# --- helpers ----------------------------------------------------------------
async def _payload(request: Request) -> Dict[str, Any]:
    """JSON body, or a regular browser form post (so plain <form method=post> also works)."""
    ctype = request.headers.get("content-type", "")
    raw = await request.body()
    if len(raw) > 20_000:
        raise HTTPException(status_code=413, detail="Request too large.")
    try:
        if "application/x-www-form-urlencoded" in ctype:
            parsed = parse_qs(raw.decode("utf-8"), keep_blank_values=True)
            return {k: (v if k in ("toy_types", "age_groups") else v[-1]) for k, v in parsed.items()}
        data = json.loads(raw or b"{}")
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="Could not read the request body.")
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="Could not read the request body.")
    return data


def _validate(model, data: Dict[str, Any]):
    try:
        return model(**data)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=[
            {"loc": ["body"] + list(e["loc"]), "msg": e["msg"].replace("Value error, ", "")}
            for e in exc.errors(include_url=False, include_context=False, include_input=False)
        ])


def _session_body(donor: Dict[str, Any]) -> DonorSession:
    return DonorSession(donor=DonorProfile(**donor), stats=PledgeStats(**db.pledge_stats(donor["id"])))


# Very small in-memory brute-force guard: 8 failed sign-ins per identifier per 10 minutes.
_FAILS: Dict[str, Deque[float]] = defaultdict(deque)
_MAX_FAILS, _WINDOW = 8, 600


def _throttled(key: str) -> bool:
    q = _FAILS[key]
    while q and q[0] < time.time() - _WINDOW:
        q.popleft()
    return len(q) >= _MAX_FAILS


# --- demo donor (local showcase login) --------------------------------------
# A non-secret, public demo account for showing the project. The password is stored only as a salted scrypt hash.
DEMO_USERNAME = "demo_donor"
DEMO_EMAIL = "demo.donor@sftoydrive.example"
DEMO_PASSWORD = "DemoToys2026!"
DEMO_PLEDGE = {
    "toy_types": ["educational_stem", "books_reading"],
    "age_groups": ["6-8", "9-12"],
    "estimated_value": 75.0,
    "quantity": 4,
    "dropoff_preference": "drop_off",
    "notes": "LEGO STEM kits and illustrated chapter books for Mission District families.",
}


def ensure_demo_donor() -> Dict[str, Any]:
    """Create the demo donor (idempotent, never duplicates) and give it one sample pledge if it has none."""
    donor = db.donor_by_username(DEMO_USERNAME)
    if donor is None:
        donor = db.create_donor({
            "full_name": "Maya Chen", "address": "742 Valencia St, San Francisco, CA 94110",
            "email": DEMO_EMAIL, "username": DEMO_USERNAME,
            "password_hash": hash_password(DEMO_PASSWORD), "auth_provider": "password",
        })
        if donor is None:  # created concurrently by another request
            donor = db.donor_by_username(DEMO_USERNAME) or db.donor_by_email(DEMO_EMAIL)
    if donor is None:
        raise HTTPException(status_code=500, detail="Could not prepare the demo donor.")
    if db.pledge_stats(donor["id"])["pledge_count"] == 0:
        db.add_pledge(donor["id"], DEMO_PLEDGE)
    return donor


# --- routes -----------------------------------------------------------------
@router.get("/options")
def options() -> Dict[str, Any]:
    return {
        "toy_types": [{"value": k, "label": v} for k, v in TOY_TYPES.items()],
        "age_groups": [{"value": k, "label": v} for k, v in AGE_GROUPS.items()],
        "dropoff_choices": list(DROPOFF_CHOICES),
    }


@router.post("/register", response_model=DonorSession, status_code=201)
async def register(request: Request, response: Response) -> DonorSession:
    reg = _validate(DonorRegister, await _payload(request))
    taken = db.donor_exists(reg.username, reg.email)
    if taken["username"] or taken["email"]:
        what = "username" if taken["username"] else "email"
        raise HTTPException(status_code=409, detail="That %s is already registered. Try signing in instead." % what)
    donor = db.create_donor({
        "full_name": reg.full_name, "address": reg.address, "email": reg.email,
        "username": reg.username, "password_hash": hash_password(reg.password),
    })
    if donor is None:  # lost a race with another sign-up
        raise HTTPException(status_code=409, detail="That username or email is already registered. Try signing in instead.")
    _start_session(request, response, donor["id"])
    return _session_body(donor)


@router.post("/login", response_model=DonorSession)
async def login(request: Request, response: Response) -> DonorSession:
    creds = _validate(DonorLogin, await _payload(request))
    key = creds.username.lower()
    if _throttled(key):
        raise HTTPException(status_code=429, detail="Too many attempts. Please wait a few minutes and try again.")
    row = db.donor_for_login(creds.username)
    ok = verify_password(creds.password, row["password_hash"] if row else _DUMMY_HASH)
    if not row or not ok:
        _FAILS[key].append(time.time())
        raise HTTPException(status_code=401, detail="Incorrect username or password.")
    _FAILS.pop(key, None)
    _start_session(request, response, row["id"])
    return _session_body(row)


def _social_username(info: DonorSocialLogin) -> str:
    """Username for a new social donor: X handle when given, otherwise the email's local part."""
    base = info.handle if (info.provider == "x" and info.handle) else info.email.split("@", 1)[0]
    base = re.sub(r"[^A-Za-z0-9_.-]", "", base)[:30]
    if len(base) < 3:
        base = (base + "_donor")[:30]
    candidate, n = base, 1
    while db.donor_by_username(candidate):
        n += 1
        candidate = "%s%d" % (base[:36], n)
    return candidate


@router.post("/social-login", response_model=DonorSession)
async def social_login(request: Request, response: Response) -> DonorSession:
    """Demo OAuth-style sign-in for the local MVP.

    No identity token is verified yet: the browser sends the (demo) provider profile. A donor is matched by email,
    otherwise created with a random, unguessable password hash (so nobody can password-login to it unless they
    reset it). Swap this for real Google / X OAuth (client secrets via 1Password) before any real deployment.
    """
    info = _validate(DonorSocialLogin, await _payload(request))
    donor = db.donor_by_email(info.email)
    if donor is None:
        donor = db.create_donor({
            "full_name": info.full_name, "address": info.address, "email": info.email,
            "username": _social_username(info),
            "password_hash": hash_password(secrets.token_urlsafe(32)),
            "auth_provider": info.provider,
        })
        if donor is None:  # lost a race with another sign-in
            donor = db.donor_by_email(info.email)
            if donor is None:
                raise HTTPException(status_code=409, detail="Could not finish sign-in. Please try again.")
        else:
            response.status_code = 201
    _start_session(request, response, donor["id"])
    return _session_body(donor)


@router.post("/demo-login", response_model=DonorSession)
def demo_login(request: Request, response: Response) -> DonorSession:
    """Local showcase: sign in as the seeded demo donor (demo_donor) with a real HttpOnly session cookie."""
    donor = ensure_demo_donor()
    _start_session(request, response, donor["id"])
    return _session_body(donor)


@router.post("/logout")
def logout(request: Request, response: Response) -> Dict[str, bool]:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        db.delete_donor_session(_token_hash(token))
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="lax")
    return {"ok": True}


@router.get("/me", response_model=DonorSession)
def me(request: Request) -> DonorSession:
    return _session_body(current_donor(request))


@router.post("/pledges", response_model=Pledge, status_code=201)
async def create_pledge(request: Request) -> Pledge:
    donor = current_donor(request)
    data = _validate(PledgeCreate, await _payload(request))
    return Pledge(**db.add_pledge(donor["id"], data.model_dump()))


@router.get("/pledges", response_model=List[Pledge])
def list_pledges(request: Request) -> List[Pledge]:
    donor = current_donor(request)
    return [Pledge(**p) for p in db.list_pledges(donor["id"])]
