import { InlineExplanation } from "../components/InlineExplanation/InlineExplanation";
import { Filter, Plus, Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { ApiError } from "../api/client";
import type { Holding, PortfolioIncompleteItem } from "../api/types";
import { usePortfolioAnalytics } from "../features/analytics/api";
import { useAssetClasses } from "../features/assetClasses/api";
import { AddHoldingDrawer } from "../features/holdings/AddHoldingDrawer";
import { AdjustmentHistoryDrawer } from "../features/holdings/AdjustmentHistoryDrawer";
import { CorrectionDrawer } from "../features/holdings/CorrectionDrawer";
import { HoldingsTable, type HoldingCommand } from "../features/holdings/HoldingsTable";
import { HoldingsMarketDataNotice } from "../features/holdings/HoldingsMarketDataNotice";
import { PurchaseDrawer } from "../features/holdings/PurchaseDrawer";
import { ReplacementDrawer } from "../features/holdings/ReplacementDrawer";
import { SaleDrawer } from "../features/holdings/SaleDrawer";
import { useArchiveHolding, useHoldings } from "../features/holdings/api";
import styles from "./HoldingsPage.module.css";
import { PageError, PageLoading } from "./PageState";

type OpenDrawer = Exclude<HoldingCommand, "archive"> | null;

export function HoldingsPage() {
  const [search, setSearch] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const holdings = useHoldings(showArchived);
  const assetClasses = useAssetClasses();
  const analytics = usePortfolioAnalytics();
  const archive = useArchiveHolding();
  const [selected, setSelected] = useState<Holding | null>(null);
  const [drawer, setDrawer] = useState<OpenDrawer>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const noticeRef = useRef<HTMLDivElement>(null);
  const [addOpen, setAddOpen] = useState(false);

  useEffect(() => {
    if (notice) noticeRef.current?.focus();
  }, [notice]);

  async function command(holding: Holding, next: HoldingCommand) {
    setNotice(null);
    if (next === "archive") {
      if (!window.confirm(`归档 ${holding.symbol} 后，默认列表将不再显示该持仓。继续吗？`)) return;
      setError(null);
      try {
        await archive.mutateAsync(holding.id);
      } catch (caught) {
        setError(caught instanceof ApiError ? caught.message : "持仓归档失败。");
      }
      return;
    }
    setSelected(holding);
    setDrawer(next);
  }

  function closeDrawer() {
    setDrawer(null);
    setSelected(null);
  }

  if (holdings.isPending || assetClasses.isPending || analytics.isPending) return <PageLoading kind="holdings" />;
  if (holdings.isError || assetClasses.isError) {
    const loadError = holdings.error ?? assetClasses.error;
    const message = loadError instanceof ApiError ? loadError.message : "持仓数据载入失败。";
    return <PageError title="持仓与成本无法载入" message={message} retryLabel="重试载入持仓" onRetry={() => { void holdings.refetch(); void assetClasses.refetch(); }} />;
  }

  const analyticsError = analytics.isError && analytics.error instanceof ApiError ? analytics.error : null;
  const analyticsIncomplete = analyticsError?.code === "PORTFOLIO_DATA_INCOMPLETE";
  if (analytics.isError && !analyticsIncomplete) {
    const message = analytics.error instanceof ApiError ? analytics.error.message : "持仓分析载入失败。";
    return <PageError title="持仓分析无法载入" message={message} retryLabel="重试载入持仓分析" onRetry={() => void analytics.refetch()} />;
  }

  const analyticsById = new Map((analytics.data?.holdings ?? []).map((item) => [item.holding_id, item]));
  const incompleteItems = analyticsIncomplete && Array.isArray(analyticsError?.detail.items)
    ? analyticsError.detail.items as unknown as PortfolioIncompleteItem[]
    : [];
  const incompleteById = new Map<string, PortfolioIncompleteItem[]>();
  for (const item of incompleteItems) incompleteById.set(item.holding_id, [...(incompleteById.get(item.holding_id) ?? []), item]);

  const activeCount = holdings.data.filter((item) => item.is_active).length;
  const archivedCount = holdings.data.filter((item) => !item.is_active).length;
  const query = search.trim().toLowerCase();
  const matches = holdings.data.filter((holding) =>
    holding.is_active !== showArchived &&
    [holding.name, holding.symbol, holding.account_name].some((field) => field.toLowerCase().includes(query)),
  );
  const filterLoading = holdings.isFetching && !holdings.isPending;
  const selectedAssetClassName = selected
    ? assetClasses.data.find((assetClass) => assetClass.id === selected.asset_class_id)?.name ?? "未知资产类别"
    : null;

  return (
    <section className={styles.page} aria-labelledby="holdings-title">
      <header className={styles.header}>
        <div><p>HOLDINGS LEDGER</p><h2 id="holdings-title">持仓与成本维护</h2><InlineExplanation label="估值口径"><p>当前价、汇率、市值与浮动盈亏按最近有效数据展示。</p></InlineExplanation></div>
        <div className={styles.headerActions}>
          <button className={styles.addButton} type="button" onClick={() => { setNotice(null); setAddOpen(true); }}>
            <Plus size={16} aria-hidden="true" />添加持仓
          </button>
          <label className={styles.filter}><Filter size={15} aria-hidden="true" /><input type="checkbox" checked={showArchived} onChange={(event) => { setSearch(""); setShowArchived(event.target.checked); }} />仅显示已归档持仓</label>
        </div>
      </header>
      <div className={styles.search}>
        <label>
          <Search size={16} aria-hidden="true" />
          <input type="search" aria-label="搜索持仓" placeholder="搜索代码、名称或账户" value={search}
            onChange={(event) => setSearch(event.target.value)} />
        </label>
        <span aria-live="polite">{query ? `找到 ${matches.length} 条持仓` : null}</span>
        {search && <button type="button" onClick={() => setSearch("")}>清除搜索</button>}
      </div>
      {error ? <div className={styles.alert} role="alert">{error}</div> : null}
      {notice ? <div ref={noticeRef} className={styles.notice} role="status" tabIndex={-1}>{notice}</div> : null}
      {analyticsIncomplete ? <HoldingsMarketDataNotice items={incompleteItems} /> : null}
      {filterLoading ? <div className={styles.filterStatus} role="status">正在载入已归档持仓...</div> : null}
      {!showArchived && activeCount === 0 ? (
        <div className={styles.emptyState}>
          <strong>尚未添加持仓</strong>
          <p>先添加持仓和初始成本，再记录买入、卖出或修正。</p>
          <button type="button" onClick={() => { setNotice(null); setAddOpen(true); }}><Plus size={16} aria-hidden="true" />添加第一个持仓</button>
        </div>
      ) : null}
      {showArchived && !filterLoading && archivedCount === 0 ? (
        <div className={styles.emptyState}><strong>没有已归档持仓</strong></div>
      ) : null}
      {((!showArchived && activeCount > 0) || (showArchived && archivedCount > 0)) ? (
        matches.length === 0 ? <div className={styles.filterStatus}>没有匹配的持仓，请更换关键词。</div> :
        <HoldingsTable holdings={matches} assetClasses={assetClasses.data} analyticsById={analyticsById} incompleteById={incompleteById} showArchived={showArchived} onCommand={(holding, next) => void command(holding, next)} />
      ) : null}
      <footer className={styles.statusBar}><span>{activeCount} 个启用持仓{showArchived ? ` · ${archivedCount} 个已归档` : ""}</span><span>成本字段来自手工维护 · 不含已实现盈亏</span></footer>

      {selected ? <PurchaseDrawer holding={selected} open={drawer === "purchase"} onClose={closeDrawer} onUpdated={closeDrawer} /> : null}
      {selected ? <SaleDrawer holding={selected} open={drawer === "sell"} onClose={closeDrawer} onUpdated={closeDrawer} /> : null}
      {selected ? <CorrectionDrawer holding={selected} open={drawer === "correction"} onClose={closeDrawer} onUpdated={closeDrawer} /> : null}
      {selected ? <AdjustmentHistoryDrawer holding={selected} open={drawer === "history"} onClose={closeDrawer} /> : null}
      {selected ? <ReplacementDrawer holding={selected} assetClassName={selectedAssetClassName ?? "未知资产类别"} open={drawer === "replace"} onClose={closeDrawer} onReplaced={(target) => {
        closeDrawer();
        setShowArchived(false);
        setNotice(`${target.symbol} 已成为新的默认调整标的。`);
      }} /> : null}
      {addOpen ? <AddHoldingDrawer assetClasses={assetClasses.data} open onClose={() => setAddOpen(false)} onCreated={() => { setAddOpen(false); setShowArchived(false); }} /> : null}
    </section>
  );
}
