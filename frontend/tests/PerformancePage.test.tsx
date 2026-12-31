import { screen, within, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { renderWithProviders } from "./testProviders";
import { portfolioFixture } from "./fixtures";
import { ContributionTreemap } from "../src/features/performance/ContributionTreemap";
import { PerformancePage } from "../src/pages/PerformancePage";
import { shanghaiDate } from "../src/features/snapshots/dateTime";

const today = shanghaiDate();
const month = today.slice(0,7) + "-01";
const year = today.slice(0,4) + "-01-01";
const row = (start: string, end: string, pnl: string | null, rate: string | null, reason: string | null = null) => ({
  date_from: start, date_to: end, coverage_from: pnl === null ? null : start,
  coverage_to: pnl === null ? null : end, pnl, return_rate: rate, complete: reason === null,
  reason, contributions: pnl === null ? [] : [{holding_id:"a",symbol:"510300",name:"沪深300",pnl}],
});
const report = {
  first_snapshot_date:year, latest_snapshot_date:today, currency:"CNY",
  methodology:"holding_book_pnl_delta", summary:row(month,today,"20","0.02"),
  days:[row(today,today,"12","0.012")],
  months:[row(month,today,"20","0.02")], years:[row(year,today,"32","0.032")],
};

describe("PerformancePage", () => {
  it("renders the calendar, switches to estimated return, and shows the daily asset contribution", async () => {
    const user = userEvent.setup();
    renderWithProviders(<PerformancePage/>,{handlers:[http.get("/api/performance", () => HttpResponse.json(report))]});
    const date = await screen.findByRole("button",{name: new RegExp(today)});
    expect(date).toHaveTextContent("+12");
    await user.click(screen.getByRole("button",{name:"收益率"}));
    expect(date).toHaveTextContent("+1.20%");
    await user.click(date);
    expect(within(screen.getByRole("region",{name:"标的收益贡献"})).getByText("510300")).toBeInTheDocument();
  });
  it("offers month, year and custom controls, and changes requested interval", async () => {
    const queries: string[] = [];
    const user = userEvent.setup();
    renderWithProviders(<PerformancePage/>, {handlers:[http.get("/api/performance", ({request}) => {
      queries.push(new URL(request.url).searchParams.toString());
      return HttpResponse.json(report);
    })]});
    await screen.findByRole("button",{name:"月收益"});
    await user.click(screen.getByRole("button",{name:"月收益"}));
    expect(await screen.findByRole("button",{name:new RegExp(today.slice(0,7))})).toBeInTheDocument();
    await user.click(screen.getByRole("button",{name:"自定义"}));
    expect(screen.getByLabelText("开始日期")).toBeInTheDocument();
    await user.click(screen.getByRole("button",{name:"应用区间"}));
    expect(queries.some(q => q.includes("from_date="))).toBe(true);
  });
  it("does not represent an unavailable result as zero", async () => {
    const unavailable = row(today,today,null,null,"snapshot_missing");
    renderWithProviders(<PerformancePage/>, {handlers:[http.get("/api/performance", () => HttpResponse.json({...report,summary:unavailable,days:[unavailable],months:[],years:[]}))]});
    const button = await screen.findByRole("button",{name:new RegExp(today)});
    expect(button).toHaveTextContent("—");
    expect(button).not.toHaveTextContent("+0");
  });
});

it("does not promote historical unknown subtotal into a period total",async()=>{
  const part={...row(month,today,null,null,"transaction_amount_missing"),partial_pnl:"15",known_days:2,total_days:3};
  renderWithProviders(<PerformancePage/>,{handlers:[http.get("/api/performance",()=>HttpResponse.json({...report,summary:part,months:[part]}))]});
  const card=await screen.findByRole("button",{name:/本月收益/});
  await waitFor(()=>expect(card).toHaveTextContent("缺少实际成交金额"));
  expect(card).toHaveTextContent("—");
  expect(card).not.toHaveTextContent("+15.00");
});

it("uses the same book P&L report for annual and cumulative return without a second analytics request",async()=>{
  const user=userEvent.setup();
  const current={...row(year,today,"-385.50","-0.03855","initial_baseline"),contributions:[{holding_id:"active",symbol:"ACTIVE",name:"当前测试标的",pnl:"-385.50"}]};
  const gap={...row(today,today,"12","0.012","snapshot_gap"),coverage_from:month};
  const unified={...report,methodology:"holding_book_pnl_delta",summary:current,years:[current],days:[gap]};
  renderWithProviders(<PerformancePage/>,{handlers:[
    http.get("/api/performance",()=>HttpResponse.json(unified)),
    http.get("/api/analytics/portfolio",()=>new HttpResponse(null,{status:409})),
  ]});
  const cumulative=await screen.findByRole("button",{name:/累计收益/});
  const annual=await screen.findByRole("button",{name:/本年收益/});
  await waitFor(()=>expect(cumulative).toHaveTextContent("−385.50"));
  expect(annual).toHaveTextContent("−385.50");
  expect(annual).toHaveTextContent("首年零基准");
  expect(cumulative).toHaveTextContent("−3.86%");
  expect(screen.getByRole("button",{name:new RegExp(today+" .*跨")})).toBeInTheDocument();
  await user.click(cumulative);
  expect(await within(screen.getByRole("region",{name:"标的收益贡献"})).findByText("ACTIVE")).toBeInTheDocument();
  expect(screen.getByRole("button",{name:/全部累计收益/})).toHaveTextContent("−385.50");
});

it("shows no amount when current endpoint is incomplete",async()=>{
  const unavailable=row(year,today,null,null,"current_holdings_unavailable");
  renderWithProviders(<PerformancePage/>,{handlers:[http.get("/api/performance",()=>HttpResponse.json({...report,summary:unavailable,years:[unavailable]}))]});
  const card=await screen.findByRole("button",{name:/累计收益/});
  await waitFor(()=>expect(card).toHaveTextContent("当前持仓数据待补齐"));
  expect(card).toHaveTextContent("—");
});

it("shows zero cumulative return when the current book P&L is zero",async()=>{
  const empty={...row(year,today,"0","0","initial_baseline"),contributions:[]};
  renderWithProviders(<PerformancePage/>,{handlers:[http.get("/api/performance",()=>HttpResponse.json({...report,summary:empty,years:[empty]}))]});
  const card=await screen.findByRole("button",{name:/累计收益/});
  await waitFor(()=>expect(card).toHaveTextContent("0.00"));
  expect(card).not.toHaveTextContent("+20.00");
});

it("uses complete calendar periods when changing grain rather than relabeling the selected day", async () => {
  const user=userEvent.setup();
  const daily=row(today,today,"-140.20","-0.0014");
  const monthly=row(month,today,"-113.39","-0.0011");
  const annual=row(year,today,"-3307.87","-0.033");
  const queries:string[]=[];
  renderWithProviders(<PerformancePage/>,{handlers:[http.get("/api/performance",({request})=>{
    const params=new URL(request.url).searchParams;
    const from=params.get("from_date");
    queries.push(from??"all");
    const summary=from===today?daily:from===month?monthly:annual;
    return HttpResponse.json({...report,summary,days:[daily],
      months:[from===today?daily:monthly],years:[from===today?daily:from===month?monthly:annual]});
  })]});
  await screen.findByRole("button",{name:/本年收益/});
  await user.click(screen.getByRole("button",{name:"当日"}));
  await waitFor(()=>expect(queries).toContain(today));
  await user.click(screen.getByRole("button",{name:"年收益"}));
  expect(screen.getByRole("button",{name:"全部"})).toHaveAttribute("aria-pressed","true");
  const yearCell=await screen.findByRole("button",{name:new RegExp(today.slice(0,4)+"年 ")});
  expect(yearCell).toHaveTextContent("−3,307.87");
  await user.click(yearCell);
  expect(within(screen.getByRole("region",{name:"标的收益贡献"})).getByText("−3,307.87")).toBeInTheDocument();
  await user.click(screen.getByRole("button",{name:"月收益"}));
  expect(screen.getByRole("button",{name:"本年"})).toHaveAttribute("aria-pressed","true");
  const monthCell=await screen.findByRole("button",{name:new RegExp(today.slice(0,7)+" ")});
  expect(monthCell).toHaveTextContent("−113.39");
  await user.click(screen.getByRole("button",{name:"日收益"}));
  expect(screen.getByRole("button",{name:"本月"})).toHaveAttribute("aria-pressed","true");
  expect(await screen.findByRole("button",{name:new RegExp(today+" ")})).toHaveTextContent("−140");
  await user.click(screen.getByRole("button",{name:"当日"}));
  await user.click(screen.getByRole("button",{name:"阶段收益"}));
  expect(screen.getByRole("button",{name:"当日"})).toHaveAttribute("aria-pressed","true");
  expect(await screen.findByRole("button",{name:new RegExp(today+" ")})).toHaveTextContent("−140.20");
});


it("lets users inspect a tiny tile and keeps zero contributions in the expandable list",async()=>{
  const user=userEvent.setup();
  renderWithProviders(<ContributionTreemap items={[
    {holding_id:"big",symbol:"BIG",name:"大标的",pnl:"-990"},
    {holding_id:"tiny",symbol:"TINY",name:"小标的",pnl:"10"},
    {holding_id:"zero",symbol:"ZERO",name:"零标的",pnl:"0"},
  ]}/>);
  const chart=screen.getByRole("group",{name:"标的收益贡献矩形树图"});
  expect(within(chart).getAllByRole("button")).toHaveLength(2);
  const tiny=within(chart).getByRole("button",{name:/TINY.*1\.0%/});
  await user.click(tiny);
  expect(screen.getByRole("status")).toHaveTextContent("+10.00 元");
  expect(screen.getByRole("status")).toHaveTextContent("小标的");
  await user.click(screen.getByText("查看全部 3 个标的明细"));
  expect(screen.getByText("零标的（ZERO）")).toBeVisible();
});

it("keeps one shared overview while switching between holdings and calendar; metric cards reopen the calendar",async()=>{
  const user=userEvent.setup();
  renderWithProviders(<PerformancePage/>,{handlers:[
    http.get("/api/performance",()=>HttpResponse.json(report)),
    http.get("/api/analytics/portfolio",()=>HttpResponse.json(portfolioFixture)),
  ]});
  const group=screen.getByRole("group",{name:"收益分析视图"});
  await user.click(within(group).getByRole("button",{name:"持仓盈亏"}));
  expect(await screen.findByRole("heading",{name:"持仓明细"})).toBeInTheDocument();
  expect(screen.getByRole("columnheader",{name:"当前价（原币）"})).toBeInTheDocument();
  expect(screen.queryByRole("region",{name:"收益图表"})).not.toBeInTheDocument();
  expect(screen.getAllByRole("button",{name:/累计收益/})).toHaveLength(1);
  expect(screen.getByText("参考成本")).toBeInTheDocument();
  expect(screen.getByText("当前市值")).toBeInTheDocument();
  await user.click(screen.getByRole("button",{name:"交易币种"}));
  expect(screen.getByRole("columnheader",{name:"交易币种市值"})).toBeInTheDocument();
  await user.click(screen.getByRole("button",{name:/本年收益/}));
  expect(within(group).getByRole("button",{name:"收益日历"})).toHaveAttribute("aria-pressed","true");
  expect(screen.getByRole("region",{name:"收益图表"})).toBeInTheDocument();
  expect(screen.getByRole("button",{name:"本年"})).toHaveAttribute("aria-pressed","true");
  expect(screen.queryByRole("heading",{name:"持仓明细"})).not.toBeInTheDocument();
});

it("opens the holdings view directly using the unified page URL",async()=>{
  renderWithProviders(<PerformancePage/>,{route:"/performance?tab=holdings",handlers:[
    http.get("/api/performance",()=>HttpResponse.json(report)),
    http.get("/api/analytics/portfolio",()=>HttpResponse.json(portfolioFixture)),
  ]});
  expect(await screen.findByRole("heading",{name:"持仓明细"})).toBeInTheDocument();
  expect(screen.getByRole("button",{name:"持仓盈亏"})).toHaveAttribute("aria-pressed","true");
  expect(screen.queryByRole("region",{name:"收益图表"})).not.toBeInTheDocument();
});

it("distinguishes market-closed dates from missing data", async () => {
  const closed = row(today,today,null,null,"market_closed");
  const response = { ...report, days:[closed] };
  const user = userEvent.setup();
  renderWithProviders(<PerformancePage/>, {handlers:[http.get("/api/performance", () => HttpResponse.json(response))]});
  const cell = await screen.findByRole("button",{name:new RegExp(today)});
  expect(cell).toHaveTextContent("休市");
  expect(cell).not.toHaveTextContent("+0");
  await user.click(cell);
  expect(cell).toHaveAccessibleName(expect.stringContaining("休市"));
});

it("labels real non-trading book movements rather than hiding them", async () => {
  const adjustment = row(today,today,"-8","-0.008","non_trading_adjustment");
  renderWithProviders(<PerformancePage/>, {handlers:[http.get("/api/performance", () => HttpResponse.json({...report,days:[adjustment]}))]});
  const cell=await screen.findByRole("button",{name:new RegExp(today)});
  expect(cell).toHaveTextContent(/[−-]8/);
  expect(cell).toHaveTextContent("调整");
});


it("keeps actual cumulative value visible while a weekend adjustment awaits attribution",async()=>{
  const pending=row(year,today,"45","0.045","pending_weekday_adjustment");
  renderWithProviders(<PerformancePage/>,{handlers:[http.get("/api/performance",()=>HttpResponse.json({...report,summary:pending}))]});
  const cumulative=await screen.findByRole("button",{name:/累计收益/});
  await waitFor(()=>expect(cumulative).toHaveTextContent("+45.00"));
  expect(cumulative).toHaveTextContent("含待顺延的周末调整");
});

it("distinguishes provisional prior-day values from a pending premarket cumulative change",async()=>{
  const estimate=row(today,today,"15","0.015","pending_daily_snapshot");
  const pending=row(year,today,"35","0.035","pending_premarket_valuation");
  renderWithProviders(<PerformancePage/>,{handlers:[http.get("/api/performance",()=>HttpResponse.json({...report,days:[estimate],summary:pending}))]});
  const cumulative=await screen.findByRole("button",{name:/\u7d2f\u8ba1\u6536\u76ca/});
  await waitFor(()=>expect(cumulative).toHaveTextContent("+35.00"));
  expect(cumulative).toHaveTextContent("\u542b\u5f85\u5f52\u5c5e\u7684\u76d8\u524d\u4f30\u503c\u53d8\u52a8");
  const cell=await screen.findByRole("button",{name:new RegExp(today)});
  expect(cell).toHaveTextContent("\u5f85\u65e5\u7ed3");
});

it("shows pre-open dates as awaiting the session instead of missing data",async()=>{
  const waiting=row(today,today,null,null,"market_not_open");
  renderWithProviders(<PerformancePage/>,{handlers:[http.get("/api/performance",()=>HttpResponse.json({...report,days:[waiting]}))]});
  const cell=await screen.findByRole("button",{name:new RegExp(today)});
  expect(cell).toHaveTextContent("待开盘");
});

it.each([
  ["日收益","日历图",today,"DAY"],
  ["月收益","日历图",today.slice(0,7),"MONTH"],
  ["年收益","日历图",today.slice(0,4)+"年","YEAR"],
  ["日收益","柱状图",today,"DAY"],
  ["月收益","柱状图",today.slice(0,7),"MONTH"],
  ["年收益","柱状图",today.slice(0,4)+"年","YEAR"],
])("toggles the selected %s period in %s",async(grain,view,label,symbol)=>{
  const user=userEvent.setup();
  const contrib=(period:ReturnType<typeof row>,symbol:string)=>({...period,
    contributions:[{holding_id:symbol,symbol,name:"Asset "+symbol,pnl:period.pnl!}]});
  const data={...report,summary:contrib(report.summary,"TOTAL"),
    days:[contrib(report.days[0],"DAY")],months:[contrib(report.months[0],"MONTH")],
    years:[contrib(report.years[0],"YEAR")]};
  renderWithProviders(<PerformancePage/>,{handlers:[http.get("/api/performance",()=>HttpResponse.json(data))]});
  const contribution=screen.getByRole("region",{name:"标的收益贡献"});
  await within(contribution).findByText("TOTAL");
  await user.click(screen.getByRole("button",{name:grain}));
  await user.click(screen.getByRole("button",{name:view}));
  const cell=await screen.findByRole("button",{name:new RegExp("^"+label+" ")});
  expect(cell).toHaveAttribute("aria-pressed","false");
  await user.click(cell);
  expect(cell).toHaveAttribute("aria-pressed","true");
  expect(within(contribution).getByText(symbol)).toBeVisible();
  expect(within(contribution).getByRole("button",{name:"查看整个区间"})).toBeVisible();
  await user.click(cell);
  expect(cell).toHaveAttribute("aria-pressed","false");
  expect(within(contribution).getByText("TOTAL")).toBeVisible();
  expect(within(contribution).queryByRole("button",{name:"查看整个区间"})).not.toBeInTheDocument();
});

it("excludes stale history and displays the verified partial month with explicit coverage",async()=>{
  const user=userEvent.setup();
  const dirty=row(today,today,null,null,"snapshot_stale");
  const baseline=month.slice(0,7)+"-04"; const incomplete={...row(month,today,"21","0.021","opening_snapshot_partial"),coverage_from:baseline};
  renderWithProviders(<PerformancePage/>,{handlers:[http.get("/api/performance",()=>HttpResponse.json({...report,summary:incomplete,months:[incomplete],days:[dirty]}))]});
  const card=await screen.findByRole("button",{name:/本月收益/});
  await waitFor(()=>expect(card).toHaveTextContent("部分区间"));
  expect(card).toHaveTextContent("+21.00"); expect(card).toHaveTextContent(baseline); expect(card).toHaveTextContent(today);
  const cell=await screen.findByRole("button",{name:new RegExp(today+" .*过期快照已排除")});
  expect(cell).toHaveTextContent("—");
  await user.click(cell);
  expect(screen.getByRole("region",{name:"标的收益贡献"})).toHaveTextContent("过期快照已排除"); await user.click(screen.getByRole("button",{name:"月收益"})); const tile=await screen.findByRole("button",{name:new RegExp("^"+today.slice(0,7)+" .*部分区间")}); expect(tile).toHaveTextContent("+21.00"); expect(tile).toHaveTextContent(baseline); await user.click(tile); expect(screen.getByRole("region",{name:"标的收益贡献"})).toHaveTextContent("510300"); await user.click(screen.getByRole("button",{name:"柱状图"})); expect(await screen.findByRole("button",{name:new RegExp("^"+today.slice(0,7)+" .*部分区间")})).toHaveTextContent(baseline);
});
