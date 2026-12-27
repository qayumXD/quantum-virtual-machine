# Quantum Virtual Machine (QVM)

A Python quantum computing toolkit that works like a classical toolchain: **install it, point it at a circuit, run it**. QVM ingests quantum programs (OpenQASM 3.0 / 2.0 / JSON / Qiskit / Cirq), transpiles them onto hardware topologies, simulates them exactly, and exports them anywhere else — through one canonical Intermediate Representation.

```
QASM 3 ──┐                              ┌──► QVM Statevector / Density-matrix / MPS simulation
QASM 2 ──┤   ┌────────────────┐         ├──► QVM Transpiler (SABRE · drift-aware Risk-FSABRE …)
JSON  ───┼──►│    QVM IR      │─────────┼──► Qiskit  (export · Aer backend)
Qiskit ──┘   │  (the pivot)   │         └──► Cirq     (export · Cirq simulator)
Cirq  ──────►└────────────────┘
```

**Highlights (v0.5.1)**

- **Pre-Flight checks:** test a circuit on simulated drifting chips with plain SABRE and drift-aware Risk-FSABRE routing, judge it by its worst-case (p5) fidelity with bootstrap confidence ranges, and get a GO / CAUTION / BLOCK verdict, ZNE help-vs-harm advice and the price of one run on six cloud QPUs
- **Error mitigation:** readout correction, arity-stratified unitary-folding ZNE and Neyman shot allocation
- **Web Workbench:** a zero-build page served by the API at `/web/`, with Studio, Pre-Flight & QPU Cost, and Docs & History modes; 23 docs pages, including 7 tutorials, whose quoted numbers are recomputed by the test suite
- Installable package (`pip install`) with a `qvm` CLI entry point
- Strict framework interop: unsupported operations **raise**, they are never silently dropped
- Full bidirectional gate coverage between QVM ↔ Qiskit ↔ Cirq (22-gate vocabulary)
- Domain exception hierarchy (`QVMError` root) for reliable error handling

Behaviour changes since 0.5.1 are listed in [CHANGELOG.md](CHANGELOG.md).

---

## Installation

Requires **Python ≥ 3.10**. The core depends only on `numpy` and `lark`; everything else is opt-in:

```bash
pip install quantum-virtual-machine              # lean core: parse, transpile, simulate
pip install "quantum-virtual-machine[qiskit]"    # + Qiskit & Aer interop
pip install "quantum-virtual-machine[cirq]"      # + Cirq interop
pip install "quantum-virtual-machine[viz]"       # + matplotlib visualizations
pip install "quantum-virtual-machine[server]"    # + FastAPI server and web Workbench
pip install "quantum-virtual-machine[dev]"       # + pytest and dev tooling
```

From source (development):

```bash
git clone https://github.com/qayumXD/quantum-virtual-machine.git
cd quantum-virtual-machine
pip install -e ".[dev]"
```

Optional backends degrade gracefully: calling an interop API without the matching extra raises `MissingBackendError` with the exact `pip install` command to fix it.

---

## Quickstart

### CLI

```bash
qvm circuit.qasm                                   # simulate a QASM file
qvm circuit.json --nqubits 4                       # simulate a JSON gate list
qvm bell.qasm --shots 1024 --seed 42               # shot-based sampling
qvm bell.qasm --transpile --routing sabre          # route onto linear topology
qvm bell.qasm --device fake_5q                     # hardware noise profile
qvm vqe_circuit.json --nqubits 2 --expectation ZZ  # Pauli expectation value
```

### Python API

```python
from qvm.parser import OpenQASM2Parser
from qvm.transpiler import Transpiler
from qvm.simulator import Simulator
from qvm.architecture import get_linear_architecture

qc = OpenQASM2Parser.parse(open("examples/bell_state.qasm").read())

arch = get_linear_architecture(qc.num_qubits)
qc = Transpiler(arch, strategy="sabre").transpile(qc)

state, classical_memory = Simulator().simulate(qc)
print((abs(state) ** 2).round(3))
```

### Running Locally

You can run QVM as a CLI, a headless Python library, or a FastAPI server that also serves the web Workbench:

