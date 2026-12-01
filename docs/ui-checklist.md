# QVM Web Workbench UI Checklist

Verification checklist for changes under [web/](../web/) (QVM's zero-build ES2022 + Design-Token CSS scientific workbench served directly by FastAPI at `/web/index.html`).

1. **Zero-Build Module & Static Serving Health**
   - Every JS module passes syntax validation (`node --check web/js/*.js`) with zero console or 404 asset errors when served from `http://127.0.0.1:8000/web/`.
   - `tests/test_api.py::test_static_client_served` passes (never skipped).

2. **Scientific & Async API State Integrity**
   - Default Bell State renders exact `50.0% |00⟩ / 50.0% |11⟩` pre-measurement analytical probabilities and cleanly toggles to sampled `counts` when `shots > 0`.
   - `/run` and `/preflight` requests show clear loading states, surface structured `{line, col}` syntax diagnostics inline in the editor, render honest `DM Verified` vs. `ESP Analytical` badges, and never display `NaN`, `undefined`, or silent ZNE/noise no-ops.
   - Cloud QPU cost cards strictly separate `Exact Formula` vs. `Est. Runtime` and `Planar Supercond.` vs. `All-to-All Ion` topologies.

3. **Accessibility (WCAG 2.2 AA)**
   - Color contrast meets >= 4.5:1 for text and >= 3.0:1 for borders/controls (WCAG 2.2 1.4.3, 1.4.11) in both Dark Instrument and Swiss Lab Light themes.
   - Every form control has an explicit `<label for>` + matching `id`, visible `:focus-visible` outlines (WCAG 2.2 2.4.7), and `aria-live="polite"` announcements (WCAG 2.2 4.1.3). Single `<header>` / `<main>` / `<footer>` landmarks only.

4. **Responsive Reflow (WCAG 2.2 1.4.10)**
   - Zero overlapping elements, zero horizontal clipping of Pre-Flight verdicts or dropdowns across `1440×900`, SRS minimum `1024×768`, and tablet `768×1024` viewports.

5. **Security & Offline Resilience**
   - All dynamic text and Markdown docs are strictly HTML-escaped (zero unsanitized XSS); docs load through allowlisted `GET /api/docs/{slug}` (CWE-22 safe).
   - Works 100% offline with zero external CDN dependencies and defaults run history to local browser storage (`localStorage`).
