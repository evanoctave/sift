.PHONY: install dev api web test lint fixtures scan-once seed gen-api fb-login migrate

install:
	cd apps/api && uv sync && uv run playwright install chromium
	cd apps/web && pnpm install

# API on :8000 and web on :3000 (Ctrl-C stops both)
dev:
	$(MAKE) -j2 api web

api:
	cd apps/api && uv run uvicorn sift.main:app --reload --port 8000

web:
	cd apps/web && pnpm dev

test:
	cd apps/api && uv run pytest -q
	cd apps/web && pnpm test

lint:
	cd apps/api && uv run ruff check . && uv run mypy sift
	cd apps/web && pnpm lint && pnpm typecheck

# Regenerate the synthetic mock photos and plant the mock history
seed:
	cd apps/api && uv run python -m sift.seed

# Refresh live OfferUp/Facebook fixtures. Hits the real sites: run by hand, never in CI.
fixtures:
	cd apps/api && uv run python scripts/inspect_offerup.py && uv run python scripts/inspect_facebook.py

# Run every enabled watchlist once, right now
scan-once:
	cd apps/api && uv run python -m sift.scheduler

# Opens a real browser window so you can log in to Facebook once
fb-login:
	cd apps/api && uv run python scripts/fb_login.py

migrate:
	cd apps/api && uv run alembic upgrade head

# Re-export the OpenAPI schema and regenerate the web client's types
gen-api:
	cd apps/api && uv run python scripts/export_openapi.py
	cd apps/web && pnpm gen:api
