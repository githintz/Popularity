"""FastAPI server exposing the popular-times scraper to the frontend."""

from __future__ import annotations

import os

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from sample_data import sample_payload
from scraper import (
    PopularTimesNotFound,
    RateLimited,
    ScrapeError,
    scrape_popular_times,
)

app = FastAPI(title="Popular Times Visualizer", version="1.0.0")

# Allow the frontend (served from anywhere during dev) to call the API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend")


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/demo")
def demo() -> dict:
    """Return a realistic sample dataset (no network required)."""
    return sample_payload()


@app.get("/api/popular-times")
def popular_times(
    url: str = Query("", description="Google Maps URL or place name"),
    demo: bool = Query(False, description="Return sample data instead of scraping"),
) -> JSONResponse:
    if demo:
        return JSONResponse(sample_payload())

    if not url.strip():
        raise HTTPException(status_code=400, detail="A Maps URL or place name is required.")

    try:
        data = scrape_popular_times(url)
    except RateLimited as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except PopularTimesNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ScrapeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return JSONResponse(data)


# Serve the frontend so the whole app runs from one origin (no CORS needed).
if os.path.isdir(FRONTEND_DIR):

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))

    app.mount("/", StaticFiles(directory=FRONTEND_DIR), name="static")
