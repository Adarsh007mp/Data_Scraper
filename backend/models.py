from typing import List, Optional

from pydantic import BaseModel, Field


class ScrapeRequest(BaseModel):
    location: str = Field(..., description="Human-readable location, e.g. 'Koramangala, Bangalore'")


class Address(BaseModel):
    street: str
    city: str
    state: str


class PlaceOut(BaseModel):
    name: str
    phone: str
    address: Address
    latitude: float
    longitude: float
    website: Optional[str] = None
    type: Optional[str] = None
    sub_type: Optional[str] = None
    category: Optional[str] = None
    photo_url: Optional[str] = None
    status: Optional[str] = None
    about: Optional[str] = None
    description: Optional[str] = None
    location_link: Optional[str] = None


class ScrapeResponse(BaseModel):
    message: str
    count: int
    new_count: int
    data: List[PlaceOut]
    sheet_url: Optional[str] = None
