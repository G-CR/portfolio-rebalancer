import { useEffect, useState, type PropsWithChildren } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { APP_ROUTES } from "./navigation";

const STORAGE_KEY = "portfolio.last-navigation.v1";
const allowedPaths = new Set(APP_ROUTES.map(route => route.path));

function readLastPath(): string | null {
  try {
    const path = window.localStorage.getItem(STORAGE_KEY);
    return path && allowedPaths.has(path) ? path : null;
  } catch {
    return null;
  }
}

function rememberPath(path: string) {
  if (!allowedPaths.has(path)) return;
  try {
    window.localStorage.setItem(STORAGE_KEY, path);
  } catch {
    // Private browsing or disabled storage must not block navigation.
  }
}

/** Mounted inside the authenticated router; only a bare-root startup restores. */
export function RememberNavigation({ children }: PropsWithChildren) {
  const location = useLocation();
  const [startupTarget, setStartupTarget] = useState(() => {
    if (location.pathname !== "/" || location.search || location.hash) return null;
    const path = readLastPath();
    return path !== "/" ? path : null;
  });
  const restoring = startupTarget !== null && location.pathname === "/" &&
    !location.search && !location.hash;

  useEffect(() => {
    if (restoring) return; // Never overwrite memory with the temporary root.
    if (startupTarget !== null) setStartupTarget(null);
    rememberPath(location.pathname);
  }, [location.pathname, restoring, startupTarget]);

  if (restoring && startupTarget) return <Navigate to={startupTarget} replace />;
  return <>{children}</>;
}