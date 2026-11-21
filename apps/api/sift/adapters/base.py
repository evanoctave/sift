from collections.abc import AsyncIterator
from datetime import date, datetime
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from sift.query.schema import StructuredQuery
from sift.risk.models import Out

Platform = Literal["ebay", "offerup", "facebook", "mock"]


class AdapterError(Exception):
    """Base for typed adapter failures; surfaced in the UI as 'platform degraded'."""


class NotConfigured(AdapterError):
    pass


class Blocked(AdapterError):
    """Login wall, CAPTCHA or bot check. We do not try to get around these."""


class ParseError(AdapterError):
    pass


class RawSeller(BaseModel):
    """Only what the marketplace itself shows on the listing / seller page."""

    platform: str
    id: str
    name: str | None = None
    joined: date | None = None
    rating: float | None = None
    rating_count: int | None = None
    feedback_pct: float | None = None
    badges: list[str] = Field(default_factory=list)
    active_listings: int | None = None
    location: str | None = None
    url: str | None = None
    other_titles: list[str] = Field(default_factory=list)


class RawListing(BaseModel):
    platform: str
    id: str
    title: str
    price: float | None = None
    currency: str = "USD"
    url: str = ""
    image_urls: list[str] = Field(default_factory=list)
    location: str | None = None
    distance_miles: float | None = None
    posted_at: datetime | None = None
    condition: str | None = None
    shipping: bool | None = None
    description: str | None = None
    seller_id: str | None = None
    seller: RawSeller | None = None


RawListingDetail = RawListing  # a detail fetch returns the same shape, more fully populated


class AdapterHealth(Out):
    platform: str
    status: Literal["ok", "degraded", "not_configured"]
    detail: str | None = None
    mock: bool = False


class MarketplaceAdapter(Protocol):
    platform: Platform

    def search(self, q: StructuredQuery) -> AsyncIterator[RawListing]: ...
    async def get_detail(self, listing_id: str) -> RawListingDetail: ...
    async def get_seller(self, seller_ref: str) -> RawSeller: ...
    async def healthcheck(self) -> AdapterHealth: ...
