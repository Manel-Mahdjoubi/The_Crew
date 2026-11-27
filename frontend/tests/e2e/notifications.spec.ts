// Notification centre against the REAL API. Expected values come from the API in each test;
// every test starts with empty browser storage (a fresh Playwright context), so nothing is read yet.
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import type { Anomaly, Incident, IncidentDetail } from "../../src/api/types";
import { buildNotifications, INFORMATIONAL_TYPES, NOTIFIED_TYPES } from "../../src/lib/notifications";
import { API } from "./incidents";

async function get<T>(request: APIRequestContext, path: string): Promise<T> {
  const response = await request.get(`${API}${path}`);
  expect(response.ok(), path).toBeTruthy();
  return response.json() as Promise<T>;
}

async function source(request: APIRequestContext) {
  const incidents = (await get<{ items: Incident[] }>(request, "/api/incidents?split=test&limit=1000")).items;
  const flagged = (await get<{ items: Anomaly[] }>(request, "/api/anomalies?split=test&is_anomaly=1&limit=1000")).items;
  return { incidents, flagged, notes: buildNotifications(incidents, flagged) };
}

const bell = (page: Page) => page.getByTestId("notification-bell").locator("visible=true");

async function ready(page: Page, path: string) {
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.waitForLoadState("networkidle");
}

test("one notification per notified incident, with unique ids that survive renumbering", async ({ request }) => {
  const { incidents, flagged, notes } = await source(request);
  const notified = incidents.filter((i) => NOTIFIED_TYPES.includes(i.incident_type));
  expect(notified.length).toBeGreaterThan(0);
  expect(notes).toHaveLength(notified.length);
  expect(new Set(notes.map((n) => n.id)).size).toBe(notes.length);
  // The same incidents delivered twice do not create duplicates.
  expect(buildNotifications([...incidents, ...incidents], flagged).map((n) => n.id)).toEqual(notes.map((n) => n.id));
  // IDs come from the incident's content, not its INC number, which E4 renumbers on reruns.
  const renumbered = incidents.map((i, k) => ({ ...i, incident_id: `INC-${900 + k}` }));
  expect(buildNotifications(renumbered, flagged).map((n) => n.id)).toEqual(notes.map((n) => n.id));
});

test("atypical-pattern incidents are informational: no severity level and no indicator comparison", async ({ request }) => {
  const { incidents, notes } = await source(request);
  const atypical = incidents.filter((i) => INFORMATIONAL_TYPES.includes(i.incident_type));
  const informational = notes.filter((n) => n.informational);
  expect(informational.map((n) => n.incidentId).sort()).toEqual(atypical.map((i) => i.incident_id).sort());
  for (const n of informational) {
    expect(n.severity).toBeNull();
    expect(n.detail).toContain("Lower confidence");
    expect(n.detail).not.toMatch(/vs usual/);
  }
  expect(notes.filter((n) => !n.informational).every((n) => n.severity !== null)).toBe(true);
});

test("severity is the detector's criticality of the incident's strongest seed day", async ({ request }) => {
  const { notes } = await source(request);
  for (const n of notes.filter((x) => !x.informational)) {
    const detail = await get<IncidentDetail>(request, `/api/incidents/${n.incidentId}`);
    const seeds = detail.members.filter((m) => m.role === "seed");
    const strongest = seeds.reduce((a, b) => (b.anomaly_score > a.anomaly_score ? b : a));
    expect(n.severity, n.incidentId).toBe(strongest.criticality);
  }
});

