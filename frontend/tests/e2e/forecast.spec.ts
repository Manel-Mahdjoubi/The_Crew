// Look ahead (extension E1) journeys against the REAL API. Expected values are fetched from the API
// in each test, never hard-coded, so the tests follow the forecast when it is rerun.
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

const API = "http://127.0.0.1:8000";
const fmt = (n: number) => Math.round(n).toLocaleString("en-GB");
const range = (low: number, high: number) => `${fmt(low)}–${fmt(high)}`;

type Band = { date: string; forecast_count: number; lower_80: number; upper_80: number; lower_95: number; upper_95: number };
type Overview = { origin: string; network: Band[]; expected_transactions_total: number; merchants_with_alerts: number };
type MerchantForecast = { merchant_id: string; alerts: string[]; alert_message: string | null; expected_transactions_7d: number; days: Band[] };
type Backtest = { chosen_method: string; items: { method: string; scope: string; wape: number | null }[] };

async function api<T>(request: APIRequestContext, path: string): Promise<T> {
  const response = await request.get(`${API}${path}`);
  expect(response.ok(), path).toBeTruthy();
  return response.json() as Promise<T>;
}

async function ready(page: Page, path: string) {
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.waitForLoadState("networkidle");
}

test("look ahead shows the network forecast equal to the API", async ({ page, request }) => {
  const forecast = await api<Overview>(request, "/api/forecast");
  await ready(page, "/forecast");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Look ahead: next 7 days");
  await expect(page.locator("#forecast-summary")).toContainText(fmt(forecast.expected_transactions_total));
  const rows = page.locator("#forecast-days tbody tr");
  await expect(rows).toHaveCount(forecast.network.length);
  for (const [i, d] of forecast.network.entries()) {
    await expect(rows.nth(i)).toContainText(fmt(d.forecast_count));
    await expect(rows.nth(i)).toContainText(range(d.lower_80, d.upper_80));
    await expect(rows.nth(i)).toContainText(range(d.lower_95, d.upper_95));
  }
  await expect(page.getByRole("img", { name: /Network transactions: last 28 days and the 7-day forecast/ })).toBeVisible();
});

test("the menu leads to the look ahead page", async ({ page }) => {
  await ready(page, "/");
  await page.getByRole("complementary", { name: "Main navigation" }).getByRole("link", { name: "Look ahead" }).click();
  await expect(page).toHaveURL(/\/forecast$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Look ahead: next 7 days");
});

test("a merchant to watch links to its forecast panel with the API values", async ({ page, request }) => {
  const all = await api<{ items: MerchantForecast[] }>(request, "/api/forecast/merchants");
  const watched = all.items.filter((m) => m.alerts.length);
  await ready(page, "/forecast");
  await expect(page.locator("#watch li")).toHaveCount(watched.length);
  test.skip(watched.length === 0, "no merchant has a forecast alert in this run");
  const target = watched[0];
  await page.locator("#watch").getByRole("link", { name: target.merchant_id }).click();
  await expect(page).toHaveURL(new RegExp(`/merchants/${target.merchant_id}#forecast$`));
  const panel = page.locator("#forecast");
  await expect(panel).toBeVisible();
  if (target.alert_message) await expect(panel).toContainText(target.alert_message);
  await expect(panel).toContainText(fmt(target.expected_transactions_7d));
  const first = target.days[0];
  await expect(panel.locator("tbody tr").first()).toContainText(range(first.lower_80, first.upper_80));
  await expect(page.getByRole("img", { name: new RegExp(`${target.merchant_id} transactions`) })).toBeVisible();
});

test("every merchant page has a forecast panel equal to the API", async ({ page, request }) => {
  const merchant = await api<MerchantForecast>(request, "/api/forecast/merchants/MER-1000");
  await ready(page, "/merchants/MER-1000");
  const rows = page.locator("#forecast tbody tr");
  await expect(rows).toHaveCount(merchant.days.length);
  for (const [i, d] of merchant.days.entries()) {
    await expect(rows.nth(i)).toContainText(range(d.lower_80, d.upper_80));
  }
  await page.getByRole("tab", { name: "Transactions" }).click();
  await expect(page.locator("main tbody tr").last()).toBeVisible();
});

test("accuracy panel shows the backtest from the API and marks the method in use", async ({ page, request }) => {
  const backtest = await api<Backtest>(request, "/api/forecast/backtest?subset=normal&horizon=all");
  const chosen = backtest.items.find((r) => r.scope === "merchant" && r.method === backtest.chosen_method);
  expect(chosen?.wape).not.toBeNull();
  await ready(page, "/forecast");
  const panel = page.locator("#accuracy");
  const inUse = panel.locator("tbody tr").filter({ hasText: "In use" });
  await expect(inUse).toHaveCount(1);
  await expect(inUse).toContainText(`${((chosen?.wape ?? 0) * 100).toFixed(1)}%`);
  await expect(panel.locator("tbody tr")).toHaveCount(backtest.items.filter((r) => r.scope === "merchant").length);
});

test("the merchant table filters by category through the URL", async ({ page, request }) => {
  const options = await api<{ categories: string[] }>(request, "/api/filters");
  const category = options.categories[0];
  const filtered = await api<{ total: number }>(request, `/api/forecast/merchants?category=${encodeURIComponent(category)}`);
  await ready(page, "/forecast");
  await page.locator("#forecast-merchants").getByLabel("Category").selectOption(category);
  await expect(page).toHaveURL(/category=/);
  await expect(page.locator("#forecast-merchants tbody tr")).toHaveCount(filtered.total);
});
