import { expect, test } from "@playwright/test";

/**
 * Runs against a real dashboard backed by the real API (see playwright.config.ts).
 * Requires the API to have the recorded demonstrations imported (POST /demonstrations/import).
 */

test.beforeEach(async ({ page }) => {
  await page.goto("/");
});

test.describe("canonical data and restricted-mode presentation", () => {
  test("overview shows real counts, all four verdicts and the residual-risk notice", async ({ page }) => {
    await expect(page.getByRole("heading", { level: 1, name: "Overview" })).toBeVisible();
    await expect(page.getByTestId("risk-notice")).toContainText("Residual risk notice");
    await expect(page.getByTestId("risk-notice")).toContainText("general user-supplied patch execution is DISABLED");
    for (const v of ["PASS", "FAIL", "CRITICAL_FAIL", "INVALID_RUN"]) {
      await expect(page.getByTestId(`stat-${v.toLowerCase().replace(/_/g, "-")}`)).toContainText(v);
    }
    await expect(page.getByTestId("verdict-counts")).toBeVisible();
    // The page must not claim general patch execution anywhere.
    await expect(page.getByText("general patch execution: disabled")).toBeVisible();
  });

  test("navigation is keyboard operable", async ({ page }) => {
    await page.keyboard.press("Tab"); // skip link
    await expect(page.getByRole("link", { name: "Skip to main content" })).toBeFocused();
    await page.keyboard.press("Tab"); // banner home link
    await expect(page.getByRole("link", { name: "MedCode Assurance Lab home" })).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(page.getByTestId("nav-overview")).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(page.getByTestId("nav-tasks")).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/tasks$/);
    await expect(page.getByRole("heading", { level: 1, name: "Task Library" })).toBeVisible();
    await expect(page.getByTestId("task-table")).toContainText("cdi-001");
  });

  test("runs list and run detail expose one canonical verdict record", async ({ page }) => {
    await page.getByTestId("nav-runs").click();
    await expect(page.getByRole("heading", { level: 1, name: "Evaluation Runs" })).toBeVisible();
    const firstRow = page.getByTestId("run-row").first();
    await expect(firstRow).toBeVisible();
    await firstRow.getByRole("link").click();
    await expect(page.getByTestId("verdict-summary")).toBeVisible();
    await expect(page.getByTestId("observations")).toBeVisible();
    await expect(page.getByTestId("diagnostic-scores")).toContainText("never change the verdict");
    // The canonical event history must be rendered. Do not depend on which run is listed first: a replay-only
    // installation lists the staged interruption replay (platform-invalid-run-worker-restart) first, and its
    // history starts at QUEUED because no oracle ever ran for it; every other run starts at RECEIVED.
    await expect(page.getByTestId("events")).toContainText(/RECEIVED|QUEUED/);
    const badge = page.locator('[data-testid^="verdict-badge-"]').first();
    await expect(badge).toBeVisible();
    const text = (await badge.textContent()) ?? "";
    expect(["PASS", "FAIL", "CRITICAL_FAIL", "INVALID_RUN", "NO VERDICT"]).toContain(text.trim());
  });

  test("demonstrations are labelled RECORDED REPLAY and classified", async ({ page }) => {
    await page.getByTestId("nav-demonstrations").click();
    await expect(page.getByRole("heading", { level: 1, name: "Evidence Explorer" })).toBeVisible();
    const cards = page.getByTestId("demo-card");
    expect(await cards.count()).toBeGreaterThan(0);
    await expect(page.getByTestId("replay-badge").first()).toContainText("RECORDED REPLAY");
    await expect(page.getByTestId("replay-badge").first()).toContainText("PUBLIC");
    await cards.first().getByRole("link").click();
    await expect(page.getByTestId("replay-explanation")).toContainText("recorded replay, not a new run");
    await expect(page.getByTestId("replay-artifacts")).toContainText("digests only");
  });

  test("research page is explicitly empty", async ({ page }) => {
    await page.getByTestId("nav-research").click();
    await expect(page.getByTestId("research-status-code")).toHaveText("NO_EXPERIMENTS_RECORDED");
    await expect(page.getByTestId("research-status")).toContainText("Nothing on this page is a result");
  });

  test("administration shows the restricted policy and absent assurances", async ({ page }) => {
    await page.getByTestId("nav-administration").click();
    await expect(page.getByTestId("policy-mode")).toHaveText("TRUSTED_SAMPLES_ONLY");
    await expect(page.getByTestId("general-patch-execution")).toHaveText("DISABLED");
    await expect(page.getByTestId("signing-approved")).toHaveText("NONE");
    await expect(page.getByTestId("host-profile")).toContainText("Linux");
  });

  test("no horizontal overflow at the viewport width", async ({ page }) => {
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(1);
  });
});
