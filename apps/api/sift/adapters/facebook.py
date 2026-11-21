"""Facebook Marketplace through your own logged-in browser profile (`make fb-login`).

There is no public API. Pages are loaded in a persistent Chromium profile, at most one every four
seconds, and the embedded JSON is parsed. If Facebook logs the session out, shows a checkpoint or
a CAPTCHA, the adapter reports "degraded" and tells you to log in again. It never tries to get
past those.

Limits: first results page only; the search area is whatever location your Marketplace is set to;
a seller's other listings and location are not read (that needs the profile page, not yet captured).
"""

import asyncio
import json
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

from sift.adapters import facebook_selectors as sel
from sift.adapters.base import AdapterHealth, Blocked, NotConfigured, ParseError, RawListing, RawSeller
from sift.adapters.browser import pool
from sift.adapters.http import RateLimiter, cache_get, cache_key, cache_put
from sift.config import get_settings
from sift.query.schema import StructuredQuery

Blobs = list[Any]
RELOGIN = "Run `make fb-login` and sign in again."


def search_url(q: StructuredQuery) -> str:
    params: dict[str, str] = {sel.PARAM_QUERY: q.text}
    if q.min_price is not None:
        params[sel.PARAM_MIN_PRICE] = f"{q.min_price:g}"
    if q.max_price is not None:
        params[sel.PARAM_MAX_PRICE] = f"{q.max_price:g}"
    if q.radius_miles:
        params[sel.PARAM_RADIUS_KM] = str(round(q.radius_miles * sel.KM_PER_MILE))
    if q.condition == ["new"]:
        params[sel.PARAM_CONDITION] = "new"
    if q.pickup_only:
        params[sel.PARAM_DELIVERY] = sel.DELIVERY_PICKUP
    params["exact"] = "false"
    return f"{sel.SEARCH_URL}?{urlencode(params)}"


def find_all(node: Any, key: str) -> Iterator[Any]:
    """Every non-empty value stored under `key` anywhere in a JSON tree (iterative, breadth-first)."""
    queue = [node]
    while queue:
        cur = queue.pop(0)
        if isinstance(cur, dict):
            if cur.get(key) not in (None, [], {}):
                yield cur[key]
            queue.extend(cur.values())
        elif isinstance(cur, list):
            queue.extend(cur)


def find_key(node: Any, key: str) -> Any:
    return next(find_all(node, key), None)


def find_listing(blobs: Blobs) -> dict[str, Any] | None:
    """The page embeds several partial copies of the listing; the full one has a title and a price."""
    for page in find_all(blobs, sel.DETAILS_PAGE):
        item = page.get("target") if isinstance(page, dict) else None
        if isinstance(item, dict) and item.get("id") and item.get(sel.TITLE) and item.get("listing_price"):
            return item
    return None


def _price(node: dict[str, Any] | None) -> float | None:
    try:
        return float((node or {})["amount"])
    except (KeyError, TypeError, ValueError):
        return None


def _when(ts: Any) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(ts), UTC)
    except (TypeError, ValueError, OSError):
        return None


def _place(location: dict[str, Any] | None) -> str | None:
    geo = (location or {}).get("reverse_geocode") or {}
    return ", ".join(x for x in (geo.get("city"), geo.get("state")) if x) or None


def _shipping(types: list[str] | None, offered: Any = None) -> bool | None:
    if offered is not None:
        return bool(offered)
    return any("SHIP" in t for t in types) if types else None


def _seller(d: dict[str, Any] | None) -> RawSeller | None:
    ref = (d or {}).get("user_id") or (d or {}).get("id")
    if not d or not ref:
        return None
    stats = (d.get("marketplace_ratings_stats_by_role_v2") or {}).get("seller_stats") or {}
    count = stats.get("five_star_total_rating_count_by_role")
    joined = _when(d.get("join_time"))
    badges = ["Verified"] if d.get("marketplace_should_display_verified_badge") else []
    return RawSeller(
        platform="facebook", id=str(ref), name=d.get("name"), joined=joined.date() if joined else None,
        rating=float(stats["five_star_ratings_average"]) if count and stats.get("five_star_ratings_average") else None,
        rating_count=int(count) if count is not None else None, badges=badges,
        url=sel.SELLER_URL.format(user_id=ref))


def parse_search(blobs: Blobs) -> list[RawListing]:
    search = find_key(blobs, sel.SEARCH)
    if not isinstance(search, dict) or "feed_units" not in search:
        raise ParseError(f"Facebook search page has no {sel.SEARCH}.feed_units (site changed?)")
    out = []
    for edge in (search["feed_units"] or {}).get("edges") or []:
        item = (edge.get("node") or {}).get("listing")
        if not item or not item.get("id") or not item.get(sel.TITLE):
            continue  # ads and other feed units
        if item.get("is_sold") or item.get("is_hidden") or item.get("is_pending"):
            continue
        photo = ((item.get("primary_listing_photo") or {}).get("image") or {}).get("uri")
        seller = item.get(sel.SELLER) or {}
        out.append(RawListing(
            platform="facebook", id=str(item["id"]), title=item[sel.TITLE], price=_price(item.get("listing_price")),
            url=sel.ITEM_URL.format(listing_id=item["id"]), image_urls=[photo] if photo else [],
            location=_place(item.get("location")), posted_at=_when(item.get("creation_time")),
            shipping=_shipping(item.get("delivery_types")), seller=_seller(seller)))
    return out


