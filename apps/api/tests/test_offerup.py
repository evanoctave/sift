"""OfferUp parsers against anonymised fixtures captured from the real site. No network, no browser."""

import json
from pathlib import Path

import pytest

from sift.adapters import offerup
from sift.adapters.base import Blocked, ParseError
from sift.adapters.offerup import OfferUpAdapter, parse_item, parse_search, parse_seller, search_url
from sift.query.schema import StructuredQuery

FIX = Path(__file__).parent / "fixtures" / "offerup"


def load(name: str) -> dict:
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def test_search_url_uses_the_verified_parameters():
    q = StructuredQuery(keywords=["rtx", "3090"], min_price=300, max_price=700, radius_miles=25, condition=["new"])
    assert search_url(q) == "https://offerup.com/search?q=rtx+3090&price_min=300&price_max=700&radius=30&condition=NEW"
    # the radius snaps up to a value the site's slider offers; two conditions are filtered on our side instead
    wide = search_url(StructuredQuery(keywords=["ps5"], radius_miles=200, condition=["new", "used"]))
    assert wide == "https://offerup.com/search?q=ps5&radius=80"


def test_parse_search_skips_ads_and_reads_listing_tiles():
    rows = parse_search(load("search"))
    assert len(rows) == 12 and all(r.platform == "offerup" for r in rows)
    first = rows[0]
    assert first.title.startswith("ASUS TUF Gaming NVIDIA GeForce RTX 3090") and first.price == 1800.0
    assert first.location == "Glendale, CA" and first.shipping is False
    assert first.url == f"https://offerup.com/item/detail/{first.id}" and first.image_urls[0].startswith("https://")
    assert first.description is None and first.seller is None  # search tiles carry neither


def test_parse_item_includes_description_photos_and_the_seller():
    d = parse_item(load("item"))
    assert d.title.startswith("ASUS TUF Gaming") and d.price == 1800.0 and d.condition == "used"
    assert d.description.startswith("The box is also available.") and len(d.image_urls) == 5
    assert d.location == "Glendale, CA" and d.distance_miles == pytest.approx(24.69) and d.shipping is False
    assert d.posted_at.isoformat().startswith("2026-11-18T16:30:56")
    s = d.seller
    assert s.id == d.seller_id == "10000001" and s.name == "Sample S." and str(s.joined) == "2018-12-29"
    assert (s.rating, s.rating_count, s.badges) == (5.0, 2, ["TruYou"])
    assert s.active_listings == 1 and s.other_titles[0].startswith("ASUS TUF") and s.location == "Glendale, CA"


def test_parse_seller_page_adds_the_confirmation_badges():
    s = parse_seller(load("seller"), "10000001")
    assert s.badges == ["TruYou", "Confirmed phone", "Confirmed Facebook", "Confirmed email"]
    assert s.rating_count == 2 and s.active_listings == 1 and s.url == "https://offerup.com/p/10000001"


def test_changed_page_shapes_raise_typed_errors():
    with pytest.raises(ParseError, match="searchFeedResponse"):
        parse_search({"somethingElse": {}})
    with pytest.raises(ParseError, match="no listing"):
        parse_item({"initialApolloState": {"ROOT_QUERY": {}}})
    with pytest.raises(ParseError, match="initialApolloState"):
        parse_seller({}, "1")


class FakeResponse:
    def __init__(self, status: int) -> None:
        self.status = status


class FakePage:
    """Stands in for a Playwright page: returns canned __NEXT_DATA__ per URL."""

    def __init__(self, pages: dict[str, tuple[int, str | None, str]]) -> None:
        self.pages, self.visited, self.current = pages, [], ""

    async def goto(self, url: str, **_: object) -> FakeResponse:
        self.visited.append(url)
        self.current = url
        return FakeResponse(self.pages[url][0])

    async def evaluate(self, _: str) -> str | None:
        return self.pages[self.current][1]

    async def content(self) -> str:
        return self.pages[self.current][2]


@pytest.fixture
def adapter(monkeypatch):
    monkeypatch.setenv("OFFERUP_RATE_PER_S", "1000")
    from sift.config import get_settings

    get_settings.cache_clear()
    q = StructuredQuery(keywords=["rtx", "3090"])
    item_id = parse_search(load("search"))[0].id
    wrap = lambda name: json.dumps({"props": {"pageProps": load(name)}})  # noqa: E731
    page = FakePage({
        search_url(q): (200, wrap("search"), ""),
        f"https://offerup.com/item/detail/{item_id}": (200, wrap("item"), ""),
        "https://offerup.com/search?q=blocked": (200, None, "<html>Please verify you are human (captcha)</html>"),
        "https://offerup.com/search?q=limited": (429, None, ""),
        "https://offerup.com/item/detail/gone": (404, None, "<html>not found</html>"),
        "https://offerup.com/search?q=changed": (200, None, "<html>new site</html>"),
    })

    async def fake_page(key: str, profile_dir: object = None) -> FakePage:
        return page

    monkeypatch.setattr(offerup.pool, "page", fake_page)
    return OfferUpAdapter(), page, q, item_id


async def test_adapter_search_detail_seller_with_one_page_load_per_listing(adapter):
    a, page, q, item_id = adapter
    rows = [r async for r in a.search(q)]
    assert len(rows) == 12
    detail = await a.get_detail(item_id)
    seller = await a.get_seller(detail.seller_id)  # came with the item page: no extra navigation
    assert seller.name == "Sample S." and len(page.visited) == 2
    assert len([r async for r in a.search(q)]) == 12 and len(page.visited) == 2  # cached


async def test_adapter_reports_blocks_and_site_changes_without_working_around_them(adapter):
    a, page, _, _ = adapter
    for text, error, match in [("blocked", Blocked, "bot check"), ("limited", Blocked, "HTTP 429"),
                               ("changed", ParseError, "no embedded data")]:
        with pytest.raises(error, match=match):
            [r async for r in a.search(StructuredQuery(keywords=[text]))]
    with pytest.raises(ParseError, match="no longer exists"):
        await a.get_detail("gone")
    health = await a.healthcheck()
    assert health.status == "degraded" and "no longer exists" in health.detail
