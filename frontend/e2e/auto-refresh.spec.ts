import { expect, test } from "@playwright/test";
import { seedPortfolio } from "./fixtures/portfolio";
import { marketDataCollectionFixture } from "../tests/fixtures";

test("visible pages refresh each minute, pause when hidden or editing, then resume", async ({page}) => {
  await page.clock.install({time:new Date("2026-12-30T12:00:00Z")});
  await seedPortfolio(page);
  const calls:string[]=[];
  let analytics=0;
  await page.route("**/api/analytics/portfolio",route=>{analytics++;return route.fallback();});
  await page.route("**/api/market-data/refresh**",route=>{
    calls.push(new URL(route.request().url()).searchParams.get("automatic")??"manual");
    return route.fulfill({json:marketDataCollectionFixture});
  });
  await page.goto("/");
  await expect(page.getByRole("heading",{name:"总览",exact:true})).toBeVisible();
  await expect.poll(()=>analytics).toBeGreaterThan(0);
  const initial=analytics;
  await page.clock.fastForward(60_000);
  await expect.poll(()=>calls).toEqual(["true"]);
  await expect.poll(()=>analytics).toBeGreaterThan(initial);
  await page.evaluate(()=>Object.defineProperty(document,"visibilityState",{configurable:true,value:"hidden"}));
  await page.clock.fastForward(120_000);
  expect(calls).toEqual(["true"]);
  await page.evaluate(()=>Object.defineProperty(document,"visibilityState",{configurable:true,value:"visible"}));
  await page.clock.fastForward(60_000);
  await expect.poll(()=>calls).toEqual(["true","true"]);
  await page.getByRole("link",{name:"再平衡",exact:true}).click();
  await page.clock.fastForward(120_000);
  expect(calls).toEqual(["true","true"]);
  await page.getByRole("link",{name:"持仓与成本",exact:true}).click();
  await page.getByRole("button",{name:"添加持仓"}).click();
  await expect(page.getByRole("dialog",{name:"添加持仓"})).toBeVisible();
  await page.clock.fastForward(120_000);
  expect(calls).toEqual(["true","true"]);
  await page.getByRole("dialog",{name:"添加持仓"}).getByRole("button",{name:"取消",exact:true}).click();
  await expect(page.getByRole("dialog",{name:"添加持仓"})).toHaveCount(0);
  await page.clock.fastForward(60_000);
  await expect.poll(()=>calls).toEqual(["true","true","true"]);
  await page.getByRole("button",{name:"刷新",exact:true}).click();
  await expect.poll(()=>calls).toEqual(["true","true","true","manual"]);
});


test("slow automatic request never overlaps and a failure leaves the page usable", async ({page}) => {
  await page.clock.install({time:new Date("2026-12-30T12:00:00Z")});
  await seedPortfolio(page);
  let calls=0;
  let release!:()=>void;
  const wait=new Promise<void>(resolve=>{release=resolve;});
  await page.route("**/api/market-data/refresh**",async route=>{
    calls++;
    if(calls===1){
      await wait;
      return route.fulfill({status:503,json:{detail:{code:"TEST",message:"unavailable"}}});
    }
    return route.fulfill({json:marketDataCollectionFixture});
  });
  await page.goto("/");
  await expect(page.getByRole("heading",{name:"总览",exact:true})).toBeVisible();
  await page.clock.fastForward(60_000);
  await expect.poll(()=>calls).toBe(1);
  await page.clock.fastForward(120_000);
  expect(calls).toBe(1);
  release();
  await expect(page.getByRole("button",{name:"刷新",exact:true})).toBeEnabled();
  await expect(page.getByText("刷新失败，已保留当前市场数据。")).toHaveCount(0);
  await page.clock.fastForward(60_000);
  await expect.poll(()=>calls).toBe(2);
});

test("automatic market refresh updates daily performance without reloading the page", async ({page}) => {
  await page.clock.install({time:new Date("2026-12-30T12:00:00Z")});
  await seedPortfolio(page);
  let pnl="10";
  await page.route("**/api/market-data/refresh**",route=>{
    pnl="100";
    return route.fulfill({json:marketDataCollectionFixture});
  });
  await page.route("**/api/performance**",route=>{
    const row={date_from:"2026-12-30",date_to:"2026-12-30",coverage_from:"2026-12-30",
      coverage_to:"2026-12-30",pnl,return_rate:"0.0001",complete:true,reason:null,contributions:[]};
    return route.fulfill({json:{first_snapshot_date:"2026-12-01",latest_snapshot_date:"2026-12-30",
      currency:"CNY",methodology:"holding_book_pnl_delta",summary:row,days:[row],months:[row],years:[row]}});
  });
  await page.goto("/performance");
  const day=page.getByRole("button",{name:/2026-12-30 /});
  await expect(day).toContainText("+10");
  // Keep selection across the update, proving the page was not reloaded.
  await day.click();
  await expect(day).toHaveAttribute("aria-pressed","true");
  await page.clock.fastForward(60_000);
  await expect(day).toContainText("+100");
  await expect(day).toHaveAttribute("aria-pressed","true");
});

test("switching between read-only pages keeps the one-minute timer running", async ({page}) => {
  await page.clock.install({time:new Date("2026-12-30T12:00:00Z")});
  await seedPortfolio(page);
  let calls=0;
  await page.route("**/api/market-data/refresh**",route=>{
    calls++;
    return route.fulfill({json:marketDataCollectionFixture});
  });
  await page.goto("/");
  await expect(page.getByRole("heading",{name:"总览",exact:true})).toBeVisible();
  await page.clock.fastForward(30_000);
  await page.getByRole("link",{name:"持仓与成本",exact:true}).click();
  await expect(page.getByRole("button",{name:"添加持仓"})).toBeVisible();
  expect(calls).toBe(0);
  await page.clock.fastForward(30_000);
  await expect.poll(()=>calls).toBe(1);
});
