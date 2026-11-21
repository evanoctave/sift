"""Fan a query out to every adapter and stream typed events back as they happen."""

import asyncio
from collections.abc import AsyncIterator

import structlog
from pydantic import BaseModel
from sqlmodel import Session, select

from sift.adapters import get_adapters
from sift.adapters.base import MarketplaceAdapter
from sift.adapters.mock import MockAdapter
from sift.api.schemas import DoneEvent, PlatformEvent, ScoredListing, listing_out
from sift.db.models import Listing, Search, SearchResult
from sift.db.session import new_session
from sift.pipeline.enrich import enrich
from sift.pipeline.normalize import upsert_listing
from sift.query.schema import StructuredQuery
from sift.risk.engine import assess, evaluate_match

log = structlog.get_logger()
Event = tuple[str, BaseModel]
MAX_PER_PLATFORM = 40


def score(s: Session, listing: Listing, q: StructuredQuery, search_id: str | None) -> ScoredListing:
    scored = ScoredListing(listing=listing_out(s, listing), match=evaluate_match(listing, q),
                           risk=assess(s, listing, q))
    if search_id:
        row = s.exec(select(SearchResult).where(SearchResult.search_id == search_id,
                                                SearchResult.listing_id == listing.id)).first()
        row = row or SearchResult(search_id=search_id, listing_id=listing.id)
        row.match_score, row.match_notes = scored.match.score, scored.match.notes
        row.hidden_reason, row.risk = scored.match.hidden_reason, scored.risk.model_dump()
        s.add(row)
        s.commit()
    return scored


async def _run_platform(adapter: MarketplaceAdapter, q: StructuredQuery, search_id: str | None,
                        out: asyncio.Queue[Event | None], results: dict[str, ScoredListing]) -> None:
    platform, ids = adapter.platform, []
    mock = isinstance(adapter, MockAdapter)
    await out.put(("platform_started", PlatformEvent(platform=platform, mock=mock)))
    try:
        # Pass 1: stream cards as fast as the platform returns them.
        async for raw in adapter.search(q):
            with new_session() as s:
                listing = upsert_listing(s, raw)
                s.commit()
                ids.append(listing.id)
                await out.put(("listing", listing_out(s, listing)))
            if len(ids) >= MAX_PER_PLATFORM:
                break
        # Pass 2: the slow part (detail + seller pages are rate limited), one listing at a time.
        for lid in ids:
            try:
                with new_session() as s:
                    listing = s.get_one(Listing, lid)
                    await enrich(s, adapter, listing)
                    results[lid] = score(s, listing, q, search_id)
                    await out.put(("listing_scored", results[lid]))
            except Exception as e:  # one bad listing must not take the platform down
                log.exception("listing_failed", listing=lid, error=str(e))
    except Exception as e:  # one broken adapter must never kill the whole search
        log.warning("platform_failed", platform=platform, error=str(e), kind=type(e).__name__)
        await out.put(("platform_error", PlatformEvent(platform=platform, message=str(e) or type(e).__name__)))
    finally:
        await out.put(("platform_done", PlatformEvent(platform=platform, count=len(ids), mock=mock)))


async def search_events(q: StructuredQuery, search_id: str | None = None) -> AsyncIterator[Event]:
    out: asyncio.Queue[Event | None] = asyncio.Queue()
    results: dict[str, ScoredListing] = {}
    tasks = [asyncio.create_task(_run_platform(a, q, search_id, out, results)) for a in get_adapters(q.platforms)]

    async def close() -> None:
        await asyncio.gather(*tasks, return_exceptions=True)
        await out.put(None)

    closer = asyncio.create_task(close())
    try:
        while (event := await out.get()) is not None:
            yield event
        done = DoneEvent(total=len(results),
                         hidden=sum(1 for r in results.values() if r.match.hidden_reason))
        if search_id:
            with new_session() as s:
                search = s.get(Search, search_id)
                if search:
                    search.status, search.summary = "done", done.model_dump(mode="json")
                    s.add(search)
                    s.commit()
        yield ("done", done)
    finally:  # client went away mid-search: stop hitting the platforms
        for t in [*tasks, closer]:
            t.cancel()


async def replay_events(search_id: str) -> AsyncIterator[Event]:
    """A finished search is replayed from the DB instead of hitting the platforms again."""
    with new_session() as s:
        search = s.get_one(Search, search_id)
        for row in s.exec(select(SearchResult).where(SearchResult.search_id == search_id)).all():
            listing = s.get(Listing, row.listing_id)
            if listing:
                yield ("listing_scored", ScoredListing.model_validate(dict(
                    listing=listing_out(s, listing), risk=row.risk,
                    match=dict(score=row.match_score, notes=row.match_notes, hidden_reason=row.hidden_reason))))
        yield ("done", DoneEvent.model_validate(search.summary))
