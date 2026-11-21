"""eBay via the official Browse API (OAuth client-credentials grant). No scraping.

Field names follow eBay's published OpenAPI spec for buy/browse/v1 (ItemSummary, Item, Seller).
The Browse API exposes a seller's username, feedback score and feedback percentage only; it has
no account registration date and no separate seller endpoint, so those are what we store.
Sold prices are not available here: the Marketplace Insights API is limited to approved partners.
"""

import base64
import json
import re
import time
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any
from urllib.parse import quote

import httpx

from sift.adapters.base import AdapterHealth, NotConfigured, ParseError, RawListing, RawSeller
from sift.adapters.http import RateLimiter, cache_get, cache_key, cache_put, explain, strip_html, with_retry
from sift.config import get_settings
from sift.query.schema import StructuredQuery

API = "https://api.ebay.com/buy/browse/v1"
TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
SCOPE = "https://api.ebay.com/oauth/api_scope"
PAGE = 50
MAX_RESULTS = 100
# https://developer.ebay.com/devzone/finding/callref/enums/conditionIdList.html
CONDITION_IDS = {"new": "1000|1500|1750", "refurb": "2000|2010|2020|2030|2500", "used": "2750|3000|4000|5000|6000",
                 "parts": "7000"}


def condition_of(condition_id: str | None, label: str | None) -> str | None:
    try:
        n = int(condition_id or "")
    except ValueError:
        return (label or "").lower() or None
    return "new" if n < 2000 else "refurb" if n < 2750 else "parts" if n >= 7000 else "used"


def build_params(q: StructuredQuery, zip_code: str, offset: int = 0) -> dict[str, str]:
    filters = ["buyingOptions:{FIXED_PRICE|BEST_OFFER}"]  # auctions' current bids are not asking prices
    if q.min_price is not None or q.max_price is not None:
        lo = f"{q.min_price:g}" if q.min_price is not None else ""
        hi = f"{q.max_price:g}" if q.max_price is not None else ""
        filters.append(f"price:[{lo}..{hi}],priceCurrency:USD")
    if q.condition:
        filters.append("conditionIds:{" + "|".join(CONDITION_IDS[c] for c in q.condition) + "}")
    if q.pickup_only:  # the four pickup filters must be sent together
        filters.append(f"deliveryOptions:{{SELLER_ARRANGED_LOCAL_PICKUP}},pickupCountry:US,pickupPostalCode:{zip_code},"
                       f"pickupRadius:{q.radius_miles or 30},pickupRadiusUnit:mi")
    else:
        filters.append("itemLocationCountry:US")
    return {"q": q.text, "limit": str(PAGE), "offset": str(offset), "filter": ",".join(filters)}


def _seller(d: dict[str, Any] | None, top_rated: bool = False, programs: list[str] | None = None) -> RawSeller | None:
    if not d or not d.get("username"):
        return None
    pct = d.get("feedbackPercentage")
    badges = (["Top Rated Plus"] if top_rated else []) + (
        ["eBay Refurbished"] if "EBAY_REFURBISHED" in (programs or []) else [])
    return RawSeller(platform="ebay", id=d["username"], name=d["username"], rating_count=d.get("feedbackScore"),
                     feedback_pct=float(pct) if pct not in (None, "") else None, badges=badges,
                     url=f"https://www.ebay.com/usr/{quote(d['username'])}")


def parse_item(d: dict[str, Any]) -> RawListing:
    """Works for both ItemSummary (search) and Item (getItem); they share these field names."""
    try:
        price = d.get("price") or d.get("currentBidPrice") or {}
        loc = d.get("itemLocation") or {}
        place = ", ".join(x for x in (loc.get("city"), loc.get("stateOrProvince")) if x) or loc.get("postalCode")
        candidates = [d.get("image") or {}, *(d.get("additionalImages") or [])]
        images = [i["imageUrl"] for i in candidates if i.get("imageUrl")]
        distance = (d.get("distanceFromPickupLocation") or {}).get("value")
        created = d.get("itemCreationDate")
        aspects = "\n".join(f"{a['name']}: {a['value']}" for a in d.get("localizedAspects") or [] if a.get("value"))
        description = strip_html(d["description"]) if d.get("description") else d.get("shortDescription")
        if description and aspects:
            description = f"{description}\n{aspects}"
        return RawListing(
            platform="ebay", id=d["itemId"], title=d["title"],
            price=float(price["value"]) if price.get("value") is not None else None,
            currency=price.get("currency") or "USD", url=d.get("itemWebUrl") or "", image_urls=images,
            location=place, distance_miles=float(distance) if distance is not None else None,
            posted_at=datetime.fromisoformat(created.replace("Z", "+00:00")) if created else None,
            condition=condition_of(d.get("conditionId"), d.get("condition")), shipping=bool(d.get("shippingOptions")),
            description=description or aspects or None,
            seller=_seller(d.get("seller"), bool(d.get("topRatedBuyingExperience")), d.get("qualifiedPrograms")))
    except (KeyError, TypeError, ValueError) as e:
        raise ParseError(f"unexpected eBay item shape: {e!r}") from e


