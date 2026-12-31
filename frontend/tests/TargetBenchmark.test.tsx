import { screen, within, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { renderWithProviders } from "./testProviders";
import { PerformancePage } from "../src/pages/PerformancePage";

const key="portfolio.target-annual-rate.v1";
const start="2026-10-15", end="2026-12-31";
const oldRow={date_from:start,date_to:end,coverage_from:start,coverage_to:end,pnl:"-800",return_rate:"-0.008",complete:true,reason:null,contributions:[]};
const oldReport={first_snapshot_date:start,latest_snapshot_date:end,currency:"CNY",methodology:"holding_book_pnl_delta",summary:oldRow,days:[],months:[],years:[]};
const initial={day:start,actual_pnl:"0",benchmark_pnl:"0",excess_pnl:"0",market_value:"10000",benchmark_value:"10000",net_contribution:"0",provisional:false};
const last={day:end,actual_pnl:"-100",benchmark_pnl:"150",excess_pnl:"-250",market_value:"10900",benchmark_value:"11150",net_contribution:"1000",provisional:true};
const report={annual_rate:"0.06",coverage_from:start,coverage_to:end,first_observation_date:"2026-08-17",initial_market_value:"10000",partial_reason:"quantity_mismatch",record_date_fallback_count:3,points:[initial,last]};

beforeEach(()=>localStorage.removeItem(key));
afterEach(()=>localStorage.removeItem(key));

it("keeps existing book P&L and compares both curves with the same scope and actual coverage",async()=>{
  const user=userEvent.setup();
  let calls=0;
  renderWithProviders(<PerformancePage/>,{handlers:[
    http.get("/api/performance",()=>HttpResponse.json(oldReport)),
    http.get("/api/performance/benchmark",()=>{calls++;return HttpResponse.json(report);}),
  ]});
  const cumulative=await screen.findByRole("button",{name:/累计收益/});
  await waitFor(()=>expect(cumulative).toHaveTextContent("−800.00"));
  expect(calls).toBe(0);
  await user.click(screen.getByRole("button",{name:"目标基准"}));
  const region=await screen.findByRole("region",{name:"目标收益基准"});
  await waitFor(()=>expect(within(region).getByText("−100.00")).toBeInTheDocument());
  expect(within(region).getByText("+150.00")).toBeInTheDocument();
  expect(within(region).getByText("−250.00")).toBeInTheDocument();
  expect(within(region).getByText(/2026-10-15 至 2026-12-31/)).toBeInTheDocument();
  expect(within(region).getByText(/已清仓标的已剔除/)).toBeInTheDocument();
  expect(within(region).getByText(/3 笔.*记账日/)).toBeInTheDocument();
  expect(within(region).getByRole("img",{name:"实际收益与目标收益基准曲线"})).toBeInTheDocument();
  expect(cumulative).toHaveTextContent("−800.00");
  await user.click(cumulative);
  expect(screen.getByRole("button",{name:"收益日历"})).toHaveAttribute("aria-pressed","true");
  expect(screen.queryByRole("region",{name:"目标收益基准"})).not.toBeInTheDocument();
});

it("validates, applies and remembers the editable target",async()=>{
  const user=userEvent.setup(), rates:string[]=[];
  renderWithProviders(<PerformancePage/>,{route:"/performance?tab=benchmark",handlers:[
    http.get("/api/performance",()=>HttpResponse.json(oldReport)),
    http.get("/api/performance/benchmark",({request})=>{
      const rate=new URL(request.url).searchParams.get("annual_rate")!;
      rates.push(rate);return HttpResponse.json({...report,annual_rate:rate});
    }),
  ]});
  const input=await screen.findByLabelText("目标年化（%）");
  expect(input).toHaveValue(6);
  await waitFor(()=>expect(rates).toContain("0.06"));
  await user.clear(input);await user.type(input,"8.5");
  await user.click(screen.getByRole("button",{name:"应用目标"}));
  await waitFor(()=>expect(rates).toContain("0.085"));
  expect(localStorage.getItem(key)).toBe("8.5");
  await user.clear(input);await user.type(input,"110");
  await user.click(screen.getByRole("button",{name:"应用目标"}));
  expect(screen.getByRole("alert")).toHaveTextContent("0–100%");
  expect(rates).not.toContain("1.1");
  await user.click(screen.getByRole("button",{name:"收益日历"}));
  await user.click(screen.getByRole("button",{name:"目标基准"}));
  expect(screen.getByLabelText("目标年化（%）")).toHaveValue(8.5);
});

it("shows no synthetic totals for missing history",async()=>{
  renderWithProviders(<PerformancePage/>,{route:"/performance?tab=benchmark",handlers:[
    http.get("/api/performance",()=>HttpResponse.json(oldReport)),
    http.get("/api/performance/benchmark",()=>HttpResponse.json({...report,points:[],coverage_from:end,coverage_to:end})),
  ]});
  const region=await screen.findByRole("region",{name:"目标收益基准"});
  expect(await within(region).findByText(/至少两条有效估值/)).toBeInTheDocument();
  expect(within(region).queryByRole("img")).not.toBeInTheDocument();
  expect(within(region).queryByText("+0.00")).not.toBeInTheDocument();
});