```bash
pip install -e ".[server]"
# Start the API and the Workbench on port 8000
PYTHONPATH=src python3 -m uvicorn api.app:app --host 127.0.0.1 --port 8000 --reload
# Verify health
curl http://127.0.0.1:8000/health
```

Then open **http://127.0.0.1:8000/web/**. The Workbench is plain HTML, CSS and JavaScript modules: there is nothing to build and no `npm` step. Its user guide and tutorials are under **Docs & History**, and the same pages live in [`web/docs-content/`](web/docs-content/).

---

## The Workbench

The web Workbench has three modes:

1. **Studio:** write a circuit in OpenQASM 3, OpenQASM 2 or JSON, pick an engine (statevector up to 14 qubits, density matrix up to 8, MPS up to 24), one of seven simulated chips and one of five routers, and read the results: exact probabilities or sampled counts, expectation values with optional ZNE, ESP, routing overhead and a logical/physical circuit diagram. **Step through** shows the amplitudes and every qubit's Bloch vector after each column. **Export** gives OpenQASM 2.0, a cURL command, a shareable link or a Pre-Flight report.
2. **Pre-Flight & QPU Cost:** the verdict card, a table of chips with worst-case fidelities, an interactive coupling map with a calibration-age slider and click-to-inject faults, the ZNE help-vs-harm panel with a shot-budget slider, Router A/B Compare, and the cloud cost table.
3. **Docs & History:** the user guide, concept pages, seven tutorials with **Open in Studio & run** buttons, and the runs you made in this browser.

---

## Framework interoperability

All conversions go through the QVM IR pivot (N+M converters instead of N×M). The interop layer is governed by two guarantees:

1. **No silent drops.** Every operation either converts faithfully or raises `UnsupportedGateError` naming the offending gate. A conversion that returns means the returned circuit *is* your circuit.
2. **Physical equivalence.** Exported circuits reproduce QVM's measurement probability distributions (validated by a triple-engine test suite: QVM vs Qiskit vs Cirq).

Supported vocabulary:

| Class | Gates |
|---|---|
| 1-qubit, no parameters | `h`, `x`, `y`, `z`, `s`, `sdg`, `t`, `tdg`, `sx`, `sxdg`, `id` |
| 1-qubit, 1 angle | `rx(θ)`, `ry(θ)`, `rz(θ)`, `p(λ)` |
| 2-qubit, no parameters | `cx`, `cz`, `swap` |
| 2-qubit, 1 angle | `rxx(θ)`, `rzz(θ)`, `cp(λ)` |
| 3-qubit | `ccx` |
| Ancillary | `measure`, `barrier`, `delay` |

Notes:

- **Parameters**: symbolic parameters survive conversion (Qiskit `Parameter` ↔ QVM `Parameter` ↔ Cirq sympy symbols). Fully-bound expressions export as floats; partially-bound ones raise `QVMConversionError` until you call `bind_parameters()`.
- **Measurements**: Cirq keys use the canonical `"register[index]"` format; legacy tuple-string keys are still parsed on import.
- **Global phase** is not represented in the IR and is therefore not preserved (physically unobservable, same convention as OpenQASM).
- **Multi-controlled gates** (`mcx`, `mcphase`, `mcry`, `mcrz`, `ccz`, ...) are lowered *exactly* into basis gates during import — Grover oracles built with native `mcx` just work.
- Anything else outside the vocabulary fails loudly with a message listing the supported set (or pass `transpile_foreign=True` to auto-transpile via Qiskit).

Full details: [`docs/guides/INTEROP.md`](docs/guides/INTEROP.md)

---

## Error handling

Every QVM error derives from one base class, so callers can catch broadly or narrowly:

```python
from qvm.exceptions import (
    QVMError,               # root
    QVMParseError,          # syntax / grammar failures        (ValueError)
    QVMCompilationError,    # routing / decomposition / conversion failures
    UnsupportedGateError,   # gate outside a subsystem's vocabulary
    QVMConversionError,     # unfaithful-or-impossible format conversion
    MissingBackendError,    # optional Qiskit/Cirq extra not installed (ImportError)
    QVMRuntimeError,        # simulation failures               (RuntimeError)
    QVMResourceLimitError,  # op-budget breaches                (RuntimeError)
)
```

