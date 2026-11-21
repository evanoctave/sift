"""Cross-listing matching on content only (photos and description text), plus removal tracking.

This never compares who the sellers are. Two listings are "the same item" when they share a photo
or have near-identical descriptions; that is all that is looked at.
"""

from sqlmodel import Session, col, select

from sift.db.models import Listing, ListingImage, Search, SearchResult, TextSignature, utcnow
from sift.history.snapshots import jaccard
from sift.pipeline.images import same_image
from sift.query.schema import StructuredQuery

TEXT_SAME = 0.8


def duplicates_of(s: Session, listing_id: str, among: set[str] | None = None) -> set[str]:
    """Ids of other listings showing the same item. `among` restricts the search to those ids."""
    found: set[str] = set()
    mine = s.exec(select(ListingImage).where(ListingImage.listing_id == listing_id,
                                             col(ListingImage.phash).is_not(None))).all()
    if mine:
        stmt = select(ListingImage).where(ListingImage.listing_id != listing_id, col(ListingImage.phash).is_not(None))
        if among is not None:
            stmt = stmt.where(col(ListingImage.listing_id).in_(among))
        for other in s.exec(stmt).all():
            if other.listing_id not in found and any(
                    same_image(m.phash, m.dhash, other.phash, other.dhash) for m in mine):
                found.add(other.listing_id)
    sig = s.get(TextSignature, listing_id)
    if sig:
        stmt2 = select(TextSignature).where(TextSignature.listing_id != listing_id)
        if among is not None:
            stmt2 = stmt2.where(col(TextSignature.listing_id).in_(among))
        for row in s.exec(stmt2).all():
            if jaccard(sig.minhash, row.minhash) >= TEXT_SAME:
                found.add(row.listing_id)
    return found


def clusters(s: Session, listing_ids: list[str]) -> list[list[str]]:
    """Groups the given listings so that each group is one item, however many times it was posted."""
    pool, groups, placed = set(listing_ids), [], set()
    for lid in listing_ids:
        if lid in placed:
            continue
        group, frontier = [lid], [lid]
        placed.add(lid)
        while frontier:  # follow chains: A matches B by photo, B matches C by text
            for dup in sorted(duplicates_of(s, frontier.pop(), pool) - placed):
                placed.add(dup)
                group.append(dup)
                frontier.append(dup)
        groups.append(group)
    return groups


def mark_removed(s: Session, platform: str, q: StructuredQuery, seen_ids: set[str], complete: bool) -> int:
    """Listings an earlier identical search returned on this platform that are gone now get `removed_at`.

    Only when `complete`: if the platform truncated its results, a missing listing may simply have
    fallen off the first page. That makes this most useful for watchlists, which repeat one query.
    """
    if not complete:
        return 0
    same = q.model_dump()
    earlier = [x.id for x in s.exec(select(Search).order_by(col(Search.created_at).desc()).limit(60)).all()
               if x.query == same]
    if not earlier:
        return 0
    known = s.exec(select(SearchResult.listing_id).where(col(SearchResult.search_id).in_(earlier))).all()
    gone = {lid for lid in known if lid.startswith(f"{platform}:")} - seen_ids
    n = 0
    for lid in gone:
        row = s.get(Listing, lid)
        if row and row.removed_at is None:
            row.removed_at = utcnow()
            s.add(row)
            n += 1
    s.commit()
    return n
