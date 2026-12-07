---
title: REST API
group: Reference
order: 20
summary: Every endpoint, every request field with its default and limits, the response fields, and the error codes.
---
# REST API

Everything the Workbench does goes through this HTTP API, so you can script it too. When the server is running, interactive documentation generated from the code is at `/docs` (Swagger) and `/redoc`. This page is the guided version.

Base URL when running locally: `http://127.0.0.1:8000`. Requests and responses are JSON. To get the exact request for the circuit in your editor, use **Export → cURL /run** in Studio.

## Endpoints

| Method | Path | What it does |
| --- | --- | --- |
| GET | `/` | Version and a list of endpoints |
| GET | `/health` | `{"status": "ok", "version": …}`; never cached |
| GET | `/api/devices` | The simulated chips: links, error rates, drift spread per link (`edge_error_stds`), defect-prone links (`tls_profiles`: spike chance per hour, spiked and calm error) and readout errors |
| GET | `/api/pricing` | The cloud QPU price list and its *verified* date |
| GET | `/api/docs` | The docs index: title, group, order and summary of every page |
| GET | `/api/docs/{slug}` | One docs page as Markdown |
| POST | `/run` | Parse, route, add noise, simulate, mitigate and price one circuit |
| POST | `/preflight` | Test a circuit on every built-in chip and give a verdict |
| POST | `/compare-routing` | Paired A/B comparison of two routers on one chip |
| POST | `/inspect` | Step through an ideal circuit: the state after every diagram column |
| GET | `/history` | Run history from the optional shared database |
| GET · POST | `/circuits` | Circuit library in the optional shared database |

## The circuit (all POST endpoints)

| Field | Default | Notes |
| --- | --- | --- |
| `source_type` | `"qasm"` (`"json"` for `/run`) | `"qasm"` reads `qasm`; `"json"` reads `circuit` + `nqubits` |
| `qasm` | none | OpenQASM 2 or 3 text, up to 100,000 characters |
| `circuit` | none | List of `{"name", "qubits", "params"}` gates |
| `nqubits` | none | 1–24, required with `circuit` |
| `expectation_pauli` | none | Observable as `{"ZZ": 1.0, "XI": 0.5}`; strings may not be longer than the circuit |

## `POST /run`

| Field | Default | Notes |
| --- | --- | --- |
| `engine` | `"statevector"` | `"statevector"` (≤ 14 qubits), `"density_matrix"` (≤ 8), `"mps"` (≤ 24, noise-free) |
| `shots` | `0` | 0–50,000; 0 returns probabilities only |
| `seed` | none | Fixes sampling |
| `device_backend` | none | A chip id from `/api/devices`, e.g. `"fake_5q_drifting"` |
| `transpile` | `false` | Route onto the chip |
| `routing` | `"greedy"` | `"greedy"`, `"sabre"`, `"fsabre"`, `"risk_fsabre"`, `"zne_aware"` |
| `restore_mapping` | `true` | Add SWAPs at the end to undo routing moves |
| `risk_kappa` | `2.0` | 0–10, Risk-FSABRE's caution |
| `staleness_hours` | `1.0` | 0–168, calibration age |
| `noise_depol`, `noise_readout`, `noise_amp_damp`, `noise_phase_damp` | `0.0` | 0–1, manual noise channels |
| `degraded_edge`, `degraded_error` | none | Inject a fault, e.g. `[0, 1]` and `0.14` |
| `enable_zne` | `false` | Needs noise and an observable |
| `zne_extrapolation` | `"linear"` | `"linear"`, `"exponential"`, `"richardson"` |
| `mitigate_readout` | `true` | Readout error mitigation |
| `neyman_shots` | `false` | Neyman split of ZNE shots |
| `provider_id` | none | A vendor id from `/api/pricing` for the price |
| `vqa_evals_reference` | `1` | 1–10,000 runs, for the offload saving |
| `include_plots` | `true` | Also return Matplotlib PNG plots (slower) |

The Workbench sends its own values for these fields, for example `risk_fsabre`, `restore_mapping: false`, `exponential`, `neyman_shots: true` and `include_plots: false`. The defaults above only apply when you call the API yourself.

**Response fields:**

| Field | Meaning |
| --- | --- |
| `probabilities` | Exact probabilities over every simulated (physical) qubit, `q[0]` as the lowest bit |
| `logical_probabilities` | The same over your own qubits, with routing undone |
| `probability_trajectories` | Set when probabilities are an average of runs (dynamic circuits) |
| `counts` | Sampled outcomes keyed by measured physical qubit, lowest first |
| `logical_counts` | Sampled outcomes keyed by your classical bits, `c[0]` first |
| `classical_memory` | Classical bits after one example run |
| `logical_operations`, `transpiled_operations` | The circuit before and after routing |
| `routing_layout` | Final placement: your qubit → chip qubit |
| `nqubits`, `logical_nqubits` | Simulated and logical qubit counts |
| `expectation_value`, `mitigated_expectation`, `zne_details` | ⟨H⟩ raw, after ZNE, and the ZNE points. `zne_details` also has `fit_model` (`polynomial` or `exponential`), `fit_params` (polynomial coefficients highest power first, or `[c, a, b]` for c + a·e^(−b·λ)) and `ideal_value`, the noise-free ⟨H⟩ of the same circuit |
| `esp_estimate` | Estimated success probability (`null` for ideal runs) |
| `noise_summary` | Description of the active noise (`null` if ideal) |
| `help_vs_harm`, `cost_analysis` | ZNE advice and cloud prices. `help_vs_harm` includes `single_shot_variance`, `eff_var_mult_eq` and `eff_var_mult_neyman`, so the expected error √(bias² + m·σ²/n) can be redrawn for any shot count *n* |
| `openqasm2`, `circuit_plot`, `histogram_plot` | Export text and optional plots |
| `warnings`, `execution_time_ms` | Notes about the run and how long it took |

