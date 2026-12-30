import { expect, test } from "@playwright/test";
import { seedPortfolio } from "./fixtures/portfolio";

test("liquid glass shell floats above the canvas without obscuring data",async({page},testInfo)=>{
  await seedPortfolio(page);
  await page.setViewportSize({width:1440,height:960});
  await page.goto("/");
  const nav=page.getByRole("complementary",{name:"主导航"});
  const toolbar=page.getByRole("banner");
  const metrics=page.getByRole("region",{name:"组合汇总指标"});
  await expect(metrics).toContainText("1,268,420.00");
  await expect.poll(()=>nav.evaluate(el=>el.getBoundingClientRect().left)).toBeGreaterThanOrEqual(8);
  await expect.poll(()=>toolbar.evaluate(el=>el.getBoundingClientRect().top)).toBeGreaterThanOrEqual(8);
  await expect.poll(()=>toolbar.evaluate(el=>getComputedStyle(el).borderRadius)).not.toBe("0px");
  await expect.poll(()=>page.locator("body").evaluate(el=>getComputedStyle(el).backgroundImage)).toContain("radial-gradient");
  await expect.poll(()=>metrics.evaluate(el=>getComputedStyle(el).backgroundImage)).toContain("gradient");
  await expect(page.getByRole("group",{name:/核心池市值走势/})).toBeVisible();
  await page.screenshot({path:testInfo.outputPath("glass-desktop.png"),animations:"disabled"});
  for(const width of [1024,390,320]){
    await page.setViewportSize({width,height:844});
    await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    await expect(toolbar).toBeVisible();
    if(width<=760){
      await page.getByRole("button",{name:"打开导航"}).click();
      const mobileNav=page.getByRole("dialog",{name:"主导航"});
      await expect(mobileNav).toBeVisible();
      await expect.poll(()=>mobileNav.evaluate(el=>el.getBoundingClientRect().left)).toBeGreaterThanOrEqual(6);
      if(width===390) await page.screenshot({path:testInfo.outputPath("glass-mobile-navigation.png"),animations:"disabled"});
      await page.getByRole("button",{name:"关闭导航"}).click();
      await expect(mobileNav).toBeHidden();
    }
    if(width===390) await page.screenshot({path:testInfo.outputPath("glass-mobile.png"),animations:"disabled",fullPage:true});
  }
  await page.getByRole("button",{name:"隐藏总览金额"}).click();
  await expect(metrics).not.toContainText("1,268,420.00");
  await page.getByRole("button",{name:"显示总览金额"}).click();
  await expect(metrics).toContainText("1,268,420.00");
});
