import { ChevronLeft, ChevronRight, CalendarDays, BarChart3 } from "lucide-react";
import { useState } from "react";
import { usePortfolioAnalytics } from "../features/analytics/api";

import { decimalSign, formatSignedAmount, formatSignedPercent } from "../features/analytics/format";
import { shanghaiDate } from "../features/snapshots/dateTime";
import { usePerformance, type Range, type PerformancePeriod } from "../features/performance/api";
import styles from "./PerformancePage.module.css";

type Preset = "当日"|"本月"|"近三月"|"本年"|"全部"|"自定义";
type Grain = "日收益"|"月收益"|"年收益"|"阶段收益";
type Metric = "amount"|"rate";
const presets:Preset[]=["当日","本月","近三月","本年","全部","自定义"];
const grains:Grain[]=["日收益","月收益","年收益","阶段收益"];
const daysOfWeek=["日","一","二","三","四","五","六"];
const reasons:Record<string,string>={
  snapshot_missing:"缺少相邻快照",snapshot_invalid:"快照不完整",snapshot_stale:"行情已过期",
  snapshot_manual:"包含手动估值",quantity_mismatch:"份额与流水不一致",
  ledger_not_open:"早于首个有效快照",manual_correction:"区间含份额更正",
  reference_fx_missing:"参考汇率或交易费用待补齐",transaction_amount_missing:"缺少实际成交金额",return_denominator_invalid:"收益率基数不可用",
  partial_coverage:"仅显示已核验区间",daily_gaps:"部分日收益缺失，无法链接收益率",
  no_interval:"需要两个估值时点",current_holdings_unavailable:"当前持仓数据待补齐",
};

function reason(row?:PerformancePeriod) {
  return row?.reason ? (reasons[row.reason] ?? "数据待核验") : "暂无收益数据";
}
function isPartialAmount(row?:PerformancePeriod) {
  return row?.pnl == null && row?.partial_pnl != null;
}
function partialLabel(row?:PerformancePeriod) {
  return isPartialAmount(row) ? "已核算部分 " + row?.known_days + "/" + row?.total_days + " 天" : "";
}
function metricValue(row:PerformancePeriod|undefined, metric:Metric) {
  return metric === "amount" ? (row?.pnl ?? row?.partial_pnl) : row?.return_rate;
}
function display(row:PerformancePeriod|undefined, metric:Metric, short=false) {
  const v=metricValue(row,metric);
  return v == null ? "—" : metric === "amount" ? formatSignedAmount(v,short?0:2) : formatSignedPercent(v,2);
}
function tone(value:string|null|undefined) {
  return value == null ? styles.missing : decimalSign(value)>0 ? styles.gain : decimalSign(value)<0 ? styles.loss : styles.flat;
}
function monthStart(month:string) { return month.slice(0,7)+"-01"; }
function iso(d:Date) { return d.toISOString().slice(0,10); }
function shiftMonth(month:string, offset:number) {
  const d=new Date(monthStart(month)+"T00:00:00Z");
  d.setUTCMonth(d.getUTCMonth()+offset);
  return iso(d).slice(0,7);
}
function monthEnd(month:string) {
  const d=new Date(monthStart(shiftMonth(month,1))+"T00:00:00Z");
  d.setUTCDate(0);
  return iso(d);
}
function getRange(p:Preset,today:string):Range {
  if (p==="当日") return {from:today,to:today};
  if (p==="本月") return {from:monthStart(today),to:today};
  if (p==="近三月") return {from:monthStart(shiftMonth(today,-2)),to:today};
  if (p==="本年") return {from:today.slice(0,4)+"-01-01",to:today};
  if (p==="全部") return {};
  return {from:monthStart(today),to:today};
}
function periodKey(row:PerformancePeriod) { return row.date_from + "/" + row.date_to; }
function periodLabel(row:PerformancePeriod, grain:Grain) {
  if(grain==="月收益") return row.date_from.slice(0,7);
  if(grain==="年收益") return row.date_from.slice(0,4)+"年";
  return row.date_from===row.date_to ? row.date_from : row.date_from+" 至 "+row.date_to;
}
function calendarDates(month:string) {
  const first=new Date(monthStart(month)+"T00:00:00Z");
  const firstWeekday=first.getUTCDay();
  const lastDay=Number(monthEnd(month).slice(-2));
  const slots=Math.ceil((firstWeekday+lastDay)/7)*7;
  return Array.from({length:slots},(_,i)=>{
    const d=new Date(first);
    d.setUTCDate(i-firstWeekday+1);
    return iso(d);
  });
}
function Coverage({row}:{row:PerformancePeriod|undefined}) {
  if(!row) return null;
  if(!row.complete || row.pnl===null) return <small className={styles.coverage}>
    {partialLabel(row) ? partialLabel(row)+" · " : ""}{reason(row)}{row.coverage_from && row.coverage_to ? " · "+row.coverage_from+" 至 "+row.coverage_to : ""}
  </small>;
  return row.coverage_from && row.coverage_to ? <small className={styles.coverage}>{row.coverage_from} 至 {row.coverage_to}</small> : null;
}

