import NumberFlow, { useIsSupported } from "@number-flow/react";
import { useReducedMotion } from "motion/react";
import styles from "./AnimatedValue.module.css";

/** Parse only the already rounded display string; never use animation for accounting. */
export function animationInput(text: string) {
  const m = /^([+−±-]?)((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(%?)$/.exec(text);
  if (!m) return null;
  const [, prefix, magnitude, suffix] = m;
  const plain = magnitude.replaceAll(",", "");
  const digits = plain.split(".")[1]?.length ?? 0;
  if (digits > 8 || BigInt(plain.replace(".", "")) > BigInt(Number.MAX_SAFE_INTEGER)) return null;
  const value = Number(plain);
  const options = { minimumFractionDigits: digits, maximumFractionDigits: digits };
  if (!Number.isFinite(value) || new Intl.NumberFormat("en-US", options).format(value) !== magnitude) return null;
  return {value,prefix,suffix,digits};
}

const timing = { duration: 240, easing: "cubic-bezier(0.22, 1, 0.36, 1)" };

export function AnimatedValue({text}: {text:string}) {
  const supported=useIsSupported();
  const reduced=useReducedMotion();
  const canAnimate=supported&&!reduced;
  const input = animationInput(text);
  // Masking, missing values, precision overflow and unsupported browsers stay literal.
  if (!input || !canAnimate) return <span className={styles.value}>{text}</span>;
  return <span className={styles.value}>
    <span className={styles.exact}>{text}</span>
    <NumberFlow aria-hidden="true" className={styles.flow}
      value={input.value} prefix={input.prefix} suffix={input.suffix}
      locales="en-US" format={{minimumFractionDigits:input.digits,maximumFractionDigits:input.digits}}
      transformTiming={timing} spinTiming={timing} opacityTiming={{duration:150,easing:"ease-out"}}
      isolate respectMotionPreference />
  </span>;
}
