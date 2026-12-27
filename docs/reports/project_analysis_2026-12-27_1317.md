# Quantum Virtual Machine (QVM) — Comprehensive Project Analysis & Audit Report

**Generated Timestamp:** `2026-12-27T13:17:39+05:00`  
**Repository & Commit:** `quantum-virtual-machine` (`v0.5.1` · branch `roadmap/hardening` @ `3052990`, synced with `main`)  
**Verification Environment:** Linux · Python `3.14.4` · Node.js `v22.24.0` · NumPy `2.5.1` · SciPy `1.18.0` · Lark `1.3.1` · FastAPI `0.139.0` · Qiskit `2.5.0` · Cirq `1.7.0`

> [!IMPORTANT]
> **Overall Verdict:** QVM has evolved substantially beyond an educational toy into a local-first **Quantum Circuit Pivot Compiler, Pre-Flight Drift/ZNE Advisor, and Cloud QPU Cost Gatekeeper** backed by **377 passing tests (`0` skipped)** and a **20/20 cross-framework algorithm corpus**. Most historical Milestone-1 bottlenecks (`np.kron` 1Q gates, pure-Python $O(4^N)$ Kraus loops, uncached Lark parsing, full-statevector MPS sampling) have been resolved. However, deep static and empirical testing uncovered **2 `Critical` algorithmic/numerical defects** and **8 `High` correctness, API resource-bound, and packaging gaps** outside existing test coverage that must be resolved before final release and evaluation demonstrations.

---

## 1. Executive Summary & Codebase Vital Signs

### 1.1 Repository Footprint & Live Verification Metrics

| Subsystem / Layer | Key Path(s) | Tracked Files | Lines of Code | Live Verification Status |
| :--- | :--- | ---: | ---: | :--- |
| **Core Quantum Package** | [`src/qvm/`](../../src/qvm/) | 24 `.py` + 1 `.lark` + 3 `.json` | 9,209 | `377 passed` (unit, interop, stress, docs) |
| **FastAPI Service** | [`api/app.py`](../../api/app.py) | 2 `.py` | 1,349 | API, CSP, auth & concurrency tests passing |
| **Zero-Build Web Workbench** | [`web/`](../../web/) | 1 HTML + 12 JS + 3 CSS | 6,974 | `12/12` ES2022 modules pass `node --check` |
| **In-App Docs & Diagrams** | [`web/docs-content/`](../../web/docs-content/) | 23 `.md` + 8 `.svg` + 8 `.dot` | ~4,800 | Quoted tutorial/concept numbers CI-recomputed |
| **Test Suite & Corpus Benchmarks** | [`tests/`](../../tests/), [`benchmarks/`](../../benchmarks/) | 33 test files + 24 bench files | 8,019 | `377/377` pytest (`50.8s`); `20/20` corpus (`8.4s`) |
| **Executable Tutorials & Guides** | [`tutorials/`](../../tutorials/), [`docs/`](../../docs/) | 4 `.ipynb` + 31 `.md` | ~5,500 | All 4 Jupyter notebooks executed cleanly in pytest |

### 1.2 Dimension-by-Dimension Maturity Scorecard

