"""Dataset-backed adapter. Stands in for any platform when ADAPTER_MODE=mock."""

import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

from sift.adapters.base import AdapterHealth, NotConfigured, RawListing, RawSeller
from sift.config import get_settings
from sift.db.models import utcnow
from sift.mock_data.dataset import LISTINGS, SELLERS
from sift.pipeline.images import MOCK_PREFIX
from sift.query.schema import StructuredQuery

CATEGORY_WORDS = {
    "gpu": {"rtx", "gtx", "gpu", "3090", "3080", "4090", "graphics", "nvidia", "radeon"},
    "laptop": {"macbook", "laptop", "mbp", "m3", "m2", "thinkpad"},
    "console": {"ps5", "playstation", "xbox", "console", "switch"},
}


def image_url(name: str) -> str:
    return f"{MOCK_PREFIX}{name.replace('~re', '-re')}.jpg"


def to_seller(platform: str, key: str) -> RawSeller:
    d = dict(SELLERS[key])
    joined = utcnow().date() - timedelta(days=d.pop("joined_days"))
    url = f"https://example.invalid/{platform}/user/{key}"
    return RawSeller(platform=platform, id=key, joined=joined, url=url, **d)


def to_listing(d: dict[str, Any], detail: bool) -> RawListing:
    return RawListing(
        platform=d["platform"], id=d["id"], title=d["title"], price=d["price"],
        url=f"https://example.invalid/{d['platform']}/item/{d['id']}",
        image_urls=[image_url(n) for n in (d["images"] if detail else d["images"][:1])],
        location=d["location"], distance_miles=d["distance"],
        posted_at=utcnow() - timedelta(hours=d["hours_ago"]), condition=d["condition"],
        shipping=d["shipping"], seller_id=d["seller"],
        description=d["description"] if detail else None,  # like real search results: no description
    )


class MockAdapter:
    def __init__(self, platform: str, fail: bool = False) -> None:
        self.platform: Any = platform
        self.fail = fail

    def _matches(self, d: dict[str, Any], q: StructuredQuery) -> bool:
        if d["platform"] != self.platform:
            return False
        if q.max_price is not None and d["price"] > q.max_price:
            return False
        if q.min_price is not None and d["price"] < q.min_price:
            return False
        if q.radius_miles is not None and d["distance"] is not None and d["distance"] > q.radius_miles \
                and not (d["shipping"] and not q.pickup_only):
            return False
        tokens = {t.lower() for k in q.keywords for t in k.split()}
        cat = q.category_hint or next((c for c, ws in CATEGORY_WORDS.items() if tokens & ws), None)
        if cat:
            return bool(d["category"] == cat)
        title = d["title"].lower()
        return any(t in title for t in tokens)

    async def search(self, q: StructuredQuery) -> AsyncIterator[RawListing]:
        if self.fail:
            raise NotConfigured(f"{self.platform} mock set to fail")
        delay = get_settings().mock_delay_ms / 1000
        for d in LISTINGS:
            if self._matches(d, q):
                await asyncio.sleep(delay)
                yield to_listing(d, detail=False)

    async def get_detail(self, listing_id: str) -> RawListing:
        return to_listing(next(d for d in LISTINGS if d["id"] == listing_id and d["platform"] == self.platform), True)

    async def get_seller(self, seller_ref: str) -> RawSeller:
        return to_seller(self.platform, seller_ref)

    async def healthcheck(self) -> AdapterHealth:
        return AdapterHealth(platform=self.platform, status="ok", detail="mock dataset", mock=True)
