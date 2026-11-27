// Main user journeys against the REAL API. Expected values are fetched from the API in each test,
// never hard-coded, so the tests follow the data when the pipeline is rerun.
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { plainText } from "../../src/lib/format";
import { API, resolvePath } from "./incidents";

const CARD = /\b\d{4} \d{2}\*\* \*{4} \d{4}\b/;
const fmt = (n: number) => Math.round(n).toLocaleString("en-GB");
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const day = (iso: string) => `${Number(iso.slice(8, 10))} ${MONTHS[Number(iso.slice(5, 7)) - 1]} ${iso.slice(0, 4)}`;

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

type Filters = { date_range: { end_date: string }; periods: { test: { start_date: string; end_date: string } } };
type Incident = { incident_id: string; scope: string; status: string; priority_rank: number; incident_type: string; split: string };

test("overview shows the data period and KPIs equal to the API", async ({ page, request }) => {
  const filters = await api<Filters>(request, "/api/filters");
  const { start_date, end_date } = filters.periods.test;
  const dashboard = await api<{ kpis: { transaction_count: number; rejection_rate: number } }>(
    request, `/api/dashboard?start_date=${start_date}&end_date=${end_date}`);
  await ready(page, "/");
  await expect(page.getByTestId("data-period").first()).toHaveText(`Data through ${day(filters.date_range.end_date)} · Daily aggregates`);
  const kpis = page.locator("#kpis");
  await expect(kpis.getByText(fmt(dashboard.kpis.transaction_count), { exact: true })).toBeVisible();
  await expect(kpis.getByText(`${(dashboard.kpis.rejection_rate * 100).toFixed(2)}%`, { exact: true })).toBeVisible();
  await expect(page.getByRole("img", { name: /Daily network transactions/ })).toBeVisible();
});

test("overview queue lists the open test incidents in API rank order and links to them", async ({ page, request }) => {
  const all = await api<{ items: Incident[] }>(request, "/api/incidents?split=test&limit=1000");
  const open = all.items.filter((i) => i.status !== "resolved").sort((a, b) => a.priority_rank - b.priority_rank);
  await ready(page, "/");
  const items = page.locator("#queue ol > li");
  await expect(items).toHaveCount(Math.min(open.length, 6));
  await expect(items.first()).toContainText(open[0].incident_id);
  await items.first().getByRole("link").click();
  await expect(page).toHaveURL(new RegExp(`/incidents/${open[0].incident_id}$`));
  await expect(page.getByRole("heading", { level: 1 })).toContainText(open[0].incident_id);
});

test("incident queue matches the API, filters through the URL and explains the rank", async ({ page, request }) => {
  const queue = await api<{ items: Incident[]; total: number }>(request, "/api/incidents?limit=1000");
  await ready(page, "/incidents");
  const rows = page.locator("tbody > tr").filter({ has: page.getByRole("button", { name: /why/ }) });
  await expect(rows).toHaveCount(queue.total);
  await expect(rows.first()).toContainText(queue.items[0].incident_id);

  await rows.first().getByRole("button", { name: /why/ }).click();
  await expect(page.locator(`#why-${queue.items[0].incident_id}`)).toContainText("Priority components");

  const resolved = await api<{ total: number }>(request, "/api/incidents?status=resolved&limit=1");
  await page.getByLabel("Status").selectOption("resolved");
  await expect(page).toHaveURL(/status=resolved/);
  await expect(rows).toHaveCount(resolved.total);
});

test("shared tab shows possible shared incidents with the correlation caveat", async ({ page, request }) => {
  const shared = await api<{ items: Incident[]; total: number }>(request, "/api/incidents?scope=shared&limit=1000");
  await ready(page, "/incidents?scope=shared");
  await expect(page.getByText("Daily data cannot show that they share a cause.")).toBeVisible();
  await expect(page.getByRole("tab", { name: /Possible shared/ })).toContainText(String(shared.total));
  if (shared.total) {
    await page.getByRole("link", { name: /Channel rejection|Category activity loss/ }).first().click();
    await expect(page.getByText(/does not establish a common cause/)).toBeVisible();
  }
});

test("incident detail shows priority, recovery, evidence and every member from the API", async ({ page, request }) => {
  const shared = (await api<{ items: Incident[] }>(request, "/api/incidents?split=all&scope=shared&limit=1")).items[0]
    ?? (await api<{ items: Incident[] }>(request, "/api/incidents?limit=1")).items[0];
  const detail = await api<{ members: unknown[]; priority_score: number; status_reason: string; estimated_affected_transactions: number | null }>(
    request, `/api/incidents/${shared.incident_id}`);
  await ready(page, `/incidents/${shared.incident_id}`);
  await expect(page.locator("#members tbody tr")).toHaveCount(detail.members.length);
  await expect(page.locator("#why")).toContainText(detail.priority_score.toFixed(2));
  await expect(page.locator("#status")).toContainText(detail.status_reason);
  await expect(page.locator("#estimate")).toContainText("not a financial loss");
  await expect(page.locator("#why")).toContainText("provisional");
  await expect(page.locator("#timeline svg").first()).toBeVisible();
  // members link to their anomaly
  await page.locator("#members tbody tr").first().getByRole("link").nth(1).click();
  await expect(page).toHaveURL(/\/anomalies\/MER-\d+\/\d{4}-\d{2}-\d{2}$/);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});

