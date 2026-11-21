from collections.abc import Callable

from sift.adapters.base import MarketplaceAdapter
from sift.adapters.ebay import EbayAdapter
from sift.adapters.facebook import FacebookAdapter
from sift.adapters.mock import MockAdapter
from sift.adapters.offerup import OfferUpAdapter
from sift.config import get_settings
from sift.query.schema import PLATFORMS

# Real adapters register themselves here as they are implemented; they are long-lived singletons
# so each keeps one rate limiter (and, for browser-based ones, one browser context).
LIVE: dict[str, Callable[[], MarketplaceAdapter]] = {
    "ebay": EbayAdapter, "offerup": OfferUpAdapter, "facebook": FacebookAdapter}
_instances: dict[str, MarketplaceAdapter] = {}


def get_adapter(platform: str) -> MarketplaceAdapter:
    mode = get_settings().adapter_mode
    key = f"{mode}:{platform}"
    if key not in _instances:
        if mode == "live" and platform in LIVE:
            _instances[key] = LIVE[platform]()
        else:
            _instances[key] = MockAdapter(platform, fail=mode == "live")
    return _instances[key]


def get_adapters(platforms: list[str] | None = None) -> list[MarketplaceAdapter]:
    return [get_adapter(p) for p in PLATFORMS if not platforms or p in platforms]
