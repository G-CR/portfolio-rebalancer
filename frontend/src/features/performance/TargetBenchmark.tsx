import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { apiRequest } from "../../api/client";
import { performanceQueryRoot } from "../../api/queryKeys";
import { decimalSign, formatAmount, formatSignedAmount } from "../analytics/format";
import { InlineExplanation } from "../../components/InlineExplanation/InlineExplanation";
import pageStyles from "../../pages/PerformancePage.module.css";
import styles from "./TargetBenchmark.module.css";

export type BenchmarkPoint = {
  day: string; actual_pnl: string; benchmark_pnl: string; excess_pnl: string;
  market_value: string; benchmark_value: string; net_contribution: string; provisional: boolean;
};
export type TargetBenchmarkReport = {
  annual_rate: string; coverage_from: string|null; coverage_to: string|null;
  first_observation_date: string|null; initial_market_value: string|null;
  partial_reason: string|null; record_date_fallback_count: number; points: BenchmarkPoint[];
};

const STORAGE_KEY = "portfolio.target-annual-rate.v1";
const coverageReasons: Record<string,string> = {
  quantity_mismatch: "历史份额与流水不一致",
  transaction_amount_missing: "历史成交金额缺失",
  reference_fx_missing: "历史交易汇率或费用缺失",
  manual_correction: "历史有未记录成交的份额更正",
  backdated_trade: "存在补录交易，早期估值不可直接比较",
  trade_date_invalid: "历史成交日期不可核验",
  benchmark_balance_negative: "历史退出金额超过基准余额",
};

function validRate(value: string) {
  const n=Number(value);
  return value.trim()!=="" && Number.isFinite(n) && n>=0 && n<=100;
}

function rememberedRate() {
  try {
    const value=localStorage.getItem(STORAGE_KEY);
    return value!==null && validRate(value) ? value : "6";
  } catch { return "6"; }
}

function tone(value:string) {
  return decimalSign(value)>0?styles.gain:decimalSign(value)<0?styles.loss:styles.neutral;
}

