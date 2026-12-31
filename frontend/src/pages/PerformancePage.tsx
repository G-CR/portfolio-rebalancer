import { AnimatedValue } from "../components/AnimatedValue/AnimatedValue";
import { SelectionPill } from "../components/SelectionPill";
import { InlineExplanation } from "../components/InlineExplanation/InlineExplanation";
import { ChevronLeft, ChevronRight, CalendarDays, BarChart3, Target } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { PnlPage } from "./PnlPage";

import { decimalSign, formatSignedAmount, formatSignedPercent } from "../features/analytics/format";
import { shanghaiDate } from "../features/snapshots/dateTime";
import { usePerformance, type Range, type PerformancePeriod } from "../features/performance/api";
import styles from "./PerformancePage.module.css";
import { ContributionTreemap } from "../features/performance/ContributionTreemap";
import { TargetBenchmark } from "../features/performance/TargetBenchmark";

type Preset = "当日"|"本月"|"近三月"|"本年"|"全部"|"自定义";
type Grain = "日收益"|"月收益"|"年收益"|"阶段收益";
type Metric = "amount"|"rate";
const presets:Preset[]=["当日","本月","近三月","本年","全部","自定义"];
const grains:Grain[]=["日收益","月收益","年收益","阶段收益"];
const daysOfWeek=["日","一","二","三","四","五","六"];
const reasons:Record<string,string>={
  snapshot_missing:"缺少相邻快照",snapshot_invalid:"快照不完整",snapshot_stale:"过期快照已排除",
  snapshot_manual:"包含手动估值",quantity_mismatch:"份额与流水不一致",
  ledger_not_open:"尚未开始记录",manual_correction:"区间含份额更正",
  reference_fx_missing:"参考汇率或交易费用待补齐",transaction_amount_missing:"缺少实际成交金额",return_denominator_invalid:"收益率基数不可用",
  partial_coverage:"仅显示已核验区间",daily_gaps:"部分日收益缺失，无法链接收益率",
  no_interval:"需要两个估值时点",current_holdings_unavailable:"当前持仓数据待补齐",
  initial_baseline:"首年零基准",snapshot_gap:"跨日快照变动",
  market_closed:"休市",non_trading_adjustment:"含非交易日账面调整",
  opening_snapshot_missing:"缺少有效期初快照",opening_snapshot_partial:"部分区间",current_market_data_stale:"当前行情过期，暂不计入收益",
  market_not_open:"待开盘",
  pending_daily_snapshot:"待日结估算",pending_premarket_valuation:"含待归属的盘前估值变动",
  pending_weekday_adjustment:"含待顺延的周末调整",
};

function reason(row?:PerformancePeriod) {
  return row?.reason ? (reasons[row.reason] ?? "数据待核验") : "暂无收益数据";
}
function periodStatus(row:PerformancePeriod) {
  return row.reason==="opening_snapshot_partial"&&row.coverage_from&&row.coverage_to
    ? reason(row)+" · "+row.coverage_from+" 至 "+row.coverage_to
    : reason(row);
}
function metricValue(row:PerformancePeriod|undefined, metric:Metric) {
  return metric === "amount" ? row?.pnl : row?.return_rate;
}
function display(row:PerformancePeriod|undefined, metric:Metric, short=false) {
  const v=metricValue(row,metric);
  if(v==null && row?.reason==="market_not_open") return "待开盘";
  if(v==null && row?.reason==="market_closed") return "休市";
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
    {reason(row)}{row.coverage_from && row.coverage_to ? " · "+row.coverage_from+" 至 "+row.coverage_to : ""}
  </small>;
  return row.coverage_from && row.coverage_to ? <small className={styles.coverage}>{row.coverage_from} 至 {row.coverage_to}</small> : null;
}

