# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Quantum computing students & educators:** Learning circuit mechanics, entanglement, transpilation, and noise effects interactively through OpenQASM 2/3 circuits and bundled tutorials without cloud accounts or paid QPU access.
- **Quantum algorithm developers & debuggers:** Iterating rapidly on VQE, QAOA, Grover, and dynamic OpenQASM 3 circuits locally with exact statevector, density-matrix, and MPS engines before spending real hardware credits.
- **Quantum researchers & cost gatekeepers:** Stress-testing circuits under calibration drift (`Risk-FSABRE`), evaluating finite-shot ZNE Help-vs-Harm break-even budgets, and comparing vendor QPU pricing before submitting jobs to real hardware.

## Product Purpose

Quantum Virtual Machine (QVM) is an open, local-first quantum circuit workbench and Pre-Flight QPU Cost Gatekeeper. It lets users author, simulate, transpile, noise-test, and cost-check quantum circuits locally so broken circuits, bad routing choices, and counterproductive error mitigation are caught before incurring expensive cloud QPU charges. Success means a user lands on an exact, trustworthy baseline result in seconds, opts into realistic hardware noise cleanly, and gets a clear, mathematically honest Go / Caution / Block decision with transparent vendor cost formulas.

## Positioning

Unlike black-box cloud portals that bill per task/shot immediately or toy ideal-only simulators that hide hardware failure modes, QVM combines an exact offline core (NumPy/SciPy/Lark) with drift-aware routing (`Risk-FSABRE`), finite-shot ZNE Help-vs-Harm analysis with Neyman shot allocation, bootstrap uncertainty bounds on worst-case drift fidelity ($p_5$), and a versioned multi-vendor cloud QPU pricing engine—all in a zero-build, zero-CDN workbench that runs identically offline on `localhost` and online on Vercel + Render.

## Operating Context

- **Primary workspace:** Browser-based 3-mode Workbench SPA (`Studio`, `Pre-Flight & QPU Cost`, `Docs & History`) served directly by FastAPI at `/web/index.html` and deployed statically to Vercel backed by FastAPI on Render.
- **Companion workflows:** Python API (`from qvm import ...`), CLI (`qvm`), Qiskit/Cirq bidirectional interop bridges, 23 bundled Markdown guides/tutorials with one-click `"Open in Studio"` QASM loading, and academic/FYP thesis & benchmark reporting (`benchmarks/run_audit.py`, `benchmarks/ablation_noise_routing.py`).
- **Privacy & storage:** Local browser `localStorage` is the default run ledger; remote Supabase persistence is strictly opt-in behind Bearer token authentication.

## Capabilities and Constraints

- **Core stack:** Pure NumPy, SciPy, and Lark in `src/qvm/`; optional `qiskit`, `cirq`, `viz`, and `server` extras degrade cleanly via `MissingBackendError`.
- **Frontend constraint:** Zero-build ES2022 modules (`web/js/*.js`) + CSS design tokens (`web/styles/*.css`), 100% offline-ready with **zero external CDN dependencies** (no Google Fonts CDN, no remote KaTeX/Mermaid CDNs).
- **Scientific invariants:** Exact unitarity on ideal gates, PSD trace-1 density matrices, logical-register marginalization for both probabilities and unmeasured sampled counts, honest `DM Verified` vs. `ESP Calibrated` vs. `ESP Analytical` labeling, and strict separation of planar superconducting vs. all-to-all trapped-ion QPU billing models.
- **Resource & security bounds:** Pydantic validation and OWASP API4 qubit/shot bounds (`statevector ≤ 14Q`, `density_matrix ≤ 8Q`, `mps ≤ 24Q`), CWE-22 allowlisted doc loading, explicit CORS configuration, and fail-closed sanitized error responses (`HTTP 401`/`503`).
- **Undecided / future items:** Multi-tenant cloud user accounts (Supabase JWT + PostgreSQL RLS, `BL-002`) and empirical runtime-second calibration logs for IBM Quantum / Azure Rigetti (`BL-006`).

## Brand Commitments

- **Name:** QVM (Quantum Virtual Machine).
- **Voice:** Clear, direct, scientifically rigorous, and pedagogical—explaining trade-offs plainly without hype or fabricated claims.
- **Hard truthfulness commitment:** Never fabricate benchmark metrics, never inflate session cost-savings counters on page load, and never hide uncertainty or simulation approximations behind vague labels.

## Evidence on Hand

- **Verified test suite & audits:** `tests/` (391+ passing tests across 34 modules), `benchmarks/run_audit.py` (20-case cross-framework corpus audit), `benchmarks/ablation_noise_routing.py` + `benchmarks/ablation_results.json`.
- **Hardware & pricing data:** Versioned calibration snapshots in `src/qvm/calibrations/` (`generic_5q_v2_snapshot.json`, `heavy_hex_7q_drift_profile.json`) and offline pricing catalog in `src/qvm/pricing_catalog.json` (verified `2026-12-01`).
- **Documentation corpus:** 23 Markdown guides & tutorials in `web/docs-content/` plus technical glossary in `docs/glossary.md`.
- **Absences not to fabricate:** No live QPU hardware job submission API, no real customer testimonials, and no empirical IBM/Rigetti runtime-second telemetry logs yet.

## Product Principles

1. **Truthful baseline first:** Show exact ideal logical results on arrival; make hardware noise, routing complexity, and mitigation explicit, reversible opt-ins.
2. **Prevent expensive mistakes before QPU spend:** Surface clear Go / Caution / Block verdicts, ZNE Help-vs-Harm break-even thresholds, and transparent vendor cost formulas before users submit hardware jobs.
3. **Zero-friction offline operation:** Work identically on `localhost` with zero internet access, zero build tools, and zero external CDNs while gracefully handling hosted cold starts and latency.
4. **Honest precision over false polish:** Distinguish exact density-matrix fidelity from calibrated analytical ESP, report bootstrap confidence intervals, and never let stale results masquerade as fresh runs.
5. **Teach while operating:** Pair every diagnostic, diagram, and tutorial with actionable context so students learn real quantum engineering habits alongside researchers.

## Accessibility & Inclusion

- **Standard:** WCAG 2.2 AA across both Dark Instrument and Swiss Lab Light themes.
- **Requirements:** ≥ 4.5:1 contrast for text and ≥ 3.0:1 for controls/borders (WCAG 1.4.3, 1.4.11), explicit `<label for>` + visible `:focus-visible` outlines (2.4.7), polite `aria-live` status announcements (4.1.3), and clean responsive reflow across `1440×900`, `1024×768`, `768×1024`, and mobile widths (1.4.10).
