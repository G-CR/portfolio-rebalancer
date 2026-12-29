import { expect, test } from "@playwright/test";

import { seedPortfolio } from "./fixtures/portfolio";

test("dashboard remains functional at supported widths", async ({ page }, testInfo) => {
  await seedPortfolio(page, "balanced");
  for (const viewport of [
    { width: 1440, height: 900, name: "desktop" },
    { width: 1024, height: 768, name: "compact" },
    { width: 390, height: 844, name: "mobile" },
  ]) {
    await page.setViewportSize(viewport);
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "配置在目标区间内" })).toBeVisible();
    await expect(page.getByRole("table", { name: "各类资产占比对比" })).toBeVisible();
    await expect(page.getByRole("group", { name: /核心池市值走势/ })).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    expect(overflow).toBe(false);
    await expect(page.getByRole("button", { name: "隐藏总览金额" })).toBeVisible();
    // Capture the revised UI in ignored local test artifacts, not in the public repository.
    await page.screenshot({ path: testInfo.outputPath(`dashboard-${viewport.name}.png`), animations: "disabled", fullPage: true });
  }
});

test("empty portfolio keeps the asset configuration entry point", async ({ page }) => {
  await seedPortfolio(page, "empty");
  await page.goto("/");
  await expect(page.getByText("开始建立组合")).toBeVisible();
  await page.getByRole("link", { name: "资产配置" }).click();
  await expect(page.getByRole("heading", { name: "资产配置", level: 1 })).toBeVisible();
});


test("overview hides balances and handles sparse history", async ({ page }) => {
  await seedPortfolio(page);
  await page.route("**/api/snapshots?*", route => route.fulfill({ json: { items: [], total: 0 } }));
  await page.goto("/");
  await expect(page.getByText(/至少需要两条完整快照/)).toBeVisible();
  await page.getByRole("button", { name: "30天" }).click();
  await expect(page.getByRole("button", { name: "30天" })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "隐藏总览金额" }).click();
  await expect(page.getByText("1,268,420.00")).toHaveCount(0);
  await expect(page.getByText("盈亏拆分")).toHaveCount(0);
  await page.getByRole("button", { name: "显示总览金额" }).click();
  await expect(page.getByText("1,268,420.00")).toBeVisible();
});
