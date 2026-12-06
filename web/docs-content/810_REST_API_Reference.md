---
title: REST API
group: Reference
order: 20
status: legacy
tags: [api, reference, rest, preflight, cost]
type: reference
---
# REST API Reference (v0.5.1)

Base local URL: `http://127.0.0.1:8000`

## Core Endpoints

- `GET /` — Service metadata, version (`0.5.1`), frontend path (`/web/index.html`), and endpoint index.
- `GET /health` — Live health status, active version, and `supabase_configured` flag.
- `GET /api/devices` — Coupling graphs, per-edge 2Q error rates/stds, TLS links, readout errors, and provenance metadata.
- `GET /api/pricing` — Versioned offline cloud QPU pricing catalog (`src/qvm/pricing_catalog.json`).
- `GET /api/docs` & `GET /api/docs/{slug}` — Allowlisted read-only Markdown documentation loader.
- `POST /run` — Parse, optionally transpile, simulate (`statevector`, `density_matrix`, or noiseless `mps`), compute Pauli expectations, apply ZNE + REM (with optional Neyman shot allocation), and estimate cloud QPU cost.
- `POST /preflight` — Multi-topology Hop-SABRE vs. Risk-FSABRE drift-tail evaluation, ZNE Help-vs-Harm break-even analysis, and multi-vendor QPU cost-savings breakdown.
- `GET /history` & `GET/POST /circuits` — Optional Supabase persistence endpoints.

## Example: `POST /run` (Bell State)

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

Analytical pre-measurement `probabilities` returns `[0.5, 0.0, 0.0, 0.5]` while `counts` returns stochastic samples near `{"00": ~500, "11": ~500}` alongside `logical_operations`, `transpiled_operations`, `openqasm2`, `cost_analysis`, and `execution_time_ms`.

## Example: `POST /preflight`

```json
{
  "source_type": "qasm",
  "qasm": "OPENQASM 3.0;\nqubit[4] q;\nh q[0]; h q[1]; h q[2]; h q[3];\ncx q[0], q[1]; rz(pi/4) q[1]; cx q[0], q[1];\ncx q[1], q[2]; rz(pi/4) q[2]; cx q[1], q[2];\ncx q[2], q[3]; rz(pi/4) q[3]; cx q[2], q[3];\ncx q[3], q[0]; rz(pi/4) q[0]; cx q[3], q[0];",
  "total_shots": 1500,
  "risk_kappa": 2.0,
  "staleness_hours": 1.0,
  "degraded_edge": [0, 1],
  "degraded_error": 0.14
}
```

## Resource Limits (OWASP API4)

- `qasm`: max `100,000` chars; `shots`: `0..50,000`; `drift_draws`: `5..200`.
- Engine qubit caps: `statevector <= 14`, `density_matrix <= 8`, `mps <= 24`.
- `engine="mps"` rejects active noise parameters with HTTP `400` rather than silently simulating noiselessly.
