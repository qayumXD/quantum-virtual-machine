---
tags: [api, web, dashboard, preflight, cost]
type: guide
---
# Web API & Zero-Build Quantum Workbench (v0.5.1)

QVM pairs a headless **FastAPI REST server** (`api/app.py`) with a **zero-build, offline-ready ES2022 + Design-Token CSS Workbench** (`web/index.html`) mounted directly at `/web/index.html`.

## Launching Both API and Workbench Locally

```bash
PYTHONPATH=src python3 -m uvicorn api.app:app --host 127.0.0.1 --port 8000 --reload
```

Open **`http://127.0.0.1:8000/web/`** in any browser — no `npm install`, no bundler, and no external CDN required.

## 3-Mode Persona-Scoped Workspace

1. **Studio (Students & Debuggers)**
   - Curated presets (`Bell State`, `QAOA MaxCut 4Q`, `VQE H₂`, `5Q GHZ`, `Quantum Teleportation`, `Grover 3Q`) plus auto-detected `.qasm` and `.json` import.
   - Line-numbered editor with inline red line/column diagnostics and `Ctrl+Enter` execution.
   - Interactive SVG **Logical vs. Physical Circuit Diff** showing all 22 QVM gates, amber SWAP insertions, and classical `if` guards.
   - Dual **Analytical Pre-Measurement Probabilities** vs. **Sampled Shot Counts** SVG histogram.
2. **Pre-Flight & QPU Cost (Algorithm Designers & Cost Gatekeeper)**
   - **Interactive Hardware Coupling Map:** Click any link on `fake_5q_drifting`, `fake_5q_bowtie`, `fake_4q_ring`, `fake_7q_hetero`, `qiskit_generic_5q_v2`, or `heavy_hex_7q_drift` to inject or clear a live TLS fault.
   - **Multi-Topology Drift Tail Comparison:** Benchmarks Hop-SABRE vs. Risk-FSABRE `p5` tail fidelity with honest `DM Verified` vs. `ESP Analytical` badges.
   - **ZNE Help-vs-Harm & Neyman Shot Budget:** Prevents wasted ZNE shots below the break-even threshold and computes optimal OLS Neyman splits (`-22.2%` shots on linear `[1,2,3]`).
   - **Cloud QPU Cost-Savings Gatekeeper:** Separates planar superconducting QPUs (AWS Braket Rigetti/IQM, IBM Quantum) from all-to-all trapped-ion QPUs (AWS Braket IonQ Forte, Azure Quantinuum HQC, Azure IonQ AQT).
3. **Docs & History (Educators & Integrators)**
   - Serves all 17 bundled Markdown guides cleanly through the CWE-22-safe `/api/docs` endpoint with **Open in Studio** buttons on OpenQASM blocks.
   - Local-first run history (`localStorage`) with optional Supabase synchronization.
