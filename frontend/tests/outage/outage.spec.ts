// Starts with NO backend, then starts, stops and restarts the real API, checking what the user sees.
import { expect, test } from "@playwright/test";
import { spawn, type ChildProcess } from "node:child_process";
import path from "node:path";

const ROOT = path.resolve(process.cwd(), "..");
const HEALTH = "http://127.0.0.1:8000/api/health";

async function isUp(): Promise<boolean> {
  try { return (await fetch(HEALTH, { signal: AbortSignal.timeout(1500) })).ok; } catch { return false; }
}

async function waitFor(predicate: () => Promise<boolean>, ms = 40_000) {
  const end = Date.now() + ms;
  while (Date.now() < end) { if (await predicate()) return; await new Promise((r) => setTimeout(r, 300)); }
  throw new Error("timed out");
}

function startBackend(): ChildProcess {
  // Same module path as the documented command; run from the repository root.
  return spawn("python", ["-m", "uvicorn", "backend.api.main:app", "--host", "127.0.0.1", "--port", "8000"],
    { cwd: ROOT, stdio: "ignore", windowsHide: true });
}

async function stopBackend(proc: ChildProcess) {
  proc.kill();
  await waitFor(async () => !(await isUp()));
}

test("the app reports a stopped backend and recovers by itself when it starts again", async ({ page }) => {
  expect(await isUp(), "port 8000 must be free before this test").toBe(false);
  const consoleErrors: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text()); });

  // 1. Backend down: banner + error state with the command, no endless loading.
  await page.goto("/");
  await expect(page.getByTestId("api-status")).toContainText("is not reachable");
  await expect(page.getByTestId("api-status")).toContainText("uvicorn backend.api.main:app --reload --reload-dir backend");
  await expect(page.getByRole("alert").first()).toContainText("cannot be reached", { timeout: 20_000 });
  await expect(page.getByRole("status").filter({ hasText: "Loading" })).toHaveCount(0);

  // 2. Backend starts: the same page recovers without a reload.
  let backend = startBackend();
  try {
    await waitFor(isUp);
    await expect(page.getByTestId("api-status")).toHaveCount(0);
    await expect(page.locator("#kpis").getByText("Transactions")).toBeVisible();
    await expect(page.getByRole("img", { name: /Daily network transactions/ })).toBeVisible();
    await expect(page.getByRole("alert")).toHaveCount(0);

    // 3. Backend stops mid-session: navigating shows the outage clearly.
    await stopBackend(backend);
    await page.getByRole("link", { name: "Merchants" }).first().click();
    await expect(page.getByTestId("api-status")).toBeVisible({ timeout: 20_000 });
    await expect(page.getByRole("alert").first()).toBeVisible({ timeout: 20_000 });

    // 4. Restart: "Try again" works and the page recovers.
    backend = startBackend();
    await waitFor(isUp);
    const retry = page.getByRole("button", { name: "Try again" }).first();
    if (await retry.isVisible()) await retry.click();
    await expect(page.locator("tbody tr").first()).toBeVisible();
    await expect(page.getByTestId("api-status")).toHaveCount(0);
    await expect(page.getByRole("alert")).toHaveCount(0);
  } finally {
    backend.kill();
  }
  // Only the expected failed fetches while the API was down may appear in the console.
  const unexpected = consoleErrors.filter((e) => !/Failed to load resource|ERR_CONNECTION_REFUSED|net::/.test(e));
  expect(unexpected).toEqual([]);
});
