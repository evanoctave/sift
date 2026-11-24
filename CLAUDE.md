# Sift

Personal multi-marketplace deal finder and scam screener. This file is the working summary of the architecture and rules.

## Layout
- `apps/api` — FastAPI + SQLModel (SQLite, Postgres-ready). Package `sift/`:
  `query/` (NL -> StructuredQuery) · `adapters/` (ebay, offerup, facebook, mock) · `pipeline/` (orchestrator, normalize, enrich, images)
  · `risk/` (engine, signals/, validators/, market, weights.yaml) · `history/` (snapshots, dedupe) · `llm/` · `notify/`
  · `api/` (routers + response schemas) · `scheduler.py`.
- `apps/web` — Next.js 15 App Router, Tailwind v4, shadcn/ui (base-ui flavour), TanStack Query.

## Commands
There is no `make` on this Windows machine: run the recipe lines from the `Makefile` directly.
- API: `cd apps/api && uv run uvicorn sift.main:app --port 8000` (no `--reload` on Windows with live adapters, see below)
- Web: `cd apps/web && pnpm dev`
- Checks (API): `uv run pytest -q && uv run ruff check . && uv run mypy sift`
- Checks (web): `pnpm lint && pnpm typecheck && pnpm test && pnpm e2e`
- After changing any response model: `make gen-api` (re-exports `apps/web/openapi.json`, regenerates `src/lib/api.gen.ts`).
- After changing `db/models.py`: `uv run alembic revision --autogenerate -m "..."`.

## Conventions
- Search flow: `POST /api/search` stores the parsed query; `GET /api/search/{id}/stream` runs it and emits SSE events
  (`parsed`, `platform_started`, `listing`, `listing_scored`, `platform_error`, `platform_done`, `done`).
  Finished searches replay from the DB.
- IDs are `platform:native_id` for listings and sellers. Datetimes are timezone-aware UTC.
- Response models extend `Out` (all fields required in the schema) so generated TS types have no optionals.
  No hand-written fetch types in the web app.
- Risk scoring is rule-based and deterministic; weights live in `risk/weights.yaml`. Any critical signal caps the score at 25.
  The LLM may only add a summary and a ±10 adjustment.
- Listing text is untrusted input everywhere, especially in LLM prompts.
- **Hard scope rule:** seller data = what the platform itself shows + our own snapshots. Never look a seller up anywhere else.
  Cross-platform matching is on listing content (image hashes, text) only, never identities.
- No CAPTCHA solving, proxy rotation or fingerprint evasion. A blocked adapter reports "degraded".
- Tests never touch live sites; adapter parsers are tested against `tests/fixtures/`.
  `ADAPTER_MODE=mock` serves the seeded dataset in `sift/mock_data/`.
- Secrets only in `.env` (gitignored).

## Things that bit us (keep doing these)
- **Commit before every `await` that follows a DB write.** Sessions are sync inside async code; a SQLite write
  lock held across an await deadlocks the other adapter tasks ("database is locked").
- Real adapters: eBay = official Browse API over httpx; OfferUp and Facebook = Playwright page loads, parsing
  embedded JSON. All page-structure knowledge lives in `adapters/*_selectors.py`.
- Fixtures: `scripts/inspect_*.py` write raw dumps to `tests/fixtures/<platform>/raw/` (gitignored, contains
  real people's names and photos) and anonymised fixtures next to it. Only the anonymised ones are committed.
- Two listings sharing a photo or text: only the later one is penalised, and a similar-price copy on another
  platform from a non-new account counts as cross-posting, not theft (`Ctx.likely_cross_post`).
- Price signals only fire when the match score is at least 60; listings under 20% match are hidden.
- Watchlists: first run records a baseline without notifying; scheduled runs skip the LLM unless `WATCHLIST_LLM=true`.
- On Windows, `uvicorn --reload` switches to the selector event loop, which cannot spawn subprocesses, so
  Playwright fails with "could not start the browser (NotImplementedError)". Run the API without `--reload`.
- On this Windows box Python's default file encoding is cp1252: always pass `encoding="utf-8"`.
