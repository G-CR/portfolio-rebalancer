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


test("contribution treemap fills one rectangle with exact amount-weighted areas on mobile and desktop",async({page})=>{
  await page.clock.install({time:new Date("2026-12-29T07:00:00Z")});
  await seedPortfolio(page);
  const contributions=[{holding_id:"a",symbol:"A",name:"多元宽基",pnl:"-50"},{holding_id:"b",symbol:"B",name:"海外宽基",pnl:"35"},{holding_id:"c",symbol:"C",name:"红利指数",pnl:"10"},{holding_id:"d",symbol:"D",name:"小贡献",pnl:"5"},{holding_id:"e",symbol:"E",name:"零贡献",pnl:"0"}];
  const result={...report,summary:{...summary,pnl:"0",contributions}};
  await page.route("**/api/performance**",route=>route.fulfill({json:result}));
  await page.setViewportSize({width:390,height:844});
  await page.goto("/performance");
  const chart=page.getByRole("group",{name:"标的收益贡献矩形树图"});
  await expect(chart.getByRole("button")).toHaveCount(4);
  for(const width of [390,1440]){
    await page.setViewportSize({width,height:950});
    await expect.poll(async()=>chart.evaluate(el=>{
      const box=el.getBoundingClientRect();
      return Array.from(el.querySelectorAll("button")).map(b=>{const r=b.getBoundingClientRect();return Math.round(100*r.width*r.height/(box.width*box.height));});
    })).toEqual([50,35,10,5]);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  }
  await page.setViewportSize({width:390,height:844});
  await chart.getByRole("button",{name:/小贡献 D .*5\.0%/}).click();
  const section=page.getByRole("region",{name:"标的收益贡献"});
  await expect(section.getByRole("status")).toContainText("+5.00 元");
  await section.getByText("查看全部 5 个标的明细").click();
  await expect(section.getByText("零贡献（E）")).toBeVisible();
});


test("unified analysis keeps holdings and the calendar available under one navigation entry",async({page},testInfo)=>{
  await page.clock.install({time:new Date("2026-12-29T07:00:00Z")});
  await seedPortfolio(page);
  await page.route("**/api/performance**",route=>route.fulfill({json:{...report,summary:cumulativeReport}}));
  await page.setViewportSize({width:390,height:844});
  await page.goto("/analysis");
  await expect(page).toHaveURL(/\/performance\?tab=holdings$/);
  await expect(page.getByRole("heading",{name:"持仓明细"})).toBeVisible();
  await expect(page.getByRole("button",{name:/^累计收益/})).toContainText("−385.50");
  await expect(page.getByRole("columnheader",{name:"当前价（原币）"})).toBeVisible();
  expect(await page.getByRole("columnheader",{name:"浮动盈亏"}).evaluate(el=>el.getBoundingClientRect().right <= innerWidth)).toBe(true);
  await expect(page.getByRole("region",{name:"收益图表"})).toHaveCount(0);
  await page.getByRole("button",{name:"交易币种",exact:true}).click();
  await expect(page.getByRole("columnheader",{name:"交易币种市值"})).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  await page.screenshot({path:testInfo.outputPath("unified-holdings-mobile.png"),fullPage:true,animations:"disabled"});
  await page.getByRole("button",{name:"打开导航"}).click();
  const nav=page.getByRole("dialog",{name:"主导航"});
  await expect(nav.getByRole("link",{name:"盈亏分析"})).toHaveCount(0);
  await expect(nav.getByRole("link",{name:"收益分析"})).toHaveCount(1);
  await nav.getByRole("link",{name:"收益分析"}).click();
  await expect(page.getByRole("region",{name:"收益图表"})).toBeVisible();
  await page.getByRole("button",{name:"持仓盈亏",exact:true}).click();
  await expect(page.getByRole("heading",{name:"持仓明细"})).toBeVisible();
  await page.getByRole("button",{name:/本年收益/}).click();
  await expect(page.getByRole("button",{name:"本年",exact:true})).toHaveAttribute("aria-pressed","true");
  await expect(page.getByRole("region",{name:"收益图表"})).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading",{name:"持仓明细"})).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading",{name:"持仓明细"})).toBeVisible();
  await page.setViewportSize({width:1440,height:950});
  await expect(page.getByRole("link",{name:"收益分析"})).toBeVisible();
  await expect(page.getByRole("link",{name:"盈亏分析"})).toHaveCount(0);
  await page.screenshot({path:testInfo.outputPath("unified-holdings-desktop.png"),fullPage:true,animations:"disabled"});
});

