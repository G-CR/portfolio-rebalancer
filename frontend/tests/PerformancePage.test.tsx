import { screen, within, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { renderWithProviders } from "./testProviders";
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
  methodology:"modified_dietz_daily_midpoint", summary:row(month,today,"20","0.02"),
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

it("labels known subtotal rather than pretending it is complete monthly return", async () => {
  const part = {...row(month,today,null,null,"transaction_amount_missing"), partial_pnl:"15", known_days:2, total_days:3};
  renderWithProviders(<PerformancePage/>, {handlers:[http.get("/api/performance", () => HttpResponse.json({...report,summary:part,months:[part]}))]});
  const card=await screen.findByRole("button",{name:/本月收益/});
  await waitFor(()=>expect(card).toHaveTextContent("+15.00"));
  expect(card).toHaveTextContent("已核算部分 2/3 天");
  expect(card).not.toHaveTextContent("+1.50%");
});
