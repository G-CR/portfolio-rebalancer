import { Eye, EyeOff } from "lucide-react";
import { AnimatedValue } from "../../components/AnimatedValue/AnimatedValue";
import { SelectionPill } from "../../components/SelectionPill";
import { useState } from "react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { PortfolioAnalytics } from "../../api/types";
import { useSnapshots } from "../snapshots/api";
import { snapshotRangeStart, type SnapshotRange } from "../snapshots/dateTime";
import { formatAmount, formatSignedAmount } from "./format";
import { pnlTone } from "./palette";
import styles from "./PortfolioMetrics.module.css";

const ranges = ["30", "90", "180", "365", "all"] as const;

function MarketHistory({ range }: { range: SnapshotRange }) {
  const series = useSnapshots({ fromDate: snapshotRangeStart(range) });
  if (series.isPending) return <p role="status">正在载入历史快照…</p>;
  if (series.isError) return <p role="alert">历史快照载入失败。<button onClick={() => void series.refetch()}>重试</button></p>;
  const points = series.data.items
    .filter(item => item.data_complete && item.total_market_value_cny != null)
    .map(item => ({ time: Date.parse(item.captured_at), date: item.local_date, amount: item.total_market_value_cny, value: Number(item.total_market_value_cny) }))
    .filter(item => Number.isFinite(item.time) && Number.isFinite(item.value))
    .sort((a, b) => a.time - b.time);
  if (points.length < 2) return <p>所选时段内至少需要两条完整快照才能显示市值走势。</p>;

  return <div className={styles.plot} role="group" aria-label="核心池市值走势，包含资金进出">
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={points} margin={{ top: 10, right: 22, bottom: 0, left: 22 }}>
        <defs>
          <linearGradient id="marketFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--theme-chart,#3478f6)" stopOpacity={0.22} />
            <stop offset="100%" stopColor="var(--theme-chart,#3478f6)" stopOpacity={0.01} />
          </linearGradient>
        </defs>
        <CartesianGrid vertical={false} stroke="var(--color-rule)" strokeDasharray="4 5" />
        <XAxis type="number" dataKey="time" domain={["dataMin", "dataMax"]} tickCount={7} minTickGap={32}
          axisLine={false} tickLine={false} tick={{ fontSize: 12, fill: "var(--color-muted)" }}
          tickFormatter={time => new Date(time).toLocaleDateString("zh-CN", { timeZone: "Asia/Shanghai", month: "numeric", day: "numeric" })} />
        <YAxis hide domain={["auto", "auto"]} />
        <Tooltip content={({ active, payload }) => {
          const point = payload?.[0]?.payload;
          return active && point ? <div className={styles.tip}>{point.date} · ¥{formatAmount(point.amount, 2)}</div> : null;
        }} />
        <Area dataKey="value" type="linear" stroke="var(--theme-chart,#3478f6)" strokeWidth={2.4} fill="url(#marketFill)" isAnimationActive={false} />
      </AreaChart>
    </ResponsiveContainer>
    <small>{points[0].date} – {points[points.length - 1].date} · 市值变化包含资金进出</small>
  </div>;
}

export function PortfolioMetrics({ portfolio, hidden, onToggle }: {
  portfolio: PortfolioAnalytics; hidden: boolean; onToggle: () => void;
}) {
  const [range, setRange] = useState<SnapshotRange>("365");
  const Icon = hidden ? EyeOff : Eye;
  return <section className={styles.hero} aria-label="组合汇总指标">
    <div className={styles.head}>
      <div>
        <div className={styles.label}>核心池市值
          <button type="button" onClick={onToggle} aria-label={hidden ? "显示总览金额" : "隐藏总览金额"}><Icon size={18} /></button>
        </div>
        <strong>¥{hidden ? "••••••" : <AnimatedValue text={formatAmount(portfolio.market_value_cny, 2)}/>}</strong>
        <div><span>浮动盈亏</span> <b data-pnl={hidden ? undefined : pnlTone(portfolio.unrealized_pnl)}>{hidden ? "••••" : <AnimatedValue text={formatSignedAmount(portfolio.unrealized_pnl)}/>}</b> CNY</div>
        <div>参考成本 {hidden ? "••••" : formatAmount(portfolio.cost_cny, 2)} CNY</div>
      </div>
      {!hidden && <div className={styles.range} role="group" aria-label="市值走势时段">
        {ranges.map(days => <button type="button" key={days} aria-pressed={range === days} onClick={() => setRange(days)}>
          {range===days&&<SelectionPill id="overview-range" className={styles.selectionPill}/>}<span>{days === "all" ? "全部" : days + "天"}</span>
        </button>)}
      </div>}
    </div>
    {!hidden && <MarketHistory range={range} />}
  </section>;
}