Concrete classes also inherit the built-in shown in parentheses, so existing `except ValueError` / `except RuntimeError` code keeps working during migration.

Validation is eager: malformed arities (`cx` on one qubit), measurements into undeclared registers, and unknown gates all fail at circuit-construction time — never mid-simulation.

---

## Simulation engines

| Engine | Use case | Notes |
|---|---|---|
| `Simulator` (statevector) | Exact amplitudes, N ≲ 12–16 | In-place tensor-stride kernels, full classical memory + label/jump control flow, stochastic Kraus noise trajectories |
| `DensityMatrixSimulator` | Exact noisy results, N ≤ 8 | Kraus channels applied exactly; used by **Add realistic noise** and Pre-Flight |
| `MPSSimulator` | Low-entanglement circuits, 20+ qubits | SVD evolution with exact SWAP-routing of long-range gates — see [benchmark](docs/reports/benchmark_2026-08-24.md): GHZ-24 in 1.6 ms |

Noise modeling supports depolarizing, amplitude damping, and phase damping channels plus eight simulated chip profiles with per-link error rates, calibration drift and TLS defect spikes (`fake_5q_drifting`, `fake_7q_hetero`, … and `ideal`). For the current audit and scaling assessment, see [`docs/reports/project_analysis_2026-12-27_1317.md`](docs/reports/project_analysis_2026-12-27_1317.md) (superseding the historical Milestone-1 [`docs/production_readiness_analysis.md`](docs/production_readiness_analysis.md)).

---

## Testing

```bash
pytest                                        # whole unit + interop suite
pytest tests/test_interop_roundtrip.py -v     # interop guarantees (triple-engine equivalence)
python -m benchmarks.run_audit --all          # 20-algorithm audit corpus (QASM/Qiskit/Cirq/VQE/QAOA)
python benchmarks/ablation_noise_routing.py   # noise / routing / mitigation ablation
```

## Tutorials & Practical Use Cases

QVM includes comprehensive, executable tutorials available as both CI-verified Jupyter notebooks and step-by-step markdown guides:

| Tutorial | Focus & Capabilities | Notebook | Markdown Guide |
|---|---|---|---|
| **1. Quantum Circuit Basics** | Qubits, superposition, gates ($X, H, R_y$), projective measurement, and REST API calls. | — | [`docs/tutorials/01_quantum_circuit_basics.md`](docs/tutorials/01_quantum_circuit_basics.md) |
| **2. Quantum Entanglement** | Bell state $|\Phi^+\rangle$, CNOT correlations, exact state evolution, and Qiskit/Cirq export. | [`tutorials/01_hello_bell.ipynb`](tutorials/01_hello_bell.ipynb) | [`docs/tutorials/02_quantum_entanglement.md`](docs/tutorials/02_quantum_entanglement.md) |
| **3. Grover's Search Algorithm** | 3-qubit unstructured search marking $\|101\rangle$, phase oracle, diffusion operator, and probability amplification. | [`tutorials/03_grover_search.ipynb`](tutorials/03_grover_search.ipynb) | [`docs/tutorials/03_grovers_algorithm.md`](docs/tutorials/03_grovers_algorithm.md) |
| **4. Quantum Teleportation** | Dynamic circuits in OpenQASM 3: 3-qubit protocol, mid-circuit measurement, and classical conditional corrections. | [`tutorials/02_teleportation.ipynb`](tutorials/02_teleportation.ipynb) | [`docs/tutorials/04_quantum_teleportation.md`](docs/tutorials/04_quantum_teleportation.md) |
| **5. Variational Quantum Eigensolver** | $\text{H}_2$ ground-state energy in STO-3G, parameterized ansatz, Pauli Hamiltonian expectation values, and classical optimization. | [`tutorials/04_vqe_in_30_lines.ipynb`](tutorials/04_vqe_in_30_lines.ipynb) | [`docs/tutorials/05_variational_quantum_eigensolver.md`](docs/tutorials/05_variational_quantum_eigensolver.md) |

