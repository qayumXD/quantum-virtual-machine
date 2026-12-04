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
