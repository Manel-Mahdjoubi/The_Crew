// Full-page screenshots of every route, for visual review (written to tests/screenshots/, git-ignored).
import { expect, test } from "@playwright/test";
import { resolvePath } from "./incidents";

const ROUTES: [string, string][] = [
  ["overview", "/"],
  ["incidents", "/incidents"],
  ["incident-shared", "/incidents/:shared"],
  ["incident-active", "/incidents/:active"],
  ["anomalies", "/anomalies"],
  ["anomaly", "/anomalies/MER-7175/2026-10-25"],
  ["merchants", "/merchants"],
  ["merchant", "/merchants/MER-7175"],
  ["forecast", "/forecast"],
  ["method", "/method"],
];

for (const [name, path] of ROUTES) {
  test(`screenshot ${name}`, async ({ page, request }, info) => {
    await page.goto(await resolvePath(request, path));
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(1300); // let the one-time pulse animation finish
    await page.screenshot({ path: `tests/screenshots/${info.project.name}-${name}.png`, fullPage: true });
  });
}
