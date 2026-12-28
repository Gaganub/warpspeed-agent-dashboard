# ADR-0011: Frontend design tokens, light theme, and @xyflow/react DAG canvas

## Context
AUDIT M6/M7: 22 ad-hoc hex colors inline, dark-only, custom SVG DAG with no animated
edges, 729-line `App.tsx` mixing simulation engine + SSE + layout.

## Options
1. Keep custom SVG, just recolor — cheapest, keeps hand-rolled hit-testing/keyboard code.
2. Design tokens via CSS variables consumed by Tailwind (incl. a real light theme), and
   `@xyflow/react` for the canvas (chosen). Self-host fonts via `@fontsource` packages
   instead of Google Fonts `<link>` (no third-party runtime dependency).
3. Full component-library adoption (MUI/antd) — heavy, fights the existing aesthetic.

## Decision
- `frontend/src/design/tokens.css`: `--ws-*` custom properties for dark (default) and
  `[data-theme="light"]`; Tailwind config maps `surface/ink/accent/...` colors to those
  variables. Components use token utility classes — a grep gate (CI lint step) fails on
  raw hex in `src/**/*.tsx`.
- `WorkflowDAGView` rebuilt on `@xyflow/react` (v12, React 18): level-layout positions,
  animated edges while running, status-ring node styling via tokens, retry badges,
  gate lock, background dots; keyboard navigation (←/→ cycle, Enter select) preserved on
  the container for parity with the previous implementation and its tests.
- App broken into `hooks/useRunStream.ts` + `hooks/useRunHistory.ts` and feature
  components (left rail with history+heatmap, right inspector tabs, command palette,
  toasts). Demo engine pieces move behind the hooks; component props/contracts stay
  compatible so existing RTL tests keep covering behaviour.

## Consequences
Bundle grows by xyflow (~100 KB gz) — accepted for a real scene graph (pan/zoom/animated
edges). Two themes double the visual QA surface; screenshots now capture both and CI's
axe job runs in dark and light. Token discipline is enforced by grep, not convention.
