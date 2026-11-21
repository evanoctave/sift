"""Watchlist runner: re-runs saved searches on their interval and notifies about new matches.

`python -m sift.scheduler` runs every enabled watchlist once, right now (`make scan-once`).
"""

import asyncio
from datetime import timedelta
from typing import Any

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlmodel import col, select

from sift import notify
from sift.api.schemas import PlatformEvent, ScoredListing
from sift.config import get_settings
from sift.db.models import Watchlist, WatchlistSeen, utcnow
from sift.db.session import new_session
from sift.history.dedupe import clusters, duplicates_of
from sift.notify import Notification
from sift.pipeline.orchestrator import search_events
from sift.query.schema import StructuredQuery

log = structlog.get_logger()
MIN_MATCH = 60  # a watchlist only cares about listings that are the thing asked for
MAX_MESSAGES = 8  # per run; the rest are summarised in one line
_lock = asyncio.Lock()  # one watchlist at a time: adapters share rate limits and one browser


def message(r: ScoredListing) -> Notification:
    listing, risk = r.listing, r.risk
    price = f"${listing.price:,.0f}" if listing.price is not None else "no price"
    top = next((s for s in risk.signals if s.weight > 0), None) or next(iter(risk.signals), None)
    where = " in ".join(x for x in (listing.platform.capitalize(), listing.location) if x)
    body = f"{where}. Match {r.match.score}%.\n" + (
        f"Top signal: {top.title} ({top.evidence})" if top else "No risk signals fired.")
    return Notification(title=f"{listing.title[:80]}: {price}, trust {risk.trust_score}", body=body, url=listing.url)


async def run_watchlist(watchlist_id: int) -> dict[str, Any]:
    """Runs one watchlist now. Returns a small summary (also stored on the watchlist row)."""
    async with _lock:
        with new_session() as s:
            w = s.get(Watchlist, watchlist_id)
            if w is None:
                raise LookupError(f"watchlist {watchlist_id} not found")
            q, first_run = StructuredQuery.model_validate(w.query), w.last_run is None
            min_trust, max_price, channels, name = w.min_trust, w.max_price, list(w.channels), w.name

        final: dict[str, ScoredListing] = {}
        errors: list[str] = []
        async for event, payload in search_events(q, use_llm=get_settings().watchlist_llm):
            if isinstance(payload, ScoredListing):
                final[payload.listing.id] = payload
            elif event == "platform_error" and isinstance(payload, PlatformEvent):
                errors.append(f"{payload.platform}: {payload.message}")

        matches = [r for r in final.values()
                   if not r.match.hidden_reason and r.match.score >= MIN_MATCH and r.risk.trust_score >= min_trust
                   and (max_price is None or (r.listing.price is not None and r.listing.price <= max_price))]
        with new_session() as s:
            seen = set(s.exec(select(WatchlistSeen.listing_id).where(WatchlistSeen.watchlist_id == watchlist_id)).all())
            fresh = [r for r in matches if r.listing.id not in seen]
            to_send: list[ScoredListing] = []
            # One item posted on two platforms (or reposted) notifies once: group by shared photos / text,
            # skip groups we have already told you about, and send the most trustworthy, then cheapest, copy.
            for group in clusters(s, [r.listing.id for r in fresh]):
                if any(duplicates_of(s, lid, seen) for lid in group):
                    continue
                best = min((final[lid] for lid in group),
                           key=lambda r: (-r.risk.trust_score, r.listing.price or float("inf")))
                to_send.append(best)
            if first_run:
                to_send = []  # the first run only records what is already out there
            sent_ids = {r.listing.id for r in to_send}
            for r in fresh:
                s.add(WatchlistSeen(watchlist_id=watchlist_id, listing_id=r.listing.id,
                                    notified=r.listing.id in sent_ids))
            s.commit()

        failures: list[str] = []
        if channels and to_send:
            ordered = sorted(to_send, key=lambda r: -r.risk.trust_score)
            notes = [message(r) for r in ordered[:MAX_MESSAGES]]
            if len(ordered) > MAX_MESSAGES:
                notes.append(Notification(title=f"{name}: {len(ordered) - MAX_MESSAGES} more new matches",
                                          body="Open Sift to see them all.", url=get_settings().public_web_url))
            for note in notes:
                for channel, err in (await notify.send_all(channels, note)).items():
                    if err:
                        failures.append(f"{channel}: {err}")

        problems = errors + sorted(set(failures))
        with new_session() as s:
            w = s.get_one(Watchlist, watchlist_id)
            w.last_run, w.new_matches = utcnow(), len(fresh) if first_run else len(to_send)
            w.last_error = "; ".join(problems)[:500] or None
            s.add(w)
            s.commit()
        log.info("watchlist_run", id=watchlist_id, name=name, results=len(final), matches=len(matches),
                 new=len(to_send), first_run=first_run, problems=len(problems))
        return {"results": len(final), "matches": len(matches), "notified": len(to_send), "errors": problems}


def due(w: Watchlist) -> bool:
    return w.enabled and (w.last_run is None or utcnow() - w.last_run >= timedelta(minutes=w.interval_min))


async def tick() -> int:
    """Runs every watchlist that is due. Called once a minute by the scheduler."""
    with new_session() as s:
        ids = [w.id for w in s.exec(select(Watchlist).order_by(col(Watchlist.last_run))).all() if due(w)]
    for wid in ids:
        try:
            await run_watchlist(wid)  # type: ignore[arg-type]
        except Exception as e:  # keep the loop alive whatever one watchlist does
            log.exception("watchlist_failed", id=wid, error=str(e))
            with new_session() as s:
                row = s.get(Watchlist, wid)
                if row:
                    row.last_run, row.last_error = utcnow(), f"{type(e).__name__}: {e}"[:500]
                    s.add(row)
                    s.commit()
    return len(ids)


def start() -> AsyncIOScheduler:
    # ponytail: one job that polls for due watchlists each minute; per-watchlist jobs only if
    # minute granularity ever matters.
    scheduler = AsyncIOScheduler()
    scheduler.add_job(tick, "interval", seconds=60, max_instances=1, coalesce=True, id="watchlists")
    scheduler.start()
    return scheduler


async def scan_once() -> None:
    from sift.adapters.browser import pool
    from sift.db.session import migrate

    migrate()
    with new_session() as s:
        ids = [(w.id, w.name) for w in s.exec(select(Watchlist).where(col(Watchlist.enabled).is_(True))).all()]
    if not ids:
        print("No enabled watchlists. Create one from a search in the web app.")
    for wid, name in ids:
        result = await run_watchlist(wid)  # type: ignore[arg-type]
        print(f"{name}: {result['results']} results, {result['matches']} matches, {result['notified']} notified"
              + (f", problems: {result['errors']}" if result["errors"] else ""))
    await pool.close()


if __name__ == "__main__":
    asyncio.run(scan_once())
