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
from fastapi.responses import HTMLResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from fastapi.templating import Jinja2Templates  # noqa: E402

from backend import cache, db, donor, hr, scout  # noqa: E402
from backend.models import SearchRequest, SearchResponse  # noqa: E402

BASE_DIR = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="SF Holiday Toy Drive Finder", version="1.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
app.include_router(donor.router)
app.include_router(hr.router)
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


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


async def _run_search(zip_code: str, kids_ages: Optional[str]) -> SearchResponse:
    try:
        scout.assert_ready()
        if scout.is_mock_mode():
            return await scout.search(zip_code, kids_ages)
        key = "search:%s:%s" % (zip_code, scout.parse_ages(kids_ages))
        hit = cache.get(key)
        if hit:
            try:
                return SearchResponse(**hit)
            except Exception:  # corrupt / schema-invalid cache row -> treat as a miss and refetch
                pass
        result = await scout.search(zip_code, kids_ages)
        cache.set(key, result.model_dump())
        return result
    except scout.ScoutConfigError as exc:
        raise HTTPException(status_code=503, detail={"error": "missing_api_key", "message": str(exc)})
    except scout.ScoutUpstreamError as exc:
        raise HTTPException(status_code=502, detail={"error": "search_unavailable", "message": str(exc)})


@app.post("/api/search", response_model=SearchResponse)
async def search_post(req: SearchRequest):
    return await _run_search(req.zip_code, req.kids_ages)


@app.get("/api/search", response_model=SearchResponse)
async def search_get(zip_code: str, kids_ages: Optional[str] = None):
    try:
        req = SearchRequest(zip_code=zip_code, kids_ages=kids_ages)
    except ValueError:
        raise HTTPException(status_code=422, detail="Please enter a 5-digit ZIP code.")
    return await _run_search(req.zip_code, req.kids_ages)
