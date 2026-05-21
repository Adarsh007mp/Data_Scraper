from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import httpx

from config import get_settings


settings = get_settings()

# --- Legacy (Places API) ---
GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"
NEARBY_SEARCH_URL = "https://maps.googleapis.com/maps/api/place/nearbysearch/json"
TEXT_SEARCH_URL = "https://maps.googleapis.com/maps/api/place/textsearch/json"
DETAILS_URL = "https://maps.googleapis.com/maps/api/place/details/json"
PHOTO_URL_LEGACY = "https://maps.googleapis.com/maps/api/place/photo"

# --- Places API (New) ---
PLACES_NEW_BASE = "https://places.googleapis.com/v1"

SEARCH_RADIUS_METERS = 15000
MAX_PAGES = 3


class PlacesNewApiDisabledError(Exception):
    """Raised when Places API (New) is not enabled; caller may fall back to legacy."""


def _text_queries(location: str) -> List[str]:
    loc = location.strip()
    return [
        f"hostels in {loc}",
        f"paying guest PG in {loc}",
        f"girls women ladies hostel in {loc}",
        f"boys mens gents hostel in {loc}",
        f"student accommodation hostel in {loc}",
        f"lodging accommodation rooms in {loc}",
    ]


NEARBY_KEYWORDS = ["hostel", "paying guest", "pg hostel", "lodging"]


def _raise_if_legacy_places_error(data: Dict[str, Any], context: str) -> None:
    status = data.get("status")
    if status in ("OK", "ZERO_RESULTS"):
        return
    msg = data.get("error_message") or ""
    raise RuntimeError(f"Google Places {context}: {status} {msg}".strip())


def _new_api_disabled_from_response(resp: httpx.Response) -> bool:
    if resp.status_code not in (403, 404):
        return False
    try:
        body = resp.json()
    except Exception:
        return True
    err = body.get("error") or {}
    msg = (err.get("message") or "").lower()
    status = (err.get("status") or "").upper()
    if status == "PERMISSION_DENIED":
        return True
    if "not enabled" in msg or "has not been used" in msg or "legacy" in msg:
        return True
    return resp.status_code == 403


# ---------------------------------------------------------------------------
# Places API (New) — Text Search + Place Details
# ---------------------------------------------------------------------------


async def _new_search_text_collect_ids(client: httpx.AsyncClient, location: str) -> List[str]:
    seen: set[str] = set()
    ordered: List[str] = []
    first_call = True

    for q in _text_queries(location):
        page_token: Optional[str] = None
        for _ in range(MAX_PAGES):
            body: Dict[str, Any] = {
                "textQuery": q,
                "languageCode": "en",
                "regionCode": "IN",
                "pageSize": 20,
            }
            if page_token:
                body["pageToken"] = page_token
                await asyncio.sleep(1)

            resp = await client.post(
                f"{PLACES_NEW_BASE}/places:searchText",
                headers={
                    "Content-Type": "application/json",
                    "X-Goog-Api-Key": settings.google_places_api_key,
                    "X-Goog-FieldMask": "places.id",
                },
                json=body,
            )

            if _new_api_disabled_from_response(resp):
                if first_call:
                    raise PlacesNewApiDisabledError(resp.text[:800])
                break

            if resp.status_code != 200:
                if first_call:
                    raise RuntimeError(
                        f"Places API (New) searchText failed: HTTP {resp.status_code} {resp.text[:500]}"
                    )
                break

            first_call = False
            data = resp.json()
            for p in data.get("places") or []:
                pid = p.get("id")
                if pid and pid not in seen:
                    seen.add(pid)
                    ordered.append(pid)
            page_token = data.get("nextPageToken")
            if not page_token:
                break

    return ordered


NEW_PLACE_FIELD_MASK = ",".join(
    [
        "id",
        "displayName",
        "formattedAddress",
        "nationalPhoneNumber",
        "internationalPhoneNumber",
        "location",
        "websiteUri",
        "types",
        "regularOpeningHours",
        "currentOpeningHours",
        "photos",
        "googleMapsUri",
        "addressComponents",
        "editorialSummary",
        "businessStatus",
    ]
)