| Dimension | Maturity | Key Strengths | Primary Gaps Found |
| :--- | :--- | :--- | :--- |
| **IR & Framework Interop** | **Strong** | N+M pivot IR ([`src/qvm/ir.py`](../../src/qvm/ir.py)), 22 basis gates + 6 lowered multi-controlled macros, strict Qiskit/Cirq round-trip equivalence, cached LALR(1) OpenQASM 3 parser. | `QuantumCircuit.to_qasm()` silently drops classical conditions (`HIGH-05`); QASM3 lacks symbolic `input float` parsing (`MED-08`); Qiskit 2.x `2*theta` imports undeclared `sympy` (`HIGH-08`). |
| **Compilation & Routing** | **Moderate** | 5 routing strategies (`greedy`, `sabre`, `fsabre`, `risk_fsabre`, `zne_aware`) with log-infidelity Dijkstra weights, broken-coupler detour bypass, and candidate layout search. | **`CRIT-01`**: `fsabre` / `risk_fsabre` / `zne_aware` evaluate disjoint chip edges without SABRE decay, entering deterministic infinite SWAP loops on certain 5Q–7Q inputs. |
| **Simulators & Physics** | **Moderate** | Vectorized `einsum` 1Q statevector kernel, cached Liouville superoperator density-matrix engine ($2{,}397\times$ faster than 1000-shot MC at 5Q), autoregressive mixed-canonical MPS sampling. | **`CRIT-02`**: Reversed `CX` (`ctrl > target`) in `MPSSimulator` transposes output axes (`SWAP·CX`); `MPSSimulator.sample()` flips bitstring endianness (`HIGH-04`); `observable.py` / `qaoa.py` endianness bug (`HIGH-01`); `cp`/`rzz`/`rxx` bypass 2Q noise (`HIGH-02`); `thermal_relaxation` under-dephases (`HIGH-03`). |
| **Pre-Flight & Cost Engine** | **Strong** | Drift-aware $p_5$ tail fidelity with 400-draw bootstrap 95% CIs, borderline detection, finite-shot ZNE Help-vs-Harm + Neyman allocation, 4 hardware-accurate vendor billing models. | `POST /preflight` lacks a QASM qubit cap before $2^N$ statevector allocation (`HIGH-06`); TLS JSON export/calm-error mismatch & full-chip readout product (`MED-10`). |
| **FastAPI & Security** | **Good** | Strict `ALLOWED_ORIGINS` CORS rule, `/web` CSP + security headers, CWE-22 allowlisted docs API, constant-time UTF-8 Bearer auth, `/preflight` semaphore + budget + disconnect watcher. | Unbounded QASM parse-time `for`-loop/register expansion (`HIGH-07`); `POST /run` lacks concurrency/timeout/disconnect guards (`MED-01`); raw `str(e)` leakage (`MED-02`); multi-tenant RLS still pending (`MED-03` / `BL-002`). |
| **Web Workbench & Accessibility** | **Strong** | Clean zero-build, zero-CDN ES2022 SPA across 3 modes, streaming 64 KiB cap on `#s=` URL shares, allowlisted `?api=` override, SVG sanitizer, reduced-motion & polite live regions. | Uncoerced numeric fields in History `.innerHTML` (`MED-04`); Export `role="tablist"` missing `role="tab"`/`aria-selected` (`MED-05`); 4 Light/SVG badge colors below 4.5:1 AA contrast (`MED-06`). |
| **Packaging, CI/CD & Docs** | **Needs Polish** | Multi-Python GitHub Actions CI (`3.10`–`3.12`) running `ruff`, `node --check`, `pytest`, and 20-algo corpus; live-tested documentation figures in `web/docs-content/`. | `pip install -e ".[server]"` crashes on missing `matplotlib` (`HIGH-08`); `scipy` missing from runtime `dependencies` (`HIGH-08`); `release.yml` skips `test_api.py` (`MED-11`); stale [`docs/production_readiness_analysis.md`](../production_readiness_analysis.md) linked from [`README.md`](../../README.md#L169) (`MED-11`). |

---

## 2. System Architecture & End-to-End Execution Pipeline

```mermaid
flowchart LR
    subgraph Ingest["1. Ingestion Front-Ends"]
        Q3["OpenQASM 3.0 (Lark LALR)"]
        Q2["OpenQASM 2.0 & JSON"]
        EXT["Qiskit & Cirq Bridges"]
    end

    subgraph CoreIR["2. Canonical Pivot IR"]
        IR["QuantumCircuit (22 Basis Gates + 6 Macros + Dynamic Ops)"]
        SYN["Macro Lowering & 3Q Decomposer"]
    end

    subgraph Compile["3. Topology & Drift Routing"]
        ARCH["TargetArchitecture & DeviceBackend (8 Chip Profiles)"]
        ROUT["Transpiler (Greedy, SABRE, F-SABRE, Risk-FSABRE, ZNE-Aware)"]
    end

    subgraph Exec["4. Simulation, Mitigation & Advisors"]
        SV["Simulator (Statevector + Kraus MC)"]
        DM["DensityMatrixSimulator (Liouville Superoperators)"]
        MPS["MPSSimulator (SVD + Canonical Sampling)"]
        MIT["Mitigation (Stratified ZNE, Neyman, Tensor REM)"]
        PF["Pre-Flight Advisor (p5 Bootstrap CI + QPU Cost Engine)"]
    end

    subgraph Surface["5. Delivery Interfaces"]
        CLI["qvm CLI & Python SDK"]
        API["FastAPI Service (api/app.py)"]
        WEB["Zero-Build 3-Mode Web Workbench (/web/)"]
    end

    Q3 --> IR
    Q2 --> IR
    EXT <--> IR
    IR --> SYN --> ROUT
    ARCH --> ROUT
    ROUT --> SV
    ROUT --> DM
    ROUT --> MPS
    SV --> MIT
    DM --> MIT
    ROUT --> PF
    ARCH --> PF
    MIT --> CLI
    MIT --> API
    PF --> API
    API <--> WEB
```

### 2.1 Ingestion, Grammar & Canonical IR
- **`QuantumCircuit` ([`src/qvm/ir.py`](../../src/qvm/ir.py#L44-L344))**: Serves as the hub-and-spoke IR so $N$ front-ends and $M$ targets require $N+M$ translators rather than $N \times M$. Enforces eager arity (`GATE_ARITY`), parameter count (`GATE_SPEC`), qubit index bounds, and classical register bounds at `add_operation()` time.
- **Multi-Controlled Gate Synthesis ([`src/qvm/synthesis.py`](../../src/qvm/synthesis.py#L37-L171))**: Exactly lowers `mcx`, `mcz`, `mcp` (`mcphase`/`mcu1`), `mcry`, `mcrz`, and `mcrx` without ancilla qubits ($O(2^k)$ CX scaling).
- **OpenQASM 3.0 & 2.0 Parsers ([`src/qvm/qasm3_parser.py`](../../src/qvm/qasm3_parser.py#L11-L384), [`src/qvm/qasm3.lark`](../../src/qvm/qasm3.lark), [`src/qvm/parser.py`](../../src/qvm/parser.py#L51-L264))**: `_CACHED_PARSER` compiles the LALR(1) grammar once at import time (`propagate_positions=True`), supporting two-pass register collection, register broadcasting (`h q;`, `c = measure q;`), inclusive `for` ranges (`[a:b]`), `while` loops, `if` blocks, `delay`, and bitwise classical register arithmetic (`&, |, ^, ~`).
- **Symbolic Parameters & Error Hierarchy ([`src/qvm/parameter.py`](../../src/qvm/parameter.py), [`src/qvm/exceptions.py`](../../src/qvm/exceptions.py))**: `__slots__`-backed `Parameter` and affine `ParameterExpression` ($c_0 + \sum_i c_i \theta_i$) round-trip with Qiskit `Parameter` and Cirq `sympy.Symbol`. Domain errors inherit both `QVMError` and Python built-ins (`ValueError`, `RuntimeError`, `ImportError`) with attached `{line, col}` diagnostics.

### 2.2 Drift-Aware Compilation & Routing
- **`TargetArchitecture` ([`src/qvm/architecture.py`](../../src/qvm/architecture.py#L11-L188))**: Models undirected coupler graphs with nominal 2Q error rates $\mu_e$, drift standard deviations $\sigma_e$, readout errors, and risk-inflated link weights:
  $$\tilde{\epsilon}_e(\kappa, \Delta t) = \text{clip}\!\left(\mu_e + \kappa \sigma_e \sqrt{\Delta t},\; 10^{-9},\; 0.99\right)$$
- **`Transpiler` ([`src/qvm/transpiler.py`](../../src/qvm/transpiler.py#L26-L832))**: Automatically decomposes 3-qubit Toffoli (`ccx`) gates into 6 CX + 9 single-qubit gates before routing (`BL-015`), then routes via `greedy`, `sabre`, `fsabre` ($\kappa=0$), `risk_fsabre` ($\kappa > 0$ log-infidelity Dijkstra weights $-\ln(1-\tilde{\epsilon}_e)$ + broken-coupler bypass + candidate initial layout scoring), or `zne_aware` (minimizing analytical post-ZNE MSE across readout-isolated layouts).

### 2.3 Simulation Backends & Step-Through Inspector
- **`Simulator` ([`src/qvm/simulator.py`](../../src/qvm/simulator.py#L15-L752))**: Dense $2^N$ `complex128` statevector engine using $O(2^N)$ `np.einsum` single-qubit tensor contractions, program-counter control flow (`label`/`jump`, `max_ops=1_000_000`), mid-circuit projective collapse, and stochastic Kraus Monte Carlo trajectories.
- **`DensityMatrixSimulator` ([`src/qvm/simulator.py`](../../src/qvm/simulator.py#L754-L974))**: Exact $2^N \times 2^N$ density-matrix evolution (`max_qubits=8`) applying cached $d^2 \times d^2$ Liouville superoperators $S = \sum_m K_m \otimes K_m^*$ via tensor contractions and exact tensor-product readout confusion matrices—achieving **$2{,}397\times$ speedup at 5Q** (`4.15 ms` vs `9,941 ms` for 1,000 Monte Carlo trajectories) and **$168\times$ at 7Q** (`54.2 ms` vs `9,102 ms`).
- **`MPSSimulator` ([`src/qvm/mps_simulator.py`](../../src/qvm/mps_simulator.py#L13-L336))**: Open-boundary 1D Matrix Product State chain (`max_bond_dim=16` default) with automatic SWAP routing for non-adjacent 2Q gates and $O(N \chi^2)$ mixed-canonical QR autoregressive shot sampling (simulating GHZ-24 in `1.6 ms` vs `13.66 s` dense statevector).
- **Column Stepper ([`src/qvm/stepper.py`](../../src/qvm/stepper.py#L30-L141))**: Packs non-overlapping gates into visual columns (`≤ 6` qubits, `≤ 200` columns) and streams amplitude magnitudes, phases, and per-qubit reduced-density-matrix Bloch vectors $(\langle X\rangle, \langle Y\rangle, \langle Z\rangle)$ via `POST /inspect`.

### 2.4 Error Mitigation, Pre-Flight Advisor & Cloud QPU Cost Engine
- **Error Mitigation ([`src/qvm/mitigation.py`](../../src/qvm/mitigation.py#L40-L818))**: Implements arity-stratified local unitary folding ($G \mapsto G(G^\dagger G)^k$, prioritizing 2Q entangling gates over 1Q rotations), OLS linear / Vandermonde Richardson / exponential extrapolation, Lagrange-optimal Neyman shot allocation ($n_j \propto |w_j|\sigma_j$, cutting required ZNE shots by ~22–23%), and $O(N \cdot 2^N)$ tensor-factorized Readout Error Mitigation (`ReadoutMitigator`).
- **Pre-Flight Advisor ([`src/qvm/preflight.py`](../../src/qvm/preflight.py#L36-L836))**: Sweeps candidate topologies under Gaussian + bimodal Two-Level System (TLS) calibration drift draws, computes exact DM or DM-calibrated ESP 5th-percentile ($p_5$) worst-case fidelities with 400-resample bootstrap 95% CIs, flags `verdict_borderline` when the CI straddles `0.75`/`0.70`, and computes finite-shot ZNE Help-vs-Harm RMSE break-even thresholds.
- **Cloud Cost Engine ([`src/qvm/cost.py`](../../src/qvm/cost.py#L29-L407), [`src/qvm/pricing_catalog.json`](../../src/qvm/pricing_catalog.json))**: Models 7 cloud QPU offerings (`verified_date: 2026-12-01`) across 4 distinct billing equations—AWS Braket per-task + per-shot (including Program Sets batching up to 100 circuits/task), Azure Quantinuum HQC credits, Azure IonQ AQT gate-shot formulas with `\$12.42`/`\$97.50` floors, and IBM Heron/Eagle (`\$1.60/s`) + Azure Rigetti (`\$2.00/s`) runtime-second intervals—while stripping planar SWAP gates when pricing all-to-all trapped-ion hardware.

### 2.5 FastAPI Backend & Zero-Build 3-Mode Web Workbench
- **FastAPI Service ([`api/app.py`](../../api/app.py#L1-L1348))**: Exposes `POST /run`, `POST /preflight`, `POST /compare-routing`, `POST /inspect`, `GET /api/devices`, `GET /api/pricing`, `GET /api/docs`, `GET /api/docs/{slug}`, `GET /health`, opt-in Bearer-authenticated Supabase routes (`/circuits`, `/history`), and mounts `/web`.
- **Zero-Build Workbench ([`web/index.html`](../../web/index.html), [`web/js/app.js`](../../web/js/app.js))**: 12 modular ES2022 files + 3 design-token CSS sheets (`Dark Instrument` and `Swiss Lab Light` themes) with zero build steps and zero external CDN requests, organized into **Studio**, **Pre-Flight & QPU Cost**, and **Docs & History**.

---

## 3. Historical Bottleneck Resolution Matrix

[`README.md`](../../README.md#L169) currently links to [`docs/production_readiness_analysis.md`](../production_readiness_analysis.md), an 843-line Milestone-1 gap report that still declares QVM *"NOT PRODUCTION-READY FOR SCALE ≥ 1000 OPS"*. Auditing current `HEAD` against all 13 bottlenecks in that document confirms **most major items were subsequently engineered out**, making that report outdated (`MED-11`):

| M1 ID | Historical Bottleneck in `production_readiness_analysis.md` | Current `HEAD` Status | Code Verification & Residual Notes |
| :--- | :--- | :--- | :--- |
| **§3.1** | Dense `np.kron` 1Q gate expansion ($O(4^N)$ RAM/time) | **Resolved in `Simulator`** | [`simulator.py`](../../src/qvm/simulator.py#L198-L210) uses `reshape` + `np.einsum("ij,kjl->kil")` ($O(2^N)$). *(Residual: `Hamiltonian.to_matrix` in [`observable.py`](../../src/qvm/observable.py#L56-L79) still uses $O(4^N)$ `np.kron`.)* |
| **§3.2** | Pure-Python $O(4^N)$ nested loops in 2Q Kraus noise | **Resolved on hot path** | [`noise.py`](../../src/qvm/noise.py#L101-L146) vectorizes trajectories in $O(M \cdot 2^N)$; [`simulator.py`](../../src/qvm/simulator.py#L805-L820) uses cached superoperators. *(Dead helper `_embed_operator` remains unused.)* |
| **§3.3** | Permutation gate array heap churn ($33 \cdot 2^N$ bytes/gate) | **Open (`MED-09`)** | [`simulator.py`](../../src/qvm/simulator.py#L211-L265) still allocates `np.arange(2**n)`, `mask`, `perm`, and `state[perm]` per 2Q/3Q gate. |
| **§3.4** | Hardcoded `max_ops = 10000` `RuntimeError` | **Resolved** | Raised to configurable `max_ops = 1_000_000` in [`simulator.py`](../../src/qvm/simulator.py#L52) raising `QVMResourceLimitError`. |
| **§3.5** | Per-call 30 ms Lark recompilation & `for_loop` unrolling | **Partially Resolved** | `_CACHED_PARSER` ([`qasm3_parser.py`](../../src/qvm/qasm3_parser.py#L11-L18)) eliminates recompilation; eager `for_loop` unrolling still lacks an iteration cap (`HIGH-07`) and ignores loop variables. |
| **§3.6** | Classical register declaration order bug & `do-while` inversion | **Resolved** *(1 edge case)* | Two-pass `_collect_declarations` ([`qasm3_parser.py`](../../src/qvm/qasm3_parser.py#L51-L69)) and pre-checked `while_loop` (`lines 351-373`) work for 1-bit flags (`1 - val` breaks for `val > 1`, `MED-08`). |
| **§3.7** | Qubit register bounds bypass & missing IR arity validation | **Resolved in QASM3 & IR** | [`qasm3_parser.py`](../../src/qvm/qasm3_parser.py#L153-L165) checks `0 <= idx < size`; [`ir.py`](../../src/qvm/ir.py#L98-L134) validates `GATE_ARITY` (missing 3Q distinctness check on `ccx [0,0,1]`). |
| **§3.8** | Symbolic parameter parsing failure in OpenQASM 3.0 | **Open (`MED-08`)** | [`qasm3.lark`](../../src/qvm/qasm3.lark) lacks `input float` rules; symbolic parameters work via Python API / Qiskit / Cirq bridges. |
| **§3.9** | Missing `rxx`, `rzz`, `cp` simulator dispatch | **Partially Resolved** | Dispatched in all 3 engines, **but** reversed-order MPS fails (`CRIT-02`) and `DeviceBackend` omits 2Q noise on them (`HIGH-02`). |
| **§3.10** | Full-SV contraction on MPS `sample()` & adjacent-only CX | **Partially Resolved** | [`mps_simulator.py`](../../src/qvm/mps_simulator.py#L149-L168) SWAP-routes long-range gates and samples in $O(N\chi^2)$ (`lines 266-318`), **but** reversed CX (`CRIT-02`), bitstring endianness (`HIGH-04`), and `cli.py:229` `get_statevector()` (`MED-07`) need fixes. |
| **§3.11** | Marginal measurement $O(4^N)$ boolean masking | **Open (`MED-09`)** | `_measure_and_collapse` ([`simulator.py`](../../src/qvm/simulator.py#L718-L751)) still loops over $2^{|Q|}$ masks per collapsed shot. |
| **§3.12** | Matplotlib linear `depth`-inch figure blowout | **Resolved (clamped)** | [`visual.py`](../../src/qvm/visual.py#L64-L66) clamps width to `min(24.0, max(7.0, depth * 0.85))` so Matplotlib cannot crash. |
| **§3.13** | Missing domain exceptions & CLI options | **Resolved** *(minor CLI gaps)* | Full `QVMError` hierarchy in [`exceptions.py`](../../src/qvm/exceptions.py) and expanded flags in [`cli.py`](../../src/qvm/cli.py) (`--json` output still absent). |

---

## 4. Empirical Verification & Benchmark Evidence

All checks below were executed directly in this workspace on `2026-12-27` or cross-checked against reproducible saved artifacts ([`benchmarks/ablation_results.json`](../../benchmarks/ablation_results.json)):

1. **Automated Test Suite (`PYTHONPATH=src python3 -m pytest tests/ -q -rs`)**:
   - **Result**: **`377 passed, 0 skipped, 0 failed`** in `50.80s` (1 upstream Starlette `httpx` deprecation warning in system site-packages).
   - **Coverage highlights**: Triple-engine equivalence (`QVM ↔ Qiskit ↔ Cirq`) in [`tests/test_interop_roundtrip.py`](../../tests/test_interop_roundtrip.py), 675-line stress suite in [`tests/test_stress.py`](../../tests/test_stress.py), all 4 Jupyter notebooks in [`tests/test_tutorials.py`](../../tests/test_tutorials.py), recomputation of every numerical claim across the 23 web docs/tutorials in [`tests/test_docs_tutorials.py`](../../tests/test_docs_tutorials.py) and [`tests/test_docs_concepts.py`](../../tests/test_docs_concepts.py), and 845 lines of FastAPI/CSP/security tests in [`tests/test_api.py`](../../tests/test_api.py).
2. **Web Module Syntax Gate (`node --check web/js/*.js`)**:
   - **Result**: **`12 / 12` ES2022 modules passed** with zero syntax errors.
3. **20-Algorithm Cross-Framework Corpus (`PYTHONPATH=src python3 -m benchmarks.run_audit`)**:
   - **Result**: **`20 / 20 clean`** in `8.4s` (`import✗=0 sim✗=0 match✗=0 validate✗=0`), covering Bell, GHZ-3/5/10, dynamic OpenQASM 3 Teleportation (`3,000` shots), Grover-3 & Grover-4 (`mcx`), Bernstein-Vazirani, Deutsch-Jozsa, W-state, QFT round-trips, QPE (`T` gate), MaxCut QAOA, Portfolio QAOA (`3,529` parameter binds), $\text{H}_2$ STO-3G VQE (`-1.857275 Ha`), VQC classifier (`8/8` accuracy), and negative fail-fast assertions (`n40`).
4. **Saved Routing & Mitigation Ablation Evidence ([`benchmarks/ablation_results.json`](../../benchmarks/ablation_results.json))**:
   - **Heterogeneous Noise Routing**: On `hetero_14pct`, `fsabre`/`risk_fsabre` lift exact density-matrix fidelity over hop-only `sabre` from `0.7475 → 0.9142` (`q30_qaoa_maxcut`), `0.8039 → 0.9840` (`q31_vqe_h2`), and `0.6066 → 0.9027` (`q32_portfolio_qaoa`), while collapsing identically to `sabre` on `uniform_1pct` controls.
   - **Bimodal TLS Drift Protection (`fake_5q_drifting`, `q30_qaoa_maxcut`)**: `risk_fsabre` lifts 5th-percentile worst-case drift fidelity ($p_5$) from **`0.7554`** (`hop_sabre`, std `0.0549`) to **`0.9030`** (95% CI `[0.8876, 0.9078]`, std `0.0097`).
   - **Finite-Shot ZNE Help-vs-Harm (`q31` $\text{H}_2$ VQE)**: Accurately predicts that ZNE **hurts** at `1,500` total shots (empirical raw equal-budget RMSE `21.87 mHa` vs ZNE `29.68 mHa`) and **helps** above the break-even threshold (`7,615` uniform / `5,704` Neyman shots; at `12,000` shots, raw RMSE `17.84 mHa` vs ZNE `10.90 mHa`).

---

## 5. Standards-Tagged Audit Findings (`AGENTS.md` §4.4)

Across all 9,209 core Python lines, 1,349 API lines, 6,974 frontend lines, CI/CD workflows, and docs, we identified **28 findings**: **2 `Critical`**, **8 `High`**, **11 `Medium`**, and **7 `Low`**. Every `Critical` and `High` defect was empirically reproduced against live code.

> [!CAUTION]
> **Definition of Done Gate (`AGENTS.md` §5):** The two `Critical` bugs (`CRIT-01` infinite routing loop and `CRIT-02` corrupted MPS reversed-CX unitary) and eight `High` findings must be remediated before final release or evaluation demonstrations.

### 5.1 Critical Findings (2)

#### `CRIT-01` — Deterministic Infinite SWAP Loop in `fsabre`, `risk_fsabre`, `zne_aware`, and `run_preflight_advisor`
- **Location:** [`src/qvm/transpiler.py`](../../src/qvm/transpiler.py#L563-L610) (`_transpile_fidelity`) and [`src/qvm/transpiler.py`](../../src/qvm/transpiler.py#L201-L229) (`_transpile_sabre`); reachable via `POST /run`, `POST /preflight`, and `POST /compare-routing`.
- **Standard / Principle:** Algorithmic Termination Invariant & OWASP API Security Top 10 (`API4:2023 Unrestricted Resource Consumption`).
- **Plain-English Explanation:** When the front-layer 2-qubit gate `(p1, p2)` is non-adjacent, `_transpile_fidelity` scores candidate SWAPs across **every edge in `self.architecture.connectivity`**—even couplers completely disconnected from `p1`, `p2`, and the 3-gate lookahead window—with **no per-qubit SABRE decay multiplier** and **no stagnation limit**. Whenever all SWAPs touching `(p1, p2)` temporarily increase the lookahead distance by more than the single-SWAP cost of an idle low-error coupler elsewhere on the chip, the router picks that idle coupler forever, appending infinite SWAPs without moving any active logical qubit (and starving `preflight.py`'s inter-draw timeout checkpoint).
- **Empirical Reproduction:** Routing a 3-gate 5-qubit circuit (`cx q[0], q[4]; cx q[1], q[2]; cx q[1], q[2]`) onto `DeviceBackend.fake_7q_heterogeneous().to_target_architecture()` with `strategy="fsabre"` deterministically hangs (`TimeoutError: HUNG > 1.0s` as idle coupler `(5, 6)` with `err=0.008` is chosen repeatedly).
- **Concrete Fix:**
  1. Restrict candidate SWAP edges `(s1, s2)` in both `_transpile_sabre` and `_transpile_fidelity` to edges incident to the active front-layer gate (`if s1 not in (p1, p2) and s2 not in (p1, p2): continue`).
  2. Introduce standard SABRE per-qubit decay (`qubit_decay = [1.0] * n_phys`, multiplying `heur` by `max(qubit_decay[s1], qubit_decay[s2])`, incrementing by `0.001` on SWAP, and resetting on gate execution).
  3. Add a fallback progress guard: if `swaps_since_progress > 4 * n_phys`, route `(p1, p2)` directly along `_dijkstra_fidelity_path` / `_bfs_shortest_path`.

#### `CRIT-02` — `MPSSimulator` Reversed-Control `CX` (`ctrl > target`) Applies $\text{SWAP} \cdot \text{CX}$ Instead of $\text{CX}$
- **Location:** [`src/qvm/mps_simulator.py`](../../src/qvm/mps_simulator.py#L193-L196) (`_apply_cx_adjacent`).
- **Standard / Principle:** Physical & Numerical Invariants — Exact Unitary Gate Semantics (`AGENTS.md` §5).
- **Plain-English Explanation:** In `_apply_cx_adjacent`, `q1 = min(ctrl, target)` occupies tensor axis `b` and `q2 = max(ctrl, target)` occupies axis `c`, while `cx_mat` has axes `(ctrl_out, target_out, ctrl_in, target_in) = (x, y, ..., ...)`. When `ctrl > target` (`q1 = target, q2 = ctrl`), line 196 runs `np.einsum('abcd,xycb->axyd', combined, cx_mat)`. Reversing `bc -> cb` swaps the *input* wires, but leaving `axyd` unswapped writes `x` (`ctrl_out`, belonging to `q2`) onto `q1` and `y` (`target_out`, belonging to `q1`) onto `q2`—physically applying $\text{SWAP} \cdot \text{CX}_{q_2 \to q_1}$! Because `_apply_cz`, `_apply_rzz`, `_apply_rxx`, `_apply_cp`, and lowered multi-controlled macros all delegate to `_apply_cx`, **every entangling gate with `q0 > q1` in `MPSSimulator` corrupts the quantum state**.
- **Empirical Reproduction:** On 2 qubits (`x q[0]; cx q[1], q[0];` preparing $|q_1=0, q_0=1\rangle$ with control `q1=0`), `Simulator` yields exact probabilities `[0, 1, 0, 0]`, whereas `MPSSimulator` yields `[0, 0, 1, 0]` (swapping the excitation onto `q1`).
- **Concrete Fix:** Change [`src/qvm/mps_simulator.py`](../../src/qvm/mps_simulator.py#L196) from `np.einsum('abcd,xycb->axyd', combined, cx_mat)` to `np.einsum('abcd,xycb->ayxd', combined, cx_mat)` and add randomized `Simulator` vs. `MPSSimulator` equivalence tests covering `ctrl > target` across `cx, cz, cp, rxx, rzz`.

---

### 5.2 High Findings (8)

#### `HIGH-01` — Little-Endian vs. Big-Endian Mismatch in `observable.py` Helpers and `QAOA` Flattens Asymmetric Landscapes
- **Location:** [`src/qvm/observable.py`](../../src/qvm/observable.py#L190-L207) (`pauli_z`, `pauli_x`, `zz_interaction`) and [`src/qvm/qaoa.py`](../../src/qvm/qaoa.py#L126-L149) + [`src/qvm/qaoa.py`](../../src/qvm/qaoa.py#L238-L265) (`_apply_cost_term`, `maxcut_hamiltonian`, `maxcut_cost`).
- **Standard / Principle:** Physical & Numerical Invariants — Tensor-Product Qubit Indexing Consistency (`AGENTS.md` §5).
- **Plain-English Explanation:** QVM's statevector and `PauliOp.to_matrix` ([`observable.py`](../../src/qvm/observable.py#L69-L77)) follow little-endian convention where `pauli_string[i]` acts on qubit `n - 1 - i` (`"ZI"` $= Z_1 \otimes I_0$). However, `pauli_z`, `pauli_x`, `zz_interaction`, and `QAOA.maxcut_hamiltonian` place operators at string index `q` instead of `n - 1 - q`, while `QAOA._apply_cost_term` reads string index `i` directly as qubit `i`! On symmetric graphs (like the 4-node ring in `q30`) the reversed labeling happens to be isomorphic, masking the bug; on any asymmetric graph, `QAOA` evolves the wrong qubits relative to the Hamiltonian it measures.
- **Empirical Reproduction:** (1) After `x q[0]` on 2 qubits, `Simulator().expectation_value(qc, pauli_z(0, 2))` returns `+1.0` instead of `-1.0`. (2) For `QAOA.maxcut_hamiltonian([(0, 1)], num_qubits=3)`, `<H>` evaluates to `-0.5` identically across $(\gamma, \beta) \in \{(0.1, 0.2), (0.7, 0.4), (1.3, 0.9)\}$ (completely flat landscape).
- **Concrete Fix:** Index string characters at `num_qubits - 1 - q` in `pauli_z`, `pauli_x`, `zz_interaction`, and `QAOA.maxcut_hamiltonian`, and map `z_positions = [self.num_qubits - 1 - i for i, c in enumerate(term.pauli_string) if c == "Z"]` in `QAOA._apply_cost_term` (aligning `maxcut_cost` with `Simulator.sample()` bit order).

#### `HIGH-02` — Native 2-Qubit Gates (`cp`, `rzz`, `rxx`) and Untranspiled `ccx` Silently Bypass Hardware Gate Noise
- **Location:** [`src/qvm/noise.py`](../../src/qvm/noise.py#L541) (`to_noise_model`), [`src/qvm/noise.py`](../../src/qvm/noise.py#L629) (`sample_drifted_noise_model`), [`src/qvm/cli.py`](../../src/qvm/cli.py#L185), and [`src/qvm/simulator.py`](../../src/qvm/simulator.py#L663-L673).
- **Standard / Principle:** Scientific Integrity & Physical Noise Completeness (`AGENTS.md` §3, §5).
- **Plain-English Explanation:** `DeviceBackend` registers 2-qubit depolarizing channels exclusively on `two_q_gates = ["cx", "cz", "swap"]`. Because `Transpiler` preserves `cp`, `rzz`, and `rxx` as native 2Q operations, QFT (`cp`) and Ising/QAOA (`rzz`/`rxx`) circuits suffer **zero 2-qubit gate noise** during noisy simulation, ZNE, and Pre-Flight checks! Furthermore, passing an untranspiled circuit with `ccx` directly to noisy `Simulator` or `DensityMatrixSimulator` skips `decompose_three_qubit_gates`, bypassing noise as well.
- **Empirical Reproduction:** Applying five consecutive `cp` gates across the degraded 14%-error coupler `(0, 1)` of `fake_4q_ring` yields `0.9995` density-matrix fidelity (only 1Q Hadamard noise applied; 0% 2Q noise).
- **Concrete Fix:** Register `"cp"`, `"rzz"`, `"rxx"` in `DeviceBackend.to_noise_model()`, `sample_drifted_noise_model()`, and `cli.py` (with appropriate multi-CX effective error rates for `rzz`/`rxx` and unexpanded `swap`), and invoke `decompose_three_qubit_gates(circuit)` at the entry of noisy simulation paths when untranspiled.

#### `HIGH-03` — `NoiseChannel.thermal_relaxation` Decays Off-Diagonal Coherence at Half the Physical $1/T_2$ Rate
- **Location:** [`src/qvm/noise.py`](../../src/qvm/noise.py#L270).
- **Standard / Principle:** Physical & Numerical Invariants — Lindblad / Kraus $T_1, T_2$ Master Equation (`AGENTS.md` §5).
- **Plain-English Explanation:** Under amplitude damping ($\gamma_{\text{ad}} = 1 - e^{-t/T_1}$) composed with QVM's phase-damping parameterization ($K_0^{\text{pd}} = \text{diag}(1, \sqrt{1-\gamma_{\text{pd}}})$), off-diagonal coherence $\rho_{01}$ scales by $\sqrt{1-\gamma_{\text{ad}}}\sqrt{1-\gamma_{\text{pd}}}$. Matching physical $T_2$ decay $\rho_{01}(t) = \rho_{01}(0)e^{-t/T_2} = \rho_{01}(0)(1 - p_{\text{phase}})$ requires $1 - \gamma_{\text{pd}} = \frac{(1 - p_{\text{phase}})^2}{1 - p_{\text{amplitude}}}$. Line 270 omits the square and divides by $\sqrt{1 - p_{\text{amplitude}}}$, causing coherence to decay as $e^{-t/(2T_2) - t/(4T_1)}$ instead of $e^{-t/T_2}$.
- **Empirical Reproduction:** For $T_1 = 100\,\text{ns}, T_2 = 50\,\text{ns}, t = 50\,\text{ns}$ on $|+\rangle$, coherence retention $|\rho_{01}(t)| / |\rho_{01}(0)|$ is `0.5353` instead of $e^{-1} = 0.3679$ (a 45.5% relative error).
- **Concrete Fix:** Update [`src/qvm/noise.py`](../../src/qvm/noise.py#L270) to `p_phase_residual = max(0.0, 1.0 - ((1.0 - p_phase) ** 2) / max(1e-15, 1.0 - p_amplitude))`.

#### `HIGH-04` — Bitstring Endianness & Partial-Measurement Disagreement in `MPSSimulator.sample()`
- **Location:** [`src/qvm/mps_simulator.py`](../../src/qvm/mps_simulator.py#L306) and [`src/qvm/mps_simulator.py`](../../src/qvm/mps_simulator.py#L315) vs. [`src/qvm/simulator.py`](../../src/qvm/simulator.py#L526).
- **Standard / Principle:** Cross-Engine Behavioral Consistency (`AGENTS.md` §5).
- **Plain-English Explanation:** `Simulator.sample()` and `DensityMatrixSimulator.sample()` emit bitstrings ordered by ascending `measured_qubits` (`bitstring[pos]` = qubit `measured_qubits[pos]`), whereas `MPSSimulator.sample()` formats `reversed(range(n))` and ignores partial `measure` subsets. Note that `POST /run` computes `logical_counts` separately via `creg` mapping, which hid this discrepancy in the web UI, while direct Python API and CLI callers receive inverted bitstrings when switching engines.
- **Empirical Reproduction:** On a 2-qubit circuit with `x q[0]`, `Simulator().sample(qc, shots=10)` returns `{'10': 10}`, whereas `MPSSimulator().sample(qc, shots=10)` returns `{'01': 10}`.
- **Concrete Fix:** Use `measured_qubits = Simulator._extract_measured_qubits(circuit) or list(range(n))` in `MPSSimulator.sample()` and emit `"".join(str(bits[q]) for q in measured_qubits)`.

#### `HIGH-05` — Strict Interop Violations in `QuantumCircuit.to_qasm()` and `DensityMatrixSimulator` Mid-Circuit Measurements
- **Location:** [`src/qvm/ir.py`](../../src/qvm/ir.py#L319-L338) and [`src/qvm/simulator.py`](../../src/qvm/simulator.py#L840-L845).
- **Standard / Principle:** Strict Interop Invariant (`AGENTS.md` §3: *"Unsupported gates or dynamic features must raise `QVMError` subclasses — never silently drop operations"*).
- **Plain-English Explanation:** (1) `QuantumCircuit.to_qasm()` silently drops `op["condition"]` (turning conditional gates into unconditional gates!), formats `delay` without `[duration]`, and emits raw `label`/`jump`/`classical_op` strings instead of raising `UnsupportedGateError`. (2) `DensityMatrixSimulator.simulate_density_matrix()` silently skips `"measure"` operations even when mid-circuit (e.g., `h q[0]; c[0] = measure q[0]; h q[0];` returns pure $|0\rangle\langle 0|$ instead of dephased $I/2$ or raising `UnsupportedGateError`).
- **Concrete Fix:** Emit `if (reg[idx] == val) { ... }` in `to_qasm()` and raise `UnsupportedGateError` on unexportable control-flow ops; in `DensityMatrixSimulator`, either apply projective measurement dephasing $\rho \leftarrow P_0 \rho P_0 + P_1 \rho P_1$ for unconditioned mid-circuit measurements or raise `UnsupportedGateError`.

#### `HIGH-06` — Missing Qubit Cap on `POST /preflight` Before Dense $2^N$ Statevector Allocation
- **Location:** [`api/app.py`](../../api/app.py#L189), [`api/app.py`](../../api/app.py#L756-L783), and [`src/qvm/preflight.py`](../../src/qvm/preflight.py#L450-L504).
- **Standard / Principle:** OWASP API Security Top 10 (`API4:2023 Unrestricted Resource Consumption`, `CWE-770`) & `AGENTS.md` §5.
- **Plain-English Explanation:** When `POST /preflight` receives OpenQASM (`source_type="qasm"`), `req.nqubits` is `None`, bypassing Pydantic's `le=24`. `_run_preflight` never validates `qc.num_qubits`, and `run_preflight_advisor` unconditionally runs `Simulator().simulate(eval_qc)` (`16 · 2^N` bytes) even when `n_phys > 7` and `observable is None` (where `psi_ideal` is never used!). Sending `OPENQASM 3.0; qubit[32] q; h q[0];` attempts a **64 GiB** allocation, crashing the worker immediately; even a 24Q Studio MPS circuit allocates 268 MB+ per statevector array on a 512 MB host.
- **Concrete Fix:** Enforce `if qc.num_qubits > 24:` (HTTP `400`) in `_run_preflight` (and `> 14` when an observable requires dense evaluation), and inside `run_preflight_advisor` only run `sv_sim.simulate(eval_qc)` when `circuit.num_qubits <= 7` or `observable is not None`.

#### `HIGH-07` — Unbounded OpenQASM Register Sizes & Parse-Time `for`-Loop Unrolling Before Endpoint Guards
- **Location:** [`src/qvm/qasm3_parser.py`](../../src/qvm/qasm3_parser.py#L59-L60), [`src/qvm/qasm3_parser.py`](../../src/qvm/qasm3_parser.py#L341-L349), and [`src/qvm/parser.py`](../../src/qvm/parser.py#L133-L134).
- **Standard / Principle:** OWASP API Security Top 10 (`API4:2023 Unrestricted Resource Consumption`, `CWE-400`).
- **Plain-English Explanation:** `_parse_request()` executes before any endpoint checks `qc.num_qubits` or `len(qc.operations)`. Neither parser caps declared register sizes or unrolled `for` loop iterations. A `<80`-byte request like `OPENQASM 3.0; qubit[1] q; for i in [0:20000000] { h q[0]; }` or `qubit[5000000] q; h q;` synchronously allocates tens of millions of dicts/tuples in RAM, bypassing `max_length=100_000` and endpoint semaphores.
- **Concrete Fix:** Enforce configurable `max_qubits` (e.g. `64` SDK default, `24` via API) and `max_operations` (`100_000`) inside `OpenQASM3Parser`, `OpenQASM2Parser`, and `QuantumCircuit.add_operation()`, raising `QVMResourceLimitError`.

#### `HIGH-08` — Packaging & Dependency Manifest Breaks (`[server]` Missing `matplotlib`, Core Missing `scipy`, Undeclared `sympy`, Unpackaged `api/`)
- **Location:** [`pyproject.toml`](../../pyproject.toml#L26-L60), [`api/app.py`](../../api/app.py#L15-L18), [`src/qvm/vqe.py`](../../src/qvm/vqe.py#L139), [`src/qvm/qaoa.py`](../../src/qvm/qaoa.py#L171), [`src/qvm/mitigation.py`](../../src/qvm/mitigation.py#L334), [`src/qvm/ir.py`](../../src/qvm/ir.py#L601), [`src/qvm/visual.py`](../../src/qvm/visual.py#L8), [`src/qvm/server.py`](../../src/qvm/server.py#L9).
- **Standard / Principle:** Python Packaging Authority (PEP 621 / PEP 639) & Lean Core / `MissingBackendError` Contract (`AGENTS.md` §3).
- **Plain-English Explanation:**
  1. [`api/app.py`](../../api/app.py#L15) runs `import matplotlib` unconditionally at startup, yet `[project.optional-dependencies].server` omits `matplotlib`—so following [`README.md`](../../README.md#L87-L89) (`pip install -e ".[server]"`) in a clean virtualenv crashes `uvicorn` immediately with `ModuleNotFoundError`.
  2. `scipy>=1.9` is required by `VQE.run()`, `QAOA.run()`, and `extrapolate_exponential()` (which silently falls back to linear fit without warning when `scipy` is missing!) and is named as core in `AGENTS.md` §3, yet appears **only** in `[dev]`.
  3. [`src/qvm/ir.py`](../../src/qvm/ir.py#L601) imports `sympy` inside `from_qiskit` for `2 * theta` expressions, which fails on `[qiskit]`-only installs under Qiskit 2.x (which dropped `sympy`).
  4. `src/qvm/__init__.py` and `src/qvm/util/__init__.py` are missing (implicit namespace packages), `qvm.visual`/`qvm.server` raise raw `ModuleNotFoundError` instead of `MissingBackendError`, and `api/` is excluded from wheel builds so `python -m qvm.server` fails outside a git repo.
- **Concrete Fix:** Add `"scipy>=1.9"` to `dependencies`, make `matplotlib` lazy in `api/app.py` (when `include_plots=True`) and `visual.py`, add `"sympy>=1.12"` to `[qiskit]` (or parse affine Qiskit expressions natively), add `src/qvm/__init__.py` (`__version__ = "0.5.1"`), and update `license = "MIT"` per PEP 639.

---

### 5.3 Medium Findings (11)

| ID | Location | Standard / Principle | Plain-English Explanation | Concrete Fix |
| :--- | :--- | :--- | :--- | :--- |
| **`MED-01`** | [`api/app.py`](../../api/app.py#L127), [`api/app.py`](../../api/app.py#L828-L829) | OWASP API4:2023 (`CWE-770`) | `RunRequest.circuit`, `PreFlightRequest.circuit`, and `CompareRoutingRequest.circuit` lack `max_length` bounds, and `POST /run` lacks a concurrency semaphore, wall-clock timeout, and disconnect cancellation. | Add `Field(None, max_length=10_000)` to JSON `circuit` lists and wrap `POST /run` in a bounded semaphore + wall-clock budget + cooperative disconnect `Event`. |
| **`MED-02`** | [`api/app.py`](../../api/app.py#L752-L753), [`api/app.py`](../../api/app.py#L824-L825), [`api/app.py`](../../api/app.py#L1090-L1091) | OWASP API8:2023 / `CWE-209` Error Info Exposure | `/compare-routing`, `/preflight`, and `/run` catch bare `Exception as e` and return raw `{e}` strings to HTTP clients instead of limiting detailed messages to `QVMError`. | Catch `(QVMError, ValueError)` for `400` responses; log unexpected `Exception` server-side and return generic `500 Internal simulation error`. |
| **`MED-03`** | [`api/app.py`](../../api/app.py#L85-L114), [`web/js/api.js`](../../web/js/api.js#L101) | OWASP Top 10 A01:2021 & PostgreSQL RLS (`BL-002`) | Remote Supabase persistence is safely disabled by default and gated by constant-time static `QVM_API_TOKEN`, but lacks per-user JWT verification, `user_id` ownership, SQL RLS migrations, and UI token headers. | Keep remote persistence disabled on public demos until per-user Supabase JWT validation + `user_id` RLS policies are added. |
| **`MED-04`** | [`web/js/docs-history.js`](../../web/js/docs-history.js#L480), [`web/js/cost-panel.js`](../../web/js/cost-panel.js#L72), [`web/js/compare-panel.js`](../../web/js/compare-panel.js#L62-L64) | OWASP Top 10 A03:2021 / `CWE-79` DOM XSS | `renderHistoryView` interpolates `${r.num_qubits}` and `${r.num_gates}` from `localStorage` / `/history` into `.innerHTML` without `Number()` or `escapeHtml()`. | Wrap all interpolated numeric fields in `Number.isFinite(Number(x)) ? Number(x) : "—"` or `escapeHtml(...)`. |
| **`MED-05`** | [`web/index.html`](../../web/index.html#L618-L624), [`web/js/app.js`](../../web/js/app.js#L1630-L1636) | WCAG 2.2 SC 4.1.2 Name, Role, Value | Export `<dialog>` uses `<div class="modal-tabs" role="tablist">` over plain `<button>` children with no `role="tab"` and no `aria-selected`/`aria-pressed` updates when switching tabs. | Add `role="tab"` + `aria-selected="true\|false"` (and arrow-key tab navigation) or use `role="group"` with `aria-pressed`. |
| **`MED-06`** | [`web/styles/tokens.css`](../../web/styles/tokens.css#L59-L64), [`web/js/topology-svg.js`](../../web/js/topology-svg.js#L140) | WCAG 2.2 SC 1.4.3 Contrast (Minimum) | Four `<18pt` text pairings fall just below 4.5:1 AA contrast: Light `.badge-warn` (`3.88:1` on `.panel-bar`, `4.39:1` on `#fff`), Light `.badge-success` (`4.24:1` on `.panel-bar`), and Dark active topology node `q[i]` (`#e2e8f0` on `#1d63ed`, `4.20:1`). | Darken Light `--warn` to `#92400e` (`≥5.4:1`), Light `--good` to `#065f46` (`≥5.6:1`), and set active SVG node label fill to `#ffffff` (`5.17:1`). |
| **`MED-07`** | [`src/qvm/simulator.py`](../../src/qvm/simulator.py#L349-L355), [`src/qvm/simulator.py`](../../src/qvm/simulator.py#L674-L680), [`src/qvm/cli.py`](../../src/qvm/cli.py#L229-L238), [`src/qvm/transpiler.py`](../../src/qvm/transpiler.py#L201) | Statistical & Ensemble Invariants (`AGENTS.md` §5) | (1) Ideal `expectation_value()` on dynamic circuits evaluates only 1 collapsed trajectory instead of averaging `shots`; (2) mid-circuit `measure` ignores readout flip errors on `classical_memory`; (3) `cli.py` calls `mps.get_statevector()` (OOM at $N \ge 28$) and prints ideal SV probs under `--device`; (4) SABRE mutates wire maps across `while` loop back-edges. | Average dynamic `expectation_value()` over trajectories; apply readout confusion on mid-circuit `measure`; use `mps.sample()` / `trajectory_probabilities()` in `cli.py`; reject or pin layouts across `label`/`jump` loops. |
| **`MED-08`** | [`src/qvm/qasm3_parser.py`](../../src/qvm/qasm3_parser.py#L117), [`src/qvm/qasm3_parser.py`](../../src/qvm/qasm3_parser.py#L333), [`src/qvm/qasm3_parser.py`](../../src/qvm/qasm3_parser.py#L363), [`src/qvm/parser.py`](../../src/qvm/parser.py#L132-L155) | OpenQASM 2.0 / 3.0 Language Semantics | QASM3 `while_loop` inverts conditions via `1 - val` (infinite loop if `val not in (0,1)`), nested `if` overwrites outer condition, `input float` parameters aren't supported in `qasm3.lark`, and QASM2 multi-`qreg` overwrites `qc` while `if(creg==val)` checks only `creg[0]`. | Add explicit `"negate": True` condition semantics, conjunction for nested `if`, multi-`qreg` offset mapping + full-register `if` comparison in QASM2, and `input float` parameter declarations in QASM3. |
| **`MED-09`** | [`src/qvm/simulator.py`](../../src/qvm/simulator.py#L211-L265), [`src/qvm/simulator.py`](../../src/qvm/simulator.py#L718-L751), [`src/qvm/observable.py`](../../src/qvm/observable.py#L56-L79) | Algorithmic Complexity & Memory Scaling | `_measure_and_collapse` (`O(4^N)` boolean masks per dynamic shot), `Hamiltonian.to_matrix` (`O(4^N)` dense Kronecker matrix, 4 GB at 14Q), and 2Q/3Q permutation gates (`33 · 2^N` bytes/gate index copies) limit deep 12Q–16Q workloads. | Vectorize marginal collapse via `reshape([2]*n).sum(axis=...)`, compute `<ψ\|P\|ψ>` via $O(2^N)$ Pauli tensor action for $N > 10$, and use slice views for 2Q gates. |
| **`MED-10`** | [`src/qvm/noise.py`](../../src/qvm/noise.py#L906-L913), [`src/qvm/noise.py`](../../src/qvm/noise.py#L947-L963), [`src/qvm/preflight.py`](../../src/qvm/preflight.py#L200-L230) | Calibration & Statistical Modeling Integrity | `from_calibration_json` reads `spike_std` into `calm_error` (setting `heavy_hex_7q` edge `1-2` calm error to `0.015` instead of `0.011`) and `to_calibration_dict` drops `tls_spike_profiles`; `evaluate_zne_help_vs_harm` multiplies readout amplification over all chip qubits instead of observable-support qubits and uses fixed `0.12 * bias_raw` in deep saturated circuits. | Serialize `tls_spike_profiles` with `calm_error` fallback to `edge_errs[key]`, restrict REM variance product to observable support qubits, and derive residual ZNE bias from `esp_gate` ($\lambda = -\ln(\text{esp}_{\text{gate}})$). |
| **`MED-11`** | [`Dockerfile`](../../Dockerfile), [`deploy_render.py`](../../deploy_render.py), [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml), [`.github/workflows/release.yml`](../../.github/workflows/release.yml), [`docs/production_readiness_analysis.md`](../production_readiness_analysis.md), [`src/examples/full_pipeline.py`](../../src/examples/full_pipeline.py#L48) | Reproducible Builds, CI Gates, `CWE-250`, Documentation Integrity | `Dockerfile` runs as `root` without `HEALTHCHECK` and installs unpinned `requirements.txt` (bundling `qiskit`/`cirq`/`pytest`); `deploy_render.py` omits `ALLOWED_ORIGINS` and requires optional Supabase vars; `ci.yml` runs `mypy` on only 2 files and omits Python `3.13` & `pip-audit`; `release.yml` skips `tests/test_api.py`; [`README.md`](../../README.md#L169) links stale `production_readiness_analysis.md`; `src/examples/full_pipeline.py` crashes unpacking `simulate()`. | Install `".[server,viz]"` under non-root `USER` + `HEALTHCHECK` in `Dockerfile`, set `ALLOWED_ORIGINS` on Render, run full `test_api.py` + `ruff` + `node --check` in `release.yml`, archive/update `production_readiness_analysis.md`, and fix `full_pipeline.py:48`. |

---

### 5.4 Low Findings (7)

| ID | Location | Standard / Principle | Summary & Concrete Fix |
| :--- | :--- | :--- | :--- |
| **`LOW-01`** | [`RELEASE.md`](../../RELEASE.md#L26), [`api/app.py`](../../api/app.py#L80), [`web/index.html`](../../web/index.html#L29) | Release Automation Accuracy | `RELEASE.md`'s `sed` command searches `"version":` in `api/app.py`, matching 0 lines (`QVM_VERSION = "0.5.1"`). Read version via `importlib.metadata.version` or fix `RELEASE.md`. |
| **`LOW-02`** | [`scripts/dev_api.sh`](../../scripts/dev_api.sh#L7), [`docs/guides/API_REFERENCE.md`](../guides/API_REFERENCE.md), [`docs/guides/GUI_Usage.md`](../guides/GUI_Usage.md), [`docs/guides/CLI_Usage.md`](../guides/CLI_Usage.md) | Developer Experience & Guide Parity | `scripts/dev_api.*` omit `PYTHONPATH=src` (failing without editable install); `docs/guides/*` document legacy v0.3 endpoints/flags and ignored `"register"`/`"collapse"` JSON keys. Sync with `web/docs-content/810_REST_API_Reference.md`. |
| **`LOW-03`** | [`PRODUCT.md`](../../PRODUCT.md#L45-L47), [`AGENTS.md`](../../AGENTS.md#L52), [`web/index.html`](../../web/index.html#L151-L161) | Catalog & Metadata Consistency | `PRODUCT.md` cites `17` docs (`23` actual), `268` tests (`377` actual), and outdated calibration filenames; Studio `#cfg-device` lists 7 noisy chips, omitting `fake_7q` returned by `/api/devices`. |
| **`LOW-04`** | [`web/styles/components.css`](../../web/styles/components.css#L718), [`web/styles/components.css`](../../web/styles/components.css#L952-L969), [`web/styles/components.css`](../../web/styles/components.css#L1428-L1458) | Design System Governance ([`DESIGN.md`](../../DESIGN.md)) | 4 selectors use `10px`–`11.5px` fonts (below `DESIGN.md`'s 12px floor), uppercase nav group titles, and `3px`/`4px` `border-left` callouts. Align CSS tokens or document exceptions in `DESIGN.md`. |
| **`LOW-05`** | [`docs/guides/QVM.md`](../guides/QVM.md), [`src/ir.py`](../../src/ir.py), [`src/parser.py`](../../src/parser.py), [`src/requirements.txt`](../../src/requirements.txt), root `*.py`, [`.gitignore`](../../.gitignore#L9) | Workspace & Repository Hygiene | Git tracks an early personal chat transcript (`docs/guides/QVM.md`), dead Qiskit-0.x Dual-IR files (`src/ir.py`, `src/parser.py`), stale `src/requirements.txt`, and 6 root scratch scripts; `.gitignore` misses `.env.*`. |
| **`LOW-06`** | [`api/app.py`](../../api/app.py#L304-L320), [`web/vercel.json`](../../web/vercel.json#L8-L14) | OWASP Secure Headers Project | Add `Strict-Transport-Security` (HSTS) to `web/vercel.json` / HTTPS responses and `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` on JSON API responses. |
| **`LOW-07`** | [`web/js/app.js`](../../web/js/app.js#L1258), [`src/qvm/parser.py`](../../src/qvm/parser.py#L39-L48) | Shell Export Quoting (`CWE-78`) & JSON Strictness | Escape embedded single quotes (`'\''`) in Studio's `cURL /run` exporter, and raise `QVMParseError` (forwarding `target_bit`/`condition`) in `QASMParser.parse`. |

---

## 6. Prioritized Remediation Roadmap

```mermaid
flowchart TD
    P0["Phase P0: Critical Physics, Termination & API4 DoS Fixes (~1 Day)"]
    P1["Phase P1: Packaging, API Resilience & WCAG 2.2 AA Polish (~2 Days)"]
    P2["Phase P2: Container/CI Hardening, Vectorization & Repo Cleanup (~2 Days)"]
    P3["Phase P3: Backlog Horizons (BL-002 Multi-Tenant RLS & BL-006 Runtime Telemetry)"]

    P0 --> P1 --> P2 --> P3
```

1. **Phase P0 — Immediate Correctness & DoS Blockers (`CRIT-01`, `CRIT-02`, `HIGH-01`..`HIGH-07`)**:
   - Fix `_transpile_fidelity` / `_transpile_sabre` incident-edge filtering + SABRE decay + stagnation fallback (`CRIT-01`).
   - Fix `MPSSimulator._apply_cx_adjacent` reversed-CX `einsum` output indices (`CRIT-02`) and `MPSSimulator.sample()` bitstring ordering (`HIGH-04`).
   - Align qubit endianness in `observable.py` helpers and `QAOA` (`HIGH-01`), add `cp`/`rzz`/`rxx` + untranspiled `ccx` noise coverage (`HIGH-02`), fix `thermal_relaxation` squared residual phase formula (`HIGH-03`), and enforce strict condition/mid-measure handling in `to_qasm()` & `DensityMatrixSimulator` (`HIGH-05`).
   - Enforce `max_qubits` / `max_operations` caps in QASM parsers (`HIGH-07`) and `POST /preflight` (`HIGH-06`).
2. **Phase P1 — Packaging, API Guards & WCAG 2.2 AA Compliance (`HIGH-08`, `MED-01`..`MED-08`, `MED-10`)**:
   - Fix `pyproject.toml` (`scipy>=1.9`, lazy `matplotlib`, `src/qvm/__init__.py`, PEP 639 `license = "MIT"`).
   - Add semaphore/timeout/disconnect guards to `POST /run` (`MED-01`), sanitize `500` errors (`MED-02`), coerce `.innerHTML` numbers (`MED-04`), and fix Export `tablist` ARIA attributes (`MED-05`) + Light/SVG 4.5:1 badge contrasts (`MED-06`).
   - Fix dynamic `expectation_value` ensemble averaging, mid-circuit readout flips, `while` condition negation, and TLS calibration JSON round-tripping (`MED-07`, `MED-08`, `MED-10`).
3. **Phase P2 — Performance Vectorization, CI/Container Supply Chain & Repo Hygiene (`MED-09`, `MED-11`, `LOW-01`..`LOW-07`)**:
   - Vectorize `_measure_and_collapse` and $O(2^N)$ Pauli expectations (`MED-09`).
   - Harden `Dockerfile` (non-root `USER`, `".[server,viz]"`, `HEALTHCHECK`), `release.yml` (include `test_api.py`, `ruff`, `node --check`), `ci.yml` (expand `mypy`, Python `3.13`, `pip-audit`), refresh `docs/production_readiness_analysis.md`, and clean up legacy Dual-IR / root scratch scripts.

---

## 7. Teaching Mode Spotlight: Core Concepts & Check Questions (`AGENTS.md` §4.1)

> [!TIP]
> Per `AGENTS.md` §4, this appendix pairs QVM's most important architectural patterns with concrete failure modes observed during the audit and realistic senior-engineer / supervisor viva check questions.

### Track A — Quantum & Numerical Computing
1. **Liouville Superoperator Density-Matrix Evolution** ([`src/qvm/simulator.py`](../../src/qvm/simulator.py#L805-L820), [`src/qvm/noise.py`](../../src/qvm/noise.py#L72-L81))
   - *Definition:* Representing a CPTP Kraus map $\mathcal{E}(\rho) = \sum_m K_m \rho K_m^\dagger$ as a precomputed $d^2 \times d^2$ linear operator $S = \sum_m K_m \otimes K_m^*$ contracted directly onto target tensor axes of $\rho$.
   - *Why QVM needs it / What breaks without it:* Eliminates Monte Carlo trajectory sampling variance and gives exact noisy expectations in milliseconds for $N \le 8$ ($2{,}397\times$ faster than 1,000 trajectories at 5Q); without it, interactive Pre-Flight drift sweeps would time out.
2. **Drift-Aware Routing (`Risk-FSABRE`) & Tail Fidelity ($p_5$)** ([`src/qvm/architecture.py`](../../src/qvm/architecture.py#L64-L81), [`src/qvm/transpiler.py`](../../src/qvm/transpiler.py#L450-L625))
   - *Definition:* Routing two-qubit gates over log-infidelity edge costs $-\ln(1 - [\mu_e + \kappa\sigma_e\sqrt{\Delta t}])$ and evaluating the 5th-percentile worst-case fidelity across stochastic calibration + bimodal TLS defect draws.
   - *Why QVM needs it / What breaks without it:* Mean-calibrated routers (`fsabre`) still route through volatile TLS couplers whose error spikes 10× hours after calibration; however, candidate SWAP search must still preserve SABRE's active-gate locality and per-qubit decay, or idle low-error couplers induce infinite SWAP loops (`CRIT-01`).
3. **Finite-Shot ZNE Bias-Variance Trade-Off & Neyman Allocation** ([`src/qvm/mitigation.py`](../../src/qvm/mitigation.py#L365-L445), [`src/qvm/preflight.py`](../../src/qvm/preflight.py#L140-L280))
   - *Definition:* Balancing ZNE's systematic bias reduction against OLS variance inflation $\Gamma = \sum_j w_j^2 > 1$ across a fixed shot budget $N_{\text{total}}$, allocating $n_j \propto |w_j|\sigma_j$ to minimize estimator variance.
   - *Why QVM needs it / What breaks without it:* At low shot budgets (e.g. `1,500` shots on $\text{H}_2$ VQE), splitting shots across 3 noise scales inflates statistical error (`29.68 mHa`) beyond raw unmitigated execution (`21.87 mHa`), wasting paid QPU shots.

### Track B — Software Engineering & Security
1. **Canonical Pivot IR & Strict Interop** ([`src/qvm/ir.py`](../../src/qvm/ir.py), [`src/qvm/exceptions.py`](../../src/qvm/exceptions.py))
   - *Definition:* Funneling all front-end parsers and external SDKs through one validated intermediate representation that guarantees physical equivalence or fails loudly with a typed `QVMError`.
   - *Why QVM needs it / What breaks without it:* Prevents silent gate/condition dropping (`HIGH-05`), which is the most dangerous class of compiler bug in scientific computing because simulations succeed while solving the wrong physical problem.
2. **Defense-in-Depth Compute Envelopes (OWASP API4:2023)** ([`api/app.py`](../../api/app.py#L618-L658))
   - *Definition:* Enforcing resource bounds at every stage of an exponential-complexity pipeline—payload byte size, **parse-time AST/unroll limits**, post-parse `num_qubits` per-engine caps, runtime `max_ops` loop counters, concurrency semaphores, and disconnect cancellation.
   - *Why QVM needs it / What breaks without it:* Because Hilbert space scales as $2^N$ and loops amplify operation counts multiplicatively, missing a guard at *any single stage* (such as parse-time `for` unrolling in `HIGH-07` or `/preflight` QASM qubit bounds in `HIGH-06`) allows a `<100`-byte HTTP request to OOM the server.

### Supervisor / Senior-Engineer Check Questions
1. **Quantum / Numerical Trade-Off Question:** *"Why did you restrict exact `DensityMatrixSimulator` verification in `auto` Pre-Flight mode to $N_{\text{phys}} \le 5$ and switch to DM-calibrated ESP at $N_{\text{phys}} \in \{6, 7\}$, and under what physical circuit structures (e.g., coherent over-rotations or constructive Pauli error cancellation) does multiplicative ESP diverge systematically from exact state fidelity?"*
2. **Systems / Security Trade-Off Question:** *"Your `POST /preflight` endpoint runs inside FastAPI's threadpool behind an `asyncio.BoundedSemaphore(1)` and checks a `threading.Event` between drift draws to cancel on client disconnect (`HTTP 499`). Why isn't aborting the HTTP response sufficient in Python when a single transpilation or NumPy call blocks inside a `while` loop (`CRIT-01`), and when would you move compute isolation from threads to a separate worker process with OS memory/CPU cgroups?"*
