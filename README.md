# Sift

Type what you are hunting for, in plain words:

> rtx 3090 under $700 within 30 miles, no mining cards

Sift searches **eBay, OfferUp and Facebook Marketplace** at the same time, streams results in as they
arrive, checks that each listing is actually the thing you asked for, and gives every listing an
explainable **Trust Score** from 0 to 100 with the evidence behind it. Saved searches re-run on a
schedule and tell you only about new, trustworthy matches.

Low-volume tool, took about 2 days to make

![Results](docs/screenshots/results-desktop.png)

| Listing detail | Phone |
|---|---|
| ![Detail](docs/screenshots/detail-desktop.png) | ![Phone](docs/screenshots/results-phone.png) |

## Run it

You need Python 3.12, [uv](https://docs.astral.sh/uv/), Node 20+ and pnpm.

```bash
make install        # Python deps, the Playwright browser, web deps
cp .env.example .env
make dev            # API -> http://localhost:8000, web -> http://localhost:3000
```

run this if u dont have 'make' (Windows):

```bash
cd apps/api && uv sync && uv run playwright install chromium && uv run uvicorn sift.main:app --reload --port 8000
cd apps/web && pnpm install && pnpm dev
```

With an empty `.env` Sift runs on a **built-in demo dataset**: 64 listings across the three platforms
with planted scams (stolen photos reused by another seller, Zelle-only text, a 4-day-old account selling
a $350 "sealed" 3090, copy-pasted descriptions, a delete-and-repost with a price drop, a ratings jump).
Search `rtx 3090`, `macbook pro m3`, or `ps5` to see every signal fire without any credentials.

Docker: `docker compose up --build` (add `--profile pg` for Postgres). Both images are built in CI.
Ports are bound to `127.0.0.1`: the API has no auth and drives your logged-in browser profiles, so reach it
remotely only through something that authenticates (Tailscale, Cloudflare Access, Caddy `basic_auth`).

## Going live

Set `ADAPTER_MODE=live` in `.env`, then set up whichever platforms you want. A platform that is not set
up, blocked or broken shows as "degraded" and never stops the others.

**eBay** uses the official Browse API.
1. Create a free account at [developer.ebay.com](https://developer.ebay.com/my/keys) and generate a **Production** keyset.
2. Put the App ID in `EBAY_CLIENT_ID` and the Cert ID in `EBAY_CLIENT_SECRET`.
3. Restart the API. Settings shows eBay as "Working" once a token is issued.

**OfferUp** needs no setup. Pages are loaded in a plain Chromium at most once every two seconds.

**Facebook Marketplace** needs your own login, once:
1. Run `make fb-login`. A browser window opens.
2. Log in by hand, wait for Marketplace to load, close the window.
3. The session is kept in `~/.sift/fb-profile` and reused. If Facebook logs it out or shows a checkpoint,
   Settings shows Facebook as "Degraded": run `make fb-login` again.

Sift does not solve CAPTCHAs, rotate proxies or disguise the browser. If a site says no, the adapter stops.

**AI (optional).** `LLM_PROVIDER=anthropic` with `ANTHROPIC_API_KEY`, or `LLM_PROVIDER=local` with an
OpenAI-compatible endpoint such as Ollama (`LOCAL_LLM_BASE_URL`). The LLM parses your request and writes
a short review of each listing. With `LLM_PROVIDER=none` the built-in parser and the rule engine do
everything. A listing review costs about one cent on Sonnet and is cached; `LLM_REVIEW_MAX` caps how many
are made per search, and scheduled watchlist runs skip the LLM unless `WATCHLIST_LLM=true`.

**Notifications.** Set any of these, restart, then pick channels per watchlist and press "Send a test" in Settings:
- `NTFY_URL` — a full topic URL, e.g. `https://ntfy.sh/your-long-secret-topic` or your self-hosted server
- `DISCORD_WEBHOOK_URL`
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_TO`

Every variable is documented in [`.env.example`](.env.example).

## How the Trust Score works

Scoring is rule-based and deterministic. A listing starts at 78; every signal that fires takes its
weight away, reassuring signals add points, and the result is clamped to 0–100.

- **Price**: against the market median for the item (eBay active listings, outliers removed, cached 6 hours).
- **Wording**: off-platform payment (Zelle, Cash App, gift cards, wire, crypto), contact details written
  to dodge filters, "deployed / out of town", deposits, verification-code requests, pressure, copied text.
- **Photos**: perceptual hashes (pHash + dHash) of every photo; the same picture under another seller,
  stock images, screenshots, too few photos.
- **Seller**: only what the platform itself shows — account age, ratings, badges, number of listings.
- **History**: Sift's own snapshots over time — reposts under a new account, delete-and-repost, price
  drops after relisting, ratings that jump.
- **The item**: per-category checks. A "3090" with 12GB, an iCloud-locked MacBook, a banned console, a box with no card in it.

Any **critical** signal (gift cards, a verification-code request, an activation-locked device, box only)
caps the score at 25 whatever else is true. The LLM can add a summary and move the score by at most ±10,
and its claims only count when they quote text that is really in the listing.

All weights and thresholds are in [`apps/api/sift/risk/weights.yaml`](apps/api/sift/risk/weights.yaml);
edit the file or use the sliders in Settings. A separate **Match Score** says how well a listing fits
what you asked for; near misses (a 3090 Ti, a 3080, an accessory "for RTX 3090") are marked down, and
anything under 20% is hidden and counted.

**Seller data stops at the marketplace.** Sift uses what a platform shows on its own listing and seller
pages plus its own scan history. It never looks a seller up anywhere else, and it matches listings across
platforms by their photos and text only, never by who posted them.

## What is live and what is mocked

| Piece | State |
|---|---|
| Demo dataset, all risk signals, watchlists, UI | Works with no credentials |
| eBay | Built against eBay's published API spec and tested with scripted responses. **No real call has been made yet** (no keys were available) |
| OfferUp | Verified live: a real search returned and scored 40 listings |
| Facebook | Parser built and tested on real captured pages. A logged-in run needs your `make fb-login`, so that path is **untested live** |
| Anthropic LLM | Verified live (query parsing and listing review) |
| ntfy / Discord / email | Payloads tested with scripted transports; no real message has been sent |
| Docker | Both images build in CI (`docker` job); compose not run end to end |

## Known limits

- OfferUp and Facebook: first results page only (45 and 15 listings in the captured pages). OfferUp searches wherever
  it geolocates your IP; Facebook searches the area your Marketplace is set to. Sift does not geocode.
- eBay sold prices are not available: the Marketplace Insights API is limited to approved partners. The
  market price comes from active listings, new and used mixed.
- eBay's API has no seller join date; Facebook seller location and listing counts are not read yet.
- Detail pages are rate limited (OfferUp 2s, Facebook 4s per page), so a first search of 40 new listings
  takes a couple of minutes to finish scoring. Results are cached for 15 minutes.
- Watermark and "wrong item in photo" detection need the optional vision pass (`LLM_VISION=true`).
- The category validators cover GPUs, MacBooks and consoles; everything else gets the generic checks.
- These sites change. Page-structure knowledge is isolated in `*_selectors.py`; re-capture with
  `make fixtures` and fix it there.

## Commands

| | |
|---|---|
| `make dev` | API + web |
| `make test` / `make lint` | pytest + Vitest / ruff, mypy, eslint, tsc |
| `cd apps/web && pnpm e2e` | Playwright end to end (starts both servers on the mock adapter) |
| `make scan-once` | Run every enabled watchlist now |
| `make fb-login` | One-time manual Facebook login |
| `make fixtures` | Re-capture OfferUp / Facebook pages (hits the live sites; never in CI) |
| `make seed` | Regenerate the demo photos |
| `make gen-api` | Re-export OpenAPI and regenerate the web client types |

Architecture and conventions are in [`CLAUDE.md`](CLAUDE.md).