def _split_new_address_components(
    formatted_address: str, components: List[Dict[str, Any]]
) -> Dict[str, str]:
    city = state = street = ""

    for comp in components:
        types = comp.get("types") or []
        long_text = (comp.get("longText") or comp.get("shortText") or "").strip()
        if "locality" in types and not city:
            city = long_text
        if ("sublocality" in types or "sublocality_level_1" in types) and not city:
            city = long_text
        if "administrative_area_level_1" in types and not state:
            state = long_text
        if "administrative_area_level_2" in types and not city:
            city = long_text

    if not city or not state:
        parts = [p.strip() for p in formatted_address.split(",")]
        if len(parts) >= 3:
            street = ", ".join(parts[:-2])
            if not city:
                city = parts[-2]
            if not state:
                state = parts[-1]
        elif len(parts) == 2:
            if not city:
                city = parts[0]
            if not state:
                state = parts[1]
        elif parts:
            if not city:
                city = parts[0]

    if not street and formatted_address:
        street = formatted_address

    return {"street": street, "city": city, "state": state}


def _fill_address_from_location_hint(addr: Dict[str, str], location_hint: str) -> Dict[str, str]:
    if addr.get("city") and addr.get("state"):
        return addr
    parts = [p.strip() for p in location_hint.split(",") if p.strip()]
    if not parts:
        return addr
    out = dict(addr)
    if not out.get("city"):
        out["city"] = parts[0]
    if not out.get("state"):
        out["state"] = parts[-1] if len(parts) > 1 else parts[0]
    return out


def _status_from_new_place(place: Dict[str, Any]) -> Optional[str]:
    hours = place.get("currentOpeningHours") or place.get("regularOpeningHours") or {}
    if hours.get("openNow") is True:
        return "open"
    if hours.get("openNow") is False:
        return "closed"
    bs = place.get("businessStatus")
    if bs:
        return str(bs).lower().replace("_", " ")
    return None


def _type_fields(types: List[str]) -> Dict[str, Optional[str]]:
    if not types:
        return {"type": None, "sub_type": None, "category": None}
    main_type = types[0]
    sub_type = None
    generic = {"point_of_interest", "establishment", "lodging"}
    for t in types[1:]:
        if t not in generic:
            sub_type = t
            break
    return {"type": main_type, "sub_type": sub_type, "category": ", ".join(types)}


def _location_link(lat: float, lng: float, place_id: Optional[str]) -> str:
    base = "https://www.google.com/maps/search/?api=1"
    q = f"query={lat},{lng}"
    if place_id:
        return f"{base}&{q}&query_place_id={place_id}"
    return f"{base}&{q}"


def _new_photo_url(photo_resource_name: str) -> str:
    # photo.name like places/ChIJ.../photos/AW...
    path = quote(photo_resource_name, safe="/")
    return (
        f"{PLACES_NEW_BASE}/{path}/media?maxWidthPx=400&key={settings.google_places_api_key}"
    )


def _normalize_new_place(
    place: Dict[str, Any], place_id: str, location_hint: str
) -> Optional[Dict[str, Any]]:
    name = (place.get("displayName") or {}).get("text")
    formatted_address = place.get("formattedAddress")
    if not name or not formatted_address:
        return None

    phone = (
        (place.get("nationalPhoneNumber") or "").strip()
        or (place.get("internationalPhoneNumber") or "").strip()
    )
    if not phone:
        phone = f"(no phone listed) {place_id}"

    addr_parts = _split_new_address_components(
        formatted_address, place.get("addressComponents") or []
    )
    addr_parts = _fill_address_from_location_hint(addr_parts, location_hint)
    if not addr_parts.get("city") or not addr_parts.get("state"):
        return None

    loc = place.get("location") or {}
    dlat = float(loc.get("latitude", 0))
    dlng = float(loc.get("longitude", 0))

    photo_url = None
    photos = place.get("photos") or []
    if photos:
        pname = photos[0].get("name")
        if pname:
            photo_url = _new_photo_url(pname)

    type_info = _type_fields(place.get("types") or [])
    editorial = place.get("editorialSummary") or {}
    about = editorial.get("text")
    location_link = place.get("googleMapsUri") or _location_link(dlat, dlng, place_id)

    return {
        "place_id": place_id,
        "name": name,
        "phone": phone,
        "address": addr_parts,
        "latitude": dlat,
        "longitude": dlng,
        "website": place.get("websiteUri"),
        "photo_url": photo_url,
        "status": _status_from_new_place(place),
        "about": about,
        "description": about,
        "location_link": location_link,
        "type": type_info["type"],
        "sub_type": type_info["sub_type"],
        "category": type_info["category"],
    }


