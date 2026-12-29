import { expect, test } from "@playwright/test";
import { seedPortfolio } from "./fixtures/portfolio";

const values=[180,-115,64,-220,0,0,320,47,-125,180,-300,0,0,290,-140,-60,-120,95,0,0,-75,140,-65,260,-81,0,0,-59,123];
const rows=values.map((v,i)=>{
  const day="2026-12-"+String(i+1).padStart(2,"0");
  const missing=v===0;
  return {date_from:day,date_to:day,coverage_from:missing?null:day,coverage_to:missing?null:day,
    pnl:missing?null:String(v),return_rate:missing?null:String(v/100000),complete:!missing,
    reason:missing?"snapshot_missing":null,
    contributions:missing?[]:[{holding_id:"a",symbol:"510300",name:"沪深300",pnl:String(v)}]};
});
const summary={date_from:"2026-12-01",date_to:"2026-12-29",
  coverage_from:"2026-12-01",coverage_to:"2026-12-29",pnl:"339.00",return_rate:null,complete:false,reason:"daily_gaps",
  contributions:[{holding_id:"a",symbol:"510300",name:"沪深300",pnl:"-230.00"},{holding_id:"b",symbol:"159307",name:"红利低波100",pnl:"312.00"},{holding_id:"c",symbol:"VOO",name:"标普500",pnl:"257.00"}]};
const cumulativeReport={...summary,date_from:"2026-01-01",pnl:"-385.50",return_rate:"-0.03855",reason:"initial_baseline"};
const report={first_snapshot_date:"2026-11-30",latest_snapshot_date:"2026-12-29",currency:"CNY",
  methodology:"holding_book_pnl_delta",summary,days:rows,months:[summary],years:[cumulativeReport]};

test("performance calendar renders and switches in desktop and mobile with mock data",async({page},testInfo)=>{
  await page.clock.install({time:new Date("2026-12-29T07:00:00Z")});
  await seedPortfolio(page);
  await page.route("**/api/performance**",route=>route.fulfill({json:new URL(route.request().url()).searchParams.has("from_date")?report:{...report,summary:cumulativeReport}}));
  await page.setViewportSize({width:1440,height:1000});
  await page.goto("/performance");
  await expect(page.getByRole("heading",{name:"收益分析",level:2})).toBeVisible();
  const day=page.getByRole("button",{name:/2026-12-29 /});
  await expect(day).toContainText("+123");
  await page.screenshot({path:testInfo.outputPath("performance-desktop.png"),fullPage:true,animations:"disabled"});
  await page.getByRole("button",{name:"收益率",exact:true}).click();
  await expect(day).toContainText("%");
  await day.click();
  await expect(page.getByRole("region",{name:"标的收益贡献"})).toContainText("510300");
  await page.getByRole("button",{name:"月收益",exact:true}).click();
  await expect(page.getByRole("button",{name:/2026-12 /})).toBeVisible();
  await page.getByRole("button",{name:"日收益",exact:true}).click();
  await page.getByRole("button",{name:"金额",exact:true}).click();
  await page.setViewportSize({width:390,height:844});
  await expect(day).toBeVisible();
  const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth);
  expect(overflow).toBe(false);
  await page.screenshot({path:testInfo.outputPath("performance-mobile.png"),fullPage:true,animations:"disabled"});
  const cumulative=page.getByRole("button",{name:/累计收益/});
  await expect(cumulative).toContainText("−385.50");
  await expect(page.getByRole("button",{name:/本年收益/})).toContainText("−385.50");
  await cumulative.click();
  await expect(page.getByRole("button",{name:/全部累计收益/})).toContainText("−385.50");
  await page.getByRole("button",{name:"收益率",exact:true}).click();
  await expect(page.getByRole("button",{name:/全部累计收益/})).toContainText("−3.86%");
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);

});

test("mobile year and month tabs cannot display a one-day value as a calendar period", async ({page}) => {
  await page.clock.install({time:new Date("2026-12-29T07:00:00Z")});
  await page.setViewportSize({width:390,height:844});
  await seedPortfolio(page);
  const daily={...rows[28],pnl:"-140.20",return_rate:"-0.0014"};
  const monthly={...summary,pnl:"-113.39",return_rate:"-0.0011"};
  const annual={...cumulativeReport,pnl:"-3307.87",return_rate:"-0.033"};
  await page.route("**/api/performance**",route=>{
    const from=new URL(route.request().url()).searchParams.get("from_date");
    const selected=from==="2026-12-29"?daily:from==="2026-12-01"?monthly:annual;
    return route.fulfill({json:{...report,summary:selected,days:[daily],
      months:[from==="2026-12-29"?daily:monthly],
      years:[from==="2026-12-29"?daily:from==="2026-12-01"?monthly:annual]}});
  });
  await page.goto("/performance");
  await page.getByRole("button",{name:"当日",exact:true}).click();
  await expect(page.getByRole("button",{name:/2026-12-29 /})).toContainText("−140");
  await page.getByRole("button",{name:"年收益",exact:true}).click();
  await expect(page.getByRole("button",{name:"全部",exact:true})).toHaveAttribute("aria-pressed","true");
  await expect(page.getByRole("button",{name:/2026年 /})).toContainText("−3,307.87");
  await page.getByRole("button",{name:"月收益",exact:true}).click();
  await expect(page.getByRole("button",{name:"本年",exact:true})).toHaveAttribute("aria-pressed","true");
  await expect(page.getByRole("button",{name:/2026-12 /})).toContainText("−113.39");
  await page.getByRole("button",{name:"柱状图",exact:true}).click();
  await expect(page.getByRole("button",{name:/2026-12 /})).toContainText("−113.39");
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
});
