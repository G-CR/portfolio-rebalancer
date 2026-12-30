export type ThemePreference = "system" | "light" | "dark";
export const THEME_STORAGE_KEY = "portfolio:appearance";
export const DARK_MEDIA_QUERY = "(prefers-color-scheme: dark)";

let fallbackPreference: ThemePreference = "system";

export function parseThemePreference(value: string | null): ThemePreference {
  return value === "dark" || value === "light" ? value : "system";
}

export function readThemePreference(): ThemePreference {
  try {
    return parseThemePreference(window.localStorage.getItem(THEME_STORAGE_KEY));
  } catch {
    return fallbackPreference;
  }
}

export function writeThemePreference(preference: ThemePreference) {
  fallbackPreference = preference;
  try { window.localStorage.setItem(THEME_STORAGE_KEY, preference); } catch { /* private storage unavailable */ }
}

export function systemThemeQuery(): MediaQueryList | undefined {
  return typeof window.matchMedia === "function" ? window.matchMedia(DARK_MEDIA_QUERY) : undefined;
}

export function applyTheme(preference: ThemePreference, systemDark = systemThemeQuery()?.matches ?? false) {
  const theme = preference === "system" ? (systemDark ? "dark" : "light") : preference;
  document.documentElement.dataset.theme = theme;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "dark" ? "#111725" : "#e9eff6");
}
