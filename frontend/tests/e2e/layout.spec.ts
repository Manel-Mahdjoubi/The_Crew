// Responsive checks: runs on the desktop, tablet and mobile projects (see playwright.config.ts).
import { expect, test } from "@playwright/test";
import { resolvePath } from "./incidents";

const ROUTES = ["/", "/incidents", "/incidents/:shared", "/anomalies", "/merchants", "/merchants/MER-7175", "/forecast", "/notifications", "/method"];

for (const path of ROUTES) {
  test(`no horizontal page overflow on ${path}`, async ({ page, request }, info) => {
    await page.goto(await resolvePath(request, path));
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
    // Wide tables scroll inside their own container; the page itself must not.
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, `${info.project.name} ${path}`).toBeLessThanOrEqual(1);
    const name = path === "/" ? "overview" : path.slice(1).replaceAll("/", "-").replace(":", "");
    await page.screenshot({ path: `tests/screenshots/${info.project.name}-layout-${name}.png`, fullPage: false });
  });
}

test("navigation is reachable on every screen size", async ({ page }, info) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  if (info.project.name === "desktop") {
    await page.getByRole("complementary", { name: "Main navigation" }).getByRole("link", { name: "Incidents" }).click();
  } else {
    await page.getByRole("button", { name: "Open navigation" }).click();
    await page.getByRole("dialog", { name: "Navigation" }).getByRole("link", { name: "Incidents" }).click();
  }
  await expect(page).toHaveURL(/\/incidents$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Incident queue");
});

test("keyboard users can reach an incident from the network pulse", async ({ page }) => {
  await page.goto("/");
  const marker = page.getByRole("link", { name: /^INC-\d+, / }).first();
  await expect(marker).toBeVisible();
  await marker.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/incidents\/INC-\d+$/);
});
