---
title: Studio
group: Use the Workbench
order: 10
summary: The editor, presets, import and export, and every setting in Execution & Hardware Controls.
---
# Studio

**Studio** is where you write circuits and run them. The left column holds the editor and the settings; the right column shows the results, which [Reading your results](/docs/030_Reading_Results) explains.

## The editor

Type or paste a circuit into the **Circuit Editor**. QVM detects the format by itself and shows it in the badge next to the title:

- **OpenQASM 3** - the modern quantum assembly language, with `qubit[2] q;`, `bit[2] c;` and `c[0] = measure q[0];`.
- **OpenQASM 2** - the older dialect, with `qreg q[2];`, `creg c[2];` and `measure q[0] -> c[0];`.
- **JSON Circuit** - a list of gates, useful when another program writes the circuit for you.

The line under the editor counts qubits and statements as you type. Press **Run Simulation** or `Ctrl+Enter` to run.

A JSON circuit is a list of gates, each with a `name`, the `qubits` it acts on and optional `params` (angles in radians), plus the number of qubits:

```json
{
  "nqubits": 2,
  "circuit": [
    {"name": "h", "qubits": [0]},
    {"name": "cx", "qubits": [0, 1]}
  ]
}
```

### When something is wrong

If the circuit has an error, a red banner names the line and column, for example *Syntax / Validation Error at Line 8, Col 1*, and that line is marked in the gutter. Results from your last successful run stay visible but are dimmed under an amber **Showing previous run** notice, so old numbers are never mistaken for new ones.

## Presets, Import and Export

- **Presets…** loads one of six example circuits together with matching settings. The list is in [Getting started](/docs/010_Getting_Started).
- **Import** opens a `.qasm`, `.json` or `.txt` file from your computer into the editor.
- **Export** opens a window with five tabs: the routed circuit as **OpenQASM 2.0**, a ready-to-paste **cURL** command for the QVM API, the **JSON request** the Workbench sends, a **Share link** that opens this circuit with these settings, and the **Pre-Flight report** of your last check. **Copy to Clipboard** copies the active tab; see [History and sharing](/docs/050_History_and_Sharing) for links and reports.

## Execution & Hardware Controls

These settings apply to the next run.

| Setting | What it does |
| --- | --- |
| **Engine** | Which simulator runs the circuit. **Statevector** is exact and handles up to 14 qubits. **Density Matrix** models noise exactly and handles up to 8 qubits. **MPS Tensor Network** approximates larger circuits, up to 24 qubits. |
| **Shots** | How many times the circuit is sampled for the **Sampled Counts** chart. Set 0 to skip sampling and only compute exact probabilities. |
| **Device Profile** | **Ideal (No Noise)** or one of seven simulated chips. A chip brings its own qubit connections and error rates. |
| **Routing Strategy** | How qubits are placed on the chip and where SWAP gates are inserted (see below). |
| **Transpile to Topology** | Map the circuit onto the chip's real connections. Leave it on when a chip is selected. |
| **Restore Identity Map** | Add SWAPs at the end so every qubit returns to where it started. Costs extra gates. |
| **Seed** | Fixes the random numbers so the same run gives the same counts every time (default 42). |

### Simulated chips

| Device | Qubits | What it is like |
| --- | --- | --- |
| `fake_5q_drifting` | 5 | A bow-tie layout whose error rates drift as the calibration ages; link P0–P1 is the weakest. |
| `fake_5q_bowtie` | 5 | The same bow-tie layout with one badly broken link (P0–P1 at 14% error). |
| `fake_5q` | 5 | Five qubits in a line. |
| `fake_4q_ring` | 4 | Four qubits in a ring. |
| `fake_7q_hetero` | 7 | A T-shaped layout with very uneven links; P1–P4 is poor and drifts. |
| `qiskit_generic_5q_v2` | 5 | Five qubits in a line, with error rates copied from Qiskit's generic test backend. |
| `heavy_hex_7q_drift` | 7 | A synthetic seven-qubit heavy-hex patch with drifting links. |

### Routing strategies

Real chips only let certain pairs of qubits interact. When your circuit needs two unconnected qubits to interact, routing inserts **SWAP** gates (drawn in amber in the circuit diagram) to move them next to each other. Each SWAP costs three CX gates, so routing choices matter.

| Strategy | Chooses placement and SWAPs that… |
| --- | --- |
| **Risk-FSABRE (Drift-Aware)** | …have the best expected fidelity *and* avoid links whose error rate is likely to have drifted since the last calibration. The default. |
| **F-SABRE (Static Fidelity)** | …have the best fidelity using today's calibration only. |
| **ZNE-Aware** | …give the smallest error after zero-noise extrapolation. |
| **SABRE (Hop Count)** | …need the fewest SWAPs, ignoring error rates. |
| **Greedy (BFS)** | …follow the shortest path, one gate at a time. A simple baseline. |

## Advanced: Drift Risk, Fault Injection & ZNE Mitigation

This section is collapsed by default. Open it when you want to explore noise in depth.

- **Risk Multiplier κ** - how cautious Risk-FSABRE is. 0 ignores drift; higher values avoid uncertain links more strongly.
- **Calibration Age Δt** - hours since the chip was calibrated. Older calibration means more drift.
- **Fault Link** and **Fault 2Q Error %** - break one link on purpose, for example `0,1` at 14%, to see how routing and Pre-Flight react. You can also click a link on the coupling map in Pre-Flight mode.
- **Pauli Observable JSON** - the quantity to measure for the **Expectation ⟨H⟩** card, for example `{"ZZ": 1.0}`. **Auto Z…Z** fills in a Z on every qubit.
- **Enable Unitary-Folding ZNE** - zero-noise extrapolation: run the circuit at amplified noise levels and extrapolate back to zero noise. Needs a noisy device and an observable. **ZNE Extrapolation** picks the curve (linear, exponential or Richardson).
- **Readout REM** - correct for measurement (readout) errors.
- **Neyman Shots** - spread the shot budget across noise levels in the most efficient way.
- **Target Cloud QPU Vendor** - which cloud QPU the **Cloud QPU Equiv.** card prices.
- **Custom Manual Noise Channels** - with **Device Profile** set to Ideal, add your own depolarizing, readout, amplitude-damping or phase-damping noise.

## While a run is going

The **Run Simulation** button shows the elapsed time and a **Cancel** button appears. On the hosted demo, the first request after a quiet period can take 15 to 40 seconds while the server wakes up; a banner at the top says so. You can keep editing in the meantime.
