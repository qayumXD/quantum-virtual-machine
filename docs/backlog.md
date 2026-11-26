# QVM Technical Backlog

Audit findings below `Critical` (or pre-existing items scoped outside the active task) are tracked here instead of triggering infinite review loops, per the Definition of Done in [AGENTS.md](../AGENTS.md). Every item names its governing standard/principle, severity, location, plain-English explanation, and proposed fix.

| ID | Severity | Standard / Principle | Location | Status |
| :--- | :--- | :--- | :--- | :--- |
| `BL-001` | High (Pre-existing) | OWASP Top 10 A05:2021 Security Misconfiguration | [api/app.py](../api/app.py#L125-L131) | Open |
| `BL-002` | High (Pre-existing, public deploy blocker) | OWASP Top 10 A01:2021 Broken Access Control | [api/app.py](../api/app.py#L176-L184), [api/app.py](../api/app.py#L443) | Open |
| `BL-003` | Medium | Clean Code & Automated Quality Gates | [pyproject.toml](../pyproject.toml#L31-L44), [.github/workflows/ci.yml](../.github/workflows/ci.yml#L28-L31) | Open |
| `BL-004` | Medium | Reproducible Builds & Release Verification | [web/package.json](../web/package.json), [docs/presentation/generate_pptx_t1.py](../docs/presentation/generate_pptx_t1.py) | Open |
| `BL-005` | Low | Workspace Customization Hygiene (Antigravity) | [.gitignore](../.gitignore#L108) | Open |

---

### `BL-001` — Restrict Wildcard CORS with Credentials
- **Severity:** High (Pre-existing; safe only for localhost-only dev until fixed)
- **Standard / Principle:** OWASP Top 10 A05:2021 Security Misconfiguration & WHATWG Fetch Spec
- **Plain-English Explanation:** `CORSMiddleware` currently sets `allow_origins=["*"]` alongside `allow_credentials=True`. Allowing any external site to issue credentialed cross-origin requests expands CSRF/data-exposure risk if cookies or auth headers are added later.
- **Proposed Fix:** Read `ALLOWED_ORIGINS` from environment config (Twelve-Factor), default to `http://localhost:3000,http://127.0.0.1:3000`, and keep `allow_credentials=False` unless explicit origins are configured.

### `BL-002` — Add Endpoint Authentication & Supabase RLS Before Multi-User Hosting
- **Severity:** High (Pre-existing; blocks public multi-tenant deployment)
- **Standard / Principle:** OWASP Top 10 A01:2021 Broken Access Control & PostgreSQL Row-Level Security (RLS)
- **Plain-English Explanation:** `POST /circuits` and persistence writes to `simulation_runs` insert into Supabase using server credentials with no user authentication, ownership check, or per-user tenant isolation. Anyone reaching a hosted API can write arbitrary records or read shared history (`GET /circuits`, `GET /history`).
- **Proposed Fix:** Gate persistence routes behind verified user tokens/JWTs, attach `user_id` ownership, and enable Supabase RLS policies on `circuit_library` and `simulation_runs`.

### `BL-003` — Configure Python Linting (`ruff`) and Type-Checking (`mypy`)
- **Severity:** Medium
- **Standard / Principle:** Static Analysis & CI Shift-Left Quality Gates
- **Plain-English Explanation:** `pyproject.toml` and `.github/workflows/ci.yml` run `pytest` and `benchmarks.run_audit`, but do not yet declare or run a Python linter or static type-checker, so `AGENTS.md` DoD cannot enforce Python lint/type checks cleanly.
- **Proposed Fix:** Add `ruff` and `mypy` to `[project.optional-dependencies].dev` in [pyproject.toml](../pyproject.toml) and add non-blocking/gated CI steps in [.github/workflows/ci.yml](../.github/workflows/ci.yml).

### `BL-004` — Run Local `web/` Production Build & Regenerate `.pptx` Decks
- **Severity:** Medium
- **Standard / Principle:** Reproducible Build Verification
- **Plain-English Explanation:** Offline network restrictions prevented installing `web/node_modules` (`npm ci && npm run build`) and `python-pptx` locally. Consequently `tests/test_api.py:96` (`test_static_client_served`) skipped and the `.pptx` binaries in `docs/presentation/` remain at the older pre-ablation versions.
- **Proposed Fix:** Run `cd web && npm ci && npm run build` (which populates `web/out` so `test_api.py:96` executes) and run `generate_pptx_t1.py` / `generate_pptx_t2.py` with `python-pptx` installed.

### `BL-005` — Clean Up Gitignored `.agents/` Legacy Logs
- **Severity:** Low
- **Standard / Principle:** Antigravity Workspace Customization Conventions
- **Plain-English Explanation:** Antigravity reserves `.agents/` for project-scoped `rules/` and `skills/`, whereas `.agents/` currently contains untracked/gitignored Aug 23 multi-agent execution logs (`.gitignore` line 108).
- **Proposed Fix:** Delete or archive the old Aug 23 `.agents/` run folders if no longer needed, and narrow `.gitignore` if we later decide to track shared `.agents/rules/` or `.agents/skills/` files.
