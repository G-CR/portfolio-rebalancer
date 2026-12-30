import { MotionConfig } from "motion/react";
import { AuthGate } from "../features/auth/AuthGate";
import { AppRouter } from "./router";

export function App() {
  return <MotionConfig reducedMotion="user" transition={{duration:.22,ease:[.22,1,.36,1]}}><AuthGate><AppRouter /></AuthGate></MotionConfig>;
}
