// The SATIM look, the overview's "Types of problems" and network-pulse switch, the guide page, and plain language
// everywhere. Against the REAL API: expected values are fetched in each test, never hard-coded.
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { API, resolvePath } from "./incidents";

type Incident = { incident_id: string; incident_type: string; anomaly_count: number };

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

test("the SATIM logo is in the navigation and is the browser-tab icon", async ({ page, request, baseURL }) => {
  await ready(page, "/");
  await expect(page.getByRole("complementary", { name: "Main navigation" }).getByRole("img", { name: "SATIM" })).toBeVisible();
  await expect(page.locator('link[rel="icon"]')).toHaveAttribute("href", "/favicon.png");
  expect((await request.get(`${baseURL}/favicon.png`)).ok()).toBeTruthy();
});

test("types of problems count the evaluation period's incidents by type, as the API does", async ({ page, request }) => {
  const { items } = await api<{ items: Incident[] }>(request, "/api/incidents?split=test&limit=1000");
  const byType = new Map<string, { n: number; days: number }>();
  for (const i of items) {
    const row = byType.get(i.incident_type) ?? { n: 0, days: 0 };
    byType.set(i.incident_type, { n: row.n + 1, days: row.days + i.anomaly_count });
  }
  await ready(page, "/");
  const rows = page.locator("#types li");
  await expect(rows).toHaveCount(byType.size);
  // Most incidents first, then most flagged days.
  const shown: { n: number; days: number }[] = [];
  for (const text of await rows.allInnerTexts()) {
    const m = text.match(/(\d+)\s*·\s*(\d+) days?/);
    expect(m, text).not.toBeNull();
    shown.push({ n: Number(m![1]), days: Number(m![2]) });
  }
  for (let k = 1; k < shown.length; k++) {
    const [a, b] = [shown[k - 1], shown[k]];
    expect(a.n > b.n || (a.n === b.n && a.days >= b.days), `row ${k}`).toBeTruthy();
  }
  expect(shown.map((r) => `${r.n}/${r.days}`).sort()).toEqual([...byType.values()].map((r) => `${r.n}/${r.days}`).sort());

  // A row opens the incident queue filtered on that type.
  await rows.first().getByRole("link").click();
  await expect(page).toHaveURL(/\/incidents\?incident_type=[A-Z_]+$/);
  const type = new URL(page.url()).searchParams.get("incident_type")!;
  const filtered = await api<{ total: number }>(request, `/api/incidents?split=test&incident_type=${type}&limit=1`);
  await expect(page.locator("tbody > tr").filter({ has: page.getByRole("button", { name: /why/ }) })).toHaveCount(filtered.total);
});

test("the network pulse switches to the rejection rate and back, through the URL", async ({ page }) => {
  await ready(page, "/");
  const chart = page.locator("#pulse svg[role=img]");
  await expect(chart).toHaveAttribute("aria-label", /^Daily network transactions/);
  await page.locator("#pulse").getByRole("tab", { name: "Rejection rate" }).click();
  await expect(page).toHaveURL(/pulse=rejection/);
  await expect(chart).toHaveAttribute("aria-label", /^Daily network rejection rate/);
  await expect(page.locator("#pulse figcaption")).toContainText("Daily rejection rate");
  await page.locator("#pulse").getByRole("tab", { name: "Transactions" }).click();
  await expect(page).not.toHaveURL(/pulse=/);
  await expect(chart).toHaveAttribute("aria-label", /^Daily network transactions/);
});

test("public holidays from the API are marked on the network pulse", async ({ page, request }) => {
  const filters = await api<{ holidays: { date: string; name: string }[] }>(request, "/api/filters");
  await ready(page, "/");
  await expect(page.getByTestId("holiday-marker")).toHaveCount(filters.holidays.length);
  if (filters.holidays.length) {
    await expect(page.locator("#pulse svg[role=img]")).toHaveAttribute("aria-label", /public holiday/);
    await expect(page.locator("#pulse figcaption")).toContainText("Public holiday");
  }
});

test("the guide explains every page of the menu, including Look ahead", async ({ page }) => {
  await ready(page, "/method");
  const menu = page.getByRole("complementary", { name: "Main navigation" }).getByRole("link");
  const names = await menu.allInnerTexts();
  expect(names.length).toBeGreaterThan(0);
  for (const name of names) {
    await expect(page.locator("#pages").getByRole("link", { name: name.trim(), exact: true })).toBeVisible();
  }
  await expect(page.locator("#forecast")).toContainText("next 7 days");
  await expect(page.locator("#checks tbody tr")).toHaveCount(5);
});

const ROUTES = ["/", "/incidents", "/incidents/:shared", "/incidents/:active", "/anomalies", "/anomalies/MER-7175/2026-10-25",
  "/merchants", "/merchants/MER-7175", "/forecast", "/notifications", "/method"];
// Internal codes: pipeline stages (E1–E4), business items (B1–B4), check codes (S1–S5), rules (R1–R4), decisions (D-0xx).
const CODE = /\b(E[1-4]|B[1-4]|S[1-5]|R[1-4])\b|D-0\d\d/;

test("no page shows internal codes", async ({ page, request }) => {
  for (const path of ROUTES) {
    await ready(page, await resolvePath(request, path));
    const text = await page.locator("main").innerText();
    expect(text.match(CODE)?.[0], path).toBeUndefined();
  }
});
