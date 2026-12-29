import { AuthGate } from "../features/auth/AuthGate";
import { AppRouter } from "./router";

export function App() {
  return <AuthGate><AppRouter /></AuthGate>;
}
