"""SF Holiday Toy Drive Finder \u2013 FastAPI entry point.

Run (sample data):   MOCK_MODE=true uvicorn main:app --reload
Run (live, 1Password): op run --env-file=.env.example -- uvicorn main:app --reload
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

# Loads a locally mounted 1Password-Environment .env if present. Never writes one,
# never overrides variables already set (e.g. by `op run`).
load_dotenv(override=False)

from fastapi import FastAPI, HTTPException, Request  # noqa: E402
from fastapi.responses import FileResponse, HTMLResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from fastapi.templating import Jinja2Templates  # noqa: E402

from backend import cache, db, donor, donor_accounts, hr, scout  # noqa: E402
from backend.models import LOCATION_HELP, LocationError, SearchRequest, SearchResponse, is_bay_area_zip  # noqa: E402

BASE_DIR = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    donor_accounts.ensure_demo_donor()
    yield


app = FastAPI(title="SF Holiday Toy Drive Finder", version="1.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
app.include_router(donor.router)
app.include_router(donor_accounts.router)
app.include_router(hr.router)
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return FileResponse(BASE_DIR / "static" / "favicon.svg", media_type="image/svg+xml")


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {"mock_mode": scout.is_mock_mode()})


@app.get("/api/health")
async def health():
    # Booleans only \u2013 never the key itself.
    return {
        "status": "ok",
        "mode": "mock" if scout.is_mock_mode() else "live",
        "live_key_configured": scout.api_key_configured(),
    }


async def _run_search(req: SearchRequest) -> SearchResponse:
    try:
        scout.assert_ready()
        # 1) Turn a ZIP / neighborhood / street address into an SF-proper (or outside-SF) ZIP.
        try:
            if req.zip_code and not (req.address or req.query):
                loc = scout.resolve_location_input(req.zip_code)
            else:
                loc = await scout.resolve_location(req.address or req.query or req.zip_code)
                if req.zip_code and req.zip_code != loc.zip_code:  # an explicit valid ZIP always wins
                    loc.zip_code = req.zip_code
                    loc.outside_sf = not is_bay_area_zip(req.zip_code)
                    loc.lat = loc.lng = None
        except LocationError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        zip_code, place = loc.zip_code, loc.label
        point = [loc.lat, loc.lng] if loc.lat is not None and loc.lng is not None else None

        # 2) Search (live results are cached by ZIP + ages; the typed address is applied afterwards).
        if scout.is_mock_mode():
            result = await scout.search(zip_code, req.kids_ages, place, point)
        else:
            key = "search:v2:%s:%s" % (zip_code, scout.parse_ages(req.kids_ages))
            result = None
            hit = cache.get(key)
            if hit:
                try:
                    result = SearchResponse(**hit)
                except Exception:  # corrupt / schema-invalid cache row -> treat as a miss and refetch
                    result = None
            if result is None:
                result = await scout.search(zip_code, req.kids_ages, place, point)
                cache.set(key, result.model_dump())
        # 3) Per-request details never come from the shared cache.
        return result.model_copy(update={"searched_address": place, "search_point": point if not loc.outside_sf else None})
    except scout.ScoutConfigError as exc:
        raise HTTPException(status_code=503, detail={"error": "missing_api_key", "message": str(exc)})
    except scout.ScoutUpstreamError as exc:
        raise HTTPException(status_code=502, detail={"error": "search_unavailable", "message": str(exc)})


@app.post("/api/search", response_model=SearchResponse)
async def search_post(req: SearchRequest):
    return await _run_search(req)


@app.get("/api/search", response_model=SearchResponse)
async def search_get(
    zip_code: Optional[str] = None,
    address: Optional[str] = None,
    query: Optional[str] = None,
    kids_ages: Optional[str] = None,
):
    try:
        req = SearchRequest(zip_code=zip_code, address=address, query=query, kids_ages=kids_ages)
    except ValueError:
        raise HTTPException(status_code=422, detail=LOCATION_HELP if not zip_code else "Please enter a 5-digit ZIP code.")
    return await _run_search(req)
