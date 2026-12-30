import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { apiRequest } from "../../api/client";
import type { MarketDataCollection } from "../../api/types";
import { applyMarketDataRefresh } from "./api";

const INTERVAL_MS = 60_000;
// These pages contain persistent editing controls or pending trade calculations.
const PAUSED_ROUTES = new Set(["/rebalance", "/allocation", "/data-sources"]);

function canRefresh() {
  return document.visibilityState === "visible" && navigator.onLine &&
    !document.querySelector('[role="dialog"][aria-modal="true"]') &&
    !document.activeElement?.matches('input, textarea, select, [contenteditable="true"]');
}

export function useVisibleMarketRefresh(pathname: string, authBusy: boolean) {
  const client = useQueryClient();
  const pending = useRef(false);
  const [refreshing, setRefreshing] = useState(false);
  const paused = authBusy || PAUSED_ROUTES.has(pathname.replace(/\/+$/, ""));

  useEffect(() => {
    if (paused) return;
    let disposed = false;
    let controller: AbortController | undefined;
    async function tick() {
      if (disposed || pending.current || !canRefresh() || client.isMutating()) return;
      pending.current = true;
      controller = new AbortController();
      setRefreshing(true);
      try {
        const data = await apiRequest<MarketDataCollection>(
          "/api/market-data/refresh?automatic=true", { method: "POST", signal: controller.signal },
        );
        // An editor or a paused route may have opened while the request was running.
        if (!disposed && canRefresh() && !client.isMutating()) {
          applyMarketDataRefresh(client, data, false);
        }
      } catch {
        // Preserve the last successful data. The next visible tick can retry.
      } finally {
        pending.current = false;
        setRefreshing(false);
      }
    }
    const timer = window.setInterval(() => void tick(), INTERVAL_MS);
    return () => {
      disposed = true;
      window.clearInterval(timer);
      controller?.abort();
    };
  }, [client, paused]);

  return refreshing;
}
