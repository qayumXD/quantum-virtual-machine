# Changelog

Behaviour changes that can affect existing circuits, scripts or API clients. Newest first.

## 0.5.2 (2026-12-27)

### Changed
- **`MPSSimulator.sample()` keys now match `Simulator.sample()`** (`HIGH-04`): ascending measured-qubit order (character *i* = `measured_qubits[i]`), honoring partial measurements instead of reversing all `n` qubits. Removed `_mps_counts_to_measured_order` workaround in `api/app.py`.
- **`observable.py` helpers and `QAOA` now use little-endian Pauli string order** (`HIGH-01`): `pauli_z`, `pauli_x`, `zz_interaction`, and `QAOA.maxcut_hamiltonian` place operators at `num_qubits - 1 - q`, and `QAOA._apply_cost_term` maps string positions consistently with `PauliOp.to_matrix`.
- **Two-qubit gate noise covers `cp`, `rzz`, `rxx`, and 3-CX `swap` errors** (`HIGH-02`): `rzz`/`rxx` apply `1 - (1 - err)^2` and unexpanded `swap` applies `1 - (1 - err)^3`; untranspiled `ccx`/`toffoli` gates decompose before noisy simulation. **Tutorial 6 recomputed:** `fake_7q_hetero` SABRE `drift_hop_p5` moved from `55.8%` to `52.6%` (`risk_fsabre` unchanged at `83.0%`), and Router A/B Compare moved from `+27.9` to `+31.5` points (95% CI `+30.2 to +32.9`).
- **`NoiseChannel.thermal_relaxation` decays coherence at the exact physical $1/T_2$ rate** (`HIGH-03`): residual phase damping uses `1 - (1 - p_phase)^2 / (1 - p_amplitude)` instead of omitting the square.
- **OpenQASM parsers enforce qubit and unrolling resource limits** (`HIGH-07`): library defaults `MAX_QUBITS=64`, `MAX_UNROLLED_OPS=200_000` (API: `24` qubits, `100_000` ops) raising `QVMResourceLimitError` (HTTP `400`). Single-bit `while` conditions outside `{0, 1}` raise `QVMParseError`.
- **API compute hardening & sanitized errors** (`MED-01`, `MED-02`, `HIGH-06`): `/preflight` rejects `>24Q` QASM (`>14Q` with observable); JSON `circuit` lists cap at `10,000` ops (`422`); `/run` enforces `QVM_RUN_MAX_CONCURRENT=4` (`429`) and `QVM_RUN_BUDGET_S=60` (`503`); unexpected `500` errors return sanitized `"Internal simulation error."`.
- **`scipy>=1.9` is now a core dependency** in `pyproject.toml`, and `matplotlib>=3.5` is included in `[server]` (lazy-imported in `api/app.py`).
- **`QuantumCircuit.to_qasm()` is strict** (`HIGH-05`): preserves `if` conditions and `delay[duration]`, raises `UnsupportedGateError` on `label`/`jump`/`classical_op` or untargeted `measure`. `DensityMatrixSimulator` applies projective dephasing to unconditioned mid-circuit measurements and rejects classical control flow.
- **Legacy Dual-IR & root scratch scripts removed** (`LOW-05`).

### Fixed
- **`CRIT-01`:** `Transpiler` (`sabre`/`fsabre`/`risk_fsabre`/`zne_aware`) restricts SWAP candidates to couplers incident to the active front-layer gate, adds per-qubit SABRE decay, and enforces a stagnation shortest-path release valve—eliminating infinite SWAP loops.
- **`CRIT-02`:** `MPSSimulator._apply_cx_adjacent` fixes reversed-control `CX` (`ctrl > target`) `einsum` output indices (`axyd` → `ayxd`), restoring exact unitarity for `cx`/`cz`/`cp`/`rzz`/`rxx`.
- **`MED-09`:** Vectorized `Simulator._measure_and_collapse` marginal computation in $O(2^N)$.
- **`MED-10`:** Fixed `DeviceBackend.from_calibration_json` TLS `calm_error` fallback and serialized `tls_spike_profiles` in `to_calibration_dict()`.
- **Web Workbench UI/UX & WCAG 2.2 AA polish:** orthogonal T-junction SVGs for `fake_7q`/`fake_7q_hetero`, 1-click preset auto-run with fault/transpile reset, dirty-state Pre-Flight verdict pills, textbook controlled-gate & `π`-fraction circuit diagrams, ideal-reference bar overlays, clickable topology/vendor rows, live docs filter, local history `"Load"` + 2-click clear, Export `role="tab"`/`aria-selected`, and `≥5.3:1` Swiss Lab Light badge contrast.

