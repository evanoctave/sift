"""eBay adapter against saved fixtures and a scripted HTTP transport. Never touches api.ebay.com."""

import json
from pathlib import Path
from urllib.parse import parse_qs, unquote

import httpx
import pytest

from sift import adapters
from sift.adapters.base import AdapterError, NotConfigured
from sift.adapters.ebay import EbayAdapter, build_params, parse_item
from sift.adapters.http import RateLimiter, strip_html
from sift.config import get_settings
from sift.query.schema import StructuredQuery

FIX = Path(__file__).parent / "fixtures" / "ebay"
SEARCH = json.loads((FIX / "search.json").read_text(encoding="utf-8"))
ITEM = json.loads((FIX / "item.json").read_text(encoding="utf-8"))
Q = StructuredQuery(keywords=["rtx", "3090"], max_price=700, condition=["used", "refurb"])


@pytest.fixture
def ebay(monkeypatch):
    """A configured adapter whose API calls are answered from `api` (default: the search fixture)."""
    monkeypatch.setenv("EBAY_CLIENT_ID", "id")
    monkeypatch.setenv("EBAY_CLIENT_SECRET", "secret")
    monkeypatch.setenv("EBAY_RATE_PER_S", "1000")
    get_settings.cache_clear()
    calls: list[httpx.Request] = []
    api: list[httpx.Response] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path.endswith("/oauth2/token"):
            return httpx.Response(200, json={"access_token": f"tok{len(calls)}", "expires_in": 7200})
        return api.pop(0) if api else httpx.Response(200, json=SEARCH)

    adapter = EbayAdapter(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return adapter, calls, api


def test_parses_search_fixture():
    rows = [parse_item(i) for i in SEARCH["itemSummaries"]]
    first = rows[0]
    assert (first.id, first.price, first.condition) == ("v1|256000000001|0", 749.0, "used")
    assert first.location == "Irvine, California" and len(first.image_urls) == 2 and first.shipping is True
    assert first.posted_at.year == 2026 and first.url == "https://www.ebay.com/itm/256000000001"
    assert first.seller.id == "techvault_oc" and first.seller.rating_count == 12840
    assert first.seller.feedback_pct == 99.6 and first.seller.badges == ["Top Rated Plus"]
    assert [r.condition for r in rows] == ["used", "used", "refurb", "parts"]
    assert rows[2].seller.badges == ["Top Rated Plus", "eBay Refurbished"] and rows[3].distance_miles == 38.2


def test_parses_item_fixture_and_strips_html():
    d = parse_item(ITEM)
    assert "Selling my RTX 3090 Founders Edition." in d.description and "Zelle accepted." in d.description
    assert "alert(1)" not in d.description and "color:red" not in d.description and "<" not in d.description
    assert "Memory Size: 24 GB" in d.description and "&amp;" not in d.description
    assert strip_html("<p>a</p><p>b &lt; c</p>") == "a\nb < c"


def test_unexpected_shape_is_a_typed_error():
    with pytest.raises(AdapterError, match="unexpected eBay item shape"):
        parse_item({"title": "no id"})


def test_filters_follow_ebay_syntax():
    f = build_params(Q, "92831")["filter"]
    assert "price:[..700],priceCurrency:USD" in f and "itemLocationCountry:US" in f
    assert "conditionIds:{2750|3000|4000|5000|6000|2000|2010|2020|2030|2500}" in f
    assert "buyingOptions:{FIXED_PRICE|BEST_OFFER}" in f
    pickup = build_params(StructuredQuery(keywords=["ps5"], pickup_only=True, radius_miles=25, min_price=100), "92831")
    assert ("deliveryOptions:{SELLER_ARRANGED_LOCAL_PICKUP},pickupCountry:US,pickupPostalCode:92831,"
            "pickupRadius:25,pickupRadiusUnit:mi") in pickup["filter"]
    assert "price:[100..],priceCurrency:USD" in pickup["filter"] and "itemLocationCountry" not in pickup["filter"]


async def test_search_sends_token_and_headers_then_caches(ebay):
    adapter, calls, _ = ebay
    rows = [r async for r in adapter.search(Q)]
    assert len(rows) == 4
    token, search = calls
    assert token.headers["authorization"].startswith("Basic ") and b"grant_type=client_credentials" in token.content
    assert search.headers["authorization"] == "Bearer tok1" and search.headers["x-ebay-c-marketplace-id"] == "EBAY_US"
    assert unquote(search.headers["x-ebay-c-enduserctx"]) == "contextualLocation=country=US,zip=92831"
    assert parse_qs(search.url.query.decode())["q"] == ["rtx 3090"]
    assert len([r async for r in adapter.search(Q)]) == 4 and len(calls) == 2  # second run: served from cache
    assert (await adapter.get_seller("techvault_oc")).feedback_pct == 99.6  # remembered from the search


async def test_expired_token_is_refreshed_once(ebay):
    adapter, calls, api = ebay
    api += [httpx.Response(401, json={"errors": []}), httpx.Response(200, json=ITEM)]
    detail = await adapter.get_detail("v1|256000000001|0")
    assert detail.description and [c.url.path.rsplit("/", 1)[-1] for c in calls].count("token") == 2
    assert calls[-1].headers["authorization"] == "Bearer tok3"


async def _noop() -> None:
    return None


async def test_transient_errors_are_retried_and_hard_ones_are_typed(ebay, monkeypatch):
    monkeypatch.setattr("sift.adapters.http.asyncio.sleep", lambda *_: _noop())
    adapter, calls, api = ebay
    api += [httpx.Response(503), httpx.Response(429), httpx.Response(200, json=SEARCH)]
    assert len([r async for r in adapter.search(Q)]) == 4
    api += [httpx.Response(403)]
    with pytest.raises(AdapterError, match="refused the request"):
        await adapter.get_detail("nope")


async def test_not_configured_and_registry(monkeypatch):
    with pytest.raises(NotConfigured):
        [r async for r in EbayAdapter().search(Q)]
    health = await EbayAdapter().healthcheck()
    assert health.status == "not_configured" and "EBAY_CLIENT_ID" in health.detail
    monkeypatch.setenv("ADAPTER_MODE", "live")
    get_settings.cache_clear()
    adapters._instances.clear()
    assert isinstance(adapters.get_adapter("ebay"), EbayAdapter)


async def test_live_search_without_keys_degrades_only_ebay(monkeypatch, session):
    """ADAPTER_MODE=live with no eBay keys: eBay reports an error, the search still completes."""
    from sift.adapters.mock import MockAdapter
    from sift.pipeline.orchestrator import search_events

    monkeypatch.setenv("ADAPTER_MODE", "live")
    get_settings.cache_clear()
    adapters._instances.clear()
    adapters._instances["live:offerup"] = MockAdapter("offerup")
    adapters._instances["live:facebook"] = MockAdapter("facebook")
    events = [(n, p) async for n, p in search_events(StructuredQuery(keywords=["rtx", "3090"], category_hint="gpu"))]
    errors = {p.platform: p.message for n, p in events if n == "platform_error"}
    assert list(errors) == ["ebay"] and "EBAY_CLIENT_ID" in errors["ebay"]
    done = events[-1][1]
    assert done.total == 20 and done.market and done.market.source == "this search, all platforms"


async def test_rate_limiter_spaces_requests(monkeypatch):
    slept: list[float] = []

    async def fake_sleep(d: float) -> None:
        slept.append(d)

    monkeypatch.setattr("sift.adapters.http.asyncio.sleep", fake_sleep)
    limiter = RateLimiter(0.25)  # the Facebook budget: one request every 4 seconds
    for _ in range(3):
        await limiter.wait()
    assert len(slept) == 2 and 3.9 < slept[0] <= 4.0 and 7.9 < slept[1] <= 8.0