def parse_item(blobs: Blobs) -> RawListing:
    item = find_listing(blobs)
    if item is None:
        raise ParseError("Facebook item page has no listing (sold, removed, or the site changed)")
    photos = [((p or {}).get("image") or {}).get("uri") for p in find_key(blobs, sel.PHOTOS) or []]
    attrs = {a.get("attribute_name"): a.get("value") for a in item.get("attribute_data") or []}
    seller = _seller(item.get(sel.SELLER))
    place = ((item.get("location_text") or {}).get("text")) or _place(item.get("location"))
    return RawListing(
        platform="facebook", id=str(item["id"]), title=item[sel.TITLE], price=_price(item.get("listing_price")),
        currency=(item.get("listing_price") or {}).get("currency") or "USD",
        url=sel.ITEM_URL.format(listing_id=item["id"]), image_urls=[u for u in photos if u], location=place,
        posted_at=_when(item.get("creation_time")), condition=sel.CONDITION.get(str(attrs.get("Condition"))),
        shipping=_shipping(item.get("delivery_types"), item.get("is_shipping_offered")),
        description=((item.get(sel.DESCRIPTION) or {}).get("text")) or "", seller=seller,
        seller_id=seller.id if seller else None)


class FacebookAdapter:
    platform: Any = "facebook"

    def __init__(self) -> None:
        self.st = get_settings()
        self.limiter = RateLimiter(self.st.facebook_rate_per_s)
        self._sellers: dict[str, RawSeller] = {}
        self._nav = asyncio.Lock()
        self.last_error: str | None = None

    def _has_profile(self) -> bool:
        d = self.st.fb_profile_dir
        return d.is_dir() and any(d.iterdir())

    async def _blobs(self, url: str, keys: list[str]) -> Blobs:
        try:
            blobs = await self._load(url, keys)
        except Exception as e:
            self.last_error = str(e)
            raise
        self.last_error = None
        return blobs

    async def _load(self, url: str, keys: list[str]) -> Blobs:
        if not self._has_profile():
            raise NotConfigured("Facebook needs a logged-in browser profile. Run `make fb-login` once.")
        key = cache_key("facebook", url)
        if (hit := cache_get(key)) is not None:
            return json.loads(hit)  # type: ignore[no-any-return]
        async with self._nav:
            await self.limiter.wait()
            page = await pool.page("facebook", self.st.fb_profile_dir)
            try:
                resp = await page.goto(url, wait_until="domcontentloaded", timeout=60_000)
                cookies = await page.context.cookies(sel.COOKIE_DOMAIN)
                raw = await page.evaluate(sel.BLOBS_JS, keys)
                final, status = page.url, (resp.status if resp else 0)
            except Exception as e:
                raise ParseError(f"could not load Facebook ({type(e).__name__}: {str(e)[:120]})") from e
        if not any(c.get("name") == sel.LOGIN_COOKIE for c in cookies):
            raise Blocked(f"Facebook is not logged in (the session expired or was logged out). {RELOGIN}")
        if any(h in final for h in sel.WALL_URL_HINTS):
            raise Blocked(
                f"Facebook redirected to a login or checkpoint page. {RELOGIN} Sift does not work around these")
        if status in (403, 429):
            raise Blocked(f"Facebook refused the request (HTTP {status}). Wait a while before searching again")
        blobs = []
        for text in raw or []:
            try:
                blobs.append(json.loads(text))
            except ValueError:
                continue
        if not blobs:
            raise ParseError(
                f"Facebook page has no embedded Marketplace data (HTTP {status}); the site may have changed")
        cache_put(key, json.dumps(blobs), self.st.cache_ttl_s)
        return blobs

    async def search(self, q: StructuredQuery) -> AsyncIterator[RawListing]:
        if not q.text:
            return
        for raw in parse_search(await self._blobs(search_url(q), [sel.SEARCH])):
            yield raw

    async def get_detail(self, listing_id: str) -> RawListing:
        raw = parse_item(await self._blobs(sel.ITEM_URL.format(listing_id=listing_id), [sel.DETAILS_PAGE, sel.PHOTOS]))
        if raw.seller:
            self._sellers[raw.seller.id] = raw.seller
        return raw

    async def get_seller(self, seller_ref: str) -> RawSeller:
        if seller_ref in self._sellers:
            return self._sellers[seller_ref]
        raise ParseError("Facebook seller details come with the item page")

    async def healthcheck(self) -> AdapterHealth:
        """Does not hit Facebook: reports the profile state and the outcome of the last real request."""
        if not self._has_profile():
            return AdapterHealth(platform="facebook", status="not_configured",
                                 detail="No logged-in browser profile yet. Run `make fb-login` once.")
        if self.last_error:
            return AdapterHealth(platform="facebook", status="degraded", detail=self.last_error)
        every = 1 / self.st.facebook_rate_per_s
        return AdapterHealth(platform="facebook", status="ok",
                             detail=f"logged-in profile found, at most one page every {every:g}s")