export function PerformancePage() {
  const today=shanghaiDate();
  const [searchParams,setSearchParams]=useSearchParams();
  const activeTab=searchParams.get("tab");
  const holdingsView=activeTab==="holdings";
  const benchmarkView=activeTab==="benchmark";
  function showAnalysis(next:"holdings"|"benchmark"|null) {
    if(next===activeTab) return;
    const params=new URLSearchParams(searchParams);
    if(next) params.set("tab",next); else params.delete("tab");
    setSearchParams(params,{preventScrollReset:true});
  }
  const [preset,setPreset]=useState<Preset>("本月");
  const [range,setRange]=useState<Range>(()=>getRange("本月",today));
  const [draftFrom,setDraftFrom]=useState(monthStart(today));
  const [draftTo,setDraftTo]=useState(today);
  const [month,setMonth]=useState(today.slice(0,7));
  const [grain,setGrain]=useState<Grain>("日收益");
  const [metric,setMetric]=useState<Metric>("amount");
  const [view,setView]=useState<"calendar"|"bar">("calendar");
  const [selected,setSelected]=useState<string|null>(null);
  function togglePeriod(row?: PerformancePeriod) {
    const key=row?periodKey(row):null;
    setSelected(previous=>previous===key?null:key);
  }
  const [error,setError]=useState("");
  const all=usePerformance({});
  const active=usePerformance(range);
  const report=active.data;
  const allReport=all.data;
  // All cards and plots use the same observed book-P&L report. Do not use a
  // separate portfolio query or the previous historical partial subtotal.
  const currentRow=allReport?.summary;
  const currentStatus=all.isPending?"当前持仓加载中":currentRow?.pnl==null?
    reason(currentRow):["pending_weekday_adjustment","pending_premarket_valuation","pending_daily_snapshot"].includes(currentRow.reason??"")?reason(currentRow):"当前持仓 · 不含已卖出";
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
    grain==="年收益" ? report?.years ?? [] : cumulativeStage ? currentRow ? [currentRow] : [] : report ? [report.summary] : [];
  const labelFor=(row:PerformancePeriod)=>cumulativeStage?"全部累计收益":periodLabel(row,grain);
  const byDate=new Map((report?.days??[]).map(row=>[row.date_from,row]));

  // Compare only the dates actually rendered in this calendar month and range.
  // Zero is a sign boundary, never a candidate for either extreme.
  const inCalendarRange=(day:string)=>day.startsWith(month)&&day<=today&&
    (!range.from||day>=range.from)&&(!range.to||day<=range.to);
  const eligibleValues=(report?.days??[]).filter(row=>inCalendarRange(row.date_from)&&
    row.reason!=="market_closed"&&metricValue(row,metric)!=null)
    .map(row=>Number(metricValue(row,metric))).filter(Number.isFinite);
  const largestGain=Math.max(0,...eligibleValues);
  const largestLoss=Math.min(0,...eligibleValues);

  const selectedRow=selected ? rows.find(row=>periodKey(row)===selected) : undefined;
  const contribution=selectedRow ?? summaryRow;
  const currentContribution=!!currentRow&&contribution===currentRow;
  const visibleRows=grain==="日收益" ? rows.filter(row=>row.date_from.startsWith(month)) : rows;
  const maxBar=Math.max(1,...visibleRows.map(r=>Math.abs(Number(metricValue(r,metric)??0))));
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
  function chooseGrain(next:Grain) {
    if(next===grain) return;
    // Grain tabs select actual calendar periods, not buckets clipped by the
    // previous range (e.g. calling a single day's movement a yearly return).
    // Stage return is the sole tab that intentionally keeps an arbitrary range.
    if(next!=="阶段收益") {
      const nextPreset:Preset=next==="日收益"?"本月":next==="月收益"?"本年":"全部";
      setPreset(nextPreset);setRange(getRange(nextPreset,today));
      setMonth(today.slice(0,7));setError("");
    }
    setGrain(next);setSelected(null);
  }

  return <section className={styles.page} aria-labelledby="performance-title">
    <header className={styles.heading}><div><p className={styles.eyebrow}>INVESTED PERFORMANCE</p>
      <h2 id="performance-title">收益分析</h2><p>已投资资产 · 持仓账面盈亏 · 人民币参考计价</p></div>
      <div className={styles.asof}>快照更新 <strong>{allReport?.latest_snapshot_date??report?.latest_snapshot_date??"—"}</strong></div></header>
    <div className={styles.metrics} aria-label="收益概览">
      {totalCards.map(card=><button className={styles.metricCard} type="button" key={card.label} onClick={()=>{showAnalysis(null);choosePreset(card.preset);}}>
        <span>{card.label}收益</span><strong className={tone(metricValue(card.row,"amount"))}><AnimatedValue text={display(card.row,"amount")}/></strong>
        <small>{display(card.row,"rate")} {card.label==="累计"?"· "+currentStatus:card.row?.reason?"· "+periodStatus(card.row):""}</small>
      </button>)}
    </div>
    <div className={styles.analysisTabs} role="group" aria-label="收益分析视图">
      <button type="button" aria-pressed={!holdingsView&&!benchmarkView} onClick={()=>showAnalysis(null)}>{!holdingsView&&!benchmarkView&&<SelectionPill id="analysis-view" className={styles.selectionPill}/>}<CalendarDays size={16} aria-hidden="true"/>收益日历</button>
      <button type="button" aria-pressed={holdingsView} onClick={()=>showAnalysis("holdings")}>{holdingsView&&<SelectionPill id="analysis-view" className={styles.selectionPill}/>}<BarChart3 size={16} aria-hidden="true"/>持仓盈亏</button>
      <button type="button" aria-pressed={benchmarkView} onClick={()=>showAnalysis("benchmark")}>{benchmarkView&&<SelectionPill id="analysis-view" className={styles.selectionPill}/>}<Target size={16} aria-hidden="true"/>目标基准</button>
    </div>
    {benchmarkView?<TargetBenchmark/>:holdingsView?<PnlPage/>:<>
    <section className={styles.panel} aria-label="收益图表">
      <div className={styles.controls}><div className={styles.segmented} role="group" aria-label="日期区间">{presets.map(p=><button type="button" key={p} aria-pressed={preset===p} onClick={()=>choosePreset(p)}>{preset===p&&<SelectionPill id="analysis-preset" className={styles.selectionPill}/>}<span>{p}</span></button>)}</div>
      <div className={styles.segmented} role="group" aria-label="收益显示单位"><button type="button" aria-pressed={metric==="amount"} onClick={()=>setMetric("amount")}>{metric==="amount"&&<SelectionPill id="analysis-unit" className={styles.selectionPill}/>}金额</button><button type="button" aria-pressed={metric==="rate"} onClick={()=>setMetric("rate")}>{metric==="rate"&&<SelectionPill id="analysis-unit" className={styles.selectionPill}/>}收益率</button></div></div>
      {preset==="自定义"&&<div className={styles.custom}>
        <label>开始日期<input type="date" value={draftFrom} max={today} onChange={e=>setDraftFrom(e.target.value)}/></label>
        <label>结束日期<input type="date" value={draftTo} max={today} onChange={e=>setDraftTo(e.target.value)}/></label>
        <button type="button" onClick={applyRange}>应用区间</button>{error&&<small role="alert">{error}</small>}
      </div>}
      <div className={styles.grains} role="group" aria-label="收益粒度">{grains.map(g=><button type="button" key={g} aria-pressed={grain===g} onClick={()=>chooseGrain(g)}>{g}</button>)}</div>
      <div className={styles.chartHeading}><div className={styles.segmented} role="group" aria-label="图形"><button type="button" aria-pressed={view==="calendar"} onClick={()=>setView("calendar")}>{view==="calendar"&&<SelectionPill id="analysis-chart" className={styles.selectionPill}/>}<CalendarDays size={15} aria-hidden="true"/> 日历图</button><button type="button" aria-pressed={view==="bar"} onClick={()=>setView("bar")}>{view==="bar"&&<SelectionPill id="analysis-chart" className={styles.selectionPill}/>}<BarChart3 size={15} aria-hidden="true"/> 柱状图</button></div>
      {grain==="日收益"&&<div className={styles.month}><button aria-label="上一月" type="button" disabled={!canPrev} onClick={()=>changeMonth(-1)}><ChevronLeft size={18}/></button><strong>{month.slice(0,4)}年 {Number(month.slice(-2))}月</strong><button aria-label="下一月" type="button" disabled={!canNext} onClick={()=>changeMonth(1)}><ChevronRight size={18}/></button></div>}</div>
      {active.isPending&&<p role="status" className={styles.state}>正在计算收益…</p>}
      {active.isError&&<p role="alert" className={styles.state}>收益数据加载失败。<button type="button" onClick={()=>void active.refetch()}>重试</button></p>}
      {(report||cumulativeStage)&&<>
        {view==="calendar"&&grain==="日收益"&&<div className={styles.calendar} aria-label="日收益日历">
          {daysOfWeek.map(day=><span key={day} className={styles.weekday}>{day}</span>)}
          {calendarDates(month).map(day=>{
            const row=byDate.get(day), value=metricValue(row,metric);
            if(!inCalendarRange(day)) return <div key={day} className={styles.inactiveCell}><span>{Number(day.slice(-2))}</span></div>;
            const num=Number(value);
            const extreme=value!=null&&row?.reason!=="market_closed"&&Number.isFinite(num)
              ? num>0&&num===largestGain?"gain":num<0&&num===largestLoss?"loss":undefined
              : undefined;
            const extremeLabel=extreme==="gain"?" 区间最大盈利":extreme==="loss"?" 区间最大亏损":"";
            return <button type="button" key={day} aria-label={day+" "+display(row,metric)+(row?.reason?" "+reason(row):value==null?" "+reason(row):"")+extremeLabel}
              aria-pressed={!!row&&selected===periodKey(row)} data-extreme={extreme} className={styles.day+" "+tone(value)}
              onClick={()=>togglePeriod(row)}><span>{day===today?"今":Number(day.slice(-2))}</span><strong>{display(row,metric,true)}</strong>
              {row&&!row.complete&&value!=null&&<small>{row.reason==="pending_daily_snapshot"?"待日结":row.reason==="initial_baseline"?"初始":row.reason==="snapshot_gap"?"跨日":row.reason==="non_trading_adjustment"?"调整":"估值"}</small>}</button>;
          })}</div>}
        {view==="calendar"&&grain!=="日收益"&&<div className={styles.periodGrid}>
          {visibleRows.map(row=><button type="button" key={periodKey(row)} className={styles.periodCell+" "+tone(metricValue(row,metric))}
            aria-label={labelFor(row)+" "+display(row,metric)+(row.reason==="opening_snapshot_partial"?" "+periodStatus(row):"")} aria-pressed={selected===periodKey(row)} onClick={()=>togglePeriod(row)}>
            <span>{labelFor(row)}</span><strong>{display(row,metric)}</strong>{row.reason&&<small>{periodStatus(row)}</small>}</button>)}
        </div>}
        {view==="bar"&&<div className={styles.bars}>
          {visibleRows.map(row=>{const value=metricValue(row,metric),num=Number(value??0);
            return <button type="button" key={periodKey(row)} className={styles.barRow} aria-label={labelFor(row)+" "+display(row,metric)+(row.reason==="opening_snapshot_partial"?" "+periodStatus(row):"")} aria-pressed={selected===periodKey(row)} onClick={()=>togglePeriod(row)}>
              <span>{labelFor(row)}</span><span className={styles.barTrack}><i className={styles.barZero}/><i className={num<0?styles.barLoss:styles.barGain} style={{width:(Math.abs(num)/maxBar*50)+"%",left:num<0?(50-Math.abs(num)/maxBar*50)+"%":"50%"}}/></span>
              <strong className={tone(value)}>{display(row,metric)}{row.reason&&<small>{periodStatus(row)}</small>}</strong></button>;})}
        </div>}
        <div className={styles.summary}><div><span>{isAll?"累计收益":"所选区间收益"}</span><strong className={tone(metricValue(summaryRow,metric))}><AnimatedValue text={display(summaryRow,metric)}/></strong>{isAll?<small className={styles.coverage}>{currentStatus}</small>:<Coverage row={summaryRow}/>}</div>
        </div>
        {report&&!report.first_snapshot_date&&<p className={styles.state}>尚无历史快照，生成至少两条日终快照后可计算收益。</p>}
      </>}
    </section>
    <section className={styles.panel} aria-label="标的收益贡献">
      <div className={styles.contributionHeading}><div><h3>标的收益贡献</h3><p>{currentContribution?"当前持仓":selectedRow?labelFor(selectedRow):"所选区间"} · 人民币收益金额</p></div>
      {selectedRow&&<button type="button" onClick={()=>setSelected(null)}>查看整个区间</button>}</div>
      {contribution?.pnl==null?<p className={styles.state}>{reason(contribution)}，暂无可核验的标的贡献。</p>:
        <><ContributionTreemap period={periodKey(contribution)} items={contribution.contributions}/><Coverage row={contribution}/></>}
    </section>
    </>}
    <InlineExplanation label="按持仓账面盈亏计算">
      <p><strong>收益口径：</strong>仅统计持仓账面浮盈亏变化。卖出移除原浮盈亏、成本价更正均反映在账面变化中，不等于实际赚取的交易利润。现金、逆回购及未记录分红不计入。</p>
      <p><strong>年度基准：</strong>首个记录年度采用零基准，累计与首年一致；之后采用上年末最近有效快照。</p>
      <p><strong>区间计算：</strong>区间包含起止日，以区间末实际记录减去开始日前最近有效记录。今日采用最新持仓估值，历史使用实际快照。</p>
      <p><strong>数据缺失：</strong>缺失日留空，下次有效记录标注跨日变化。缺少有效期初时，以区间内最早的有效快照为基准，展示部分区间及实际起止日期；不足两条记录仍留空。</p>
      <p><strong>收益率：</strong>账面盈亏变化 ÷ 期末持仓参考成本，不做几何链接。</p>
      <p><strong>日期口径：</strong>北京时间早间快照归属前一工作日，周末统一显示休市；真实周末调整顺延到下一工作日并标记。若当前仍处周末，累计包含待顺延调整，日、月、年收益在下一工作日计入。暂不区分各市场节假日。</p>
    </InlineExplanation>
  </section>;
}
