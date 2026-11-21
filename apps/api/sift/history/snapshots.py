"""Our own scan history: one snapshot per listing/seller whenever something we track changed."""

import hashlib
import re
from datetime import datetime

from datasketch import MinHash
from sqlmodel import Session, col, select

from sift.db.models import (
    Listing,
    ListingImage,
    ListingSnapshot,
    Seller,
    SellerSnapshot,
    TextSignature,
    utcnow,
)

NUM_PERM = 64
MIN_WORDS = 12  # shorter descriptions ("works, no lowballs") match each other by accident


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def title_hash(title: str) -> str:
    return hashlib.sha1(" ".join(words(title)).encode()).hexdigest()[:16]


def minhash(text: str) -> list[int] | None:
    w = words(text)
    if len(w) < MIN_WORDS:
        return None
    m = MinHash(num_perm=NUM_PERM)
    for i in range(len(w) - 2):
        m.update(" ".join(w[i : i + 3]).encode())
    return [int(v) for v in m.hashvalues]


def jaccard(a: list[int], b: list[int]) -> float:
    return sum(x == y for x, y in zip(a, b, strict=False)) / NUM_PERM


def update_text_signature(s: Session, listing: Listing) -> None:
    sig = minhash(listing.description or "")
    if sig is None:
        return
    row = s.get(TextSignature, listing.id) or TextSignature(listing_id=listing.id)
    row.seller_id, row.minhash = listing.seller_id, sig
    s.add(row)


def snapshot_listing(s: Session, listing: Listing, at: datetime | None = None) -> None:
    hashes = sorted(h for h in s.exec(
        select(ListingImage.phash).where(ListingImage.listing_id == listing.id)).all() if h)
    last = s.exec(select(ListingSnapshot).where(ListingSnapshot.listing_id == listing.id)
                  .order_by(col(ListingSnapshot.seen_at).desc())).first()
    th = title_hash(listing.title)
    if at is None and last and (last.price, last.title_hash, last.image_hashes) == (listing.price, th, hashes):
        return
    s.add(ListingSnapshot(listing_id=listing.id, seen_at=at or utcnow(), price=listing.price,
                          title_hash=th, image_hashes=hashes))


def snapshot_seller(s: Session, seller: Seller, at: datetime | None = None) -> None:
    last = s.exec(select(SellerSnapshot).where(SellerSnapshot.seller_id == seller.id)
                  .order_by(col(SellerSnapshot.seen_at).desc())).first()
    cur = (seller.rating, seller.rating_count, seller.active_listings)
    if at is None and last and (last.rating, last.rating_count, last.active_listings) == cur:
        return
    s.add(SellerSnapshot(seller_id=seller.id, seen_at=at or utcnow(), rating=seller.rating,
                         rating_count=seller.rating_count, active_listings=seller.active_listings))
