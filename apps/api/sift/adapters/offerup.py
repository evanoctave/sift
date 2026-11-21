"""OfferUp. No public API, so pages are loaded in a browser and their embedded JSON is parsed.

Limits worth knowing: only the first results page is read (about 45 listings); the search location
is whatever OfferUp infers for this machine (it geolocates by IP), because the site takes latitude
and longitude rather than a place name and Sift does not geocode.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any
from urllib.parse import urlencode

from sift.adapters import offerup_selectors as sel
from sift.adapters.base import AdapterHealth, Blocked, ParseError, RawListing, RawSeller
from sift.adapters.browser import pool
from sift.adapters.http import RateLimiter, cache_get, cache_key, cache_put
from sift.config import get_settings
from sift.query.schema import StructuredQuery

PageProps = dict[str, Any]


def search_url(q: StructuredQuery) -> str:
    params: dict[str, str] = {sel.PARAM_QUERY: q.text}
    if q.min_price is not None:
        params[sel.PARAM_PRICE_MIN] = f"{q.min_price:g}"
    if q.max_price is not None:
        params[sel.PARAM_PRICE_MAX] = f"{q.max_price:g}"
    if q.radius_miles:
        params[sel.PARAM_RADIUS] = str(next((r for r in sel.RADIUS_STEPS if r >= q.radius_miles), sel.RADIUS_STEPS[-1]))
    if q.condition and len(q.condition) == 1:  # one value is verified; several are filtered on our side
        params[sel.PARAM_CONDITION] = sel.CONDITION_PARAM[q.condition[0]]
    return f"{sel.SEARCH_URL}?{urlencode(params)}"


def _iso(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


def _num(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def parse_search(props: PageProps) -> list[RawListing]:
    try:
        tiles = props[sel.SEARCH_RESPONSE][sel.TILES]
    except (KeyError, TypeError) as e:
        raise ParseError(f"OfferUp search page has no {sel.SEARCH_RESPONSE}.{sel.TILES} (site changed?)") from e
    out = []
    for tile in tiles:
        item = tile.get("listing") if tile.get("tileType") == sel.TILE_TYPE_LISTING else None  # skip ad tiles
        if not item or not item.get("listingId") or not item.get("title"):
            continue
        flags = item.get("flags") or []
        image = (item.get("image") or {}).get("url")
        out.append(RawListing(
            platform="offerup", id=item["listingId"], title=item["title"], price=_num(item.get("price")),
            url=sel.ITEM_URL.format(listing_id=item["listingId"]), image_urls=[image] if image else [],
            location=item.get("locationName"), shipping=any("SHIP" in f for f in flags) if flags else None,
            condition=(item.get("conditionText") or "").lower() or None))
    return out


def _seller(user_id: str, profile: dict[str, Any], listings: list[dict[str, Any]] | None) -> RawSeller:
    rating = profile.get("ratingSummary") or {}
    badges = (["TruYou"] if profile.get("isTruyouVerified") else []) + [
        b["label"] for b in profile.get("badges") or [] if b.get("label")]
    if profile.get("isBusinessAccount"):
        badges.append("Business account")
    active = [x for x in listings or [] if x.get("state") == sel.STATE_LISTED]
    joined = _iso(profile.get("dateJoined"))
    return RawSeller(
        platform="offerup", id=str(user_id), name=profile.get("name"), joined=joined.date() if joined else None,
        rating=_num(rating.get("average")) if rating.get("count") else None,
        rating_count=int(rating["count"]) if rating.get("count") is not None else None, badges=badges,
        active_listings=len(active) if listings is not None else None,
        location=profile.get("publicLocationName"), url=sel.SELLER_URL.format(user_id=user_id),
        other_titles=[x["title"] for x in active if x.get("title")][:60])


def _root(props: PageProps) -> tuple[dict[str, Any], dict[str, Any]]:
    try:
        state = props[sel.APOLLO]
        return state, state[sel.ROOT]
    except (KeyError, TypeError) as e:
        raise ParseError(f"OfferUp page has no {sel.APOLLO}.{sel.ROOT} (site changed?)") from e


def _user_listings(root: dict[str, Any]) -> list[dict[str, Any]] | None:
    key = next((k for k in root if k.startswith(sel.USER_LISTINGS_PREFIX)), None)
    return (root[key] or {}).get("listings") if key else None


def parse_item(props: PageProps) -> RawListing:
    state, root = _root(props)
    key = next((k for k in root if k.startswith(sel.LISTING_PREFIX)), None)
    item = root.get(key) if key else None
    if not item or not item.get("listingId"):
        raise ParseError("OfferUp item page has no listing (removed, or the site changed)")
    photos = [(p.get("detailFull") or p.get("detail") or p.get("list") or {}).get("url")
              for p in item.get("photos") or []]
    where = item.get("locationDetails") or {}
    ship = item.get("fulfillmentDetails") or {}
    owner_id = str(item.get("ownerId") or "")
    owner = state.get((item.get("owner") or {}).get("__ref", "")) or {}
    try:
        condition = sel.CONDITION_CODE.get(int(item.get("condition")))
    except (TypeError, ValueError):
        condition = None
    return RawListing(
        platform="offerup", id=item["listingId"], title=item.get("title") or "", price=_num(item.get("price")),
        url=sel.ITEM_URL.format(listing_id=item["listingId"]), image_urls=[u for u in photos if u],
        location=where.get("locationName"), distance_miles=_num((item.get("distance") or {}).get("value")),
        posted_at=_iso(item.get("postDate")), condition=condition,
        shipping=bool(ship.get("shippingEnabled")) if ship else None, description=item.get("description") or "",
        seller_id=owner_id or None,
        seller=_seller(owner_id, owner["profile"], _user_listings(root)) if owner.get("profile") and owner_id else None)


def parse_seller(props: PageProps, user_id: str) -> RawSeller:
    state, root = _root(props)
    profile = state.get(f"{sel.PROFILE_PREFIX}{user_id}") or next(
        (v for k, v in state.items() if k.startswith(sel.PROFILE_PREFIX)), None)
    if not profile:
        raise ParseError("OfferUp profile page has no UserProfile (removed, or the site changed)")
    return _seller(user_id, profile, _user_listings(root))


class OfferUpAdapter:
    platform: Any = "offerup"

    def __init__(self) -> None:
        self.st = get_settings()
        self.limiter = RateLimiter(self.st.offerup_rate_per_s)
        self._sellers: dict[str, RawSeller] = {}
        self._nav = asyncio.Lock()  # one page, one navigation at a time
        self.last_error: str | None = None

    async def _props(self, url: str) -> PageProps:
        """pageProps of an OfferUp page, from the cache or a (rate-limited) browser navigation."""
        try:
            props = await self._load(url)
        except Exception as e:
            self.last_error = str(e)
            raise
        self.last_error = None
        return props

    async def _load(self, url: str) -> PageProps:
        key = cache_key("offerup", url)
        if (hit := cache_get(key)) is not None:
            return json.loads(hit)  # type: ignore[no-any-return]
        async with self._nav:
            await self.limiter.wait()
            page = await pool.page("offerup")
            try:
                resp = await page.goto(url, wait_until="domcontentloaded", timeout=45_000)
                raw = await page.evaluate(sel.NEXT_DATA_JS)
                status = resp.status if resp else 0
                body = "" if raw else (await page.content()).lower()
            except Exception as e:
                raise ParseError(f"could not load OfferUp ({type(e).__name__}: {str(e)[:120]})") from e
        if status in (403, 429) or (not raw and any(h in body for h in sel.BLOCK_HINTS)):
            raise Blocked(
                f"OfferUp is showing a bot check or block page (HTTP {status}). Sift does not work around these")
        if status == 404:
            raise ParseError("OfferUp says this page no longer exists")
        if not raw:
            raise ParseError(f"OfferUp page has no embedded data (HTTP {status}); the site may have changed")
        try:
            props: PageProps = json.loads(raw)["props"]["pageProps"]
        except (ValueError, KeyError, TypeError) as e:
            raise ParseError("OfferUp embedded data is not in the expected shape") from e
        cache_put(key, json.dumps(props), self.st.cache_ttl_s)
        return props

    async def search(self, q: StructuredQuery) -> AsyncIterator[RawListing]:
        if not q.text:
            return
        for raw in parse_search(await self._props(search_url(q))):
            yield raw

    async def get_detail(self, listing_id: str) -> RawListing:
        raw = parse_item(await self._props(sel.ITEM_URL.format(listing_id=listing_id)))
        if raw.seller:  # the item page already carries the seller: no second page load needed
            self._sellers[raw.seller.id] = raw.seller
        return raw

    async def get_seller(self, seller_ref: str) -> RawSeller:
        if seller_ref in self._sellers:
            return self._sellers[seller_ref]
        return parse_seller(await self._props(sel.SELLER_URL.format(user_id=seller_ref)), seller_ref)

    async def healthcheck(self) -> AdapterHealth:
        """Cheap on purpose: does not hit OfferUp. A real failure shows up as 'degraded' on the next search."""
        try:
            import playwright  # noqa: F401
        except ImportError:
            return AdapterHealth(platform="offerup", status="not_configured", detail="Playwright is not installed")
        if self.last_error:
            return AdapterHealth(platform="offerup", status="degraded",
                                 detail=f"last request failed: {self.last_error}")
        return AdapterHealth(platform="offerup", status="ok",
                             detail=f"browser adapter, at most one page every {1 / self.st.offerup_rate_per_s:g}s")
