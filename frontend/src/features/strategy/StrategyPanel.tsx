import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { FormEvent } from "react";
import { apiRequest, jsonBody } from "../../api/client";
import type { Holding } from "../../api/types";
import { FormField } from "../../components/FormField/FormField";
import styles from "../rebalance/Rebalance.module.css";
import { strategyKey, strategyMoney, type StrategyView } from "./api";

const balanceFields = [
  ["csi_cash", "沪深 300 可用人民币"],
  ["csi_repo", "沪深 300 待到期逆回购"],
  ["rebalance_cny", "再平衡池可用人民币"],
  ["rebalance_usd", "再平衡池可用美元"],
] as const;

export function StrategyBalances({ view }: { view: StrategyView }) {
  return <div className={styles.tradeTotals}><dl>{balanceFields.map(([key, label]) =>
    <div key={key}><dt>{label}</dt><dd>{strategyMoney(view.state[key], key === "rebalance_usd" ? "USD" : "CNY")}</dd></div>
  )}</dl></div>;
}

function BalanceFields({ view }: { view?: StrategyView }) {
  return <>{balanceFields.map(([key, label]) => <FormField key={key} label={label} required>
    <input name={key} type="number" min="0" step="0.000001" defaultValue={view?.state[key] ?? "0"} required />
  </FormField>)}</>;
}

export function StrategyPanel({ view, holdings }: { view: StrategyView | null; holdings: Holding[] }) {
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: ({ path, method, payload }: { path: string; method: string; payload: object }) =>
      apiRequest<StrategyView>(`/api/strategy/${path}`, { method, body: jsonBody(payload) }),
    onSuccess: (next) => queryClient.setQueryData(strategyKey, next),
    onError: () => void queryClient.invalidateQueries({ queryKey: strategyKey }),
  });
  const submit = (path: string, method = "POST", extra: object = {}) => (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    mutation.mutate({ path, method, payload: { ...data, ...extra } });
  };
  const state = view?.state;
  const signal = state?.signal;
  const trade = view?.trade;
  const lastContribution = state && Object.entries(state.contributions).sort(([a], [b]) => b.localeCompare(a))[0];
  const button = (text: string) => <button type="submit" className={styles.secondary} disabled={mutation.isPending}>{text}</button>;

  return <section className={styles.allocation} aria-label="V1.5 策略">
    {mutation.error && <p role="alert" className={styles.error}>{mutation.error.message}</p>}
    {!view || !state ? <details>
      <summary>设置 V1.5 双资金池</summary>
      <p>选择沪深 300 ETF、登记两池的实际起始余额。启用后，现有再平衡只使用其余资产和再平衡池余额。</p>
      <form className={styles.strategyForm} onSubmit={submit("setup")}>
        <FormField label="沪深 300 持仓" required>
          <select name="holding_id" required defaultValue=""><option value="">选择持仓</option>
            {holdings.filter((holding) => holding.trade_currency === "CNY").map((holding) =>
              <option key={holding.id} value={holding.id}>{holding.symbol} · {holding.name}</option>)}
          </select>
        </FormField>
        <BalanceFields />
        {button("启用 V1.5")}
      </form>
    </details> : <>
      <div className={styles.sectionHeading}><h2>沪深 300 · {view.symbol}</h2><span>月末估值策略</span></div>
      <StrategyBalances view={view} />
      {lastContribution && <p>{lastContribution[0]} 新增 {strategyMoney(lastContribution[1])} · 沪深 300 {strategyMoney(Number(lastContribution[1]) / 5)} · 其余资产 {strategyMoney(Number(lastContribution[1]) * .8)}</p>}
      {signal && <p>十年 PE 分位 <strong>{signal.percentile}%</strong> · {signal.observation_date} · {signal.source}</p>}
      {!view.signal_current ? <p>等待 {view.completed_month} 月末估值，暂不生成买卖建议。</p>
        : view.csi_holdings_value == null ? <p>等待有效价格，暂不生成买卖建议。</p>
        : trade && Number(trade.quantity) > 0 ? <p><strong>P{trade.tier} 档 · 建议{trade.action === "buy" ? "买入" : "卖出"} {Number(trade.quantity).toLocaleString("zh-CN")} 份</strong> · 约 {strategyMoney(trade.amount)}</p>
        : trade ? <p>P{trade.tier} 档 · 当前无需或无法按交易单位下单。</p>
        : <p>本期没有新的买卖建议。</p>}
      <div className={styles.strategyControls}>
        <details><summary>登记每月新增资金</summary>
          <form className={styles.strategyForm} onSubmit={submit("contribution")}>
            <FormField label="月份" required><input name="month" type="month" required /></FormField>
            <FormField label="实际新增人民币" required><input name="amount" type="number" min="0.01" step="0.01" required /></FormField>
            {button("登记并按 20% / 80% 分配")}
          </form>
        </details>
        <details><summary>录入月末估值</summary>
          <form key={state.version} className={styles.strategyForm} onSubmit={submit("signal", "PUT", { month: view.completed_month })}>
            <FormField label="月末最后交易日" required><input name="observation_date" type="date" defaultValue={view.signal_current ? signal?.observation_date : ""} required /></FormField>
            <FormField label="十年 PE 分位（%）" required><input name="percentile" type="number" min="0" max="100" step="0.000001" defaultValue={view.signal_current ? signal?.percentile : ""} required /></FormField>
            <FormField label="数据来源与口径" required><input name="source" defaultValue={signal?.source} readOnly={Boolean(signal)} maxLength={100} required /></FormField>
            {button("保存月末信号")}
          </form>
        </details>
        <details><summary>核对余额与逆回购</summary>
          <form key={state.version} className={styles.strategyForm} onSubmit={submit("balances", "PUT", { expected_version: state.version })}>
            <BalanceFields view={view} />
            <FormField label="变动说明" required><input name="note" maxLength={200} placeholder="例如：逆回购到期、换汇" required /></FormField>
            {button("记录实际余额")}
          </form>
        </details>
      </div>
    </>}
  </section>;
}
