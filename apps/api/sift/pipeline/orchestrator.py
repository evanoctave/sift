"""Fan a query out to every adapter and stream typed events back as they happen."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

import structlog
from pydantic import BaseModel
from sqlmodel import Session, select

from sift.adapters import get_adapters
from sift.adapters.base import MarketplaceAdapter
from sift.adapters.mock import MockAdapter
from sift.api.schemas import DoneEvent, MarketOut, PlatformEvent, ScoredListing, listing_out
from sift.config import get_settings
from sift.db.models import Listing, Search, SearchResult
from sift.db.session import new_session
from sift.history.dedupe import mark_removed
from sift.llm.provider import get_llm
from sift.pipeline.enrich import enrich
from sift.pipeline.normalize import upsert_listing
from sift.query.schema import StructuredQuery
from sift.risk import market as market_mod
from sift.risk.engine import assess, evaluate_match
from sift.risk.review import LlmReview, review_listing

log = structlog.get_logger()
Event = tuple[str, BaseModel]
MAX_PER_PLATFORM = 40
LLM_MIN_MATCH = 50  # do not spend LLM calls on listings that are not what was asked for
LLM_CONCURRENCY = 4


@dataclass
class _Run:
    q: StructuredQuery
    search_id: str | None
    use_llm: bool
    out: asyncio.Queue[Event | None] = field(default_factory=asyncio.Queue)
    results: dict[str, ScoredListing] = field(default_factory=dict)
    reviews: dict[str, LlmReview] = field(default_factory=dict)
    followups: list[asyncio.Task[None]] = field(default_factory=list)
    market: MarketOut | None = None
    market_task: asyncio.Task[MarketOut | None] | None = None
    sem: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(LLM_CONCURRENCY))

    async def load_market(self) -> None:
        if self.market_task is not None:
            try:
                self.market = await self.market_task
            except Exception as e:
                log.warning("market_failed", error=str(e))
            self.market_task = None

    def score(self, s: Session, listing: Listing) -> ScoredListing:
        scored = ScoredListing(
            listing=listing_out(s, listing), match=evaluate_match(listing, self.q),
            risk=assess(s, listing, self.q, self.market, self.reviews.get(listing.id)))
        self.results[listing.id] = scored
        if self.search_id:
            row = s.exec(select(SearchResult).where(SearchResult.search_id == self.search_id,
                                                    SearchResult.listing_id == listing.id)).first()
            row = row or SearchResult(search_id=self.search_id, listing_id=listing.id)
            row.match_score, row.match_notes = scored.match.score, scored.match.notes
            row.hidden_reason, row.risk = scored.match.hidden_reason, scored.risk.model_dump()
            s.add(row)
            s.commit()
        return scored

    async def llm_followup(self, listing_id: str) -> None:
        """Rules are emitted first; the LLM's summary arrives later as a second listing_scored event."""
        try:
            async with self.sem:
                with new_session() as s:
                    listing = s.get_one(Listing, listing_id)
                    review = await review_listing(s, listing, self.q, self.results[listing_id].risk)
                    if review is not None:
                        self.reviews[listing_id] = review
                        await self.out.put(("listing_scored", self.score(s, listing)))
        except Exception as e:  # the LLM is optional; never let it break a search
            log.warning("llm_followup_failed", listing=listing_id, error=str(e))

    async def platform(self, adapter: MarketplaceAdapter) -> None:
        name, ids = adapter.platform, []
        mock = isinstance(adapter, MockAdapter)
        await self.out.put(("platform_started", PlatformEvent(platform=name, mock=mock)))
        try:
            # Pass 1: stream cards as fast as the platform returns them.
            async for raw in adapter.search(self.q):
                with new_session() as s:
                    listing = upsert_listing(s, raw)
                    s.commit()
                    ids.append(listing.id)
                    await self.out.put(("listing", listing_out(s, listing)))
                if len(ids) >= MAX_PER_PLATFORM:
                    break
            with new_session() as s:  # things an identical earlier search saw here that are gone now
                mark_removed(s, name, self.q, set(ids), complete=len(ids) < MAX_PER_PLATFORM)
            await self.load_market()
            # Pass 2: the slow part (detail + seller pages are rate limited), one listing at a time.
            for lid in ids:
                try:
                    with new_session() as s:
                        listing = s.get_one(Listing, lid)
                        await enrich(s, adapter, listing)
                        scored = self.score(s, listing)
                    await self.out.put(("listing_scored", scored))
                    if self.use_llm and not scored.match.hidden_reason and scored.match.score >= LLM_MIN_MATCH \
                            and len(self.followups) < get_settings().llm_review_max:
                        self.followups.append(asyncio.create_task(self.llm_followup(lid)))
                except Exception as e:  # one bad listing must not take the platform down
                    log.exception("listing_failed", listing=lid, error=str(e))
        except Exception as e:  # one broken adapter must never kill the whole search
            log.warning("platform_failed", platform=name, error=str(e), kind=type(e).__name__)
            await self.out.put(("platform_error", PlatformEvent(platform=name, message=str(e) or type(e).__name__)))
        finally:
            await self.out.put(("platform_done", PlatformEvent(platform=name, count=len(ids), mock=mock)))

    def final_pass(self) -> list[ScoredListing]:
        """Re-score everything once all platforms are in: cross-listing signals (same photo, same text)
        can only fire on the first of a pair after the second has been ingested."""
        changed = []
        with new_session() as s:
            if self.market is None:  # no eBay reference: fall back to this search's own results
                prices = [r.listing.price for r in self.results.values()
                          if r.listing.price and r.match.score >= 70 and not r.match.hidden_reason]
                self.market = market_mod.store(s, market_mod.item_key(self.q), prices, "this search, all platforms")
            for lid, old in list(self.results.items()):
                new = self.score(s, s.get_one(Listing, lid))
                if new.risk != old.risk:
                    changed.append(new)
        return changed


async def _market(q: StructuredQuery) -> MarketOut | None:
    with new_session() as s:
        return await market_mod.get_market(s, q)


async def search_events(q: StructuredQuery, search_id: str | None = None,
                        use_llm: bool = True) -> AsyncIterator[Event]:
    run = _Run(q=q, search_id=search_id, use_llm=use_llm and get_llm().enabled and get_settings().llm_review)
    run.market_task = asyncio.create_task(_market(q))
    tasks = [asyncio.create_task(run.platform(a)) for a in get_adapters(q.platforms)]

    async def close() -> None:
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.gather(*run.followups, return_exceptions=True)
        await run.out.put(None)

    closer = asyncio.create_task(close())
    try:
        while (event := await run.out.get()) is not None:
            yield event
        await run.load_market()
        await market_mod.drain_background()
        for scored in run.final_pass():
            yield ("listing_scored", scored)
        done = DoneEvent(total=len(run.results), market=run.market,
                         hidden=sum(1 for r in run.results.values() if r.match.hidden_reason))
        if search_id:
            with new_session() as s:
                search = s.get(Search, search_id)
                if search:
                    search.status = "done"
                    search.summary = {**search.summary, **done.model_dump(mode="json")}
                    s.add(search)
                    s.commit()
        yield ("done", done)
    finally:  # client went away mid-search: stop hitting the platforms
        for t in [*tasks, closer, *run.followups]:
            t.cancel()
        if run.market_task:
            run.market_task.cancel()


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
