"""Photo signals: reuse across sellers, stock images, too few photos, screenshots."""

from datetime import datetime
from functools import lru_cache

from sqlmodel import col, select

from sift.config import PKG_DIR
from sift.db.models import Listing, ListingImage
from sift.pipeline.images import hash_image, same_image
from sift.risk.context import Ctx

STOCK_DIR = PKG_DIR / "risk" / "stock_images"  # drop manufacturer / press images in here


@lru_cache(maxsize=1)
def _stock_hashes(dir_mtime: float) -> list[tuple[str, str, str]]:
    out = []
    for path in sorted(STOCK_DIR.glob("*")):
        if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
            info = hash_image(path.read_bytes())
            out.append((path.name, info.phash, info.dhash))
    return out


def stock_hashes() -> list[tuple[str, str, str]]:
    return _stock_hashes(STOCK_DIR.stat().st_mtime) if STOCK_DIR.is_dir() else []


def reused_images(ctx: Ctx) -> list[tuple[int, ListingImage, Listing]]:
    """(photo number, the other image row, the other listing) for photos seen under a different seller."""
    mine = [(i, img) for i, img in enumerate(ctx.images, 1) if img.phash]
    if not mine:
        return []
    # ponytail: linear scan of every stored hash; move to a BK-tree or pgvector bit index past ~200k images.
    others = ctx.s.exec(select(ListingImage).where(ListingImage.listing_id != ctx.listing.id,
                                                   col(ListingImage.phash).is_not(None))).all()
    found: list[tuple[int, ListingImage, Listing]] = []
    seen: set[str] = set()
    for n, img in mine:
        for other in others:
            if other.listing_id in seen or not same_image(img.phash, img.dhash, other.phash, other.dhash):
                continue
            listing = ctx.s.get(Listing, other.listing_id)
            if listing is None or (listing.seller_id and listing.seller_id == ctx.listing.seller_id):
                continue
            seen.add(other.listing_id)
            found.append((n, other, listing))
    return found


def _posted(listing: Listing) -> datetime:
    return listing.posted_at or listing.first_seen


def image_signals(ctx: Ctx) -> None:
    if ctx.listing.detail_fetched_at is not None:
        if not ctx.images:
            ctx.add("image_none", "No photos", "the listing has no photos at all")
        elif len(ctx.images) == 1:
            ctx.add("image_few", "Only one photo", "1 photo; genuine sellers usually show several angles")

    # Two accounts, one photo: the listing that appeared first is treated as the original and only the
    # later one is penalised, otherwise every victim of photo theft would be flagged alongside the thief.
    mine_at = _posted(ctx.listing)
    reused = reused_images(ctx)
    crossed = [(n, other) for n, _, other in reused if ctx.likely_cross_post(other)]
    earlier = [(n, other) for n, _, other in reused if _posted(other) < mine_at and not ctx.likely_cross_post(other)]
    if crossed:
        n, other = crossed[0]
        ctx.add("image_cross_posted", "Also listed on another platform",
                f"photo {n} matches “{other.title}” on {other.platform} at a similar price "
                f"(${other.price:,.0f}); probably the same seller listing in two places")
    if earlier:
        n, other = earlier[0]
        more = f" (+{len(earlier) - 1} more listings)" if len(earlier) > 1 else ""
        ctx.add("image_reused_other_seller", "Same photo used by a different seller",
                f"photo {n} was already in “{other.title}” on {other.platform}, "
                f"posted earlier by another account{more}")
    elif reused and not crossed:
        n, _, other = reused[0]
        ctx.add("image_copied_by_newer", "This listing's photo was reused by a newer listing",
                f"photo {n} appears again in “{other.title}” on {other.platform}, posted later by another account")

    stock = stock_hashes()
    stock_hits = [(i, name) for i, img in enumerate(ctx.images, 1) for name, p, d in stock
                  if same_image(img.phash, img.dhash, p, d)]
    if stock_hits:
        all_stock = len({i for i, _ in stock_hits}) == len(ctx.images)
        ctx.add("image_stock", "Stock / press image" + (", no photo of the actual unit" if all_stock else ""),
                f"photo {stock_hits[0][0]} matches manufacturer image {stock_hits[0][1]}")

    for i, img in enumerate(ctx.images, 1):
        if img.width and img.height and img.height / img.width >= 1.9:
            ctx.add("image_screenshot", "Photo looks like a phone screenshot of another listing",
                    f"photo {i} is {img.width}×{img.height} (phone-screen proportions), not a camera photo")
            break
