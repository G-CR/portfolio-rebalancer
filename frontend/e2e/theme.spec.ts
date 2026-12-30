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

test("theme follows system, supports manual overrides and survives reloads", async ({page}, testInfo) => {
  await seedPortfolio(page);
  await page.setViewportSize({width:1440,height:960});
  await page.emulateMedia({colorScheme:"dark"});
  await page.goto("/");
  const html = page.locator("html");
  const theme = page.getByRole("combobox",{name:"外观主题"});
  await expect(theme).toHaveValue("system");
  await expect(html).toHaveAttribute("data-theme","dark");
  await expect.poll(()=>html.evaluate(el=>getComputedStyle(el).colorScheme)).toBe("dark");
  await expect(page.getByRole("region",{name:"组合汇总指标"})).toContainText("1,268,420.00");
  await page.screenshot({path:testInfo.outputPath("dark-desktop.png"),animations:"disabled",fullPage:true});
  // Dark palette text must pass AA on opaque panels and the two P&L fills.
  const ratios = await html.evaluate(el => {
    const cs = getComputedStyle(el);
    const lum = (value: string) => {
      const hex = value.trim();
      const channels = [1,3,5].map(i=>parseInt(hex.slice(i,i+2),16)/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4);
      return channels[0]*.2126+channels[1]*.7152+channels[2]*.0722;
    };
    return [["--color-ink","--color-surface"],["--color-muted","--color-surface"],["--color-actual","--color-surface"],["--color-gain","--theme-gain-bg"],["--color-loss","--theme-loss-bg"]].map(([fg,bg])=>{
      const a=lum(cs.getPropertyValue(fg)), b=lum(cs.getPropertyValue(bg));
      return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    });
  });
  for (const ratio of ratios) expect(ratio).toBeGreaterThanOrEqual(4.5);
  await theme.selectOption("light");
  await expect(html).toHaveAttribute("data-theme","light");
  await page.reload();
  await expect(theme).toHaveValue("light");
  await expect(html).toHaveAttribute("data-theme","light");
  await theme.selectOption("dark");
  await page.emulateMedia({colorScheme:"light"});
  await expect(html).toHaveAttribute("data-theme","dark");
  await theme.selectOption("system");
  await expect(html).toHaveAttribute("data-theme","light");
  await page.emulateMedia({colorScheme:"dark"});
  await expect(html).toHaveAttribute("data-theme","dark");
  await page.setViewportSize({width:390,height:844});
  await page.getByRole("button",{name:"打开导航"}).click();
  await expect(theme).toBeVisible();
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:testInfo.outputPath("dark-mobile-nav.png"),animations:"disabled"});
  await page.getByRole("button",{name:"关闭导航"}).click();
  await page.screenshot({path:testInfo.outputPath("dark-mobile.png"),animations:"disabled",fullPage:true});
});

test("dark theme works across routes and on the signed-out page", async ({page}, testInfo) => {
  await seedPortfolio(page);
  await page.emulateMedia({colorScheme:"dark",reducedMotion:"reduce"});
  await page.clock.install({time:new Date("2026-12-29T07:00:00Z")});
  await page.route("**/api/performance**",route=>route.fulfill({json:new URL(route.request().url()).searchParams.has("from_date")?report:{...report,summary:cumulativeReport}}));
  await page.setViewportSize({width:1440,height:960});
  for(const path of ["/","/holdings","/rebalance","/performance","/allocation","/history","/data-sources"]){
    await page.goto(path);
    await expect(page.locator("html")).toHaveAttribute("data-theme","dark");
    await expect(page.getByRole("banner")).toBeVisible();
    await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    if(path==="/performance") await expect(page.getByRole("button",{name:/2026-12-29 /})).toContainText("+123");
    if(path==="/performance" || path==="/holdings"){
      await page.waitForLoadState("networkidle");
      await page.screenshot({path:testInfo.outputPath(path.slice(1)+"-dark.png"),animations:"disabled",fullPage:true});
    }
  }
  await page.route("**/api/auth/session",route=>route.fulfill({json:{enabled:true,authenticated:false}}));
  await page.goto("/");
  await expect(page.getByRole("heading",{name:"欢迎回来"})).toBeVisible();
  await expect(page.getByRole("combobox",{name:"外观主题"})).toHaveValue("system");
  await page.screenshot({path:testInfo.outputPath("dark-login.png"),animations:"disabled"});
  await page.getByRole("combobox",{name:"外观主题"}).selectOption("light");
  await expect(page.locator("html")).toHaveAttribute("data-theme","light");
});
