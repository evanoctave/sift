from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from sift.db.models import Watchlist, WatchlistSeen
from sift.db.session import get_session, new_session
from sift.query.schema import StructuredQuery
from sift.risk.models import Out

router = APIRouter(prefix="/api/watchlists", tags=["watchlists"])
MIN_INTERVAL = 10


class WatchlistIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    query: StructuredQuery
    interval_min: int = Field(default=30, ge=MIN_INTERVAL, le=7 * 24 * 60)
    min_trust: int = Field(default=70, ge=0, le=100)
    max_price: float | None = Field(default=None, gt=0)
    channels: list[str] = Field(default_factory=list)
    enabled: bool = True


class WatchlistPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    interval_min: int | None = Field(default=None, ge=MIN_INTERVAL, le=7 * 24 * 60)
    min_trust: int | None = Field(default=None, ge=0, le=100)
    max_price: float | None = None
    channels: list[str] | None = None
    enabled: bool | None = None


class WatchlistOut(Out):
    id: int
    name: str
    query: StructuredQuery
    interval_min: int
    min_trust: int
    max_price: float | None
    channels: list[str]
    enabled: bool
    last_run: datetime | None
    last_error: str | None
    new_matches: int  # matches found by the most recent run
    total_matches: int  # every match this watchlist has ever notified about
    created_at: datetime


def out(s: Session, w: Watchlist) -> WatchlistOut:
    total = len(s.exec(select(WatchlistSeen.id).where(WatchlistSeen.watchlist_id == w.id,
                                                      col(WatchlistSeen.notified).is_(True))).all())
    return WatchlistOut(**w.model_dump(), total_matches=total)


def _get(s: Session, watchlist_id: int) -> Watchlist:
    w = s.get(Watchlist, watchlist_id)
    if not w:
        raise HTTPException(404, "watchlist not found")
    return w


@router.get("", response_model=list[WatchlistOut])
def list_watchlists(s: Session = Depends(get_session)) -> list[WatchlistOut]:
    return [out(s, w) for w in s.exec(select(Watchlist).order_by(col(Watchlist.created_at).desc())).all()]


@router.post("", response_model=WatchlistOut, status_code=201)
def create_watchlist(body: WatchlistIn, s: Session = Depends(get_session)) -> WatchlistOut:
    w = Watchlist(**body.model_dump())
    s.add(w)
    s.commit()
    return out(s, w)


@router.patch("/{watchlist_id}", response_model=WatchlistOut)
def update_watchlist(watchlist_id: int, body: WatchlistPatch, s: Session = Depends(get_session)) -> WatchlistOut:
    w = _get(s, watchlist_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(w, k, v)
    s.add(w)
    s.commit()
    return out(s, w)


@router.post("/{watchlist_id}/run", response_model=WatchlistOut)
async def run_now(watchlist_id: int) -> WatchlistOut:
    """Runs the watchlist immediately (the same code path the scheduler uses)."""
    from sift.scheduler import run_watchlist

    try:
        await run_watchlist(watchlist_id)
    except LookupError as e:
        raise HTTPException(404, "watchlist not found") from e
    with new_session() as s:
        return out(s, _get(s, watchlist_id))


@router.delete("/{watchlist_id}", status_code=204)
def delete_watchlist(watchlist_id: int, s: Session = Depends(get_session)) -> None:
    w = _get(s, watchlist_id)
    for seen in s.exec(select(WatchlistSeen).where(WatchlistSeen.watchlist_id == watchlist_id)).all():
        s.delete(seen)
    s.delete(w)
    s.commit()
