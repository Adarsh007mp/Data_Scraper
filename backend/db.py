from datetime import datetime
from typing import Any, Dict, List, Optional

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorCollection
from pymongo import ASCENDING
from pymongo.errors import BulkWriteError, DuplicateKeyError

from config import get_settings


settings = get_settings()
_client: Optional[AsyncIOMotorClient] = None


def get_client() -> AsyncIOMotorClient:
    global _client
    if _client is None:
        _client = AsyncIOMotorClient(settings.mongodb_uri)
    return _client


def get_collection() -> AsyncIOMotorCollection:
    client = get_client()
    db = client[settings.mongodb_db_name]
    collection = db[settings.mongodb_collection_name]
    return collection


async def ensure_indexes() -> None:
    collection = get_collection()
    # Unique on phone to avoid duplicates; additional non-unique index on place_id.
    await collection.create_index("phone", unique=True)
    await collection.create_index([("place_id", ASCENDING)])


async def insert_new_places(places: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Insert only non-duplicate places and return the newly inserted records."""
    collection = get_collection()
    new_docs: List[Dict[str, Any]] = []

    for place in places:
        phone = place.get("phone")
        place_id = place.get("place_id")
        if not phone:
            continue

        existing = await collection.find_one({"phone": phone}) or (
            await collection.find_one({"place_id": place_id}) if place_id else None
        )
        if existing:
            continue

        now = datetime.utcnow()
        place.setdefault("created_at", now)
        place.setdefault("updated_at", now)

        new_docs.append(place)

    if not new_docs:
        return []

    try:
        await collection.insert_many(new_docs, ordered=False)
        return new_docs
    except (BulkWriteError, DuplicateKeyError):
        # insert_many raises BulkWriteError when any doc hits unique index (e.g. duplicate phone
        # in batch or vs DB). Fall back to per-document inserts so the API still succeeds.
        actually_inserted: List[Dict[str, Any]] = []
        for doc in new_docs:
            try:
                await collection.insert_one(doc)
                actually_inserted.append(doc)
            except DuplicateKeyError:
                continue
        return actually_inserted