class EbayAdapter:
    platform: Any = "ebay"

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self.st = get_settings()
        self.client = client or httpx.AsyncClient(timeout=20)
        self.limiter = RateLimiter(self.st.ebay_rate_per_s)
        self._token: tuple[str, float] | None = None
        self._sellers: dict[str, RawSeller] = {}

    def _require_keys(self) -> None:
        if not (self.st.ebay_client_id and self.st.ebay_client_secret):
            raise NotConfigured("eBay API keys are not set (EBAY_CLIENT_ID / EBAY_CLIENT_SECRET)")

    async def _access_token(self, force: bool = False) -> str:
        self._require_keys()
        if self._token and not force and self._token[1] > time.monotonic() + 60:
            return self._token[0]
        basic = base64.b64encode(f"{self.st.ebay_client_id}:{self.st.ebay_client_secret}".encode()).decode()

        async def call() -> httpx.Response:
            r = await self.client.post(TOKEN_URL, data={"grant_type": "client_credentials", "scope": SCOPE},
                                       headers={"Authorization": f"Basic {basic}"})
            r.raise_for_status()
            return r

        try:
            data = (await with_retry(call)).json()
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (400, 401):
                raise NotConfigured("eBay rejected the client ID / secret (check the Production keyset)") from e
            raise explain(e, "eBay") from e
        except httpx.TransportError as e:
            raise explain(e, "eBay") from e
        self._token = (data["access_token"], time.monotonic() + float(data.get("expires_in", 7200)))
        return self._token[0]

    def _zip(self, q: StructuredQuery | None = None) -> str:
        m = re.fullmatch(r"\d{5}", (q.location or "").strip()) if q else None
        return m.group(0) if m else self.st.default_zip

    async def _get(self, path: str, params: dict[str, str], zip_code: str) -> dict[str, Any]:
        key = cache_key("ebay", path, params, zip_code, self.st.ebay_marketplace)
        if (hit := cache_get(key)) is not None:
            return json.loads(hit)  # type: ignore[no-any-return]

        async def call() -> httpx.Response:
            await self.limiter.wait()
            headers = {
                "Authorization": f"Bearer {await self._access_token()}",
                "X-EBAY-C-MARKETPLACE-ID": self.st.ebay_marketplace,
                "X-EBAY-C-ENDUSERCTX": "contextualLocation=" + quote(f"country=US,zip={zip_code}", safe=""),
            }
            r = await self.client.get(f"{API}{path}", params=params, headers=headers)
            if r.status_code == 401:  # token expired early: refresh once and repeat
                headers["Authorization"] = f"Bearer {await self._access_token(force=True)}"
                r = await self.client.get(f"{API}{path}", params=params, headers=headers)
            r.raise_for_status()
            return r

        try:
            body = (await with_retry(call)).text
        except (httpx.HTTPStatusError, httpx.TransportError) as e:
            raise explain(e, "eBay") from e
        cache_put(key, body, self.st.cache_ttl_s)
        return json.loads(body)  # type: ignore[no-any-return]

    async def search(self, q: StructuredQuery) -> AsyncIterator[RawListing]:
        self._require_keys()
        if not q.text:
            return
        zip_code, seen = self._zip(q), 0
        for offset in range(0, MAX_RESULTS, PAGE):
            page = await self._get("/item_summary/search", build_params(q, zip_code, offset), zip_code)
            for item in page.get("itemSummaries") or []:
                raw = parse_item(item)
                if raw.seller:
                    self._sellers[raw.seller.id] = raw.seller
                seen += 1
                yield raw
            if not page.get("next") or seen >= int(page.get("total") or 0):
                break

    async def get_detail(self, listing_id: str) -> RawListing:
        raw = parse_item(await self._get(f"/item/{quote(listing_id, safe='')}", {}, self._zip()))
        if raw.seller:
            self._sellers[raw.seller.id] = raw.seller
        return raw

    async def get_seller(self, seller_ref: str) -> RawSeller:
        # The Browse API has no seller endpoint; the seller block arrives with each item.
        if seller_ref in self._sellers:
            return self._sellers[seller_ref]
        raise ParseError("eBay only returns seller details alongside an item")

    async def healthcheck(self) -> AdapterHealth:
        try:
            await self._access_token()
        except NotConfigured as e:
            return AdapterHealth(platform="ebay", status="not_configured", detail=str(e))
        except Exception as e:
            return AdapterHealth(platform="ebay", status="degraded", detail=str(explain(e, "eBay")))
        return AdapterHealth(platform="ebay", status="ok", detail="Browse API token OK")
