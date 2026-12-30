import { Monitor, Moon, Sun } from "lucide-react";
import { useEffect, useState } from "react";
import { applyTheme, parseThemePreference, readThemePreference, systemThemeQuery, THEME_STORAGE_KEY, writeThemePreference } from "./theme";
import styles from "./ThemeControl.module.css";

export function ThemeControl({compact = false}: {compact?: boolean}) {
  const [preference, setPreference] = useState(readThemePreference);
  const Icon = preference === "dark" ? Moon : preference === "light" ? Sun : Monitor;

  useEffect(() => {
    const media = systemThemeQuery();
    const update = () => applyTheme(preference, media?.matches ?? false);
    update();
    media?.addEventListener("change", update);
    const onStorage = (event: StorageEvent) => {
      if (event.key === THEME_STORAGE_KEY || event.key === null) {
        setPreference(readThemePreference());
      }
    };
    window.addEventListener("storage", onStorage);
    return () => {
      media?.removeEventListener("change", update);
      window.removeEventListener("storage", onStorage);
    };
  }, [preference]);

  return <label className={styles.control} data-compact={compact}>
    <Icon size={16} strokeWidth={1.8} aria-hidden="true" />
    <select aria-label="外观主题" title="外观主题" value={preference} onChange={event => {
      const next = parseThemePreference(event.target.value);
      writeThemePreference(next);
      applyTheme(next);
      setPreference(next);
    }}>
      <option value="system">跟随系统</option>
      <option value="light">浅色模式</option>
      <option value="dark">深色模式</option>
    </select>
  </label>;
}