async def _search_using_places_api_new(location: str) -> List[Dict[str, Any]]:
    async with httpx.AsyncClient(timeout=45) as client:
        ids = await _new_search_text_collect_ids(client, location)

    normalized: List[Dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=45) as client:
        for place_id in ids:
            safe_id = quote(place_id, safe="")
            resp = await client.get(
                f"{PLACES_NEW_BASE}/places/{safe_id}",
                headers={
                    "X-Goog-Api-Key": settings.google_places_api_key,
                    "X-Goog-FieldMask": NEW_PLACE_FIELD_MASK,
                },
            )
            if resp.status_code != 200:
                continue
            rec = _normalize_new_place(resp.json(), place_id, location)
            if rec:
                normalized.append(rec)

    return normalized


# ---------------------------------------------------------------------------
# Legacy Places API (Nearby + Text Search + Details)
# ---------------------------------------------------------------------------


async def geocode_location(location: str) -> Optional[Tuple[float, float]]:
    params = {"address": location, "key": settings.google_places_api_key}
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(GEOCODE_URL, params=params)
        resp.raise_for_status()
        data = resp.json()

    _raise_if_legacy_places_error(data, "Geocoding")

    results = data.get("results") or []
    if not results:
        return None

    loc = results[0]["geometry"]["location"]
    return float(loc["lat"]), float(loc["lng"])


async def fetch_text_search_pages(query: str) -> List[Dict[str, Any]]:
    all_results: List[Dict[str, Any]] = []
    page_token: Optional[str] = None

    async with httpx.AsyncClient(timeout=30) as client:
        for _ in range(MAX_PAGES):
            params: Dict[str, Any] = {"query": query, "key": settings.google_places_api_key}
            if page_token:
                params["pagetoken"] = page_token
                await asyncio.sleep(2)

            resp = await client.get(TEXT_SEARCH_URL, params=params)
            resp.raise_for_status()
            data = resp.json()
            _raise_if_legacy_places_error(data, f'TextSearch "{query[:40]}..."')

            all_results.extend(data.get("results") or [])
            page_token = data.get("next_page_token")
            if not page_token:
                break

    return all_results


async def fetch_places_nearby(
    lat: float,
    lng: float,
    keyword: str,
    radius_meters: int = SEARCH_RADIUS_METERS,
) -> List[Dict[str, Any]]:
    all_results: List[Dict[str, Any]] = []
    page_token: Optional[str] = None

    async with httpx.AsyncClient(timeout=30) as client:
        for _ in range(MAX_PAGES):
            params: Dict[str, Any] = {
                "location": f"{lat},{lng}",
                "radius": radius_meters,
                "keyword": keyword,
                "type": "lodging",
                "key": settings.google_places_api_key,
            }
            if page_token:
                params["pagetoken"] = page_token
                await asyncio.sleep(2)

            resp = await client.get(NEARBY_SEARCH_URL, params=params)
            resp.raise_for_status()
            data = resp.json()
            _raise_if_legacy_places_error(data, f'NearbySearch "{keyword}"')

            all_results.extend(data.get("results") or [])
            page_token = data.get("next_page_token")
            if not page_token:
                break

    return all_results


def _split_address_components_legacy(
    formatted_address: str, components: List[Dict[str, Any]]
) -> Dict[str, str]:
    city = state = street = ""

    for comp in components:
        types = comp.get("types", [])
        long_name = comp.get("long_name", "")
        if "locality" in types and not city:
            city = long_name
        if "sublocality" in types or "sublocality_level_1" in types:
            if not city:
                city = long_name
        if "administrative_area_level_1" in types and not state:
            state = long_name
        if "administrative_area_level_2" in types and not city:
            city = long_name

    if not city or not state:
        parts = [p.strip() for p in formatted_address.split(",")]
        if len(parts) >= 3:
            street = ", ".join(parts[:-2])
            if not city:
                city = parts[-2]
            if not state:
                state = parts[-1]
        elif len(parts) == 2:
            if not city:
                city = parts[0]
            if not state:
                state = parts[1]
        elif parts:
            if not city:
                city = parts[0]

    if not street and formatted_address:
        street = formatted_address

    return {"street": street, "city": city, "state": state}


def _build_legacy_photo_url(reference: str) -> str:
    return (
        f"{PHOTO_URL_LEGACY}?maxwidth=400&photo_reference={reference}&key={settings.google_places_api_key}"
    )


