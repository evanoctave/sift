"""One shared Playwright Chromium for the browser-based adapters (OfferUp, Facebook).

A plain, unmodified browser: no stealth plugins, no proxy rotation, no fingerprint changes.
If a site blocks it, the adapter reports "degraded" and that is the end of it.
"""

import asyncio
from pathlib import Path
from typing import Any

import structlog

from sift.adapters.base import AdapterError
from sift.config import get_settings

log = structlog.get_logger()


class BrowserPool:
    def __init__(self) -> None:
        self._pw: Any = None
        self._browser: Any = None
        self._contexts: dict[str, Any] = {}
        self._pages: dict[str, Any] = {}
        self._lock = asyncio.Lock()

    async def page(self, key: str, profile_dir: Path | None = None) -> Any:
        """A long-lived page for `key`. With profile_dir the context is persistent (keeps a login)."""
        async with self._lock:
            page = self._pages.get(key)
            if page is not None and not page.is_closed():
                return page
            try:
                from playwright.async_api import async_playwright

                if self._pw is None:
                    self._pw = await async_playwright().start()
                headless = get_settings().browser_headless
                if profile_dir is not None:
                    profile_dir.mkdir(parents=True, exist_ok=True)  # noqa: ASYNC240  (one-off, local disk)
                    context = await self._pw.chromium.launch_persistent_context(str(profile_dir), headless=headless,
                                                                                locale="en-US")
                else:
                    if self._browser is None:
                        self._browser = await self._pw.chromium.launch(headless=headless)
                    context = await self._browser.new_context(locale="en-US")
            except Exception as e:
                raise AdapterError(
                    f"could not start the browser ({type(e).__name__}: {str(e)[:160]}). "
                    "Run `uv run playwright install chromium` in apps/api.") from e
            self._contexts[key] = context
            self._pages[key] = context.pages[0] if context.pages else await context.new_page()
            return self._pages[key]

    async def close(self) -> None:
        async with self._lock:
            for context in self._contexts.values():
                try:
                    await context.close()
                except Exception as e:
                    log.debug("context_close_failed", error=str(e))
            if self._browser is not None:
                await self._browser.close()
            if self._pw is not None:
                await self._pw.stop()
            self._pw = self._browser = None
            self._contexts, self._pages = {}, {}


pool = BrowserPool()