test("bell shows the unread count; opening a notification marks it read, navigates and persists", async ({ page, request }) => {
  const { notes } = await source(request);
  await ready(page, "/");
  await expect(bell(page)).toHaveAttribute("aria-label", `Notifications, ${notes.length} unread`);
  await bell(page).click();
  const panel = page.getByRole("dialog", { name: "Notifications" });
  await expect(panel).toBeVisible();
  await expect(panel.getByTestId("notification")).toHaveCount(Math.min(notes.length, 6));
  const ids = await panel.getByTestId("notification").evaluateAll((els) => els.map((e) => e.getAttribute("data-id")));
  expect(new Set(ids).size).toBe(ids.length);

  const first = notes[0];
  await panel.getByRole("link", { name: first.title }).click();
  await expect(page).toHaveURL(new RegExp(`/incidents/${first.incidentId}$`));
  await expect(page.getByRole("heading", { level: 1 })).toContainText(first.incidentId);
  await expect(bell(page)).toHaveAttribute("aria-label", `Notifications, ${notes.length - 1} unread`);

  await page.reload();
  await expect(bell(page)).toHaveAttribute("aria-label", `Notifications, ${notes.length - 1} unread`);
  await ready(page, "/notifications?status=read");
  await expect(page.getByTestId("notification")).toHaveCount(1);
  await expect(page.getByTestId("notification")).toHaveAttribute("data-id", first.id);
});

test("history filters, mark as read/unread and empty states", async ({ page, request }) => {
  const { notes } = await source(request);
  await ready(page, "/notifications?status=unread");
  const rows = page.getByTestId("notification");
  await expect(rows).toHaveCount(notes.length);

  await page.getByRole("button", { name: "Mark shown as read" }).click();
  await expect(page.getByText("No unread notifications")).toBeVisible();
  await expect(bell(page)).toHaveAttribute("aria-label", "Notifications, 0 unread");
  await expect(page.getByTestId("notification-count").locator("visible=true")).toHaveCount(0);

  const statusTabs = page.getByRole("tablist", { name: "Read status" });
  const severityTabs = page.getByRole("tablist", { name: "Severity" });
  await statusTabs.getByRole("tab", { name: /^Read/ }).click();
  await expect(page).toHaveURL(/status=read/);
  await expect(rows).toHaveCount(notes.length);
  await page.getByRole("button", { name: `Mark as unread: ${notes[0].title}` }).click();
  await expect(bell(page)).toHaveAttribute("aria-label", "Notifications, 1 unread");
  await expect(rows).toHaveCount(notes.length - 1);

  // Severity filter: an explicit "All severities" option, plus only the levels present in the data.
  await statusTabs.getByRole("tab", { name: /^All/ }).click();
  for (const level of ["critical", "high", "medium", "low", "informational"]) {
    const expected = notes.filter((n) => (level === "informational" ? n.informational : !n.informational && n.severity === level)).length;
    const tab = severityTabs.getByRole("tab", { name: new RegExp(`^${level}`, "i") });
    if (!expected) { await expect(tab).toHaveCount(0); continue; }
    await tab.click();
    await expect(page).toHaveURL(new RegExp(`severity=${level}`));
    await expect(rows).toHaveCount(expected);
  }
  await severityTabs.getByRole("tab", { name: /^All severities/ }).click();
  await expect(page).not.toHaveURL(/severity=/);
  await expect(rows).toHaveCount(notes.length);
});

test("the evaluation-period scope is stated in the panel and on the history page", async ({ page, request }) => {
  const filters = await get<{ periods: { test: { start_date: string }; train: { start_date: string } } }>(request, "/api/filters");
  await ready(page, "/");
  await bell(page).click();
  const scope = page.getByRole("dialog", { name: "Notifications" }).getByTestId("notification-scope");
  await expect(scope).toContainText("Evaluation period");
  await expect(scope).toContainText("historical data, not live alerts");
  await ready(page, "/notifications");
  const detailed = page.getByTestId("notification-scope");
  await expect(detailed).toContainText("nothing here arrives in real time");
  await detailed.getByRole("link", { name: "incident queue" }).click();
  await expect(page).toHaveURL(/\/incidents\?split=train$/);
  expect(filters.periods.test.start_date > filters.periods.train.start_date).toBe(true);
});

test("the panel closes with Escape and links to the full history", async ({ page }) => {
  await ready(page, "/anomalies");
  await bell(page).click();
  const panel = page.getByRole("dialog", { name: "Notifications" });
  await expect(panel).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(panel).toHaveCount(0);
  await bell(page).click();
  await panel.getByRole("link", { name: "Open notification history" }).click();
  await expect(page).toHaveURL(/\/notifications$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Notifications");
  await expect(page.getByTestId("notification-scope")).toContainText("historical data, not live alerts");
});
