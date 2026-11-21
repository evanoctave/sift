"""Response models. These define the OpenAPI schema the web client's types are generated from."""

from datetime import date, datetime

from pydantic import BaseModel, Field
from sqlmodel import Session, select

from sift.db.models import Listing, ListingImage, Seller
from sift.query.schema import StructuredQuery
from sift.risk.models import MatchResult, Out, RiskReport


class SellerOut(Out):
    id: str
    platform: str
    name: str | None = None
    joined: date | None = None
    rating: float | None = None
    rating_count: int | None = None
    feedback_pct: float | None = None
    badges: list[str] = Field(default_factory=list)
    active_listings: int | None = None
    location: str | None = None
    url: str | None = None


class ListingOut(Out):
    id: str
    platform: str
    title: str
    description: str | None = None
    price: float | None = None
    currency: str = "USD"
    url: str
    images: list[str] = Field(default_factory=list)
    condition: str | None = None
    location: str | None = None
    distance_miles: float | None = None
    shipping: bool | None = None
    posted_at: datetime | None = None
    first_seen: datetime
    seller: SellerOut | None = None


class ScoredListing(Out):
    listing: ListingOut
    match: MatchResult
    risk: RiskReport


class MarketOut(Out):
    item: str
    median: float
    p25: float
    p75: float
    n: int
    source: str
    prices: list[float] = Field(default_factory=list)
    updated_at: datetime


class SearchRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    query: StructuredQuery | None = None  # edited chips; skips parsing when present


class SearchCreated(Out):
    search_id: str
    parsed_query: StructuredQuery


class ParsedEvent(Out):
    search_id: str
    text: str
    query: StructuredQuery
    parser: str = "regex"


class PlatformEvent(Out):
    platform: str
    count: int = 0
    message: str | None = None
    mock: bool = False


class DoneEvent(Out):
    total: int
    hidden: int
    market: MarketOut | None = None


class StreamEvents(Out):
    """Never returned as-is: documents the payload of each SSE event name for the generated client."""

    parsed: ParsedEvent
    platform_started: PlatformEvent
    listing: ListingOut
    listing_scored: ScoredListing
    platform_error: PlatformEvent
    platform_done: PlatformEvent
    done: DoneEvent


def listing_out(s: Session, row: Listing) -> ListingOut:
    images = s.exec(select(ListingImage.url).where(ListingImage.listing_id == row.id)
                    .order_by(ListingImage.id)).all()  # type: ignore[arg-type]
    seller = s.get(Seller, row.seller_id) if row.seller_id else None
    return ListingOut(**row.model_dump(), images=list(images),
                      seller=SellerOut(**seller.model_dump()) if seller else None)