test("unknown incident shows the API's 404 message", async ({ page }) => {
  await page.goto("/incidents/INC-999");
  await expect(page.getByRole("alert")).toContainText("unknown incident_id 'INC-999'");
});

test("anomaly explorer totals and filters match the API", async ({ page, request }) => {
  const flagged = await api<{ total: number; items: { merchant_id: string; date: string; explanation: string }[] }>(request, "/api/anomalies?limit=1");
  await ready(page, "/anomalies");
  await expect(page.getByText(`${flagged.total} rows`)).toBeVisible();
  const high = await api<{ total: number }>(request, "/api/anomalies?criticality=high&limit=1");
  await page.getByLabel("Criticality").selectOption("high");
  await expect(page).toHaveURL(/criticality=high/);
  await expect(page.getByText(`${high.total} rows`)).toBeVisible();

  await page.goto(`/anomalies/${flagged.items[0].merchant_id}/${flagged.items[0].date}`);
  // The page may split labelled parts out ("Suggested next step:" ...); the opening part is shown verbatim,
  // except that check codes in it are replaced by the checks' names (plainText).
  const opening = plainText(flagged.items[0].explanation).split(/ (?:Normal level|Suggested next step|Detection): /)[0];
  await expect(page.getByText(opening)).toBeVisible();
});

test("merchants list, search and detail tabs use real data without card fields", async ({ page, request }) => {
  const merchants = await api<{ total: number; items: { merchant_id: string }[] }>(request, "/api/merchants");
  await ready(page, "/merchants");
  await expect(page.getByText(`${merchants.total} of ${merchants.total} merchants`)).toBeVisible();
  const target = merchants.items[1].merchant_id;
  await page.getByLabel("Search merchants").fill(target);
  await expect(page.locator("tbody tr")).toHaveCount(1);
  await page.getByRole("link", { name: target }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(target);
  await page.getByRole("tab", { name: "Transactions" }).click();
  await expect(page.locator("tbody tr").first()).toBeVisible();
  const text = await page.locator("main").innerText();
  expect(text).not.toMatch(CARD);
  expect(text.toLowerCase()).not.toContain("card number");
});

test("an API failure shows a clear error, never invented data", async ({ page }) => {
  // The only simulated response in the suite: forcing a server error to test the error state.
  await page.route("**/api/incidents**", (route) => route.fulfill({ status: 500, contentType: "application/json",
    body: JSON.stringify({ detail: "incident outputs are incomplete: ['incident_priority.csv'] not found." }) }));
  await page.goto("/incidents");
  await expect(page.getByRole("alert")).toContainText("The incident queue is unavailable");
  await expect(page.getByRole("alert")).toContainText("incident_priority.csv");
});

test("empty results explain what to do", async ({ page }) => {
  await ready(page, "/incidents?scope=shared&split=train");
  await expect(page.getByText("No incidents match these filters")).toBeVisible();
});

test("normal use has no console errors, failed requests or API error responses", async ({ page, request }) => {
  const shared = (await resolvePath(request, "/incidents/:shared")).split("/").pop();
  const problems: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") problems.push(`console: ${m.text()}`); });
  page.on("pageerror", (e) => problems.push(`page error: ${e.message}`));
  page.on("requestfailed", (r) => problems.push(`failed: ${r.url()} ${r.failure()?.errorText}`));
  page.on("response", (r) => { if (r.url().includes("/api/") && r.status() >= 400) problems.push(`HTTP ${r.status()}: ${r.url()}`); });
  const apiCalls: string[] = [];
  page.on("request", (r) => { if (r.url().includes("/api/")) apiCalls.push(new URL(r.url()).pathname); });

  for (const path of ["/", "/incidents", `/incidents/${shared}`, "/anomalies", "/anomalies/MER-7175/2026-10-25",
    "/merchants", "/merchants/MER-7175", "/merchants/MER-7175?tab=transactions", "/method"]) {
    await ready(page, path);
  }
  await expect(page.getByTestId("api-status")).toHaveCount(0);
  expect(problems).toEqual([]);
  // Every request goes to the one configured API origin.
  for (const endpoint of ["/api/health", "/api/filters", "/api/dashboard", "/api/incidents", `/api/incidents/${shared}`,
    "/api/anomalies", "/api/anomalies/MER-7175/2026-10-25", "/api/merchants", "/api/merchants/MER-7175", "/api/transactions"]) {
    expect(apiCalls, endpoint).toContain(endpoint);
  }
});

const ROUTES = ["/", "/incidents", "/incidents/:shared", "/incidents/:active", "/anomalies", "/anomalies/MER-7175/2026-10-25",
  "/merchants", "/merchants/MER-7175", "/merchants/MER-7175?tab=transactions", "/notifications", "/method"];

test("no forbidden wording or card data on any page", async ({ page, request }) => {
  for (const path of ROUTES) {
    await ready(page, await resolvePath(request, path));
    const text = await page.locator("body").innerText();
    expect(text.toLowerCase(), path).not.toContain("fraud");
    expect(text, path).not.toMatch(CARD);
    expect(text, path).not.toContain("masked_pan");
    expect(text.toLowerCase(), path).not.toContain("unique_cards");
  }
});