test("calculation help appears on hover and disappears on mouse leave without reflow", async ({page},testInfo) => {
  await page.clock.install({time:new Date("2026-12-29T07:00:00Z")});
  await page.setViewportSize({width:1440,height:900});
  await seedPortfolio(page);
  await page.route("**/api/performance**", route=>route.fulfill({json:report}));
  await page.goto("/performance");
  const help=page.getByRole("button",{name:"按持仓账面盈亏计算",exact:true});
  await expect(help).toBeVisible();
  const text=page.getByText("不等于实际赚取的交易利润",{exact:false});
  await expect(text).toBeHidden();
  await expect(page.getByRole("button",{name:/2026-12-05 .*缺/})).toBeVisible();
  await help.scrollIntoViewIfNeeded();
  const height=await page.evaluate(()=>document.documentElement.scrollHeight);
  await help.hover();
  await expect(text).toBeVisible();
  const tip=page.getByRole("tooltip");
  await expect(tip).toBeInViewport({ratio:1});
  expect(await page.evaluate(()=>document.documentElement.scrollHeight)).toBe(height);
  await page.screenshot({path:testInfo.outputPath("hover-help.png"),animations:"disabled"});
  await page.mouse.move(5,5);
  await expect(text).toBeHidden();
  await help.hover();
  await expect(text).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(text).toBeHidden();
  await page.getByRole("button",{name:"持仓盈亏",exact:true}).click();
  await expect(help).toBeVisible();
});

test.describe("touch help",()=>{
  test.use({hasTouch:true,isMobile:true,viewport:{width:390,height:844}});
  test("tap opens the floating help and tapping outside closes it",async({page},testInfo)=>{
    await seedPortfolio(page);
    await page.route("**/api/performance**",route=>route.fulfill({json:report}));
    await page.goto("/performance");
    const help=page.getByRole("button",{name:"按持仓账面盈亏计算",exact:true});
    const text=page.getByText("不等于实际赚取的交易利润",{exact:false});
    await expect(text).toBeHidden();
    await help.scrollIntoViewIfNeeded();
    const height=await page.evaluate(()=>document.documentElement.scrollHeight);
    await help.tap();
    await expect(text).toBeVisible();
    const tip=page.getByRole("tooltip");
    await expect(tip).toBeInViewport({ratio:1});
    expect(await page.evaluate(()=>document.documentElement.scrollHeight)).toBe(height);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
    await page.screenshot({path:testInfo.outputPath("touch-help.png"),animations:"disabled"});
    await help.tap();
    await expect(text).toBeHidden();
    await help.tap();
    await expect(text).toBeVisible();
    await page.touchscreen.tap(5,5);
    await expect(text).toBeHidden();
  });
});

test("calendar highlights only the real positive and negative extremes of the visible range", async ({page}) => {
  await page.clock.install({time:new Date("2026-12-29T07:00:00Z")});
  await seedPortfolio(page);
  const makeDay=(date:string,pnl:string|null,rate:string|null,reason:string|null=null)=>({
    ...rows[0],date_from:date,date_to:date,pnl,return_rate:rate,reason,complete:reason===null
  });
  const mixed=[
    makeDay("2026-11-30","9000","0.9"),
    makeDay("2026-12-01","100","0.003"),
    makeDay("2026-12-02","320","0.001"),
    makeDay("2026-12-03","-300","-0.001"),
    makeDay("2026-12-04","-80","-0.007"),
    makeDay("2026-12-05",null,null,"market_closed"),
    makeDay("2026-12-07","0","0"),
    makeDay("2026-12-08",null,null,"snapshot_missing"),
    makeDay("2026-12-30","10000","1")
  ];
  let days=mixed;
  await page.route("**/api/performance**",route=>route.fulfill({json:{...report,days}}));
  await page.setViewportSize({width:390,height:844});
  await page.goto("/performance");
  const cell=(date:string)=>page.getByRole("button",{name:new RegExp(date+" ")});
  const gain=page.locator('[data-extreme="gain"]');
  const loss=page.locator('[data-extreme="loss"]');
  await expect(cell("2026-12-02")).toHaveAttribute("data-extreme","gain");
  await expect(cell("2026-12-03")).toHaveAttribute("data-extreme","loss");
  await expect(gain).toHaveCSS("background-color","rgb(169, 29, 53)");
  await expect(loss).toHaveCSS("background-color","rgb(7, 90, 62)");
  await expect(gain).toHaveCSS("color","rgb(255, 255, 255)");
  await expect(gain).toHaveCount(1);
  await expect(loss).toHaveCount(1);
  await expect(cell("2026-12-05")).not.toHaveAttribute("data-extreme");
  await expect(cell("2026-12-07")).not.toHaveAttribute("data-extreme");
  await expect(cell("2026-12-08")).not.toHaveAttribute("data-extreme");
  await page.getByRole("button",{name:"收益率",exact:true}).click();
  await expect(cell("2026-12-01")).toHaveAttribute("data-extreme","gain");
  await expect(cell("2026-12-04")).toHaveAttribute("data-extreme","loss");
  await page.getByRole("button",{name:"金额",exact:true}).click();
  await page.getByRole("button",{name:"当日",exact:true}).click();
  await expect(gain).toHaveCount(0);
  await expect(loss).toHaveCount(0);
  days=mixed.filter(d=>d.pnl===null||Number(d.pnl)<=0);
  await page.reload();
  await expect(cell("2026-12-03")).toHaveAttribute("data-extreme","loss");
  await expect(gain).toHaveCount(0);
  await expect(loss).toHaveCount(1);
  days=mixed.filter(d=>d.pnl===null||Number(d.pnl)>=0);
  await page.reload();
  await expect(cell("2026-12-02")).toHaveAttribute("data-extreme","gain");
  await expect(loss).toHaveCount(0);
  await expect(gain).toHaveCount(1);
  days=mixed.filter(d=>d.pnl===null||Number(d.pnl)===0);
  await page.reload();
  await expect(cell("2026-12-07")).toContainText("0");
  await expect(gain).toHaveCount(0);
  await expect(loss).toHaveCount(0);
});

