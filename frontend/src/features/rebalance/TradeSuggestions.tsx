import { InlineExplanation } from "../../components/InlineExplanation/InlineExplanation";
import type { CsiReserve, RebalanceTradeSuggestion } from "../../api/types";
import { formatAmount, formatDecimal, sumDecimalStrings } from "../analytics/format";
import styles from "./Rebalance.module.css";

export function TradeSuggestions({ trades, holdingNames, remaining, reserve }: { reserve?: CsiReserve | null; trades: RebalanceTradeSuggestion[]; holdingNames: Record<string, string>; remaining?: { cny: string; usd: string } }) {
  const buyTotal = sumDecimalStrings(trades.filter((trade) => trade.action === "buy").map((trade) => trade.amount_cny));
  const sellTrades = trades.filter((trade) => trade.action === "sell");
  const sellTotal = sumDecimalStrings(sellTrades.map((trade) => trade.amount_cny));
  return (
    <section className={styles.trades} aria-labelledby="trade-suggestions-title">
      <header className={styles.sectionHeading}><div><p>TRADE LIST</p><h2 id="trade-suggestions-title">建议交易清单</h2></div><span>参考金额 · 不含手续费</span></header>
      {trades.length === 0 && !reserve ? <p className={styles.empty}>当前口径下不需要产生交易。</p> : <><div className={styles.tradeTotals}>
        <dl><div><dt>预计买入金额</dt><dd>¥{formatAmount(buyTotal, 2)}</dd></div>
          {reserve && <>
            <div><dt>本次新增预留</dt><dd>¥{formatAmount(reserve.additional_cny, 2)}</dd></div>
            <div className={styles.reserveTotal}><dt>沪深 300 共需保留</dt><dd>¥{formatAmount(reserve.total_cny, 2)}</dd></div>
          </>}
          {sellTrades.length ? <div><dt>预计卖出金额</dt><dd>¥{formatAmount(sellTotal, 2)}</dd></div> : null}{remaining ? <>
          <div><dt>{reserve ? "未分配人民币" : "剩余人民币"}</dt><dd>¥{formatAmount(remaining.cny, 2)}</dd></div>
          <div><dt>剩余美元</dt><dd>${formatAmount(remaining.usd, 2)}</dd></div>
        </> : null}</dl>
        {reserve ? <p>已留 ¥{formatAmount(reserve.existing_cny, 2)}，下次测算时请填入实际预留余额。</p>
          : <InlineExplanation label="金额计算说明"><p>按参考行情和汇率折算，不含手续费；换汇不重复计入。合计按未四舍五入的金额计算。</p></InlineExplanation>}
      </div><div className={styles.tableWrap} role="region" aria-label="再平衡建议交易表格" tabIndex={0}><table>
        <thead><tr><th>标的</th><th>动作</th><th>建议份额</th><th>交易币种金额</th><th>人民币参考</th></tr></thead>
        <tbody>{trades.map((trade, index) => <tr key={`${trade.symbol}-${trade.action}-${index}`} aria-label={`${trade.symbol} ${trade.action === "buy" ? "买入" : "卖出"}`}>
          <th scope="row" data-label="标的"><span className={styles.tradeIdentity}><strong>{trade.symbol}</strong>{holdingNames[trade.symbol] ? <small>{holdingNames[trade.symbol]}</small> : null}</span></th>
          <td data-label="动作"><strong className={trade.action === "buy" ? styles.buy : styles.sell}>{trade.action === "buy" ? "买入" : "卖出"}</strong></td>
          <td data-label="建议份额">{formatDecimal(trade.quantity, 6)}</td>
          <td data-label="交易币种金额">{formatAmount(trade.amount_trade_currency, 2)}</td>
          <td data-label="人民币参考">{formatAmount(trade.amount_cny, 2)}</td>
        </tr>)}
        {reserve && <tr aria-label="510300 预留">
          <th scope="row" data-label="标的"><span className={styles.tradeIdentity}><strong>510300</strong><small>沪深 300</small></span></th>
          <td data-label="动作"><strong className={styles.reserveTotal}>{Number(reserve.additional_cny) > 0 ? "预留" : "保留原额"}</strong></td>
          <td data-label="建议份额">—</td><td data-label="交易币种金额">—</td>
          <td data-label="人民币参考">{formatAmount(reserve.additional_cny, 2)}</td>
        </tr>}
        </tbody>
      </table></div></>}
    </section>
  );
}
