// Payment-channel filter (specification §2.1) against the REAL API. Every expected value is fetched
// from the API in the test, never hard-coded, so the tests follow the data when the pipeline is rerun.
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { API } from "./incidents";

const fmt = (n: number) => Math.round(n).toLocaleString("en-GB");
const literal = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
// The select's accessible name is its label followed by the chosen option, e.g. "Payment channel All channels".
const channelSelect = (page: Page) => page.getByRole("combobox", { name: /^Payment channel\b/ });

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

type Filters = { channels: string[]; periods: { test: { start_date: string; end_date: string } } };
type Dashboard = { kpis: { transaction_count: number }; by_category: { merchant_category: string; share: number }[] };

async function testPeriod(request: APIRequestContext) {
  const filters = await api<Filters>(request, "/api/filters");
  const { start_date, end_date } = filters.periods.test;
  return { filters, period: `start_date=${start_date}&end_date=${end_date}` };
}

test("overview: the channel filter scopes the pulse and the indicators, and stays in the address", async ({ page, request }) => {
  const { filters, period } = await testPeriod(request);
  const channel = filters.channels[0];
  const scoped = await api<Dashboard>(request, `/api/dashboard?${period}&channel=${encodeURIComponent(channel)}`);
  const everything = await api<{ by_channel: unknown[] }>(request, `/api/dashboard?${period}`);

  await ready(page, "/");
  await channelSelect(page).selectOption(channel);
  await expect(page).toHaveURL(/[?&]channel=/);
  await expect(page.locator("#kpis").getByText(fmt(scoped.kpis.transaction_count), { exact: true })).toBeVisible();
  await expect(page.getByRole("img", { name: new RegExp(`^Daily network transactions on ${literal(channel)} from`) })).toBeVisible();
  // The channel breakdown keeps every channel and marks the selected one.
  await expect(page.locator("#channels li")).toHaveCount(everything.by_channel.length);
  await expect(page.locator('#channels li[aria-current="true"]')).toContainText(channel);
  // Incidents and flagged days are per merchant-day: the page says they still cover all channels.
  await expect(page.locator("#kpis")).toContainText("all channels");

  await page.reload();
  await expect(channelSelect(page)).toHaveValue(channel);
  await channelSelect(page).selectOption("");
  await expect(page).not.toHaveURL(/[?&]channel=/);
});

test("merchants directory: each merchant's figures come from the selected channel", async ({ page, request }) => {
  const { filters, period } = await testPeriod(request);
  const channel = filters.channels[0];
  const list = await api<{ items: { merchant_id: string; transaction_count: number }[] }>(
    request, `/api/merchants?${period}&channel=${encodeURIComponent(channel)}`);

  await ready(page, `/merchants?channel=${encodeURIComponent(channel)}`);
  await expect(channelSelect(page)).toHaveValue(channel);
  const first = page.locator("tbody tr").first();
  await expect(first).toContainText(list.items[0].merchant_id);
  await expect(first.locator("td").nth(1)).toHaveText(fmt(list.items[0].transaction_count));
});

test("merchant page: the channel filter applies to its indicators and its transactions", async ({ page, request }) => {
  const { period } = await testPeriod(request);
  const busiest = await api<{ items: { merchant_id: string }[] }>(request, `/api/merchants?${period}&sort_by=transaction_count&order=desc`);
  const id = busiest.items[0].merchant_id;
  const all = await api<{ by_channel: { payment_channel: string }[] }>(request, `/api/merchants/${id}?${period}`);
  const channel = all.by_channel[0].payment_channel;
  const scoped = await api<{ merchant: { transaction_count: number } }>(
    request, `/api/merchants/${id}?${period}&channel=${encodeURIComponent(channel)}`);

  await ready(page, `/merchants/${id}?tab=transactions&channel=${encodeURIComponent(channel)}`);
  await expect(channelSelect(page)).toHaveValue(channel);
  await expect(page.getByRole("heading", { name: new RegExp(`${literal(channel)} only`) })).toBeVisible();
  await expect(page.getByText(fmt(scoped.merchant.transaction_count), { exact: true }).first()).toBeVisible();
  await expect(page.getByText("28-day reference hidden: it covers all channels")).toBeVisible();

  const transactions = page.locator("table", { has: page.getByRole("columnheader", { name: "Channel", exact: true }) });
  const channelCells = transactions.locator("tbody tr td:nth-child(3)");
  await expect(channelCells.first()).toHaveText(channel);
  for (const text of await channelCells.allTextContents()) expect(text).toBe(channel);
});

test("an unknown channel in the address is ignored, not sent to the API", async ({ page, request }) => {
  const { period } = await testPeriod(request);
  const everything = await api<Dashboard>(request, `/api/dashboard?${period}`);
  const failed: string[] = [];
  page.on("response", (r) => { if (r.url().startsWith(API) && r.status() >= 400) failed.push(`${r.status()} ${r.url()}`); });

  await ready(page, "/?channel=Not%20a%20channel");
  await expect(channelSelect(page)).toHaveValue("");
  await expect(page.locator("#kpis").getByText(fmt(everything.kpis.transaction_count), { exact: true })).toBeVisible();
  expect(failed).toEqual([]);
});
