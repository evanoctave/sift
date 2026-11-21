"""Facebook Marketplace parsers against anonymised fixtures captured from the real site. No network."""

import json
from pathlib import Path

import pytest

from sift.adapters import facebook
from sift.adapters.base import Blocked, NotConfigured, ParseError
from sift.adapters.facebook import FacebookAdapter, parse_item, parse_search, search_url
from sift.config import get_settings
from sift.query.schema import StructuredQuery

FIX = Path(__file__).parent / "fixtures" / "facebook"


def load(name: str) -> list:
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def test_search_url_uses_the_verified_parameters():
    q = StructuredQuery(keywords=["rtx", "3090"], min_price=300, max_price=700, radius_miles=10, condition=["new"],
                        pickup_only=True)
    assert search_url(q) == ("https://www.facebook.com/marketplace/search/?query=rtx+3090&minPrice=300&maxPrice=700"
                             "&radius=16&itemCondition=new&deliveryMethod=local_pick_up&exact=false")
    plain = search_url(StructuredQuery(keywords=["ps5"], condition=["used", "refurb"]))
    assert plain == "https://www.facebook.com/marketplace/search/?query=ps5&exact=false"  # filtered on our side


def test_parse_search():
    rows = parse_search(load("search"))
    assert len(rows) == 10 and all(r.platform == "facebook" and r.id.isdigit() for r in rows)
    first = rows[0]
    assert first.title == "NVIDIA GeForce RTX 4 SLOT NVLINK BRIDGE for 3090 Cards - Space Gray" and first.price == 900.0
    assert first.location == "Fremont, CA" and first.shipping is False and first.posted_at.year == 2026
    assert first.url == f"https://www.facebook.com/marketplace/item/{first.id}/" and len(first.image_urls) == 1
    assert first.seller.name == "Sample Seller" and first.seller.id and first.description is None


def test_parse_item_has_description_photos_condition_and_seller():
    d = parse_item(load("item"))
    assert d.title.startswith("NVIDIA GeForce RTX 4 SLOT NVLINK BRIDGE") and d.price == 900.0 and d.currency == "USD"
    assert "Zelle" in d.description and d.condition == "used" and d.shipping is False and d.location == "Fremont, CA"
    assert len(d.image_urls) >= 1 and all(u.startswith("https://") for u in d.image_urls)
    s = d.seller
    assert s.id == d.seller_id and s.name == "Sample Seller" and str(s.joined) == "2012-07-31"
    assert (s.rating, s.rating_count, s.badges) == (5.0, 2, [])


def test_sold_and_non_listing_units_are_skipped_and_bad_shapes_are_typed():
    blobs = load("search")
    edges = facebook.find_key(blobs, "marketplace_search")["feed_units"]["edges"]
    edges[0]["node"]["listing"]["is_sold"] = True
    edges[1]["node"] = {"__typename": "MarketplaceFeedAdStory"}
    assert len(parse_search(blobs)) == 8
    with pytest.raises(ParseError, match="feed_units"):
        parse_search([{"something": "else"}])
    with pytest.raises(ParseError, match="no listing"):
        parse_item([{"marketplace_product_details_page": {"target": None}}])


class FakeContext:
    def __init__(self, logged_in: bool) -> None:
        self.logged_in = logged_in

    async def cookies(self, _: str) -> list[dict]:
        return [{"name": "c_user", "value": "1"}] if self.logged_in else [{"name": "datr", "value": "x"}]


class FakePage:
    def __init__(self, pages: dict[str, tuple[int, list[str], str | None]], logged_in: bool = True) -> None:
        self.pages, self.visited, self.url = pages, [], ""
        self.context = FakeContext(logged_in)

    async def goto(self, url: str, **_: object):
        self.visited.append(url)
        status, _, redirect = self.pages[url]
        self.url = redirect or url
        self._current = url
        return type("Resp", (), {"status": status})()

    async def evaluate(self, _: str, __: object = None) -> list[str]:
        return self.pages[self._current][1]


@pytest.fixture
def fb(monkeypatch, tmp_path):
    profile = tmp_path / "fb-profile"
    profile.mkdir()
    (profile / "Cookies").write_text("x")
    monkeypatch.setenv("FB_PROFILE_DIR", str(profile))
    monkeypatch.setenv("FACEBOOK_RATE_PER_S", "1000")
    get_settings.cache_clear()
    q = StructuredQuery(keywords=["rtx", "3090"])
    item_id = parse_search(load("search"))[0].id
    pages = {
        search_url(q): (200, [json.dumps(b) for b in load("search")], None),
        f"https://www.facebook.com/marketplace/item/{item_id}/": (200, [json.dumps(b) for b in load("item")], None),
        search_url(StructuredQuery(keywords=["wall"])): (200, [], "https://www.facebook.com/login/?next=marketplace"),
        search_url(StructuredQuery(keywords=["empty"])): (200, [], None),
        search_url(StructuredQuery(keywords=["limited"])): (429, [], None),
        search_url(StructuredQuery(keywords=["fresh"])): (200, [json.dumps(b) for b in load("search")], None),
    }
    state = {"page": FakePage(pages)}

    async def fake_page(key: str, profile_dir: object = None) -> FakePage:
        assert key == "facebook" and profile_dir == profile  # always the persistent, logged-in profile
        return state["page"]

    monkeypatch.setattr(facebook.pool, "page", fake_page)
    return FacebookAdapter(), state, q, item_id, pages


async def test_adapter_search_and_detail(fb):
    a, state, q, item_id, _ = fb
    assert len([r async for r in a.search(q)]) == 10
    detail = await a.get_detail(item_id)
    assert (await a.get_seller(detail.seller_id)).name == "Sample Seller"
    assert len(state["page"].visited) == 2 and (await a.healthcheck()).status == "ok"
    assert len([r async for r in a.search(q)]) == 10 and len(state["page"].visited) == 2  # cached


async def test_login_walls_logouts_and_blocks_degrade_with_instructions(fb):
    a, state, q, _, pages = fb
    with pytest.raises(Blocked, match="login or checkpoint"):
        [r async for r in a.search(StructuredQuery(keywords=["wall"]))]
    with pytest.raises(Blocked, match="HTTP 429"):
        [r async for r in a.search(StructuredQuery(keywords=["limited"]))]
    with pytest.raises(ParseError, match="no embedded Marketplace data"):
        [r async for r in a.search(StructuredQuery(keywords=["empty"]))]
    state["page"] = FakePage(pages, logged_in=False)
    with pytest.raises(Blocked, match="make fb-login"):
        [r async for r in a.search(StructuredQuery(keywords=["fresh"]))]
    health = await a.healthcheck()
    assert health.status == "degraded" and "make fb-login" in health.detail


async def test_without_a_profile_it_is_not_configured_and_never_opens_a_browser(monkeypatch, tmp_path):
    monkeypatch.setenv("FB_PROFILE_DIR", str(tmp_path / "missing"))
    get_settings.cache_clear()

    async def boom(*_: object, **__: object) -> None:
        raise AssertionError("browser must not start without a profile")

    monkeypatch.setattr(facebook.pool, "page", boom)
    a = FacebookAdapter()
    with pytest.raises(NotConfigured, match="make fb-login"):
        [r async for r in a.search(StructuredQuery(keywords=["ps5"]))]
    assert (await a.healthcheck()).status == "not_configured"
