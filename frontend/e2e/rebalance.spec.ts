import { expect, test } from "@playwright/test";

import { seedPortfolio } from "./fixtures/portfolio";
import { holdingFixture, rebalancePreviewFixture } from "../tests/fixtures";

test("rebalance calculation and defaults persist without obsolete plan lifecycle", async ({ page }) => {
  await seedPortfolio(page);
  await page.goto("/rebalance");
  await expect(page.getByText("填写本次资金和约束条件后开始测算")).toBeVisible();
  await expect(page.getByRole("textbox", { name: "最小交易金额" })).toHaveCount(0);
  await page.getByRole("textbox", { name: "人民币" }).fill("12500");
  await page.getByRole("checkbox", { name: /允许卖出/ }).uncheck();
  await page.getByRole("button", { name: "开始测算" }).click();
  await expect(page.getByText("已在 1bp 精度内认证")).toBeVisible();
  await expect(page.getByText("净换汇：人民币换美元 ¥7,200")).toBeVisible();
  await expect(page.getByRole("row", { name: "518880 买入" })).toContainText("1,500");
  await expect(page.getByRole("button", { name: "保存方案" })).toHaveCount(0);

  await page.reload();
  await expect(page.getByRole("textbox", { name: "人民币" })).toHaveValue("12500");
  await expect(page.getByRole("checkbox", { name: /允许卖出/ })).not.toBeChecked();
  await expect(page.getByRole("button", { name: "开始测算" })).toBeVisible();
});

test("CSI reserved funds remain separate from new contributions", async ({ page }) => {
  await seedPortfolio(page, "balanced", { holdings: [{ ...holdingFixture, symbol: "510300", is_rebalance_preferred: true, trade_currency: "CNY" }] });
  let submitted: Record<string, unknown> = {};
  await page.route("**/api/rebalance/preview-jobs", async route => {
    submitted = route.request().postDataJSON();
    return route.fulfill({ json: { id: "preview", status: "succeeded", error: null,
      result: { ...rebalancePreviewFixture,
        csi_reserve: { existing_cny: "5000", additional_cny: "8000", total_cny: "13000" },
        result: { ...rebalancePreviewFixture.result, trades: [] },
      },
    } });
  });
  await page.goto("/rebalance");
  await page.getByRole("checkbox", { name: "暂缓买入沪深 300" }).check();
  await page.getByLabel("沪深 300 已预留现金").fill("5000");
  await page.getByLabel("本次新增人民币").fill("20000");
  await page.getByRole("button", { name: "开始测算" }).click();
  await expect(page.getByText("¥13,000.00")).toBeVisible();
  expect(submitted).toMatchObject({ csi_reserve_cny: "5000", available_cny: "20000" });
  await expect(page.getByRole("row", { name: "510300 预留" })).toContainText("8,000.00");
  await expect(page.getByText("本次无需下单")).toBeVisible();
});

test("optional rules use hover and keyboard focus without hiding trading constraints", async ({page}) => {
  await seedPortfolio(page);
  await page.setViewportSize({width:1024,height:768});
  await page.goto("/rebalance");
  const help=page.getByRole("button",{name:"最低净投入说明",exact:true});
  const text=page.getByText(/每次测算沿用此下限/);
  await expect(help).toBeVisible();
  await expect(text).toBeHidden();
  await expect(page.getByText("仅供规划，不连接券商、不自动下单。")).toBeVisible();
  await help.hover();
  await expect(text).toBeVisible();
  await page.mouse.move(5,5);
  await expect(text).toBeHidden();
  await page.keyboard.press("Tab");
  await help.focus();
  await expect(text).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(text).toBeHidden();
  await expect(page.getByRole("textbox",{name:"每月最低净投入"})).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
});
