from sift.risk.context import Ctx


def price_signals(ctx: Ctx) -> None:
    price, m = ctx.listing.price, ctx.market
    if not price or m is None or m.median <= 0:
        return
    ratio = price / m.median
    detail = f"${price:,.0f} is {ratio:.0%} of the ${m.median:,.0f} market median (n={m.n}, {m.source})"
    if ratio < ctx.t("price_high_ratio"):
        ctx.add("price_far_below_market", "Priced far below market", detail)
    elif ratio < ctx.t("price_med_ratio"):
        ctx.add("price_below_market", "Priced well below market", detail)
    elif m.p25 <= price <= m.p75:
        ctx.add("price_in_market_range", "Price is in the normal market range",
                f"${price:,.0f} sits between ${m.p25:,.0f} and ${m.p75:,.0f} (middle half of {m.n} listings)")


def round_price_signal(ctx: Ctx) -> None:
    """Only meaningful next to other warnings, so the engine calls this last."""
    price = ctx.listing.price
    if not price or price < 100 or price % 50:
        return
    others = [s for s in ctx.signals if s.severity in ("med", "high", "critical") and s.family != "price"]
    if others:
        ctx.add("price_too_round", "Suspiciously round price alongside other warnings",
                f"${price:,.0f} flat, together with: {others[0].title.lower()}")
