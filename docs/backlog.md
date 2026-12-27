# QVM Technical Backlog

Audit findings below `Critical` (or deployment-scoped items outside localhost offline runs) are tracked here instead of triggering infinite review loops, per the Definition of Done in [AGENTS.md](../AGENTS.md).

| ID | Severity | Standard / Principle | Location | Status |
| :--- | :--- | :--- | :--- | :--- |
| `BL-001` | High | OWASP Top 10 A05:2021 Security Misconfiguration | [api/app.py](../api/app.py#L145-L163) | **Resolved** (`ALLOWED_ORIGINS` env var; `allow_credentials=False` on wildcard) |
| `BL-002` | High (Multi-tenant deploy) | OWASP Top 10 A01:2021 Broken Access Control | [api/app.py](../api/app.py#L67-L85), [api/app.py](../api/app.py#L315-L385) | **Mitigated** (Remote persistence now disabled by default, fail-closed Bearer token auth + sanitized `503` errors enforced; add per-user Supabase JWT + RLS before multi-tenant accounts) |
| `BL-003` | Medium | Clean Code & Automated Quality Gates | [pyproject.toml](../pyproject.toml#L36-L84), [.github/workflows/ci.yml](../.github/workflows/ci.yml#L27-L41) | **Resolved** (`ruff`, `mypy`, `node --check web/js/*.js`, and full `pytest tests/` including `test_api.py` configured in `[dev]` and CI) |
| `BL-004` | Medium | Reproducible Builds & Artifact Refresh | [docs/presentation/generate_pptx_t1.py](../docs/presentation/generate_pptx_t1.py), `docs/fyp_latex/Figures/` | **Resolved** (All 5 live Workbench screenshots refreshed in `docs/fyp_latex/Figures/`, and both 10-slide `t1`/`t2` `.pptx` decks regenerated cleanly via `uv` with v0.5.1 metrics + live UI showcase) |
| `BL-005` | Low | Workspace Customization Hygiene (Antigravity) | [.gitignore](../.gitignore#L108) | **Resolved** (Legacy Aug 23 `.agents/` scratch runs removed and merged `feat/truthful-landing` local branch deleted) |
| `BL-006` | Medium | Empirical Runtime Pricing Calibration | [src/qvm/pricing_catalog.json](../src/qvm/pricing_catalog.json), [src/qvm/cost.py](../src/qvm/cost.py) | Open (Calibrate IBM Quantum & Azure Rigetti active-second range bounds empirically against live `job.metrics()["usage"]["quantum_seconds"]` logs) |
| `BL-007` | Medium | OWASP Top 10 A01:2021 Broken Access Control | [api/app.py](../api/app.py) (`/run` persistence block) | **Resolved** (`/run` writes to `simulation_runs` only when the request carries a valid Bearer token; anonymous runs still return results) |
| `BL-008` | Medium | Decision-Making Under Uncertainty (`AGENTS.md` §3) | [src/qvm/preflight.py](../src/qvm/preflight.py) (verdict thresholds) | **Resolved** (verdict keeps its point-estimate thresholds and adds `verdict_borderline` when the p5 95% CI crosses 0.75/0.70; UI shows a borderline marker and advice; ties still marked) |
| `BL-009` | Medium | WCAG 2.2 SC 4.1.3 Status Messages | [web/index.html](../web/index.html), [web/js/app.js](../web/js/app.js) | **Resolved** (ticking seconds moved to `aria-hidden` spans; status text announced once) |
| `BL-010` | Medium | Public Exception Contract / Strict Interop (`AGENTS.md` §3) | [src/qvm/qasm3_parser.py](../src/qvm/qasm3_parser.py) | **Resolved** (the QASM 3 parser re-raises QVM errors with their own type and attaches line/col; the API reads the position from any `QVMError`) |
| `BL-011` | Low | OWASP Top 10 A05:2021 Security Misconfiguration | [api/app.py](../api/app.py) (`_require_persistence_auth`) | **Resolved** (token compared as UTF-8 bytes; non-ASCII tokens get 401) |
| `BL-012` | Low | Numerical Honesty (`AGENTS.md` §3) | [src/qvm/preflight.py](../src/qvm/preflight.py) (`min_recommended_shots_neyman_range`) | **Resolved** (upper bound of the Neyman break-even range is `null` (shown as "no limit") when a 25% larger residual bias closes the gap) |
| `BL-013` | Low | WCAG 2.2 SC 2.3.3 Animation from Interactions | [web/styles/components.css](../web/styles/components.css) (`.pf-spinner`) | **Resolved** (`prefers-reduced-motion` stops the spinner and transitions) |
| `BL-015` | Medium | Scientific Integrity (`AGENTS.md` §3) | [src/qvm/noise.py](../src/qvm/noise.py) (`to_noise_model`), [src/qvm/transpiler.py](../src/qvm/transpiler.py) | **Resolved** (`decompose_three_qubit_gates` breaks every Toffoli into 6 CX + 1-qubit gates before routing and before any noisy simulation; 1 vs 11 Toffolis now give P(111)=90.3% vs 62.9% on `fake_5q_drifting`, in line with ESP; Tutorial 3 updated to 74.9%) |
| `BL-016` | Medium | Strict Interop (`AGENTS.md` §3), OpenQASM 3 spec (inclusive ranges) | [src/qvm/qasm3_parser.py](../src/qvm/qasm3_parser.py) (`for_loop`), [tests/test_qasm3_loops.py](../tests/test_qasm3_loops.py) | **Resolved** (`for i in [a:b]` now includes b, per the OpenQASM 3 spec; loop/stress tests and docs updated; recorded in CHANGELOG.md) |
| `BL-017` | Low | Strict Interop (`AGENTS.md` §3), OpenQASM 3 spec (register-wide statements) | [src/qvm/qasm3.lark](../src/qvm/qasm3.lark) (`barrier_list`), [src/qvm/qasm3_parser.py](../src/qvm/qasm3_parser.py) (`qubit_register`) | **Resolved** (`barrier q;` and mixed lists such as `barrier q, r[1];` expand to the register's qubits, each listed once; an undeclared register is a positioned `QVMParseError`) |
| `BL-018` | Low | Strict Interop (`AGENTS.md` §3), OpenQASM 3 spec (register broadcasting) | [src/qvm/qasm3.lark](../src/qvm/qasm3.lark) (`qubit_operand`), [src/qvm/qasm3_parser.py](../src/qvm/qasm3_parser.py) (`_broadcast`, `measurement`) | **Resolved** (gates broadcast over register operands — `h q;`, `cx q, r;`, `cx q[0], r;` — and `c = measure q;` measures q[i] into c[i]; size mismatches, a qubit used twice, and one qubit measured into a multi-bit register by name are positioned `QVMParseError`s) |
| `BL-014` | Low | Docs Rendering Completeness (audit H5) | [web/js/docs-history.js](../web/js/docs-history.js) | **Resolved** (Docs Phases 1–4 rewrote every page; all diagrams are build-time Graphviz SVG and no Mermaid source remains) |
| `BL-019` | Medium | Static Type-Checking Coverage (`mypy`) | [pyproject.toml](../pyproject.toml), [.github/workflows/ci.yml](../.github/workflows/ci.yml) | Open (Expand `mypy` CI step beyond `exceptions.py` and `cost.py` to cover all `src/qvm/` and `api/` modules) |
| `BL-020` | Medium | Memory Allocation Scaling (`MED-09`) | [src/qvm/simulator.py](../src/qvm/simulator.py) (`_apply_cnot_gate`, `_apply_swap_gate`), [src/qvm/observable.py](../src/qvm/observable.py) | Open (Replace `np.arange` fancy-index copies on 2Q/3Q permutation gates with slice views and add matrix-free $O(2^N)$ Pauli expectations for $N>10$) |
| `BL-021` | Low | OpenQASM 3 Symbolic Parameters (`MED-08`) | [src/qvm/qasm3.lark](../src/qvm/qasm3.lark), [src/qvm/qasm3_parser.py](../src/qvm/qasm3_parser.py) | Open (Add `input float[64] theta;` parsing so symbolic QASM 3 circuits round-trip via `from_qasm`/`to_qasm`) |
| `BL-022` | Low | CLI Machine-Readable Output | [src/qvm/cli.py](../src/qvm/cli.py) | Open (Add `--json` output flag and noisy `trajectory_probabilities()` readout in CLI statevector summary) |
| `BL-023` | Critical–High | Audit 2026-12-27 (`CRIT-01`..`HIGH-08`, `MED-01`/`02`/`04`/`05`/`06`/`10`, `LOW-01`/`02`/`03`/`05`/`06`/`07`) | [docs/reports/project_analysis_2026-12-27_1317.md](reports/project_analysis_2026-12-27_1317.md) | **Resolved in v0.5.2** (Core engine, router, MPS, noise, parser, API, packaging, Docker/Render/Vercel, CI, and UI/WCAG fixes verified) |

---

### `BL-002` — Add Endpoint Authentication & Supabase RLS Before Multi-User Hosting
- **Severity:** High (Blocks public multi-tenant hosting; localhost student mode defaults to browser `localStorage`)
- **Standard / Principle:** OWASP Top 10 A01:2021 Broken Access Control & PostgreSQL Row-Level Security (RLS)
- **Plain-English Explanation:** When `SUPABASE_URL`/`SUPABASE_KEY` are configured on a hosted deployment, `/circuits` and `/history` do not yet require user JWT auth or per-user tenant isolation.
- **Proposed Fix:** Gate Supabase persistence routes behind verified user tokens, attach `user_id` ownership, and enable Supabase RLS policies on `circuit_library` and `simulation_runs`.

### `BL-003` — Configure Python Linting (`ruff`) and Type-Checking (`mypy`)
- **Severity:** Medium
- **Standard / Principle:** Static Analysis & CI Shift-Left Quality Gates
- **Plain-English Explanation:** `pyproject.toml` and `.github/workflows/ci.yml` run `pytest` and `benchmarks.run_audit`, but do not yet declare or execute `ruff` or `mypy`.
- **Proposed Fix:** Add `ruff` and `mypy` to `[project.optional-dependencies].dev` in [pyproject.toml](../pyproject.toml) and add CI steps in [.github/workflows/ci.yml](../.github/workflows/ci.yml).

### `BL-004` — Regenerate `.pptx` Binary Decks & Refresh FYP LaTeX Figures
- **Severity:** Medium
- **Standard / Principle:** Reproducible Build & Scientific Integrity (`AGENTS.md` §3)
- **Plain-English Explanation:** Updated both [generate_pptx_t1.py](../docs/presentation/generate_pptx_t1.py) and [generate_pptx_t2.py](../docs/presentation/generate_pptx_t2.py) to v0.5.1 facts (`268` tests, Cloud QPU Cost Gatekeeper, zero-build UI + Slide 10 live screenshots) and regenerated both 10-slide `.pptx` binaries via isolated `uv`, alongside refreshing the 5 live Workbench figures in `docs/fyp_latex/Figures/`.
- **Resolution:** Complete locally (artifacts in `docs/presentation/` and `docs/fyp_latex/` remain intentionally gitignored per `.gitignore`).

### `BL-005` — Clean Up Gitignored `.agents/` Legacy Logs
- **Severity:** Low
- **Standard / Principle:** Antigravity Workspace Customization Conventions
- **Plain-English Explanation:** Antigravity reserves `.agents/` for project-scoped `rules/` and `skills/`, whereas `.agents/` currently contains untracked/gitignored Aug 23 scratch run logs.
- **Proposed Fix:** Archive or remove old Aug 23 `.agents/` run folders and narrow `.gitignore` before tracking shared `.agents/rules/` or `.agents/skills/` files.

### `BL-006` — Empirical Calibration of Runtime-Billed QPU Estimates
- **Severity:** Medium
- **Standard / Principle:** Scientific & Cost Measurement Integrity (`AGENTS.md` §3)
- **Plain-English Explanation:** AWS Braket, Azure Quantinuum HQC, and Azure IonQ AQT formulas in `src/qvm/cost.py` are deterministic, whereas IBM Quantum (`$1.60/s`) and Azure Rigetti (`$2.00/s`) bill active QPU execution seconds including `rep_delay` and PUB overhead, currently modeled as `[low, high]` ranges.
- **Proposed Fix:** Collect 3–5 real IBM Quantum Runtime `job.metrics()["usage"]["quantum_seconds"]` logs across depth/shot sweeps to tighten runtime confidence bounds.

### `BL-007` … `BL-014` — Post-Audit Review Findings (2026-12-06)
Recorded under the `AGENTS.md` stop rule after the two `High` findings (dynamic-circuit noise honesty, unbounded Pre-Flight compute) were fixed.
- **`BL-007` (Medium, OWASP A01):** With `QVM_ENABLE_REMOTE_PERSISTENCE` on, `/history` needs a Bearer token but any anonymous `/run` still writes a row to `simulation_runs`, so strangers can fill or poison the shared history. **Fix:** persist only when the request carries a valid token (non-raising variant of `_require_persistence_auth`).
- **`BL-008` (Medium, statistics):** GO/CAUTION/BLOCK compares the p5 point estimate to 0.75/0.70 and ignores its own 95% bootstrap CI (e.g. `fake_7q_hetero` CAUTION at 74.4% with CI 72.8–75.9%); default auto mode uses 25 draws, so p5 rests on 1–2 samples. **Fix:** decide on the CI lower bound or label "borderline" when the CI straddles a threshold; use ≥ 40 draws.
- **`BL-009` (Medium, WCAG 4.1.3):** `#preflight-progress-row` (every 200 ms) and `#cold-start-banner` (every 500 ms) are live regions whose text ticks, so screen readers announce continuously. **Fix:** move the ticking seconds into an `aria-hidden` span; announce start and finish only.
- **`BL-010` (Medium, exception contract):** `OpenQASM3Parser` wraps every non-parse exception in `QVMParseError`, so `UnsupportedGateError` from `QuantumCircuit.add_operation` no longer surfaces as its own type. **Fix:** re-raise `QVMError` subclasses unchanged, attaching `line`/`col` attributes.
- **`BL-011` (Low, OWASP A05):** A non-ASCII Bearer token makes `hmac.compare_digest(str, str)` raise `TypeError` → HTTP 500. **Fix:** compare UTF-8 bytes.
- **`BL-012` (Low, numerical honesty):** When `1.25 × bias_zne ≥ bias_raw`, the perturbed gap is clamped to `1e-12` and the Neyman break-even range's upper bound becomes ~10¹² shots (found by code reading). **Fix:** return `None` ("no break-even") for that bound.
- **`BL-013` (Low, WCAG 2.3.3):** `.pf-spinner` animates without a `prefers-reduced-motion` override. **Fix:** add a reduced-motion media query that stops the rotation.
- **`BL-014` (Low, accepted):** Mermaid blocks render as labelled source, not diagrams, to keep the docs reader zero-CDN.
