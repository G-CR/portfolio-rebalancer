import { ChevronDown, Info } from "lucide-react";
import type { ReactNode } from "react";
import styles from "./InlineExplanation.module.css";

/** Optional help; warnings and required instructions belong outside this disclosure. */
export function InlineExplanation({ label, children }: { label: string; children: ReactNode }) {
  return (
    <details className={styles.details}>
      <summary className={styles.trigger}><Info size={15} aria-hidden="true" />{label}<ChevronDown className={styles.chevron} size={14} aria-hidden="true" /></summary>
      <div className={styles.content}>{children}</div>
    </details>
  );
}
