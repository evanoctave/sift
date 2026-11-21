import { expect, test } from "@playwright/test";

const QUERY = "rtx 3090 under $700 within 30 miles, no mining cards";

test("search, stream, open a listing, save a watchlist", async ({ page, isMobile }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "What are you hunting for?" })).toBeVisible();

  const box = page.getByRole("combobox", { name: "What are you hunting for?" });
  await box.fill(QUERY);
  await box.press("Enter");

  // parsed query shows up as editable chips
  await expect(page.getByRole("button", { name: /Price: ≤ \$700/ })).toBeVisible();
  await expect(page.getByRole("button", { name: "Remove exclusion mining" })).toBeVisible();

  // results stream in from all three platforms and the search finishes
  const progress = page.getByRole("list", { name: "Platform progress" });
  for (const name of ["eBay", "OfferUp", "Facebook"]) await expect(progress.getByText(name, { exact: true })).toBeVisible();
  await expect(page.getByText(/26 listings/)).toBeVisible({ timeout: 45_000 });
  await expect(page.getByText("2 hidden by your filters")).toBeVisible();

  // every card ends up with a score, and the gift-card scam is capped
  await expect(page.getByRole("img", { name: "Trust score pending" })).toHaveCount(0);
  const scam = page.getByRole("button", { name: /^RTX 3090 24GB, \$400, trust \d+\. Open details$/ });
  await scam.scrollIntoViewIfNeeded();
  await scam.click();

  const drawer = page.getByRole("dialog");
  await expect(drawer.getByText("Score capped at 25.")).toBeVisible();
  await expect(drawer.getByText("Asks for gift cards", { exact: true })).toBeVisible();
  await expect(drawer.locator("mark").first()).toBeVisible(); // evidence highlighted in the description
  await expect(drawer.getByRole("img", { name: /Price distribution of \d+ comparable listings/ })).toBeVisible();
  await expect(drawer.getByText("Jessica Miller")).toBeVisible();
  await expect(drawer.getByRole("link", { name: /Open on Facebook/ })).toHaveAttribute("href", /example\.invalid/);
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();

  // filters hide high-risk listings
  if (isMobile) await page.getByRole("button", { name: "Filters" }).click();
  await page.getByRole("switch").first().click();
  if (isMobile) await page.keyboard.press("Escape");
  await expect(page.getByText(/more behind your filters/)).toBeVisible();
  await expect(scam).toHaveCount(0);

  // one click saves the search as a watchlist
  await page.getByRole("button", { name: "Watch this search" }).click();
  await expect(page.getByRole("button", { name: "Watching" })).toBeVisible();
  await page.getByRole("link", { name: "Edit in Watchlists" }).click();
  await expect(page.getByRole("heading", { name: QUERY })).toBeVisible();
  await expect(page.getByText("rtx 3090, under $700, within 30 mi of Fullerton, CA, no mining").first()).toBeVisible();
});

test("no horizontal overflow and the page is keyboard reachable", async ({ page }) => {
  await page.goto("/");
  await page.keyboard.press("Control+k");
  await expect(page.getByRole("combobox", { name: "What are you hunting for?" })).toBeFocused();
  for (const path of ["/", "/watchlists", "/settings"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, `${path} scrolls sideways`).toBeLessThanOrEqual(0);
  }
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  await expect(page.getByText("Running on demo data")).toBeVisible();
});