export function TargetBenchmark() {
  const [percent,setPercent]=useState(rememberedRate);
  const [draft,setDraft]=useState(rememberedRate);
  const [error,setError]=useState("");
  const rate=String(Number(percent)/100);
  const query=useQuery({
    queryKey:[...performanceQueryRoot,"benchmark",rate],
    queryFn:({signal})=>apiRequest<TargetBenchmarkReport>("/api/performance/benchmark?annual_rate="+encodeURIComponent(rate),{signal}),
  });
  const report=query.data;
  const latest=report?.points.at(-1);
  const data=(report?.points??[]).map(p=>({...p, timestamp:Date.parse(p.day+"T00:00:00Z"), actual:Number(p.actual_pnl), benchmark:Number(p.benchmark_pnl)}));
  function apply() {
    if(!validRate(draft)) {setError("请输入 0–100% 的目标年化收益率。");return;}
    const value=String(Number(draft));
    setError("");setPercent(value);setDraft(value);
    try {localStorage.setItem(STORAGE_KEY,value);} catch { /* Storage unavailable; current selection still works. */ }
  }

  return <section className={pageStyles.panel} aria-labelledby="target-benchmark-title">
    <div className={styles.heading}>
      <div><h3 id="target-benchmark-title">目标收益基准</h3><p>当前持仓 · 人民币 · 已清仓标的已剔除</p></div>
      <div className={styles.targetInput}>
        <label htmlFor="target-benchmark-rate">目标年化（%）</label>
        <input id="target-benchmark-rate" type="number" inputMode="decimal" min="0" max="100" step="any" value={draft}
          onChange={e=>{setDraft(e.target.value);setError("");}} onKeyDown={e=>{if(e.key==="Enter")apply();}}/>
        <button type="button" onClick={apply}>应用目标</button>
      </div>
    </div>
    {error&&<p className={styles.error} role="alert">{error}</p>}
    {query.isPending&&<p className={styles.note} role="status">正在计算复利基准…</p>}
    {query.isError&&<p className={styles.note} role="alert">目标基准加载失败。 <button type="button" onClick={()=>void query.refetch()}>重试</button></p>}
    {report&&<>
      {report.coverage_from&&report.coverage_to&&<p className={styles.coverage}>{report.coverage_from} 至 {report.coverage_to}{latest?.provisional?" · 最新估值待日结":""}</p>}
      {report.partial_reason&&<p className={styles.note}>仅显示完整流水区间：{coverageReasons[report.partial_reason]??"历史数据不可核验"}。</p>}
      {report.record_date_fallback_count>0&&<p className={styles.note}>{report.record_date_fallback_count} 笔历史成交使用记账日（未记录成交日期）。</p>}
      {latest?<>
        <div className={styles.metrics} aria-label="基准收益对比">
          <div><span>实际策略收益</span><strong className={tone(latest.actual_pnl)}>{formatSignedAmount(latest.actual_pnl)}</strong></div>
          <div><span>目标基准收益</span><strong className={styles.neutral}>{formatSignedAmount(latest.benchmark_pnl)}</strong></div>
          <div><span>超额收益</span><strong className={tone(latest.excess_pnl)}>{formatSignedAmount(latest.excess_pnl)}</strong></div>
        </div>
        <div className={styles.legend}><span><i className={styles.actualLine}/>实际策略</span><span><i className={styles.targetLine}/>{percent}% 年化基准</span></div>
        <div className={styles.chart} role="img" aria-label="实际收益与目标收益基准曲线">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{top:8,right:8,left:0,bottom:0}}>
              <CartesianGrid stroke="var(--color-rule)" vertical={false}/>
              <XAxis type="number" dataKey="timestamp" domain={["dataMin","dataMax"]} tick={{fontSize:10,fill:"var(--color-muted)"}} minTickGap={28}
                tickFormatter={value=>new Date(Number(value)).toISOString().slice(5,10)}/>
              <YAxis width={62} tick={{fontSize:10,fill:"var(--color-muted)"}} tickFormatter={value=>formatAmount(String(value),0)}/>
              <ReferenceLine y={0} stroke="var(--color-rule)"/>
              <Tooltip labelFormatter={value=>new Date(Number(value)).toISOString().slice(0,10)}
                formatter={(_value,name,item)=>[formatSignedAmount(name==="实际策略"?item.payload.actual_pnl:item.payload.benchmark_pnl),name]}
                contentStyle={{background:"var(--color-surface)",borderColor:"var(--color-rule)",borderRadius:10,color:"var(--color-ink)"}}/>
              <Line type="linear" dataKey="actual" name="实际策略" stroke="var(--theme-actual,#007aff)" strokeWidth={2.4} dot={false} isAnimationActive={false}/>
              <Line type="linear" dataKey="benchmark" name="目标基准" stroke="var(--color-muted)" strokeDasharray="5 4" strokeWidth={2} dot={false} isAnimationActive={false}/>
            </LineChart>
          </ResponsiveContainer>
        </div>
        <div className={styles.capital}>
          <span>期初市值 <b>{formatAmount(report.initial_market_value??"0",2)}</b></span>
          <span>区间净投入 <b>{formatSignedAmount(latest.net_contribution)}</b></span>
        </div>
      </>:<p className={styles.note}>至少两条有效估值且中间资金流水完整后，才显示对比结果。</p>}
    </>}
    <InlineExplanation label="基准计算口径">
      <p>以当前仍持有的资产为范围，起点为可核验的首个比较估值。已清仓标的在历史和资金流中均剔除，因此清仓会改变本比较的历史范围。</p>
      <p>买入含交易费，部分卖出按实际净成交款退出；按原记录汇率换为人民币。资金从成交日起按自然日复利，周末计息。实际和目标扣掉相同净投入，均不计闲置现金和未记录分红。成本价更正不是投入。</p>
      <p>此处策略收益独立于上方持仓账面盈亏；历史流水缺失不估算，仅展示最近一段可核验区间。图中仅使用有效估值点。</p>
    </InlineExplanation>
  </section>;
}
