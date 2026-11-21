"""Signals only our own snapshots can produce: reposts, relist price drops, rating jumps, velocity."""

from datetime import timedelta

from sqlmodel import col, func, select

from sift.db.models import Listing, ListingSnapshot, SellerSnapshot, utcnow
from sift.history.snapshots import title_hash
from sift.risk.context import Ctx
from sift.risk.signals.images import reused_images


def _max_price(ctx: Ctx, listing_id: str) -> float | None:
    return ctx.s.exec(select(func.max(ListingSnapshot.price)).where(ListingSnapshot.listing_id == listing_id)).one()


def history_signals(ctx: Ctx) -> None:
    listing, now = ctx.listing, utcnow()

    # Same item that used to be listed by another account and has since disappeared.
    gone = [(n, other) for n, _, other in reused_images(ctx) if other.removed_at is not None]
    if gone:
        n, other = gone[0]
        days = max((now - other.removed_at).days, 0) if other.removed_at else 0
        ctx.add("history_reposted_new_seller", "Reposted under a new account",
                f"“{other.title}” with the same photos was listed by a different account and removed "
                f"{days} day{'s' if days != 1 else ''} ago", source="history")

    # Same seller deleted a listing and posted it again.
    if listing.seller_id:
        mine = {i.phash for i in ctx.images if i.phash}
        olds = ctx.s.exec(select(Listing).where(Listing.seller_id == listing.seller_id, Listing.id != listing.id,
                                                col(Listing.removed_at).is_not(None))).all()
        for old in olds:
            snaps = ctx.s.exec(select(ListingSnapshot).where(ListingSnapshot.listing_id == old.id)).all()
            same_photos = bool(mine & {h for sn in snaps for h in sn.image_hashes})
            if not same_photos and title_hash(old.title) != title_hash(listing.title):
                continue
            ctx.add("history_delete_repost", "Deleted and reposted",
                    f"the same seller removed “{old.title}” and listed it again as a new post", source="history")
            peak = max((sn.price for sn in snaps if sn.price), default=None)
            if peak and listing.price and listing.price < peak * ctx.t("relist_drop_ratio"):
                ctx.add("price_drop_after_relist", "Big price drop after relisting",
                        f"was ${peak:,.0f} before it was deleted, now ${listing.price:,.0f} "
                        f"({1 - listing.price / peak:.0%} lower)", source="history")
            break

    peak = _max_price(ctx, listing.id)
    if peak and listing.price and listing.price < peak:
        ctx.add("price_dropped", "Price reduced since we first saw it",
                f"${peak:,.0f} → ${listing.price:,.0f}", source="history")

    seller = ctx.seller
    if seller is None:
        return
    month_ago = now - timedelta(days=30)
    earliest = ctx.s.exec(select(SellerSnapshot).where(SellerSnapshot.seller_id == seller.id,
                                                       SellerSnapshot.seen_at >= month_ago)
                          .order_by(col(SellerSnapshot.seen_at))).first()
    if earliest and earliest.rating_count is not None and seller.rating_count:
        before, after = earliest.rating_count, seller.rating_count
        if after >= max(before, 1) * ctx.t("rating_jump_factor") and after - before >= 20:
            days = max((now - earliest.seen_at).days, 1)
            ctx.add("history_rating_jump", "Ratings jumped suspiciously fast",
                    f"{before} → {after} ratings in {days} days", source="history")

    recent = ctx.s.exec(select(func.count()).select_from(Listing).where(
        Listing.seller_id == seller.id, Listing.first_seen >= now - timedelta(days=7))).one()
    if recent >= ctx.t("velocity_listings"):
        ctx.add("history_listing_velocity", "Unusually many new listings",
                f"{recent} new listings from this seller in the last 7 days", source="history")
