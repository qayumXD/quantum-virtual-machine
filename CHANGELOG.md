# Changelog

Behaviour changes that can affect existing circuits, scripts or API clients. Newest first.

## Unreleased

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
