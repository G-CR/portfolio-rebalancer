import { Check, Circle, LoaderCircle } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import styles from "./PreviewProgress.module.css";

const steps = [
  {key:"queued",label:"排队",message:"正在排队测算"},
  {key:"refreshing",label:"刷新行情",message:"正在刷新行情"},
  {key:"calculating",label:"计算方案",message:"正在计算方案"},
  {key:"succeeded",label:"完成",message:"测算完成"},
] as const;
type Stage = typeof steps[number]["key"] | "submitting";

export function PreviewProgress({stage}: {stage:Stage}) {
  const index=steps.findIndex(item=>item.key===stage);
  const reduced=useReducedMotion();
  return <section className={styles.panel} aria-label="测算阶段">
    <div className={styles.caption} role="status" aria-live="polite">
      {stage==="succeeded"?<Check size={18} aria-hidden="true"/>:<LoaderCircle className={styles.spinner} size={18} aria-hidden="true"/>}
      <strong>{index<0?"正在提交测算":steps[index].message}</strong>
    </div>
    <ol className={styles.steps} aria-label="后台任务状态">
      {steps.map((step,i)=><li key={step.key} aria-current={i===index?"step":undefined} data-state={i<index?"done":i===index?"current":"pending"}>
        <motion.span className={styles.dot} aria-hidden="true" initial={false}
          animate={{scale:i===index?1.08:1}} transition={reduced?{duration:0}:{duration:.18}}>
          {i<index||stage==="succeeded"?<Check size={13}/>:i===index?<Circle size={10} fill="currentColor"/>:<Circle size={10}/>}
        </motion.span>
        <span>{step.label}</span>
      </li>)}
    </ol>
  </section>;
}
