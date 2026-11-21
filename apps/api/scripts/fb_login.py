"""Opens a real browser window on Facebook so you can log in by hand, once (`make fb-login`).

The session is kept in the persistent profile directory (FB_PROFILE_DIR, default ~/.sift/fb-profile)
and reused by the Facebook adapter. Sift never sees or stores your password: you type it into
Facebook's own page. Close the window when Marketplace has loaded.
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from playwright.async_api import async_playwright  # noqa: E402

from sift.config import get_settings  # noqa: E402


async def main() -> None:
    profile = get_settings().fb_profile_dir
    profile.mkdir(parents=True, exist_ok=True)
    print(f"Profile directory: {profile}")
    print("A browser window is opening. Log in to Facebook, wait for Marketplace to load, then close the window.")
    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(str(profile), headless=False, locale="en-US")
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto("https://www.facebook.com/marketplace/")
        closed = asyncio.Event()
        context.on("close", lambda _: closed.set())
        page.on("close", lambda _: closed.set())
        await closed.wait()
        try:
            await context.close()
        except Exception:  # noqa: S110  already closed by the user
            pass
    print("Saved. The Facebook adapter will use this session. Run this again if Settings shows Facebook as degraded.")


if __name__ == "__main__":
    asyncio.run(main())
