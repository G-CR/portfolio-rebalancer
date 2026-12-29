import { InlineExplanation } from "../../components/InlineExplanation/InlineExplanation";
import { Calculator } from "lucide-react";

import { FormField } from "../../components/FormField/FormField";
import styles from "./Rebalance.module.css";

export type RebalanceFormState = {
  reserveEnabled: boolean;
  reserveCny: string;
  availableCny: string;
  availableUsd: string;
  minimumContributionCny: string;
  tolerance: string;
  allowSell: boolean;
  allowFx: boolean;
  acknowledgeStaleData: boolean;
};

type Props = {
  value: RebalanceFormState;
  showReserve?: boolean;
  pending: boolean;
  disabled: boolean;
  hasPreview: boolean;
  onChange: (value: RebalanceFormState) => void;
  onSubmit: () => void;
};

export function RebalanceInputs({ value, showReserve, pending, disabled, hasPreview, onChange, onSubmit }: Props) {
  const set = <K extends keyof RebalanceFormState>(key: K, next: RebalanceFormState[K]) => onChange({ ...value, [key]: next });
  return (
    <aside className={styles.inputs} aria-labelledby="rebalance-inputs-title">
      <header className={styles.panelHeading}>
        <p>CALIBRATION INPUT</p>
        <h2 id="rebalance-inputs-title">本次可用资金上限与约束</h2>
      </header>

      <div className={styles.fieldGrid}>
        <FormField label={value.reserveEnabled ? "本次新增人民币" : "人民币"} suffix="CNY"><input inputMode="decimal" value={value.availableCny} disabled={disabled} onChange={(event) => set("availableCny", event.target.value)} /></FormField>
        <FormField label={value.reserveEnabled ? "本次新增美元" : "美元"} suffix="USD"><input inputMode="decimal" value={value.availableUsd} disabled={disabled} onChange={(event) => set("availableUsd", event.target.value)} /></FormField>
        <FormField label={value.reserveEnabled ? "最低分配金额" : "每月最低净投入"} suffix="CNY"><input inputMode="decimal" value={value.minimumContributionCny} disabled={disabled} onChange={(event) => set("minimumContributionCny", event.target.value)} /></FormField>
        <FormField label="允许偏离" suffix="%"><input inputMode="decimal" value={value.tolerance} disabled={disabled} onChange={(event) => set("tolerance", event.target.value)} /></FormField>
      </div>

      <InlineExplanation label={value.reserveEnabled ? "最低分配金额说明" : "最低净投入说明"}>
        {value.reserveEnabled ? <p>最低分配金额包含本次买入和新增预留。已留现金只计入沪深 300 的配置。</p>
          : <p>每次测算沿用此下限，按买入减卖出折算，不计换汇和费用。设为 0 时，由配置偏离决定实际投入。</p>}
      </InlineExplanation>
      {showReserve && <div className={styles.reserveInputs}>
        <label>
          <input type="checkbox" checked={value.reserveEnabled} disabled={disabled} onChange={(event) => set("reserveEnabled", event.target.checked)} />
          <b>暂缓买入沪深 300</b>
        </label>
        {value.reserveEnabled && <FormField label="沪深 300 已预留现金" suffix="CNY">
          <input inputMode="decimal" value={value.reserveCny} disabled={disabled} onChange={(event) => set("reserveCny", event.target.value)} />
        </FormField>}
      </div>}
      <div className={styles.switches}>
        {!value.reserveEnabled && <label><input type="checkbox" checked={value.allowSell} disabled={disabled} onChange={(event) => set("allowSell", event.target.checked)} /><span><b>允许卖出</b><small>必要时卖出高配资产</small></span></label>}
        <label><input type="checkbox" checked={value.allowFx} disabled={disabled} onChange={(event) => set("allowFx", event.target.checked)} /><span><b>允许换汇</b><small>人民币与美元双向换汇</small></span></label>
      </div>

      {value.acknowledgeStaleData ? <p className={styles.acknowledged}>已确认使用过期行情进行本次测算。</p> : null}
      <button className={styles.recalculate} type="button" onClick={onSubmit} disabled={pending || disabled}>
        <Calculator size={16} aria-hidden="true" />{pending ? "测算中" : hasPreview ? "重新测算" : "开始测算"}
      </button>
    </aside>
  );
}
