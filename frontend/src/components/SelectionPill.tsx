import { motion, useReducedMotion } from "motion/react";
/** Shared highlight is decoration only; the native button owns focus and pressed state. */
export function SelectionPill({id,className}:{id:string;className:string}) {
  const reduced=useReducedMotion();
  return <motion.span aria-hidden="true" className={className} layoutId={id}
    transition={reduced?{duration:0}:{duration:.21,ease:[.22,1,.36,1]}} />;
}
