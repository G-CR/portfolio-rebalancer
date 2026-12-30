import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "@fontsource/ibm-plex-mono/600.css";
import "@fontsource-variable/noto-sans-sc";

import { App } from "./app/App";
import { AppProviders } from "./app/providers";
import "./styles/global.css";
import { applyTheme, readThemePreference } from "./features/theme/theme";

applyTheme(readThemePreference());

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AppProviders>
      <App />
    </AppProviders>
  </StrictMode>,
);