test.describe("touch period toggle",()=>{
  test.use({hasTouch:true,isMobile:true,viewport:{width:390,height:844}});
  test("tapping the selected day, month or year restores whole-range contribution",async({page})=>{
    await page.clock.install({time:new Date("2026-12-29T07:00:00Z")});
    await seedPortfolio(page);
    await page.route("**/api/performance**",route=>route.fulfill({json:report}));
    await page.goto("/performance");
    const contribution=page.getByRole("region",{name:"标的收益贡献"});
    const reset=contribution.getByRole("button",{name:"查看整个区间"});
    for(const [grain,label] of [["日收益","2026-12-29"],["月收益","2026-12"],["年收益","2026年"]]){
      await page.getByRole("button",{name:grain,exact:true}).tap();
      const cell=page.getByRole("button",{name:new RegExp("^"+label+" ")});
      await expect(cell).toHaveAttribute("aria-pressed","false");
      await cell.tap();
      await expect(cell).toHaveAttribute("aria-pressed","true");
      await expect(reset).toBeVisible();
      await cell.tap();
      await expect(cell).toHaveAttribute("aria-pressed","false");
      await expect(reset).toHaveCount(0);
      await expect(contribution).toContainText("VOO");
    }
  });
});

test("target benchmark supports mobile and desktop, editable target, and independent book P&L",async({page},testInfo)=>{
  await page.clock.install({time:new Date("2026-12-29T07:00:00Z")});
  await seedPortfolio(page);
  await page.route("**/api/performance**",route=>route.fulfill({json:{...report,summary:cumulativeReport}}));
  const points=[
    {day:"2026-10-15",actual_pnl:"0",benchmark_pnl:"0",excess_pnl:"0",market_value:"107000",benchmark_value:"107000",net_contribution:"0",provisional:false},
    {day:"2026-11-15",actual_pnl:"-1024",benchmark_pnl:"529",excess_pnl:"-1553",market_value:"115976",benchmark_value:"117529",net_contribution:"10000",provisional:false},
    {day:"2026-12-29",actual_pnl:"-3189.16",benchmark_pnl:"1462.05",excess_pnl:"-4651.21",market_value:"132997.55",benchmark_value:"137648.76",net_contribution:"28668.99",provisional:true},
  ];
  await page.route("**/api/performance/benchmark?*",route=>{
    const rate=new URL(route.request().url()).searchParams.get("annual_rate");
    return route.fulfill({json:{annual_rate:rate,coverage_from:"2026-10-15",coverage_to:"2026-12-29",first_observation_date:"2026-08-17",initial_market_value:"107000",partial_reason:"quantity_mismatch",record_date_fallback_count:8,points}});
  });
  await page.setViewportSize({width:390,height:844});
  await page.goto("/performance");
  await page.getByRole("button",{name:"目标基准"}).click();
  const panel=page.getByRole("region",{name:"目标收益基准"});
  await expect(panel).toContainText("−4,651.21");
  await expect(panel).toContainText("2026-10-15 至 2026-12-29");
  await expect(panel.getByRole("img",{name:"实际收益与目标收益基准曲线"}).locator("svg.recharts-surface")).toBeVisible();
  for(const width of [390,320,1440]){
    await page.setViewportSize({width,height:900});
    await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  }
  await page.setViewportSize({width:390,height:844});
  await page.screenshot({path:testInfo.outputPath("target-benchmark-mobile.png"),fullPage:true,animations:"disabled"});
  const requested=page.waitForResponse(r=>r.url().includes("/benchmark?annual_rate=0.085"));
  await panel.getByLabel("目标年化（%）").fill("8.5");
  await panel.getByRole("button",{name:"应用目标"}).click();
  expect((await requested).status()).toBe(200);
  await page.reload();
  await expect(panel.getByLabel("目标年化（%）")).toHaveValue("8.5");
  await page.getByRole("button",{name:/累计收益/}).click();
  await expect(page.getByRole("button",{name:"收益日历"})).toHaveAttribute("aria-pressed","true");
  await expect(page.getByRole("button",{name:/^累计收益/})).toContainText("−385.50");
});
