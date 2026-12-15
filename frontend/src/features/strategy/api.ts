import { useQuery } from "@tanstack/react-query";
import { apiRequest } from "../../api/client";

export const strategyKey = ["valuation-strategy"] as const;

export interface StrategyView {
  symbol: string;
  completed_month: string;
  signal_current: boolean;
  csi_holdings_value: string | null;
  state: {
    holding_id: string;
    version: number;
    csi_cash: string;
    csi_repo: string;
    rebalance_cny: string;
    rebalance_usd: string;
    contributions: Record<string, string>;
    signal: { month: string; observation_date: string; percentile: string; source: string } | null;
    cycle: { buy_completed: number | null; sell_completed: number | null };
  };
  trade: { action: "buy" | "sell"; tier: number; quantity: string; amount: string } | null;
}

export function useStrategy() {
  return useQuery({
    queryKey: strategyKey,
    queryFn: ({ signal }) => apiRequest<StrategyView | null>("/api/strategy", { signal }),
    retry: false,
  });
}

export function strategyMoney(amount: string | number, currency = "CNY") {
  return new Intl.NumberFormat("zh-CN", { style: "currency", currency }).format(Number(amount));
}
