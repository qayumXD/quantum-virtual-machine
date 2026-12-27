# AGENTS.md

Single source of truth for all coding agents (Antigravity, Claude Code, Codex, etc.) working in `quantum-virtual-machine`.

## 1. Scope & File Hierarchy
- Read [README.md](README.md) for project overview, install extras, CLI, and Python API quickstart.
- [web/](web/) is a zero-build modular HTML/CSS/ES2022 frontend served directly by FastAPI at `/web/index.html` (verified against [docs/ui-checklist.md](docs/ui-checklist.md)).
- **Ignore stale local artifacts:** `PROJECT.md` and `.agents/` are gitignored historical logs from earlier runs — never treat them as current specifications.

## 2. Repository Map
- **Ingestion & IR:** `src/qvm/parser.py` (OpenQASM 2.0 / JSON), `src/qvm/qasm3_parser.py` + `src/qvm/qasm3.lark` (OpenQASM 3.0 LALR(1)), `src/qvm/ir.py` (`QuantumCircuit` IR, Qiskit/Cirq bridges), `src/qvm/util/export.py` (strict OpenQASM 2.0 export), `src/qvm/exceptions.py` (`QVMError` hierarchy).
- **Compilation & Routing:** `src/qvm/architecture.py` (coupling graphs & drift profiles), `src/qvm/transpiler.py` (`greedy`, `sabre`, `fsabre`, `risk_fsabre`, `zne_aware`), `src/qvm/decomposer.py`.
- **Simulation, Noise, Mitigation & Cost:** `src/qvm/simulator.py` (`Simulator`, `DensityMatrixSimulator`), `src/qvm/mps_simulator.py`, `src/qvm/noise.py` (Kraus channels, `NoiseModel`, `DeviceBackend` + calibration JSON snapshots), `src/qvm/mitigation.py` (arity-stratified unitary folding ZNE, Neyman shot allocation, tensor-factorized REM), `src/qvm/preflight.py` (ESP + Drift + ZNE Help-vs-Harm Advisor), `src/qvm/cost.py` + `src/qvm/pricing_catalog.json` (hardware-accurate cloud QPU cost engine), `src/qvm/observable.py`, `src/qvm/vqe.py`, `src/qvm/qaoa.py`.
- **Interfaces & Benchmarks:** `src/qvm/cli.py`, `api/app.py` (FastAPI + optional Supabase + `/web` static mount), `web/` (zero-build 3-mode Workbench SPA + `web/docs-content/`), `benchmarks/run_audit.py`, `benchmarks/ablation_noise_routing.py`.

## 3. Core Engineering & Scientific Invariants
- **Lean core:** Keep `src/qvm/` core pure NumPy, SciPy, and Lark; optional extras (`qiskit`, `cirq`, `viz`, `server`) must degrade cleanly via `MissingBackendError`.
- **Strict interop:** Unsupported gates or dynamic features must raise `QVMError` subclasses — never silently drop operations.
- **Scientific integrity:** Zero fabricated metrics in docs, reports, or slides; every benchmark claim must be reproduced from runnable scripts and saved artifacts (`benchmarks/ablation_results.json`, `benchmarks/run_audit.py`).
- **Workspace hygiene:** Work locally and never push (`git push`) unless explicitly asked; never run global `pip install` outside an active virtual environment; never commit `.env`, credentials, or gitignored local binaries.
- **Code quality:** Keep helpers small and single-purpose, avoid duplicating logic, preserve unrelated docstrings/comments, and respect documented permission/sandbox boundaries.

## 4. Teaching Mode
Follow these four practices so development builds shared understanding as well as working code:
1. **Explain every change ("What I did and why"):** After completing a task, add a short plain-English summary tagging key concepts across two tracks — **Quantum / Numerical** and **Software Engineering / Security**. For each concept include: proper technical term, one-line definition, why QVM needs it, what breaks without it, plus **one realistic supervisor / senior-engineer check question** probing the main design trade-off made.
2. **Maintain `docs/glossary.md`:** Whenever a task introduces a new concept, add or update its entry in [docs/glossary.md](docs/glossary.md) with: term name, domain track, plain-English definition, QVM file path(s), related terms, and one reputable reference link. Update existing entries in place; never duplicate.
3. **Combined Pre-Flight Checkpoint (Upgrade Prompts + Plan Before Code):** For any non-trivial request or change touching more than one file, pause **once** before editing to:
   - Restate the goal the way a senior engineer would.
   - List key assumptions and any new technical terms introduced.
   - Present a concise file-by-file implementation and verification plan, plus up to 3 clarifying questions.
   - Wait for user go-ahead (skip only for trivial single-file edits, explicitly pre-approved plans, or when the user says `skip pre-flight` / `just do it`).
4. **Name the standard in audits:** Every audit or code-review finding must cite the exact principle or standard (e.g., OWASP Top 10, OWASP API Security Top 10, WCAG 2.2, Twelve-Factor App, or physical/numerical invariants), explain it in plain English, assign a severity (`Critical`, `High`, `Medium`, `Low`), and propose a concrete fix.

## 5. Definition of Done
A task or audit loop is complete only when all applicable criteria below pass:
- **Tests & verification run after the final edit:**
  - Python test suite: `python3 -m pytest tests/ -q` passes with zero failures (report any skipped tests explicitly).
  - Algorithm corpus audit (when parsers, IR, simulators, or transpiler change): `python3 -m benchmarks.run_audit`.
  - Noise/routing/mitigation ablation (when `noise.py`, `transpiler.py`, `mitigation.py`, or `preflight.py` change): `python3 benchmarks/ablation_noise_routing.py`.
  - Web UI verification (when `web/` changes): verify zero JS syntax errors (`node --check web/js/*.js`), `tests/test_api.py::test_static_client_served` passes, and live rendering meets [docs/ui-checklist.md](docs/ui-checklist.md). Run `ruff check src/qvm api tests` and `mypy src/qvm/exceptions.py src/qvm/cost.py` (tracked expansion in `docs/backlog.md`).
- **Scientific & numerical invariants hold:** unitarity of clean gates, density-matrix trace $= 1$ and positive semi-definiteness (PSD), ideal unitary-folding state preservation, zero-noise convergence, and uniform-noise control checks where applicable.
- **Audit severity gate:** Zero `Critical` or `High` findings remain in the latest audit.
- **Security basics:**
  - Pydantic schema validation and compute resource limits (`max_qubits`, `max_ops`, `shots`, circuit size bounds — OWASP API4) enforced on simulation/compute endpoints.
  - Authentication, authorization, and Row-Level Security (RLS) enforced on every persisted or user-scoped endpoint and multi-tenant table; explicit non-wildcard CORS when `allow_credentials=True`.
  - Zero hardcoded secrets in code (Twelve-Factor config via `.env`); run `pip-audit` when dependencies change online.
- **UI work:** Passes every item in [docs/ui-checklist.md](docs/ui-checklist.md).
- **Stop rule:** Once all criteria above are met, **stop iterating**. Record remaining `Medium` and `Low` findings in [docs/backlog.md](docs/backlog.md) instead of starting another audit loop.
