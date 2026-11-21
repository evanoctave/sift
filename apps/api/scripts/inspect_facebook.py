"""Discovery step for the Facebook Marketplace adapter. Hits the live site: run by hand, never in CI.

Uses the logged-in profile from `make fb-login` when it exists (otherwise a logged-out browser, which
Facebook limits heavily). Saves the embedded JSON blobs that mention Marketplace data from one search
page, one item page and one seller page to tests/fixtures/facebook/raw/ (gitignored: real people's
names and photos), and prints where the listing data sits so a parser can be written against it.

No CAPTCHA solving, no proxies, no fingerprint changes. A login wall or checkpoint is reported and
the script stops.

    uv run python scripts/inspect_facebook.py "rtx 3090"
"""

import asyncio
import json
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sift.config import get_settings  # noqa: E402

RAW = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "facebook" / "raw"
JSON_SCRIPT = re.compile(r'<script type="application/json"[^>]*>(.*?)</script>', re.S)
WALL_HINTS = ("/login", "checkpoint", "login_form", "you must log in", "log in to continue", "captcha")


def find_paths(node: Any, key: str, path: str = "", out: list[str] | None = None, limit: int = 6) -> list[str]:
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(node, dict):
        for k, v in node.items():
            p = f"{path}.{k}"
            if k == key:
                out.append(p)
            find_paths(v, key, p, out, limit)
    elif isinstance(node, list):
        for i, v in enumerate(node[:40]):
            find_paths(v, key, f"{path}[{i}]", out, limit)
    return out


async def capture(page: Any, url: str, name: str, keys: tuple[str, ...]) -> list[Any]:
    resp = await page.goto(url, wait_until="domcontentloaded", timeout=60_000)
    await page.wait_for_timeout(5000)
    html = await page.content()
    status = resp.status if resp else 0
    blobs = []
    for raw in JSON_SCRIPT.findall(html):
        if any(k in raw for k in keys):
            try:
                blobs.append(json.loads(raw))
            except ValueError:
                continue
    walls = [h for h in WALL_HINTS if h in page.url.lower() or h in html.lower()[:200_000]]
    print(f"{name}: HTTP {status}, {len(html):,} bytes, final URL {page.url}")
    print(f"  JSON blobs mentioning {keys}: {len(blobs)}; wall hints: {walls}")
    (RAW / f"{name}.html").write_text(html, encoding="utf-8")
    if blobs:
        (RAW / f"{name}.blobs.json").write_text(json.dumps(blobs, indent=1), encoding="utf-8")
        for key in keys:
            for i, blob in enumerate(blobs):
                for p in find_paths(blob, key, limit=2):
                    print(f"  blob[{i}]{p[:230]}")
    return blobs


PERSONAL = {"name", "short_name", "tracking", "nfx_story_data", "story_key", "session_id", "logging_unit_id",
            "end_cursor", "latitude", "longitude", "accessibility_caption"}


def _scrub(node: Any, ids: dict[str, str], counter: list[int]) -> Any:
    """Replaces names, ids, photo URLs, coordinates and free text with stand-ins; keeps the structure."""
    if isinstance(node, dict):
        out: dict[str, Any] = {}
        for k, v in node.items():
            if k.startswith("profile_picture") or k.startswith("commerce_profile_picture"):
                continue
            if k in PERSONAL and isinstance(v, (str, int, float)):
                out[k] = "Sample Seller" if k in ("name", "short_name") else None
            elif k == "text" and isinstance(v, str):
                out[k] = ("Fremont, CA" if len(v) < 40 else
                          "Selling my card, works great. Used for gaming only, never overclocked. "
                          "Pickup in Fremont, cash or Zelle.")
            else:
                out[k] = _scrub(v, ids, counter)
        return out
    if isinstance(node, list):
        return [_scrub(v, ids, counter) for v in node]
    if isinstance(node, str):
        if node.startswith("http"):
            if "/marketplace/item/" in node:
                return re.sub(r"\d{8,}", lambda m: ids.setdefault(m.group(0), str(900000000000000 + len(ids))), node)
            counter[0] += 1
            return f"https://scontent.example.invalid/fixture/{counter[0]}.jpg"
        if re.fullmatch(r"\d{12,}", node) or node.startswith("pfbid"):
            return ids.setdefault(node, str(900000000000000 + len(ids)))
        if re.fullmatch(r"\d{12,}:.*", node):
            return None
    return node


