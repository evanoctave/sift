"""Discovery step for the OfferUp adapter. Hits the live site: run by hand (`make fixtures`), never in CI.

Loads one search page, one item page and one seller page in a plain Chromium and saves the embedded
`__NEXT_DATA__` JSON plus any GraphQL responses to tests/fixtures/offerup/raw/ (gitignored: it holds
real sellers' names and photos). It then writes small, anonymised fixtures next to it, which are the
ones the tests use and the only ones committed.

No login, no CAPTCHA solving, no proxies: if OfferUp blocks the request, this says so and stops.

    uv run python scripts/inspect_offerup.py "rtx 3090"
    uv run python scripts/inspect_offerup.py --sanitize-only     # rebuild fixtures from an existing raw/ dump
"""

import asyncio
import json
import re
import sys
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "offerup"
RAW = FIXTURES / "raw"
BLOCK_HINTS = ("captcha", "are you a human", "access denied", "unusual activity", "verify you are human")
PRIVATE_KEYS = {"avatars", "c2cPhoneNumber", "phoneNumber", "latitude", "longitude", "publicLocation", "websiteLink",
                "bio", "reviews", "writtenReviews", "lastActive", "followers"}
UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b|\b[0-9a-f]{32}\b")


async def capture(page: Any, url: str, name: str) -> bool:
    api: list[dict[str, Any]] = []

    async def on_response(resp: Any) -> None:
        if "json" in resp.headers.get("content-type", "") and re.search(r"graphql|/api/", resp.url):
            try:
                api.append({"url": resp.url, "status": resp.status, "request_post_data": resp.request.post_data,
                            "body": await resp.json()})
            except Exception:  # noqa: S110  body already gone or not JSON: nothing to save
                pass

    page.on("response", on_response)
    resp = await page.goto(url, wait_until="domcontentloaded", timeout=45_000)
    await page.wait_for_timeout(4000)
    page.remove_listener("response", on_response)
    html = await page.content()
    status = resp.status if resp else 0
    print(f"{name}: HTTP {status}, {len(html):,} bytes, {len(api)} JSON API responses, final URL {page.url}")
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    # A real page can mention "captcha" in a script tag; only call it a block when the data is missing too.
    if status in (403, 429) or (m is None and any(h in html.lower() for h in BLOCK_HINTS)):
        print("  BLOCKED or challenged. Not going further.")
        return False
    (RAW / f"{name}.html").write_text(html, encoding="utf-8")
    if m is None:
        print("  no __NEXT_DATA__ on this page")
        return False
    data = json.loads(m.group(1))
    (RAW / f"{name}.next_data.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    print(f"  __NEXT_DATA__ saved; pageProps keys: {list(data['props']['pageProps'])[:12]}")
    if api:
        (RAW / f"{name}.api.json").write_text(json.dumps(api, indent=1), encoding="utf-8")
    return True


def _props(name: str) -> dict[str, Any]:
    data = json.loads((RAW / f"{name}.next_data.json").read_text(encoding="utf-8"))
    return data["props"]["pageProps"]  # type: ignore[no-any-return]


def _scrub(node: Any, counter: list[int]) -> Any:
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k in PRIVATE_KEYS:
                out[k] = None
            elif k == "name" and isinstance(v, str) and node.get("__typename") == "UserProfile":
                out[k] = "Sample S."
            elif k == "description" and isinstance(v, str):
                out[k] = ("The box is also available.\nUnit is clean, fans are cleared and working properly. "
                          "Selling because I upgraded. Local pickup only, cash.")
            else:
                out[k] = _scrub(v, counter)
        return out
    if isinstance(node, list):
        return [_scrub(v, counter) for v in node]
    if isinstance(node, str) and node.startswith("https://") and "offerup" in node and "/item/detail/" not in node:
        counter[0] += 1
        return f"https://images.offerup.com/fixture/{counter[0]}.jpg"
    return node


def sanitize() -> None:
    """raw/*.next_data.json -> small anonymised fixtures (no real names, ids, photos, coordinates)."""
    search, item, seller = _props("search"), _props("item"), _props("seller")
    tiles = search["searchFeedResponse"]["looseTiles"]
    ads = [{"__typename": t["__typename"], "tileId": t["tileId"], "tileType": t["tileType"]}
           for t in tiles if t["tileType"] != "LISTING"][:2]
    listings = [t for t in tiles if t["tileType"] == "LISTING"][:12]
    out_search = {"searchFeedResponse": {"looseTiles": ads[:1] + listings + ads[1:],
                                         "query": search["searchFeedResponse"].get("query")},
                  "searchFeedParams": {k: v for k, v in search["searchFeedParams"].items()
                                       if k in ("q", "limit", "platform", "price_min", "price_max", "radius")}}

    def apollo(props: dict[str, Any], node_prefixes: tuple[str, ...], root_prefixes: tuple[str, ...]) -> dict[str, Any]:
        state = props["initialApolloState"]
        kept = {k: v for k, v in state.items() if k.startswith(node_prefixes)}
        kept["ROOT_QUERY"] = {k: v for k, v in state["ROOT_QUERY"].items() if k.startswith(root_prefixes)}
        return {"initialApolloState": kept}

    out_item = apollo(item, ("User:",), ("listing(", "userListings"))
    out_seller = apollo(seller, ("UserProfile:",), ("userListings", "publicProfile"))

    blob = json.dumps({"search": out_search, "item": out_item, "seller": out_seller})
    user_ids = set(re.findall(r'"(?:ownerId|userId)":\s*"?(\d{5,})', blob)) | set(re.findall(r"User(?:Profile)?:(\d+)", blob))
    for n, uid in enumerate(sorted(user_ids)):
        blob = blob.replace(uid, str(10000001 + n))
    for n, numeric in enumerate(sorted(set(re.findall(r'"id":\s*"(\d{7,})"', blob)) - {str(10000001 + i) for i in range(9)})):
        blob = blob.replace(numeric, str(2000000001 + n))
    for token in sorted(set(UUID_RE.findall(blob))):
        fake = uuid.uuid5(uuid.NAMESPACE_URL, f"sift-fixture-{token}")
        blob = blob.replace(token, str(fake) if "-" in token else fake.hex)
    counter = [0]
    for name, props in _scrub(json.loads(blob), counter).items():
        (FIXTURES / f"{name}.json").write_text(json.dumps(props, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote anonymised fixtures to {FIXTURES} (search: {len(listings)} listings)")


async def main(query: str) -> None:
    from playwright.async_api import async_playwright

    RAW.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        page = await browser.new_page(locale="en-US")
        ok = await capture(page, f"https://offerup.com/search?q={quote_plus(query)}", "search")
        item = re.search(r'href="(/item/detail/[^"?]+)', (RAW / "search.html").read_text(encoding="utf-8")) if ok else None
        if item:
            await asyncio.sleep(2)  # stay under one request every two seconds
            ok = await capture(page, f"https://offerup.com{item.group(1)}", "item")
            seller = re.search(r'href="(/p/[^"?]+)', (RAW / "item.html").read_text(encoding="utf-8")) if ok else None
            if seller:
                await asyncio.sleep(2)
                if await capture(page, f"https://offerup.com{seller.group(1)}", "seller"):
                    sanitize()
        await browser.close()


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--sanitize-only" in sys.argv:
        sanitize()
    else:
        asyncio.run(main(" ".join(args) or "rtx 3090"))
