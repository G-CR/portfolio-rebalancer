import { useQuery } from "@tanstack/react-query";
import { apiRequest } from "../../api/client";
import { performanceQueryRoot } from "../../api/queryKeys";

export type Contribution = {holding_id:string;symbol:string;name:string;pnl:string};
export type PerformancePeriod = {
  date_from:string;date_to:string;coverage_from:string|null;coverage_to:string|null;
  pnl:string|null;return_rate:string|null;complete:boolean;reason:string|null;contributions:Contribution[];
  partial_pnl?:string|null;known_days?:number;total_days?:number;
};
export type PerformanceReport = {
  first_snapshot_date:string|null;latest_snapshot_date:string|null;currency:string;methodology:string;
  summary:PerformancePeriod;days:PerformancePeriod[];months:PerformancePeriod[];years:PerformancePeriod[];
};
export type Range = {from?:string;to?:string};

export function usePerformance(range: Range) {
  const params = new URLSearchParams();
  if (range.from) params.set("from_date",range.from);
  if (range.to) params.set("to_date",range.to);
  const path = "/api/performance" + (params.size ? "?" + params : "");
  return useQuery({
    queryKey:[...performanceQueryRoot, range.from ?? null, range.to ?? null],
    queryFn:({signal}) => apiRequest<PerformanceReport>(path,{signal}),
  });
}
