import { test } from "@playwright/test";

// Regenerates docs/screenshots. Opt-in: SCREENSHOTS=1 pnpm e2e screenshots
test.skip(!process.env.SCREENSHOTS, "set SCREENSHOTS=1 to regenerate the README screenshots");

const OUT = "../../docs/screenshots";

test("capture", async ({ page }, info) => {
  const tag = info.project.name;
  await page.goto("/");
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: `${OUT}/home-${tag}.png` });

  await page.getByRole("button", { name: /^rtx 3090 under/ }).click();
  await page.getByText(/\d+ listings/).waitFor({ timeout: 45_000 });
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: `${OUT}/results-${tag}.png` });

  await page.getByRole("button", { name: /^RTX 3090 24GB, \$400/ }).click();
  await page.getByText("Score capped at 25.").waitFor();
  await page.waitForTimeout(600);
  await page.screenshot({ path: `${OUT}/detail-${tag}.png` });
  await page.keyboard.press("Escape");

  if (tag === "desktop") {
    await page.getByRole("button", { name: "Switch between dark and light theme" }).click();
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.waitForTimeout(500); // let colour transitions finish
    await page.screenshot({ path: `${OUT}/results-light.png` });
    await page.getByRole("button", { name: "Switch between dark and light theme" }).click();
    await page.getByRole("button", { name: "Watch this search" }).click();
    await page.goto("/watchlists");
    await page.waitForLoadState("networkidle");
    await page.screenshot({ path: `${OUT}/watchlists.png` });
    await page.goto("/settings");
    await page.waitForLoadState("networkidle");
    await page.screenshot({ path: `${OUT}/settings.png`, fullPage: false });
  }
});
