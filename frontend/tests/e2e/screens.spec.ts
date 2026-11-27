// Full-page screenshots of every route, for visual review (written to tests/screenshots/, git-ignored).
import { expect, test } from "@playwright/test";

const ROUTES: [string, string][] = [
  ["overview", "/"],
  ["incidents", "/incidents"],
  ["incident-shared", "/incidents/INC-033"],
  ["incident-active", "/incidents/INC-036"],
  ["anomalies", "/anomalies"],
  ["anomaly", "/anomalies/MER-7175/2026-10-25"],
  ["merchants", "/merchants"],
  ["merchant", "/merchants/MER-7175"],
  ["forecast", "/forecast"],
  ["method", "/method"],
];

for (const [name, path] of ROUTES) {
  test(`screenshot ${name}`, async ({ page }, info) => {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(1300); // let the one-time pulse animation finish
    await page.screenshot({ path: `tests/screenshots/${info.project.name}-${name}.png`, fullPage: true });
  });
}