```json
{
  "source_type": "qasm",
  "qasm": "OPENQASM 3.0;\nqubit[2] q;\nbit[2] c;\nh q[0];\ncx q[0], q[1];\nc[0] = measure q[0];\nc[1] = measure q[1];",
  "engine": "statevector",
  "shots": 1000,
  "seed": 42,
  "include_plots": false
}
```

This Bell-state request returns `"probabilities": [0.5, 0.0, 0.0, 0.5]` and `"logical_counts": {"00": 503, "11": 497}`.

## `POST /preflight`

| Field | Default | Notes |
| --- | --- | --- |
| `total_shots` | `1500` | 10–100,000, the shot budget for the ZNE advice and prices |
| `drift_draws` | `30` | 5–200 random calibration drifts per chip (the Workbench sends 25) |
| `drift_mode` | `"auto"` | `"auto"`, `"analytical"`, or `"dm"` (exact 7-qubit draws, at most 30) |
| `risk_kappa`, `staleness_hours` | `2.0`, `1.0` | As for `/run` |
| `degraded_edge`, `degraded_error`, `degraded_device` | none | A fault on one link of one chip |
| `vqa_evals_reference` | `100` | Runs for the offload saving (the Workbench sends 1) |
| `seed` | `42` | Fixes the drift draws |

The response lists every chip in `topologies` (routing gate counts, worst-case `drift_risk_p5` with `drift_risk_p5_ci`, exact fidelity where available, `verdict`, and `verdict_borderline` when that range crosses the 75% or 70% line), plus `recommended_topology`, `help_vs_harm` and `cost_analysis`.

## `POST /compare-routing`

| Field | Default | Notes |
| --- | --- | --- |
| `device` | `"fake_5q_drifting"` | A chip id from `/api/devices` |
| `router_a`, `router_b` | `"sabre"`, `"risk_fsabre"` | Any two routing strategies |
| `drift_draws` | `200` | 10–400 paired drift draws (`dm` mode: at most 30) |
| `drift_mode` | `"auto"` | As for `/preflight` |
| `shots`, `provider_id` | `1000`, `"braket_iqm_garnet"` | For the price per run |
| `risk_kappa`, `staleness_hours`, `degraded_edge`, `degraded_error`, `seed` | as above | |

The response has one block per router, `a` and `b`, each with:
- `swaps`, `cx`, `depth`;
- `esp` and `dm_fidelity`;
- `drift_p5` and `drift_p5_ci`;
- `cost`, and the routed `operations`.

It also has a `paired` block (per-draw `diffs`, `b_wins`, `a_wins`, `p5_diff_ci`), plus `verdict` (worst case) and `paired.verdict_typical`. A verdict is `"A_BETTER"`, `"B_BETTER"` or `"NO_CLEAR_DIFFERENCE"`.

## `POST /inspect`

Takes only the circuit (`source_type` and `qasm`, or `circuit` and `nqubits`) and runs it on the ideal statevector simulator, column by column, the way the circuit diagram packs gates.

The response has `num_qubits`, `num_columns`, the parsed `operations`, an `initial` snapshot and one entry in `columns` per diagram column, with the indices of its operations (`op_indices`). Each snapshot has:
- `magnitudes` and `phases` of all $2^n$ amplitudes (index bit *q* is qubit *q*);
- `bloch`: an `[x, y, z]` vector per qubit, from that qubit's reduced density matrix (length 1: a state of its own; shorter: entangled).

Up to 6 qubits and 200 columns; mid-circuit measurements, classical conditions and loops are rejected with 422. Measurements at the end are not applied.

## Limits and errors

| Status | When |
| --- | --- |
| 400 | The circuit, observable or settings cannot be used. Parse errors include the line and column in the message and in the `X-QVM-Error-Line` / `X-QVM-Error-Col` headers |
| 401 | Remote persistence is on but the `Authorization: Bearer` token is missing or wrong |
| 422 | A field is outside its allowed range or not one of the listed values |
| 429 | Another Pre-Flight check or router comparison is already running; retry after `Retry-After` seconds |
| 499 | The client disconnected, so the server stopped the job (you will not normally see this) |
| 503 | A Pre-Flight-class job ran past the server's time budget, or the shared database is unavailable |

`/preflight` and `/compare-routing` share one slot per server (`QVM_PREFLIGHT_MAX_CONCURRENT`, default 1) and a time budget (`QVM_PREFLIGHT_BUDGET_S`, default 180 seconds). [Run QVM on your computer](/docs/800_Run_QVM_Locally) lists every server setting.

## Optional shared persistence

`/history` and `/circuits` only use a database when the server sets `QVM_ENABLE_REMOTE_PERSISTENCE` and Supabase credentials. Each request must then carry `Authorization: Bearer <QVM_API_TOKEN>`. `POST /run` always returns results, but records the run in the shared history only when it carries the same token. Otherwise `GET` returns an empty list, `POST /circuits` returns 503, and the Workbench keeps history in your browser only.
