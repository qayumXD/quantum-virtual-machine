# QVM Web Dashboard UI Checklist

Verification checklist for changes under [web/](../web/) (replaces generic landing-page checklists for QVM's Next.js + FastAPI scientific dashboard).

1. **Next.js 16 & Build Health**
   - Comply with [web/AGENTS.md](../web/AGENTS.md): consult `node_modules/next/dist/docs/` before relying on training-data Next.js conventions.
   - Run `cd web && npm run lint && npm run build` with zero ESLint or TypeScript errors (report clearly if dependencies are unavailable offline).

2. **Async API & Scientific State Integrity**
   - Requests to `/run` and `/preflight` in [web/src/app/page.tsx](../web/src/app/page.tsx) show clear loading states (`isRunning`, `isPreflighting`) and surface actionable error logs when the backend is unreachable or returns HTTP 4xx/5xx.
   - Numeric readouts (statevector probabilities, ESP, raw vs. ZNE mitigated expectations, Help-vs-Harm RMSE, drift tail fidelity) format cleanly and never render `NaN`, `undefined`, or silent failures.

3. **Accessibility (WCAG 2.2 AA)**
   - Color contrast meets >= 4.5:1 for normal text and >= 3:1 for large text and interactive UI components (WCAG 2.2 1.4.3, 1.4.11).
   - Every form control (routing selector, `Risk κ` / `Staleness Δt` sliders, fault-injection fields, ZNE controls, action buttons) has a programmatic label and visible keyboard focus ring (WCAG 2.2 2.4.7).

4. **Responsive Layout**
   - Circuit editor, simulator configuration, and inspector panels (Probabilities, Pre-Flight Advisor, Mitigation) remain readable without horizontal overflow or clipped text on desktop (`>=1280px`) and tablet/narrow (`~768px`) viewports.

5. **Frontend Security & Config Hygiene**
   - Backend origin reads from `NEXT_PUBLIC_API_URL` (documented in [web/.env.example](../web/.env.example)) with safe localhost fallback.
   - Zero hardcoded credentials/tokens and no raw HTML injection (`dangerouslySetInnerHTML`) from circuit descriptions or server error responses.
