from functools import lru_cache
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application configuration loaded from environment variables or defaults."""

    google_places_api_key: str = ""
    mongodb_uri: str = (
        "mongodb+srv://helloworkspace123_db_user:a7uQIcWhqbE1tM9G@cluster0.3edt15p."
        "mongodb.net/"
    )
    mongodb_db_name: str = "hostel_scraper"
    mongodb_collection_name: str = "places"

    # Dev: Vite may use 5173, 5174, etc. Override with BACKEND_CORS_ORIGINS (comma-separated) if needed.
    backend_cors_origins: list[str] = [
        "http://localhost:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5174",
    ]

    # Google Sheets integration (optional — leave empty to skip Sheets)
    google_service_account_json: str = ""
    google_sheets_share_email: str = ""
    # Optional: Drive folder ID (from URL) shared with the service account as Editor — avoids SA quota errors
    google_sheets_folder_id: str = ""

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache
def get_settings() -> Settings:
    return Settings()
