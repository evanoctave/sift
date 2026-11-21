"""Market price reference for an item: median and IQR from eBay listings, cached, overridable."""

import asyncio
import statistics
from datetime import timedelta
from typing import Any

import structlog
import yaml
from sqlmodel import Session

from sift.adapters import get_adapter
from sift.adapters.mock import MockAdapter
from sift.api.schemas import MarketOut
from sift.config import PKG_DIR, get_settings
from sift.db.models import MarketPrice, utcnow
from sift.db.session import new_session
from sift.pipeline.enrich import hash_images
from sift.pipeline.normalize import upsert_listing
from sift.query.schema import StructuredQuery
from sift.risk.validators import validate

log = structlog.get_logger()
OVERRIDES_PATH = PKG_DIR / "risk" / "market_overrides.yaml"
MIN_SAMPLE = 4
MAX_SAMPLE = 100


_background: set[asyncio.Task[None]] = set()


async def _hash_later(listing_ids: list[str]) -> None:
    """Photo hashes for the price sample only serve stolen-photo detection; scoring must not wait on them."""
    try:
        with new_session() as s:
            for lid in listing_ids:
                await hash_images(s, lid)
    except Exception as e:
        log.warning("market_image_hashing_failed", error=str(e))


async def drain_background() -> None:
    """Wait for pending photo hashing (end of a search, and in tests)."""
    if _background:
        await asyncio.gather(*list(_background), return_exceptions=True)


def compute_stats(prices: list[float]) -> tuple[float, float, float, list[float]] | None:
    """(median, p25, p75, kept prices) after dropping IQR outliers; None if the sample is too small."""
    xs = sorted(p for p in prices if p and p > 0)
    if len(xs) < MIN_SAMPLE:
        return None
    q1, _, q3 = statistics.quantiles(xs, n=4, method="inclusive")
    spread = 1.5 * (q3 - q1)
    kept = [x for x in xs if q1 - spread <= x <= q3 + spread]
    if len(kept) < MIN_SAMPLE:
        return None
    p25, median, p75 = statistics.quantiles(kept, n=4, method="inclusive")
    return median, p25, p75, kept


def item_key(q: StructuredQuery) -> str:
    return (q.canonical_item or q.text).strip()


def comparable(q: StructuredQuery, title: str, condition: str | None) -> bool:
    """Is this listing a fair price sample for the item (right model, not parts, not box-only)?"""
    v = validate(q.category_hint, f"{q.canonical_item or ''} {q.text}", title, "")
    return condition != "parts" and v.cap >= 60 and not v.flags


def _override(item: str) -> MarketOut | None:
    if not OVERRIDES_PATH.is_file():
        return None
    data: dict[str, Any] = yaml.safe_load(OVERRIDES_PATH.read_text(encoding="utf-8")) or {}
    row = {k.lower(): v for k, v in data.items()}.get(item.lower())
    if not row:
        return None
    median = float(row["median"])
    return MarketOut(item=item, median=median, p25=float(row.get("p25", median * 0.9)),
                     p75=float(row.get("p75", median * 1.1)), n=0, source="manual override", prices=[],
                     updated_at=utcnow())


def _out(row: MarketPrice) -> MarketOut:
    return MarketOut(**row.model_dump())


def store(s: Session, item: str, prices: list[float], source: str) -> MarketOut | None:
    stats = compute_stats(prices)
    if stats is None:
        return None
    median, p25, p75, kept = stats
    row = s.merge(MarketPrice(item=item, median=median, p25=p25, p75=p75, n=len(kept), source=source,
                              prices=kept, updated_at=utcnow()))
    s.commit()
    return _out(row)


async def get_market(s: Session, q: StructuredQuery, refresh: bool = False) -> MarketOut | None:
    item = item_key(q)
    if not item:
        return None
    if (manual := _override(item)) is not None:
        return manual
    cached = s.get(MarketPrice, item)
    if cached and not refresh and utcnow() - cached.updated_at < timedelta(seconds=get_settings().market_ttl_s):
        return _out(cached)
    adapter = get_adapter("ebay")
    wide = StructuredQuery(keywords=q.keywords, category_hint=q.category_hint, canonical_item=q.canonical_item,
                           platforms=["ebay"])  # no price cap: the buyer's budget must not bias the sample
    prices: list[float] = []
    seen: list[str] = []
    try:
        async for raw in adapter.search(wide):
            # Keep what we see: photos lifted from a pricier eBay listing can only be recognised
            # if that listing is in our history, even when it is over the buyer's budget.
            seen.append(upsert_listing(s, raw).id)
            s.commit()  # never hold a SQLite write lock across an await
            if raw.price and comparable(q, raw.title, raw.condition):
                prices.append(raw.price)
            if len(seen) >= MAX_SAMPLE:
                break
        _background.add(task := asyncio.create_task(_hash_later(seen)))
        task.add_done_callback(_background.discard)
    except Exception as e:  # no eBay access: the orchestrator falls back to the search's own results
        log.warning("market_unavailable", item=item, error=str(e))
        return _out(cached) if cached else None
    source = "eBay active listings" + (" (mock data)" if isinstance(adapter, MockAdapter) else "")
    return store(s, item, prices, source) or (_out(cached) if cached else None)
