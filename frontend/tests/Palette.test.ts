import { assetColor, pnlTone } from "../src/features/analytics/palette";

it("keeps stable asset colors across aliases and custom groups", () => {
  expect(assetColor("标普 500")).toBe(assetColor("VOO"));
  expect(assetColor("纳斯达克100")).toBe(assetColor("纳指 100"));
  expect(assetColor("自定义 组合")).toBe(assetColor("自定义组合"));
  expect(new Set(["沪深300", "黄金", "红利低波100", "标普500", "纳指100"].map(assetColor)).size).toBe(5);
});

it("uses neutral styling for zero P&L", () => {
  expect(["-0.1", "0.00", "1"].map(pnlTone)).toEqual(["loss", "flat", "gain"]);
});
