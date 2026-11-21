"""All tables. Datetimes are timezone-aware UTC."""

from datetime import UTC, date, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)


class Seller(SQLModel, table=True):
    id: str = Field(primary_key=True)  # "platform:native_id"
    platform: str = Field(index=True)
    name: str | None = None  # display name exactly as the platform shows it; never looked up elsewhere
    joined: date | None = None
    rating: float | None = None  # 0-5 stars (OfferUp/Facebook)
    rating_count: int | None = None  # ratings count, or eBay feedback score
    feedback_pct: float | None = None  # eBay % positive
    badges: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    active_listings: int | None = None
    location: str | None = None
    url: str | None = None
    other_titles: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    first_seen: datetime = Field(default_factory=utcnow)
    last_seen: datetime = Field(default_factory=utcnow)
    fetched_at: datetime | None = None


class Listing(SQLModel, table=True):
    id: str = Field(primary_key=True)  # "platform:native_id"
    platform: str = Field(index=True)
    native_id: str
    title: str
    description: str | None = None
    price: float | None = None
    currency: str = "USD"
    url: str = ""
    condition: str | None = None
    location: str | None = None
    distance_miles: float | None = None
    shipping: bool | None = None
    posted_at: datetime | None = None
    seller_id: str | None = Field(default=None, index=True)
    category: str | None = None
    first_seen: datetime = Field(default_factory=utcnow)
    last_seen: datetime = Field(default_factory=utcnow)
    removed_at: datetime | None = None
    detail_fetched_at: datetime | None = None


class ListingImage(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    listing_id: str = Field(index=True)
    url: str
    phash: str | None = Field(default=None, index=True)
    dhash: str | None = None
    width: int | None = None
    height: int | None = None


class ListingSnapshot(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    listing_id: str = Field(index=True)
    seen_at: datetime = Field(default_factory=utcnow)
    price: float | None = None
    title_hash: str = ""
    image_hashes: list[str] = Field(default_factory=list, sa_column=Column(JSON))


class SellerSnapshot(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    seller_id: str = Field(index=True)
    seen_at: datetime = Field(default_factory=utcnow)
    rating: float | None = None
    rating_count: int | None = None
    active_listings: int | None = None


class TextSignature(SQLModel, table=True):
    listing_id: str = Field(primary_key=True)
    seller_id: str | None = None
    minhash: list[int] = Field(default_factory=list, sa_column=Column(JSON))


class Search(SQLModel, table=True):
    id: str = Field(default_factory=lambda: uuid4().hex, primary_key=True)
    text: str
    query: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    status: str = "pending"  # pending | done
    summary: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow)


class SearchResult(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    search_id: str = Field(index=True)
    listing_id: str = Field(index=True)
    match_score: int = 0
    match_notes: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    hidden_reason: str | None = None
    risk: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow)


class Watchlist(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    query: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    interval_min: int = 30
    min_trust: int = 70
    max_price: float | None = None
    channels: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    enabled: bool = True
    last_run: datetime | None = None
    last_error: str | None = None
    new_matches: int = 0
    created_at: datetime = Field(default_factory=utcnow)


class WatchlistSeen(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    watchlist_id: int = Field(index=True)
    listing_id: str = Field(index=True)
    notified: bool = False
    seen_at: datetime = Field(default_factory=utcnow)


class HttpCache(SQLModel, table=True):
    key: str = Field(primary_key=True)
    body: str
    expires_at: datetime


class LlmCache(SQLModel, table=True):
    key: str = Field(primary_key=True)
    model: str
    response: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    created_at: datetime = Field(default_factory=utcnow)


class MarketPrice(SQLModel, table=True):
    item: str = Field(primary_key=True)
    median: float
    p25: float
    p75: float
    n: int
    source: str
    prices: list[float] = Field(default_factory=list, sa_column=Column(JSON))
    updated_at: datetime = Field(default_factory=utcnow)
