import { useState } from "react";
import { AllocationOverview } from "./AllocationOverview";
import { RefreshCw } from "lucide-react";

import { ApiError } from "../api/client";
import type { PortfolioIncompleteItem } from "../api/types";
import { CalibrationRail } from "../components/CalibrationRail/CalibrationRail";
import { DecisionBanner } from "../features/analytics/DecisionBanner";
import { boundedRatioPercent, formatDataTime, formatPercent, formatPercentagePoints, formatSignedPercentagePoints, statusLabel } from "../features/analytics/format";
import { PortfolioMetrics } from "../features/analytics/PortfolioMetrics";
import { usePortfolioAnalytics } from "../features/analytics/api";
import styles from "./DashboardPage.module.css";
import { PageError } from "./PageState";

function AnalyticsLoading() {
  return <section className={styles.loading} role="status" aria-label="正在载入组合分析"><span /><span /><span /><span /></section>;
}

function IncompleteState({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  const items = Array.isArray(error.detail.items) ? error.detail.items as unknown as PortfolioIncompleteItem[] : [];
  return (
    <section className={styles.incomplete} role="alert">
      <strong>组合数据不完整</strong>
      <p>以下必需行情或汇率没有可用值。补充数据后可继续查看组合分析。</p>
      <ul>{items.map((item) => <li key={`${item.holding_id}-${item.input}`}><b>{item.symbol}</b><span>{item.input === "price" ? "当前价" : "当前汇率"}</span><em>{statusLabel(item.status)}</em></li>)}</ul>
      <button type="button" onClick={onRetry}><RefreshCw size={16} aria-hidden="true" />重试载入分析</button>
    </section>
  );
}

export function DashboardPage() {
  const [hidden, setHidden] = useState(false);
  const [showRails, setShowRails] = useState(false);
  const portfolio = usePortfolioAnalytics();
  if (portfolio.isPending) return <AnalyticsLoading />;
  if (portfolio.isError) {
    if (portfolio.error instanceof ApiError && portfolio.error.code === "PORTFOLIO_DATA_INCOMPLETE") {
      return <IncompleteState error={portfolio.error} onRetry={() => void portfolio.refetch()} />;
    }
    const message = portfolio.error instanceof ApiError ? portfolio.error.message : "组合分析载入失败。";
    return <PageError title="总览无法载入" message={message} retryLabel="重试载入分析" onRetry={() => void portfolio.refetch()} />;
  }

  const data = portfolio.data;
  if (data.decision.status === "setup") {
    return <section className={styles.page}><DecisionBanner decision={data.decision} /></section>;
  }

  const domestic = data.data_inputs.filter((item) => item.input === "price" && /^price:\d/.test(item.key));
  const overseas = data.data_inputs.filter((item) => item.input === "price" && !/^price:\d/.test(item.key));
  const fx = data.data_inputs.filter((item) => item.key !== "fx:CNY/CNY" && item.input === "fx");
  const groups = [["国内行情", domestic], ["美股行情", overseas], ["USD/CNY", fx]] as const;

  return (
    <section className={[styles.page, styles.dashboard].join(" ")} aria-label="组合总览">
      <div className={styles.judgment}><DecisionBanner decision={data.decision} /></div>
      <PortfolioMetrics portfolio={data} hidden={hidden} onToggle={() => setHidden(!hidden)} />
      <section className={styles.rails} aria-labelledby="allocation-title">
        <div className={styles.sectionHeading}>
          <div><h2 id="allocation-title">资产配置校准</h2><span>允许偏离 ±{formatPercentagePoints(data.tolerance)}</span></div>
          <div className={styles.switcher} role="group" aria-label="配置视图">
            <button type="button" aria-pressed={!showRails} onClick={() => setShowRails(false)}>占比对比</button>
            <button type="button" aria-pressed={showRails} onClick={() => setShowRails(true)}>校准尺</button>
          </div>
        </div>
        {showRails ? <div className={styles.railGrid}>
          {data.asset_classes.map((item) => <CalibrationRail
            key={item.id}
            assetName={item.name}
            target={boundedRatioPercent(item.target_weight)}
            actual={boundedRatioPercent(item.actual_weight)}
            tolerance={boundedRatioPercent(data.tolerance)}
            targetText={formatPercent(item.target_weight)}
            actualText={formatPercent(item.actual_weight)}
            deviationText={formatSignedPercentagePoints(item.drift)}
            toleranceValueText={formatPercentagePoints(data.tolerance).replace(/pp$/, "")}
          />)}
        </div> : <AllocationOverview hidden={hidden} portfolio={data} />}
      </section>
      <section className={styles.dataStatus} aria-labelledby="data-status-title">
        <div className={styles.sectionHeading}><div><h2 id="data-status-title">数据状态</h2></div>{data.has_stale_data ? <strong>数据已过期</strong> : data.has_manual_data ? <strong>包含手动值</strong> : <strong>组合输入有效</strong>}</div>
        <div className={styles.statusGrid}>{groups.map(([label, items]) => {
          const attention = items.find((item) => item.status === "failed" || item.status === "missing") ?? items.find((item) => item.status === "stale") ?? items.find((item) => item.status === "manual") ?? items[0];
          const source = attention?.source === "manual" ? "手动覆盖" : attention?.source ?? "本机";
          return <div key={label}><span>{label}</span><b>{attention ? statusLabel(attention.status) : "未涉及"}</b><small>{attention ? `${source} · ${formatDataTime(attention.market_time)}` : "当前组合无此类数据"}</small><i className={styles.statusLight} data-status={attention?.status ?? "unused"} aria-hidden="true" /></div>;
        })}</div>
      </section>
    </section>
  );
}
