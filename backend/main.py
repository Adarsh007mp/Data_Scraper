import logging
from typing import List
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from config import get_settings
from db import ensure_indexes, insert_new_places
from google_client import search_hostels_and_pg
from models import PlaceOut, ScrapeRequest, ScrapeResponse
from sheets import create_location_sheet, verify_sheets_credentials_sync


settings = get_settings()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await ensure_indexes()
    yield


app = FastAPI(title="Hostel & PG Scraper", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.backend_cors_origins,
    # Any localhost / 127.0.0.1 port (Vite often picks 5174 if 5173 is busy)
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.get("/health/sheets")
async def health_sheets() -> dict:
    """Verify service account JSON path and Google Sheets + Drive API access."""
    if not (settings.google_service_account_json or "").strip():
        return {
            "status": "skipped",
            "message": "GOOGLE_SERVICE_ACCOUNT_JSON is not set in .env",
        }
    try:
        info = verify_sheets_credentials_sync()
        info["folder_id_configured"] = bool((settings.google_sheets_folder_id or "").strip())
        return {"status": "ok", **info}
    except Exception as exc:
        return {"status": "error", "detail": str(exc)}


@app.post("/scrape", response_model=ScrapeResponse)
async def scrape(request: ScrapeRequest) -> ScrapeResponse:
    if not request.location.strip():
        raise HTTPException(status_code=400, detail="Location must not be empty.")

    try:
        places_raw = await search_hostels_and_pg(request.location)
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"Error talking to Google Places API: {exc}"
        ) from exc

    if not places_raw:
        return ScrapeResponse(message="No data fetched", count=0, new_count=0, data=[])

    # Filter records missing mandatory fields (phone may be a per-place placeholder if none listed).
    filtered = [
        p
        for p in places_raw
        if p.get("name")
        and p.get("phone")
        and (p.get("address") or {}).get("city")
        and (p.get("address") or {}).get("state")
    ]

    # Persist to MongoDB — returns only the newly inserted docs.
    try:
        new_docs = await insert_new_places(filtered)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Database error: {exc}") from exc

    # Create / populate Google Sheet with ALL scraped data (not just new).
    sheet_url: str | None = None
    if filtered:
        try:
            sheet_url = await create_location_sheet(request.location, filtered)
        except Exception as exc:
            logger.warning("Google Sheet creation failed: %s", exc, exc_info=True)

    # Build response items from ALL filtered results so the UI always shows data.
    out_items: List[PlaceOut] = []
    for doc in filtered:
        out_items.append(
            PlaceOut(
                name=doc["name"],
                phone=doc["phone"],
                address=doc["address"],
                latitude=doc["latitude"],
                longitude=doc["longitude"],
                website=doc.get("website"),
                type=doc.get("type"),
                sub_type=doc.get("sub_type"),
                category=doc.get("category"),
                photo_url=doc.get("photo_url"),
                status=doc.get("status"),
                about=doc.get("about"),
                description=doc.get("description"),
                location_link=doc.get("location_link"),
            )
        )

    return ScrapeResponse(
        message="Data fetched and saved",
        count=len(out_items),
        new_count=len(new_docs),
        data=out_items,
        sheet_url=sheet_url,
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
