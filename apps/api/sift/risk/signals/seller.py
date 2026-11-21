"""Seller signals. Inputs are strictly what the marketplace shows on its own listing and seller pages.

Nothing here (or anywhere in Sift) tries to work out who the person behind an account is.
"""

import re
from collections import Counter

from sqlmodel import col, select

from sift.db.models import Listing
from sift.risk.context import Ctx
from sift.risk.validators import detect

UNITS_RE = re.compile(r"\b(\d{1,3})\s*(?:units?|available|in\s+stock|pcs|pieces|of\s+these)\b", re.I)
STATE_RE = re.compile(r",\s*([A-Z]{2})\b")
TRUST_BADGES = {
    "top rated seller": "eBay Top Rated Seller", "top rated plus": "eBay Top Rated Plus listing",
    "truyou": "OfferUp TruYou verified", "highly rated": "Highly rated on Marketplace",
    "ebay refurbished": "eBay Refurbished programme",
}


def seller_signals(ctx: Ctx) -> None:
    seller, listing = ctx.seller, ctx.listing
    if seller is None or seller.fetched_at is None:
        if listing.detail_fetched_at is not None:
            ctx.add("seller_unknown", "Seller profile unavailable", "the platform did not return a seller profile")
        if seller is None:
            return

    age = ctx.account_age_days
    new = age is not None and age < ctx.t("new_account_days")
    if new and ctx.high_value:
        ctx.add("seller_new_account_high_value", "Brand-new account selling a high-value item",
                f"account is {age} day{'s' if age != 1 else ''} old (joined {seller.joined}); "
                f"item is worth ${max(listing.price or 0, ctx.market.median if ctx.market else 0):,.0f}")
    elif new:
        ctx.add("seller_new_account", "New account", f"account is {age} days old (joined {seller.joined})")

    count = seller.rating_count
    if count == 0:
        ctx.add("seller_no_feedback", "No feedback yet", "0 ratings on the platform")
    if seller.feedback_pct is not None and seller.feedback_pct < 95:
        ctx.add("seller_low_feedback", "Low feedback score",
                f"{seller.feedback_pct:.1f}% positive over {count or 0} ratings (most sellers are above 98%)")
    elif seller.rating is not None and seller.rating < 4.0 and (count or 0) >= 3:
        ctx.add("seller_low_feedback", "Low rating", f"{seller.rating:.1f}★ over {count} ratings")

    # Many units of the same high-value item: a reseller at best, a scam farm at worst.
    _, mine = detect(listing.title)
    shown = list(seller.other_titles)
    if listing.title in shown:
        shown.remove(listing.title)  # the platform's list of their listings includes this one
    ours = ctx.s.exec(select(Listing.title).where(Listing.seller_id == seller.id, Listing.id != listing.id,
                                                  col(Listing.removed_at).is_(None))).all()
    # the two sources overlap, so take the larger count rather than the sum
    same = max(sum(1 for t in titles if mine and detect(t)[1] == mine) for titles in (shown, ours))
    stated = UNITS_RE.search(ctx.text)
    units = max(same + 1, int(stated.group(1)) if stated else 0)
    if ctx.high_value and units >= ctx.t("many_units") and not _established(ctx):
        how = f"listing says “{stated.group(0)}”" if stated and int(stated.group(1)) >= same + 1 \
            else f"{same} other listings of the same item from this seller"
        ctx.add("seller_many_same_item", "Many units of the same high-value item", how)

    cats = Counter(c for c in (detect(t)[0] or _loose_category(t) for t in seller.other_titles) if c)
    young = age is not None and age < 2 * ctx.t("new_account_days")
    if young and (seller.active_listings or 0) >= ctx.t("spread_listings") and len(cats) >= 3:
        ctx.add("seller_category_spread", "New account with a large, scattered inventory",
                f"{seller.active_listings} active listings on a {age}-day-old account: "
                + ", ".join(f"{n} {c}s" for c, n in cats.most_common(4)))

    if listing.platform == "facebook" and seller.location and listing.location:
        a, b = STATE_RE.search(seller.location), STATE_RE.search(listing.location)
        if a and b and a.group(1) != b.group(1):
            ctx.add("seller_location_mismatch", "Seller is not where the listing says",
                    f"listing is in {listing.location}, the seller's profile says {seller.location}")

    if _established(ctx):
        score = f"{seller.feedback_pct:.1f}% positive" if seller.feedback_pct else f"{seller.rating:.1f}★"
        ctx.add("seller_established", "Established seller",
                f"member for {(age or 0) // 365} years, {score} over {count or 0:,} ratings")
    badges = [TRUST_BADGES[b.lower()] for b in seller.badges if b.lower() in TRUST_BADGES]
    if badges:
        ctx.add("seller_verified", "Verified seller", ", ".join(badges))


def _established(ctx: Ctx) -> bool:
    seller, age = ctx.seller, ctx.account_age_days
    return bool(seller and age is not None and age >= ctx.t("established_days") and (seller.rating_count or 0) >= 20
                and ((seller.feedback_pct or 0) >= 98 or (seller.rating or 0) >= 4.5))


def _loose_category(title: str) -> str | None:
    t = title.lower()
    return "phone" if re.search(r"\biphone\b|\bgalaxy\b|\bpixel\b", t) else None
