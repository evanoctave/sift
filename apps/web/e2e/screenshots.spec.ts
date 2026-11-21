import { test } from "@playwright/test";

// Regenerates docs/screenshots. Opt-in: SCREENSHOTS=1 pnpm exec playwright test screenshots
// The Settings page is left out on purpose: it shows a local filesystem path.
test.skip(!process.env.SCREENSHOTS, "set SCREENSHOTS=1 to regenerate the README screenshots");

const OUT = "../../docs/screenshots";

test("capture", async ({ page }, info) => {
  const tag = info.project.name;
  await page.goto("/");
  await page.waitForLoadState("networkidle");
  if (tag === "desktop") await page.screenshot({ path: `${OUT}/home-desktop.png` });

  await page.getByRole("button", { name: /^rtx 3090 under/ }).click();
  await page.getByText(/\d+ listings/).waitFor({ timeout: 45_000 });
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: `${OUT}/results-${tag}.png` });

  await page.getByRole("button", { name: /^RTX 3090 24GB, \$400/ }).click();
  await page.getByText("Score capped at 25.").waitFor();
  await page.waitForTimeout(600);
  await page.screenshot({ path: `${OUT}/detail-${tag}.png` });
});