### Added
- `src/qvm/__init__.py` (`__version__ = "0.5.2"`), `src/qvm/util/__init__.py`, `tests/test_audit_regressions.py`, proxy HSTS header in `api/app.py` & `web/vercel.json`, and Docker non-root `USER qvm` + `HEALTHCHECK`.

## 0.5.1 (Previous Unreleased)

### Changed
- **OpenQASM 3 `c = measure q[0];` with a multi-bit `c` is now an error** (BL-018). It used to write silently into `c[0]`; the spec treats it as a size mismatch, so name the bit (`c[0] = measure q[0];`). A single `bit c;` still works.
- **`/api/devices` `edge_error_stds` are the router's values.** Links without drift data report 0, not a made-up 0.002 (this affected `fake_5q` and `fake_7q`). New field `tls_profiles` gives each defect-prone link's spike chance and error levels.
- **OpenQASM 3 `for` ranges include the end value** (BL-016). `for i in [a:b]` now runs for *a, a+1, …, b*, as the OpenQASM 3 specification requires. Up to 0.5.1, QVM left out *b*, so a loop written `[0:4]` ran 4 times and now runs 5. To keep the old repeat count, write `[0:3]`.
- **Toffoli gates are decomposed before routing and before noisy simulation** (BL-015). On a chip, each `ccx` becomes six CX gates plus single-qubit gates, so it now picks up the chip's noise. Noisy results for Toffoli-heavy circuits are lower, and realistic. Ideal runs are unchanged.
- **`/run` `logical_counts` are keyed by classical bit** (character *i* = `c[i]`) for every engine. Routed circuits and `c[0] = measure q[1]`-style measurements were previously keyed by sorted physical qubit, and MPS counts were highest-qubit-first.
- **`/run` `esp_estimate` is `null` for ideal runs** (no noise model), instead of a number.
- **An observable longer than the circuit returns HTTP 400** with a clear message, instead of 500.

### Added
- OpenQASM 3 `barrier` accepts whole registers (`barrier q;`, `barrier q, r[1];`), per the spec (BL-017).
- OpenQASM 3 register-wide statements (BL-018): gates broadcast over registers (`h q;`, `cx q, r;`, `cx q[0], r;`) and `c = measure q;` measures q[i] into c[i].
- **Step through** in Studio and `POST /inspect`: the ideal state after every circuit column, with amplitudes and a Bloch vector per qubit (up to 6 qubits, 200 columns). `Simulator.simulate` gains an `on_step` callback.
- **Drift scrubber** under the Pre-Flight coupling map: link labels show μ + κσ√Δt (to two decimals, matching the docs) and TLS links their spike chance; it shares Δt with Studio's Calibration Age.
- **Share link** and **Pre-Flight report** tabs in Export: a `#s=` link carries the circuit and Studio settings (compressed, validated on load, never sent to a server); the report is Markdown with a .json twin.
- Pre-Flight **Shot budget** slider: expected error with and without ZNE, and the price of one run, at any shot count from 50 to 100,000. `help_vs_harm` now returns `single_shot_variance`, `eff_var_mult_eq` and `eff_var_mult_neyman`.
- `POST /run` `zne_details` now includes `fit_model`, `fit_params` and `ideal_value`; the Workbench ZNE chart draws the fitted curve and the noise-free value.
- `POST /compare-routing` (paired Router A/B comparison) and `POST /run` fields `logical_probabilities`, `logical_counts` and `probability_trajectories`.
- Pre-Flight compute limits: `drift_mode="dm"` is capped at 30 draws (422); one job at a time per server (429); a wall-clock budget (503); and cancellation when the client disconnects.
