"""Fill in what search results leave out: description, seller profile, image hashes."""

from datetime import timedelta

import structlog
from sqlmodel import Session, select

from sift.adapters.base import AdapterError, MarketplaceAdapter
from sift.db.models import Listing, ListingImage, Seller, utcnow
from sift.history.snapshots import snapshot_listing, snapshot_seller, update_text_signature
from sift.pipeline.images import hash_image, load_image
from sift.pipeline.normalize import upsert_listing, upsert_seller

log = structlog.get_logger()
DETAIL_TTL = timedelta(hours=6)
SELLER_TTL = timedelta(hours=24)


async def hash_images(s: Session, listing_id: str) -> None:
    for img in s.exec(select(ListingImage).where(ListingImage.listing_id == listing_id,
                                                 ListingImage.phash == None)).all():  # noqa: E711
        data = await load_image(img.url)
        if not data:
            continue
        try:
            info = hash_image(data)
        except Exception as e:  # corrupt or unsupported image: skip it, keep the listing
            log.warning("image_hash_failed", url=img.url, error=str(e))
            continue
        img.phash, img.dhash, img.width, img.height = info.phash, info.dhash, info.width, info.height
        s.add(img)
        s.commit()  # never hold a SQLite write lock across an await


async def enrich(s: Session, adapter: MarketplaceAdapter, listing: Listing) -> list[str]:
    """Returns a list of things that could not be fetched (shown as 'partial data' evidence)."""
    now, gaps = utcnow(), []
    if listing.detail_fetched_at is None or now - listing.detail_fetched_at > DETAIL_TTL:
        try:
            upsert_listing(s, await adapter.get_detail(listing.native_id))
            listing.detail_fetched_at = now
            s.commit()
        except AdapterError as e:
            gaps.append(f"detail page: {e}")
    if listing.seller_id:
        seller = s.get(Seller, listing.seller_id)
        if seller is None or seller.fetched_at is None or now - seller.fetched_at > SELLER_TTL:
            try:
                seller = upsert_seller(s, await adapter.get_seller(listing.seller_id.split(":", 1)[1]))
                seller.fetched_at = now
            except AdapterError as e:
                gaps.append(f"seller page: {e}")
        if seller:
            snapshot_seller(s, seller)
    s.commit()
    await hash_images(s, listing.id)
    update_text_signature(s, listing)
    snapshot_listing(s, listing)
    s.commit()
    return gaps
