import { assetColor } from "../features/analytics/palette";
import type { PortfolioAnalytics } from "../api/types";
import { boundedRatioPercent, formatAmount, formatPercent, formatSignedPercentagePoints } from "../features/analytics/format";
import styles from "./DashboardPage.module.css";


export function AllocationOverview({ portfolio, hidden }: { portfolio: PortfolioAnalytics; hidden: boolean }) {
  const items = portfolio.asset_classes;
  let offset = 0;
  const stops = items.map((item) => {
    const start = offset;
    offset += Math.max(0, boundedRatioPercent(item.actual_weight));
    return assetColor(item.name) + " " + start + "% " + offset + "%";
  });
  const background = stops.length ? "conic-gradient(" + stops.join(", ") + ", var(--color-subtle) 0)" : undefined;

  return (
    <div className={styles.overview}>
      <div className={styles.ring} style={{ background }} aria-hidden="true">
        <div><strong>{items.length}</strong>资产类别</div>
      </div>
      <table className={styles.weights} aria-label="各类资产占比对比">
        <thead><tr>
          <th scope="col">资产类别</th><th scope="col">市值 (CNY)</th>
          <th scope="col">实际</th><th scope="col">目标</th><th scope="col">剔汇率</th><th scope="col">偏离</th>
        </tr></thead>
        <tbody>{items.map((item) => (
          <tr key={item.id}>
            <th scope="row"><i style={{ background: assetColor(item.name) }} />{item.name}</th>
            <td>{hidden ? "••••" : formatAmount(item.market_value_cny)}</td>
            <td><strong>{formatPercent(item.actual_weight)}</strong></td>
            <td>{formatPercent(item.target_weight)}</td>
            <td>{formatPercent(item.fx_neutral_weight)}</td>
            <td>{Math.abs(Number(item.drift)) > Number(portfolio.tolerance)
              ? <strong className={styles.warning}>超限 {formatSignedPercentagePoints(item.drift)}</strong>
              : <span>{formatSignedPercentagePoints(item.drift)}</span>}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}
