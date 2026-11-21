"""Read-only detail endpoints: one listing, one seller, the market reference."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, col, select

from sift.api.schemas import ListingOut, MarketOut, SellerOut, listing_out
from sift.db.models import (
    Listing,
    ListingImage,
    ListingSnapshot,
    MarketPrice,
    SearchResult,
    Seller,
    SellerSnapshot,
)
from sift.db.session import get_session
from sift.pipeline.images import same_image
from sift.query import regex_parser
from sift.risk import market as market_mod
from sift.risk.models import MatchResult, Out, RiskReport
from sift.risk.validators import detect

router = APIRouter(prefix="/api", tags=["detail"])


class ImageMatch(Out):
    listing_id: str
    title: str
    platform: str
    same_seller: bool
    removed: bool


class ImageDetail(Out):
    url: str
    also_in: list[ImageMatch]  # other listings where this exact picture appears


class PricePoint(Out):
    seen_at: datetime
    price: float | None


class SellerSnapshotOut(Out):
    seen_at: datetime
    rating: float | None
    rating_count: int | None
    active_listings: int | None


class SellerListing(Out):
    id: str
    title: str
    price: float | None
    first_seen: datetime
    last_seen: datetime
    removed_at: datetime | None


class SellerDetail(Out):
    seller: SellerOut
    first_seen: datetime
    snapshots: list[SellerSnapshotOut]
    listings: list[SellerListing]


class ListingDetail(Out):
    listing: ListingOut
    match: MatchResult | None
    risk: RiskReport | None
    images: list[ImageDetail]
    price_history: list[PricePoint]
    market: MarketOut | None
    seller: SellerDetail | None
    first_seen: datetime
    removed_at: datetime | None


def seller_detail(s: Session, seller: Seller) -> SellerDetail:
    snaps = s.exec(select(SellerSnapshot).where(SellerSnapshot.seller_id == seller.id)
                   .order_by(col(SellerSnapshot.seen_at))).all()
    listings = s.exec(select(Listing).where(Listing.seller_id == seller.id)
                      .order_by(col(Listing.first_seen).desc()).limit(50)).all()
    return SellerDetail(seller=SellerOut(**seller.model_dump()), first_seen=seller.first_seen,
                        snapshots=[SellerSnapshotOut(**x.model_dump()) for x in snaps],
                        listings=[SellerListing(**x.model_dump()) for x in listings])


@router.get("/listings/{listing_id}", response_model=ListingDetail)
def get_listing(listing_id: str, search_id: str | None = None, s: Session = Depends(get_session)) -> ListingDetail:
    listing = s.get(Listing, listing_id)
    if not listing:
        raise HTTPException(404, "listing not found")
    stmt = select(SearchResult).where(SearchResult.listing_id == listing_id)
    if search_id:
        stmt = stmt.where(SearchResult.search_id == search_id)
    result = s.exec(stmt.order_by(col(SearchResult.created_at).desc())).first()

    mine = s.exec(select(ListingImage).where(ListingImage.listing_id == listing_id)
                  .order_by(col(ListingImage.id))).all()
    others = s.exec(select(ListingImage).where(ListingImage.listing_id != listing_id,
                                               col(ListingImage.phash).is_not(None))).all()
    images = []
    for img in mine:
        matches: dict[str, ImageMatch] = {}
        for o in others:
            if o.listing_id not in matches and same_image(img.phash, img.dhash, o.phash, o.dhash):
                other = s.get(Listing, o.listing_id)
                if other:
                    matches[other.id] = ImageMatch(
                        listing_id=other.id, title=other.title, platform=other.platform,
                        same_seller=bool(other.seller_id and other.seller_id == listing.seller_id),
                        removed=other.removed_at is not None)
        images.append(ImageDetail(url=img.url, also_in=list(matches.values())))

    snaps = s.exec(select(ListingSnapshot).where(ListingSnapshot.listing_id == listing_id)
                   .order_by(col(ListingSnapshot.seen_at))).all()
    canonical = detect(listing.title)[1]
    market_row = s.get(MarketPrice, canonical) if canonical else None
    seller = s.get(Seller, listing.seller_id) if listing.seller_id else None
    return ListingDetail(
        listing=listing_out(s, listing),
        match=MatchResult(score=result.match_score, notes=result.match_notes,
                          hidden_reason=result.hidden_reason) if result else None,
        risk=RiskReport.model_validate(result.risk) if result and result.risk else None,
        images=images, price_history=[PricePoint(seen_at=x.seen_at, price=x.price) for x in snaps],
        market=MarketOut(**market_row.model_dump()) if market_row else None,
        seller=seller_detail(s, seller) if seller else None,
        first_seen=listing.first_seen, removed_at=listing.removed_at)


@router.get("/sellers/{platform}/{seller_id}", response_model=SellerDetail)
def get_seller(platform: str, seller_id: str, s: Session = Depends(get_session)) -> SellerDetail:
    seller = s.get(Seller, f"{platform}:{seller_id}")
    if not seller:
        raise HTTPException(404, "seller not found")
    return seller_detail(s, seller)


@router.get("/market", response_model=MarketOut)
async def get_market(item: str, refresh: bool = False, s: Session = Depends(get_session)) -> MarketOut:
    """Median, p25, p75, sample size and source for an item ("rtx 3090" or a canonical name)."""
    market = await market_mod.get_market(s, regex_parser.parse(item), refresh=refresh)
    if market is None:
        raise HTTPException(
            404, f"no market data for “{item}” (need at least {market_mod.MIN_SAMPLE} comparable listings)")
    return market