Every notebook is executed by `tests/test_tutorials.py` on every CI run, ensuring that no tutorial code rots. The Workbench's own seven tutorials (Docs & History, sources in [`web/docs-content/`](web/docs-content/)) run in the browser, and every number they quote is recomputed by `tests/test_docs_tutorials.py`.

---

## API Documentation

QVM exposes a production-ready FastAPI service for headless simulation, containerized deployments, and web interfaces:

*   **Endpoints**: `POST /run` (parse, route, add noise, simulate, mitigate and price one circuit), `POST /preflight` (the Pre-Flight verdict), `POST /compare-routing` (paired router A/B comparison), `POST /inspect` (step-through snapshots), plus `GET /api/devices`, `/api/pricing` and `/api/docs`.
*   **Documentation Guides**:
    *   [REST API Reference Guide](docs/guides/API_REFERENCE.md)
    *   [Interactive Web Docs (`/docs`)](web/docs-content/810_REST_API_Reference.md)
    *   Swagger UI: `http://localhost:8000/docs`

---

## Troubleshooting & Known Limitations

### Scaling Limits
*   **Statevector Engine (`Simulator`)**: Memory scales as $O(2^N)$ complex amplitudes. Circuits with $N \le 14$ execute in milliseconds; $N \ge 16$ requires substantial memory (~0.5–1 GB). For large 1D low-entanglement systems ($N \ge 20$), select the `engine="mps"` (Matrix Product States) backend.
*   **MPS Simulator**: Requires circuits with moderate bipartite entanglement. Deep circuits with dense all-to-all entangling gates will experience SVD truncation or high bond dimensions.

### Common Errors & Solutions
*   `MissingBackendError: Cirq is not installed`: Install the Cirq extra via `pip install "quantum-virtual-machine[cirq]"`.
*   `MissingBackendError: Qiskit is not installed`: Install the Qiskit extra via `pip install "quantum-virtual-machine[qiskit]"`.
*   `UnsupportedGateError`: QVM strictly enforces physical equivalence. Any gate outside the 22-gate vocabulary will raise this error rather than silently degrading. Pass `transpile_foreign=True` to auto-transpile through Qiskit if available.
*   `QVMParseError`: Ensure your OpenQASM header starts with `OPENQASM 2.0;` or `OPENQASM 3.0;` and uses standard includes (`qelib1.inc` or `stdgates.inc`).

---

## Project layout

```
quantum-virtual-machine/
├── pyproject.toml            # packaging, extras, console script
├── src/qvm/                  # the installable `qvm` package
│   ├── ir.py                 # QuantumCircuit IR + framework converters
│   ├── parser.py             # QASM 2.0 + JSON ingestion
│   ├── qasm3_parser.py       # OpenQASM 3.0 (Lark LALR, module-cached)
│   ├── architecture.py       # coupling graphs & drift-adjusted link errors
│   ├── transpiler.py         # Greedy, SABRE, F-SABRE, Risk-FSABRE, ZNE-aware routing
│   ├── decomposer.py         # gate decomposition passes
│   ├── simulator.py          # statevector + density-matrix engines
│   ├── mps_simulator.py      # tensor-network engine
│   ├── stepper.py            # step-through snapshots (amplitudes, Bloch vectors)
│   ├── noise.py              # Kraus channels, noise models, simulated chips
│   ├── mitigation.py         # ZNE folding, Neyman shots, readout correction
│   ├── preflight.py          # Pre-Flight verdicts and ZNE help-vs-harm
│   ├── cost.py               # cloud QPU pricing (+ pricing_catalog.json)
│   ├── observable.py         # Hamiltonians / Pauli expectations
│   ├── vqe.py / qaoa.py / gradient.py / parameter.py
│   ├── cli.py                # `qvm` command
│   ├── exceptions.py         # domain error hierarchy
│   └── util/export.py        # exporters
├── api/app.py                # optional FastAPI service (also serves /web/)
├── web/                      # zero-build Workbench + docs-content/ (in-app docs)
├── benchmarks/               # 20-algorithm audit corpus & noise/routing ablation
├── tests/                    # pytest suite (incl. interop + stress)
└── docs/                     # design docs, guides, readiness analysis
```

## License

MIT — see [LICENSE](LICENSE).