def _status_from_legacy_details(details: Dict[str, Any]) -> Optional[str]:
    business_status = details.get("business_status")
    opening = details.get("opening_hours") or {}
    if opening.get("open_now") is True:
        return "open"
    if opening.get("open_now") is False:
        return "closed"
    if business_status:
        return business_status.lower()
    return None


def _phone_from_legacy(details: Dict[str, Any], place_id: str) -> str:
    phone = (
        details.get("formatted_phone_number")
        or details.get("international_phone_number")
        or ""
    ).strip()
    if phone:
        return phone
    return f"(no phone listed) {place_id}"


async def _search_using_legacy_places(location: str) -> List[Dict[str, Any]]:
    seen_place_ids: set[str] = set()
    all_stub_places: List[Dict[str, Any]] = []

    for query in _text_queries(location):
        results = await fetch_text_search_pages(query)
        for place in results:
            pid = place.get("place_id")
            if pid and pid not in seen_place_ids:
                seen_place_ids.add(pid)
                all_stub_places.append(place)

    coords = await geocode_location(location)
    if coords:
        lat, lng = coords
        for kw in NEARBY_KEYWORDS:
            results = await fetch_places_nearby(lat, lng, kw)
            for place in results:
                pid = place.get("place_id")
                if pid and pid not in seen_place_ids:
                    seen_place_ids.add(pid)
                    all_stub_places.append(place)

    detail_fields = [
        "name",
        "formatted_phone_number",
        "international_phone_number",
        "formatted_address",
        "geometry/location",
        "website",
        "types",
        "business_status",
        "opening_hours/open_now",
        "photos",
        "editorial_summary",
        "url",
        "address_components",
    ]

    normalized: List[Dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=30) as client:
        for place in all_stub_places:
            place_id = place.get("place_id")
            if not place_id:
                continue

            details_params = {
                "place_id": place_id,
                "fields": ",".join(detail_fields),
                "key": settings.google_places_api_key,
            }
            resp = await client.get(DETAILS_URL, params=details_params)
            resp.raise_for_status()
            raw = resp.json()
            _raise_if_legacy_places_error(raw, "PlaceDetails")
            details = raw.get("result") or {}

            name = details.get("name")
            formatted_address = details.get("formatted_address")
            if not (name and formatted_address):
                continue

            phone = _phone_from_legacy(details, place_id)
            addr_parts = _split_address_components_legacy(
                formatted_address, details.get("address_components") or []
            )
            addr_parts = _fill_address_from_location_hint(addr_parts, location)
            if not addr_parts.get("city") or not addr_parts.get("state"):
                continue

            geometry = details.get("geometry", {}).get("location", {})
            plat = place.get("geometry", {}).get("location", {})
            dlat = float(geometry.get("lat", plat.get("lat", 0)))
            dlng = float(geometry.get("lng", plat.get("lng", 0)))

            photo_url = None
            photos = details.get("photos") or []
            if photos:
                photo_ref = photos[0].get("photo_reference")
                if photo_ref:
                    photo_url = _build_legacy_photo_url(photo_ref)

            status = _status_from_legacy_details(details)
            type_info = _type_fields(details.get("types") or [])
            editorial = details.get("editorial_summary") or {}
            about = editorial.get("overview")
            location_link = details.get("url") or _location_link(dlat, dlng, place_id)

            normalized.append(
                {
                    "place_id": place_id,
                    "name": name,
                    "phone": phone,
                    "address": addr_parts,
                    "latitude": dlat,
                    "longitude": dlng,
                    "website": details.get("website"),
                    "photo_url": photo_url,
                    "status": status,
                    "about": about,
                    "description": about,
                    "location_link": location_link,
                    "type": type_info["type"],
                    "sub_type": type_info["sub_type"],
                    "category": type_info["category"],
                }
            )

    return normalized


# ---------------------------------------------------------------------------
# Public entry
# ---------------------------------------------------------------------------


async def search_hostels_and_pg(location: str) -> List[Dict[str, Any]]:
    """
    Prefer Places API (New): works when legacy Places is disabled in GCP.
    Fall back to legacy Nearby + Text Search + Details if New is not enabled.
    """
    if not settings.google_places_api_key.strip():
        raise RuntimeError("GOOGLE_PLACES_API_KEY is missing or empty in backend/.env")

    try:
        return await _search_using_places_api_new(location)
    except PlacesNewApiDisabledError:
        return await _search_using_legacy_places(location)
