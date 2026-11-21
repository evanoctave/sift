"""Raw adapter output -> canonical DB rows."""

from sqlmodel import Session, select

from sift.adapters.base import RawListing, RawSeller
from sift.db.models import Listing, ListingImage, Seller, utcnow
from sift.risk.validators import detect

MAX_IMAGES = 8


def upsert_seller(s: Session, raw: RawSeller) -> Seller:
    sid = f"{raw.platform}:{raw.id}"
    row = s.get(Seller, sid) or Seller(id=sid, platform=raw.platform)
    for k, v in raw.model_dump(exclude={"platform", "id"}).items():
        if v not in (None, []):  # a sparse search-result seller must not wipe a full profile
            setattr(row, k, v)
    row.last_seen = utcnow()
    s.add(row)
    return row


def upsert_listing(s: Session, raw: RawListing) -> Listing:
    lid = f"{raw.platform}:{raw.id}"
    row = s.get(Listing, lid) or Listing(id=lid, platform=raw.platform, native_id=raw.id, title=raw.title)
    for k in ("title", "price", "currency", "url", "condition", "location", "distance_miles",
              "shipping", "posted_at", "description"):
        v = getattr(raw, k)
        if v not in (None, ""):
            setattr(row, k, v)
    seller_ref = raw.seller.id if raw.seller else raw.seller_id
    if seller_ref:
        row.seller_id = f"{raw.platform}:{seller_ref}"
    if raw.seller:
        upsert_seller(s, raw.seller)
    row.category = detect(row.title)[0]
    row.last_seen = utcnow()
    row.removed_at = None
    s.add(row)

    known = set(s.exec(select(ListingImage.url).where(ListingImage.listing_id == lid)).all())
    for url in raw.image_urls[:MAX_IMAGES]:
        if url not in known:
            known.add(url)
            s.add(ListingImage(listing_id=lid, url=url))
    return row