def sanitize() -> None:
    """raw/*.blobs.json -> small anonymised fixtures (no real names, ids, photos, coordinates or text)."""
    from sift.adapters.facebook import find_key, find_listing

    search = find_key(json.loads((RAW / "search.blobs.json").read_text(encoding="utf-8")), "marketplace_search")
    search = {"feed_units": {"edges": search["feed_units"]["edges"][:10]}}
    item_blobs = []
    for raw in JSON_SCRIPT.findall((RAW / "item.html").read_text(encoding="utf-8")):
        if "marketplace_product_details_page" in raw or "listing_photos" in raw:
            try:
                item_blobs.append(json.loads(raw))
            except ValueError:
                continue
    target = find_listing(item_blobs)
    assert target is not None, "no full listing found in raw/item.html"
    keep = ("id", "marketplace_listing_title", "listing_price", "redacted_description", "creation_time",
            "location_text", "delivery_types", "is_shipping_offered", "attribute_data", "marketplace_listing_seller",
            "is_sold", "is_pending", "is_live", "renderable_listing_status", "share_uri")
    item = {"marketplace_product_details_page": {"target": {k: target.get(k) for k in keep}},
            "listing_photos": find_key(item_blobs, "listing_photos")}
    ids: dict[str, str] = {}
    counter = [0]
    out = RAW.parent
    for name, data in (("search", {"marketplace_search": search}), ("item", item)):
        clean = _scrub(data, ids, counter)
        (out / f"{name}.json").write_text(json.dumps([clean], indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote anonymised fixtures to {out}")


async def main(query: str) -> None:
    from playwright.async_api import async_playwright

    RAW.mkdir(parents=True, exist_ok=True)
    profile = get_settings().fb_profile_dir
    logged_in = profile.is_dir() and any(profile.iterdir())
    print(f"profile: {profile} ({'found' if logged_in else 'none: running logged out'})")
    async with async_playwright() as pw:
        if logged_in:
            context = await pw.chromium.launch_persistent_context(str(profile), headless=True, locale="en-US")
        else:
            context = await (await pw.chromium.launch(headless=True)).new_context(locale="en-US")
        page = context.pages[0] if context.pages else await context.new_page()
        url = f"https://www.facebook.com/marketplace/search/?query={quote(query)}&maxPrice=900&exact=false"
        blobs = await capture(page, url, "search", ("marketplace_search", "marketplace_listing_title"))
        html = (RAW / "search.html").read_text(encoding="utf-8")
        item = re.search(r"/marketplace/item/(\d+)", html)
        if blobs and item:
            await asyncio.sleep(5)  # stay under one request every four seconds
            await capture(page, f"https://www.facebook.com/marketplace/item/{item.group(1)}/", "item",
                          ("marketplace_listing_title", "redacted_description", "marketplace_listing_seller", "listing_photos"))
            seller = re.search(r"/marketplace/profile/(\d+)", (RAW / "item.html").read_text(encoding="utf-8"))
            if seller:
                await asyncio.sleep(5)
                await capture(page, f"https://www.facebook.com/marketplace/profile/{seller.group(1)}/", "seller",
                              ("marketplace_rating_stats", "join_time", "marketplace_listing_sets"))
            else:
                print("no /marketplace/profile/<id> link on the item page")
        else:
            print("no listing data on the search page; nothing more to capture")
        await context.close()
    if (RAW / "search.blobs.json").is_file() and (RAW / "item.blobs.json").is_file():
        sanitize()


if __name__ == "__main__":
    if "--sanitize-only" in sys.argv:
        sanitize()
    else:
        asyncio.run(main(" ".join(a for a in sys.argv[1:] if not a.startswith("--")) or "rtx 3090"))
