// "Send email alert" on the incident page. No test sends a real email:
// - the "not configured" journey uses the REAL API and is skipped if the server is configured;
// - success and provider failure use simulated responses for the two email endpoints only.
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { API, resolvePath } from "./incidents";

async function get<T>(request: APIRequestContext, path: string): Promise<T> {
  const response = await request.get(`${API}${path}`);
  expect(response.ok(), path).toBeTruthy();
  return response.json() as Promise<T>;
}

async function openActive(page: Page, request: APIRequestContext) {
  const path = await resolvePath(request, "/incidents/:active");
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  return path.split("/").pop()!;
}

const panel = (page: Page) => page.locator("#email-alert");
const sendButton = (page: Page) => panel(page).getByRole("button", { name: /Send email alert|Sending|Send again/ });

function simulateConfigured(page: Page) {
  return page.route("**/api/alerts/email/status", (route) => route.fulfill({
    status: 200, contentType: "application/json",
    body: JSON.stringify({ configured: true, message: "Email alerts are configured.", missing: [], problems: [],
      recipients: ["a***@example.com"], auto_send: false, provider: "resend" }),
  }));
}

test("without server configuration the action explains what is missing and sends nothing", async ({ page, request }) => {
  const status = await get<{ configured: boolean; message: string }>(request, "/api/alerts/email/status");
  test.skip(status.configured, "the API has real email settings; this test never sends a real email");
  expect(status.message).toMatch(/not configured|invalid values/);
  const posts: string[] = [];
  page.on("request", (r) => { if (r.method() === "POST") posts.push(r.url()); });
  const id = await openActive(page, request);
  // Missing or invalid settings: the panel shows the server's own explanation.
  await expect(panel(page).getByTestId("email-not-configured")).toHaveText(status.message);
  await expect(sendButton(page)).toBeDisabled();
  expect(posts).toEqual([]);
  // The preview is available without configuration and is clearly historical.
  const href = await panel(page).getByRole("link", { name: /Preview email/ }).getAttribute("href");
  expect(href).toBe(`${API}/api/incidents/${id}/email-alert/preview`);
  const preview = await request.get(href!);
  expect(preview.ok()).toBeTruthy();
  const html = await preview.text();
  expect(html).toContain("not a real-time alert");
  expect(html).toContain(id);
  expect(html.toLowerCase()).not.toContain("fraud");
});

test("informational incidents cannot be emailed", async ({ page, request }) => {
  const atypical = (await get<{ items: { incident_id: string }[] }>(request,
    "/api/incidents?split=all&incident_type=MERCHANT_ATYPICAL&limit=1")).items[0];
  test.skip(!atypical, "no atypical-pattern incident in this run");
  await simulateConfigured(page);
  await page.goto(`/incidents/${atypical.incident_id}`);
  await expect(panel(page)).toContainText("are not emailed");
  await expect(sendButton(page)).toBeDisabled();
});

test("sending shows a loading state, then the success message; the request carries no recipient", async ({ page, request }) => {
  await simulateConfigured(page);
  const sent: { body: string | null; url: string; action?: string }[] = [];
  await page.route("**/api/incidents/*/email-alert", async (route) => {
    sent.push({ body: route.request().postData(), url: route.request().url(),
      action: route.request().headers()["x-satim-action"] });
    await new Promise((r) => setTimeout(r, 600));
    const id = route.request().url().split("/").at(-2);
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({
      status: "sent", incident_id: id, severity: "critical", recipients: ["a***@example.com"],
      provider_id: "simulated-123", sent_at: "2026-11-27T10:15:00+00:00", historical: true }) });
  });
  const id = await openActive(page, request);
  await expect(panel(page)).toContainText("a***@example.com");
  await sendButton(page).click();
  await expect(panel(page).getByRole("button", { name: "Sending…" })).toBeDisabled();
  await expect(panel(page).getByTestId("email-sent")).toContainText("Email alert sent to a***@example.com");
  await expect(panel(page).getByRole("button", { name: "Send again" })).toBeEnabled();
  expect(sent).toHaveLength(1);
  expect(sent[0].url).toBe(`${API}/api/incidents/${id}/email-alert`);
  expect(sent[0].body ?? "").not.toContain("@");
  expect(sent[0].action).toBe("send-email-alert");
});

test("a provider failure shows a useful error", async ({ page, request }) => {
  await simulateConfigured(page);
  await page.route("**/api/incidents/*/email-alert", (route) => route.fulfill({
    status: 502, contentType: "application/json",
    body: JSON.stringify({ detail: "The email provider refused the alert (HTTP 403): The domain is not verified." }) }));
  await openActive(page, request);
  await sendButton(page).click();
  await expect(panel(page).getByTestId("email-error")).toContainText("The email alert was not sent.");
  await expect(panel(page).getByTestId("email-error")).toContainText("domain is not verified");
  await expect(sendButton(page)).toBeEnabled();
});