export function PerformancePage() {
  const today=shanghaiDate();
  const [preset,setPreset]=useState<Preset>("本月");
  const [range,setRange]=useState<Range>(()=>getRange("本月",today));
  const [draftFrom,setDraftFrom]=useState(monthStart(today));
  const [draftTo,setDraftTo]=useState(today);
  const [month,setMonth]=useState(today.slice(0,7));
  const [grain,setGrain]=useState<Grain>("日收益");
  const [metric,setMetric]=useState<Metric>("amount");
  const [view,setView]=useState<"calendar"|"bar">("calendar");
  const [selected,setSelected]=useState<string|null>(null);
  const [error,setError]=useState("");
  const portfolio=usePortfolioAnalytics();
  // Cumulative is the current invested sleeve's floating P&L, not the sum
  // of historical interval returns. Reuse the same broker-cost/FX calculation
  // as the portfolio dashboard, including only active holdings.
  const currentData=portfolio.isError ? undefined : portfolio.data;
  const currentStatus=portfolio.isPending ? "当前持仓加载中" : !currentData ? "当前持仓数据待补齐" :
    currentData.data_status==="setup" ? "无当前持仓" :
    currentData.has_stale_data ? "当前持仓 · 行情已过期" :
    currentData.has_manual_data ? "当前持仓 · 含手动估值" : "当前持仓 · 不含已卖出";
  const currentRow:PerformancePeriod={
    date_from:today,date_to:today,coverage_from:null,coverage_to:null,
    pnl:currentData?.unrealized_pnl??null,return_rate:currentData?.unrealized_return??null,
    complete:!!currentData,reason:currentData?null:"current_holdings_unavailable",
    contributions:currentData?.holdings.map(h=>({holding_id:h.holding_id,symbol:h.symbol,name:h.name,pnl:h.unrealized_pnl}))??[],
  };
  const all=usePerformance({});
  const active=usePerformance(range);
  const report=active.data;
  const allReport=all.data;
  const totalCards = [
    {label:"今日",preset:"当日" as const,row:allReport?.days.find(d=>d.date_from===today)},
    {label:"本月",preset:"本月" as const,row:allReport?.months.find(d=>d.date_from.slice(0,7)===today.slice(0,7))},
    {label:"本年",preset:"本年" as const,row:allReport?.years.find(d=>d.date_from.slice(0,4)===today.slice(0,4))},
    {label:"累计",preset:"全部" as const,row:currentRow},
  ];
  const isAll=preset==="全部";
  const cumulativeStage=isAll&&grain==="阶段收益";
  const summaryRow=isAll?currentRow:report?.summary;
  const rows = grain==="日收益" ? report?.days ?? [] : grain==="月收益" ? report?.months ?? [] :
    grain==="年收益" ? report?.years ?? [] : cumulativeStage ? [currentRow] : report ? [report.summary] : [];
  const labelFor=(row:PerformancePeriod)=>cumulativeStage?"全部累计收益":periodLabel(row,grain);
  const byDate=new Map((report?.days??[]).map(row=>[row.date_from,row]));
  const selectedRow=selected ? rows.find(row=>periodKey(row)===selected) : undefined;
  const contribution=selectedRow ?? summaryRow;
  const currentContribution=contribution===currentRow;
  const visibleRows=grain==="日收益" ? rows.filter(row=>row.date_from.startsWith(month)) : rows;
  const maxBar=Math.max(1,...visibleRows.map(r=>Math.abs(Number(metricValue(r,metric)??0))));
  const maxContribution=Math.max(1,...(contribution?.contributions??[]).map(c=>Math.abs(Number(c.pnl))));
  const canPrev = !range.from || month > range.from.slice(0,7) || preset === "本月" || preset === "自定义";
  const canNext = month < today.slice(0,7);

  function choosePreset(next:Preset) {
    setPreset(next);setSelected(null);setError("");
    if(next==="自定义") {
      setDraftFrom(range.from??allReport?.summary.coverage_from??monthStart(today));
      setDraftTo(range.to??today);
      setGrain("阶段收益");
      return;
    }
    setRange(getRange(next,today));setMonth(today.slice(0,7));
    if(next==="当日"||next==="本月") setGrain("日收益");
    if(next==="近三月"||next==="本年") setGrain("月收益");
    if(next==="全部") setGrain("阶段收益");
  }
  function changeMonth(offset:number) {
    const next=shiftMonth(month,offset);
    if(next>today.slice(0,7)) return;
    setMonth(next);setSelected(null);
    if((range.from && next<range.from.slice(0,7)) || (range.to && next>range.to.slice(0,7))) {
      const from=monthStart(next), to=monthEnd(next)<today?monthEnd(next):today;
      setRange({from,to});setDraftFrom(from);setDraftTo(to);setPreset("自定义");
    }
  }
  function applyRange() {
    if(!draftFrom||!draftTo||draftFrom>draftTo||draftTo>today) {setError("请输入有效的起止日期，结束日期不得晚于今天。");return;}
    if((new Date(draftTo).getTime()-new Date(draftFrom).getTime())/86400000>=3660) {setError("每次最多查询3660天。");return;}
    setError("");setRange({from:draftFrom,to:draftTo});setMonth(draftTo.slice(0,7));setSelected(null);
  }
  function chooseGrain(next:Grain) {setGrain(next);setSelected(null);}

  return <section className={styles.page} aria-labelledby="performance-title">
    <header className={styles.heading}><div><p className={styles.eyebrow}>INVESTED PERFORMANCE</p>
      <h2 id="performance-title">收益分析</h2><p>已投资资产 · 人民币参考计价 · 不含现金、逆回购及未记录分红</p></div>
      <div className={styles.asof}>快照更新 <strong>{report?.latest_snapshot_date??"—"}</strong></div></header>
    <div className={styles.metrics} aria-label="收益概览">
      {totalCards.map(card=><button className={styles.metricCard} type="button" key={card.label} onClick={()=>choosePreset(card.preset)}>
        <span>{card.label}收益</span><strong className={tone(metricValue(card.row,"amount"))}>{display(card.row,"amount")}</strong>
        <small>{card.label==="累计" ? <>{display(card.row,"rate")} · {currentStatus}</> : <>{isPartialAmount(card.row)?partialLabel(card.row):display(card.row,"rate")} {card.row?.complete===false?"· "+reason(card.row):""}</>}</small>
      </button>)}
    </div>
    <section className={styles.panel} aria-label="收益图表">
      <div className={styles.controls}><div className={styles.segmented} role="group" aria-label="日期区间">{presets.map(p=><button type="button" key={p} aria-pressed={preset===p} onClick={()=>choosePreset(p)}>{p}</button>)}</div>
      <div className={styles.segmented} role="group" aria-label="收益显示单位"><button type="button" aria-pressed={metric==="amount"} onClick={()=>setMetric("amount")}>金额</button><button type="button" aria-pressed={metric==="rate"} onClick={()=>setMetric("rate")}>收益率</button></div></div>
      {preset==="自定义"&&<div className={styles.custom}>
        <label>开始日期<input type="date" value={draftFrom} max={today} onChange={e=>setDraftFrom(e.target.value)}/></label>
        <label>结束日期<input type="date" value={draftTo} max={today} onChange={e=>setDraftTo(e.target.value)}/></label>
        <button type="button" onClick={applyRange}>应用区间</button>{error&&<small role="alert">{error}</small>}
      </div>}
      <div className={styles.grains} role="group" aria-label="收益粒度">{grains.map(g=><button type="button" key={g} aria-pressed={grain===g} onClick={()=>chooseGrain(g)}>{g}</button>)}</div>
      <div className={styles.chartHeading}><div className={styles.segmented} role="group" aria-label="图形"><button type="button" aria-pressed={view==="calendar"} onClick={()=>setView("calendar")}><CalendarDays size={15} aria-hidden="true"/> 日历图</button><button type="button" aria-pressed={view==="bar"} onClick={()=>setView("bar")}><BarChart3 size={15} aria-hidden="true"/> 柱状图</button></div>
      {grain==="日收益"&&<div className={styles.month}><button aria-label="上一月" type="button" disabled={!canPrev} onClick={()=>changeMonth(-1)}><ChevronLeft size={18}/></button><strong>{month.slice(0,4)}年 {Number(month.slice(-2))}月</strong><button aria-label="下一月" type="button" disabled={!canNext} onClick={()=>changeMonth(1)}><ChevronRight size={18}/></button></div>}</div>
      {active.isPending&&<p role="status" className={styles.state}>正在计算收益…</p>}
      {active.isError&&<p role="alert" className={styles.state}>收益数据加载失败。<button type="button" onClick={()=>void active.refetch()}>重试</button></p>}
      {(report||cumulativeStage)&&<>
        {view==="calendar"&&grain==="日收益"&&<div className={styles.calendar} aria-label="日收益日历">
          {daysOfWeek.map(day=><span key={day} className={styles.weekday}>{day}</span>)}
          {calendarDates(month).map(day=>{
            const row=byDate.get(day), outside=day.slice(0,7)!==month, isFuture=day>today;
            const withinRange=(!range.from||day>=range.from)&&(!range.to||day<=range.to);
            const value=metricValue(row,metric);
            if(outside||isFuture||!withinRange) return <div key={day} className={styles.inactiveCell}><span>{Number(day.slice(-2))}</span></div>;
            return <button type="button" key={day} aria-label={day+" "+display(row,metric)+(value==null?" "+reason(row):"")}
              aria-pressed={!!row&&selected===periodKey(row)} className={styles.day+" "+tone(value)}
              onClick={()=>setSelected(row?periodKey(row):null)}><span>{day===today?"今":Number(day.slice(-2))}</span><strong>{display(row,metric,true)}</strong>
              {row&&!row.complete&&value!=null&&<small>部分</small>}</button>;
          })}</div>}
        {view==="calendar"&&grain!=="日收益"&&<div className={styles.periodGrid}>
          {visibleRows.map(row=><button type="button" key={periodKey(row)} className={styles.periodCell+" "+tone(metricValue(row,metric))}
            aria-label={labelFor(row)+" "+display(row,metric)} aria-pressed={selected===periodKey(row)} onClick={()=>setSelected(periodKey(row))}>
            <span>{labelFor(row)}</span><strong>{display(row,metric)}</strong>{!row.complete&&<small>{partialLabel(row) || reason(row)}</small>}</button>)}
        </div>}
        {view==="bar"&&<div className={styles.bars}>
          {visibleRows.map(row=>{const value=metricValue(row,metric),num=Number(value??0);
            return <button type="button" key={periodKey(row)} className={styles.barRow} aria-label={labelFor(row)+" "+display(row,metric)} aria-pressed={selected===periodKey(row)} onClick={()=>setSelected(periodKey(row))}>
              <span>{labelFor(row)}</span><span className={styles.barTrack}><i className={styles.barZero}/><i className={num<0?styles.barLoss:styles.barGain} style={{width:(Math.abs(num)/maxBar*50)+"%",left:num<0?(50-Math.abs(num)/maxBar*50)+"%":"50%"}}/></span>
              <strong className={tone(value)}>{display(row,metric)}{isPartialAmount(row)&&metric==="amount"&&<small>（部分）</small>}</strong></button>;})}
        </div>}
        <div className={styles.summary}><div><span>{isAll?"累计收益":isPartialAmount(summaryRow)?"所选区间已核算收益":"所选区间收益"}</span><strong className={tone(metricValue(summaryRow,metric))}>{display(summaryRow,metric)}</strong>{isAll?<small className={styles.coverage}>{currentStatus}</small>:<Coverage row={summaryRow}/>}</div>
          <small>{isAll?"累计收益率按当前持仓参考成本计算。":"收益率为 Modified Dietz 日内中点估算；缺失数据不计为 0。"}</small></div>
        {report&&!report.first_snapshot_date&&<p className={styles.state}>尚无历史快照，生成至少两条日终快照后可计算收益。</p>}
      </>}
    </section>
    <section className={styles.panel} aria-label="标的收益贡献">
      <div className={styles.contributionHeading}><div><h3>标的收益贡献</h3><p>{currentContribution?"当前持仓":selectedRow?labelFor(selectedRow):"所选区间"} · 人民币收益金额</p></div>
      {selectedRow&&<button type="button" onClick={()=>setSelected(null)}>查看整个区间</button>}</div>
      {contribution?.pnl==null&&contribution?.partial_pnl==null?<p className={styles.state}>{reason(contribution)}，暂无可核验的标的贡献。</p>:
        <><div className={styles.heatmap}>{contribution.contributions.map(c=><div key={c.holding_id} className={styles.tile+" "+tone(c.pnl)} style={{flexGrow:Math.max(0.15,Math.abs(Number(c.pnl))/maxContribution*3)}}>
          <span>{c.name || c.symbol}</span><small>{c.symbol}</small><strong>{formatSignedAmount(c.pnl,2)}</strong></div>)}</div><Coverage row={contribution}/></>}
    </section>
    <p className={styles.footnote}>累计收益采用当前持仓浮动盈亏（与盈亏分析一致），不计已卖出标的。日、月、年及自定义阶段收益仍按历史快照与交易流水计算。日期为北京时间快照日（通常早间更新），并非各市场交易日。按实际成交价款、费用及卖出净额计算（不依赖平均成本价）；外币按记录时参考汇率估算。未记录分红不计入收益。缺少成交额或份额更正的日期留空，阶段可显示已核算部分，不代表完整收益。阶段收益率按有效日收益几何链接，非实时持仓盈亏。历史缺口和人工更正不虚构收益。</p>
  </section>;
}
