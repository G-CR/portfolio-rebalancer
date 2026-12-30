# Liquid Glass dark appearance implementation

**Goal:** Add system, light and dark appearance choices without changing financial behavior.

**Architecture:** A browser-local preference and media listener apply a resolved data-theme on the document. CSS consumes a shared dark semantic palette while retaining existing light values.

1. Add failing Playwright tests in frontend/e2e/theme.spec.ts covering system changes, explicit modes, reload, responsive navigation, and login.
2. Implement theme.ts, ThemeControl.tsx and ThemeControl.module.css. Initialize in main.tsx, mount in AppShell and AuthGate. Update keyboard focus regression tests.
3. Implement dark values in tokens.css and route CSS; check text, charts, transaction forms, notices, drawered overlays, calendar and reduced transparency. Use existing financial colors semantically, not image inversion.
4. Run theme.spec.ts, TypeScript, all unit tests and browser tests, production build, review mock portfolio screenshots and check diff. Commit on codex/aplus-glass-dark only; request release decision.
