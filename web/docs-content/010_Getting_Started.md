---
title: Getting started
group: Start here
order: 20
summary: A five-minute tour - run a Bell state, add noise, run a Pre-Flight check and fix an error.
---
# Getting started

This tour takes about five minutes. You will run a two-qubit circuit, see what noise does to it, ask Pre-Flight whether it is ready for hardware, and fix a deliberate mistake. Everything happens in your browser; nothing is sent to a real quantum computer.

## 1. Run your first circuit

When QVM opens, **Studio** already holds a *Bell state* circuit, the simplest example of entanglement. It puts `q[0]` into an equal mix of 0 and 1 with a Hadamard gate (`h`), then copies that value onto `q[1]` with a controlled-NOT gate (`cx`).

```qasm
OPENQASM 3.0;
include "stdgates.inc";
qubit[2] q;
bit[2] c;

// Bell State |Φ+⟩ = (|00⟩ + |11⟩) / √2
h q[0];
cx q[0], q[1];

c[0] = measure q[0];
c[1] = measure q[1];
```

Press **Open in Studio & run** above, or click **Run Simulation** (shortcut: `Ctrl+Enter`). The chart titled *Quantum State & Measurement Distribution* shows two bars: **50.0% for |00⟩ and 50.0% for |11⟩**. The two qubits always agree: you never see 01 or 10.

Look at the green badge next to the chart title: **Ideal · exact**. This first run uses a perfect, noiseless simulator, so 50/50 is the exact answer, not an estimate. That is also why the **ESP Reliability** card says **N/A**: there is no noise, so there is nothing to estimate.

## 2. Look at individual shots

A real quantum computer does not hand you probabilities. It runs the circuit many times (each run is a *shot*) and reports how often each result appeared. Click **Sampled Counts** above the chart.

With the default 1,000 shots and seed 42 you get **503 × |00⟩ and 497 × |11⟩**: close to 50/50, but not exactly, just like flipping a coin 1,000 times. Switch back to **Analytical Probs** whenever you want the exact answer.

## 3. Add realistic noise

Under the chart, click **Add realistic noise**. QVM re-runs the same circuit on `fake_5q_drifting`, a simulated five-qubit chip whose error rates drift over time like a real device's.

- The badge turns amber: **Noisy · fake_5q_drifting**.
- The chart now shows about **47.6% for |00⟩ and |11⟩** and about **2.4% for |01⟩ and |10⟩**. Those small bars are errors the chip introduced.
- **ESP Reliability** now shows a number (about 95%): the estimated chance the whole circuit runs without a single error.
- The **Circuit Diagram** switches to the physical view and labels each wire with the chip's qubit: `P0 · q0` and `P2 · q1` mean your `q[0]` runs on the chip's qubit `P0` and your `q[1]` on `P2`.

Click **Back to ideal** to return to the noiseless result. [Reading your results](/docs/030_Reading_Results) explains every number on this screen.

## 4. Ask Pre-Flight

Click **Pre-Flight & Cost Check**. QVM switches to the **Pre-Flight & QPU Cost** mode and tests your circuit on every built-in chip that has enough qubits. For a small circuit it usually finishes in under a second on your own computer; the hosted demo can take longer, and you can press **Cancel** at any time.

The coloured card at the top gives the verdict:

- **GO** - worst-case fidelity of at least 75% on the best chip.
- **CAUTION** - between 70% and 75%.
- **BLOCK** - below 70%; fix the circuit before paying for hardware.

Below it you will find which chip and routing method won, whether error mitigation is worth it, and what one run would cost on six cloud QPUs. **Apply Recommended Config** copies the winning settings back into Studio and re-runs. Details are in [Pre-Flight checks](/docs/040_PreFlight_Checks).

## 5. Make a mistake on purpose

Go back to **Studio**, change line 8 from `cx q[0], q[1];` to `cx q[0];` and run again. A red banner appears:

> Syntax / Validation Error at Line 8, Col 1 - Gate 'cx' acts on 2 qubit(s), got 1

The line number in the editor gutter is highlighted, and an amber notice above the results says they come from your **previous** run, so you never mistake old results for new ones. Put `, q[1]` back and run again to clear it.

## 6. Try something bigger

Open the **Presets…** menu above the editor. Each preset loads a circuit together with sensible settings:

| Preset | What it shows |
| --- | --- |
| Bell State (2Q Entanglement) | The circuit from this tour. |
| QAOA MaxCut 4Q | An optimisation circuit on a noisy chip, with SWAPs inserted by routing. |
| VQE H₂ Ground State | A chemistry circuit with error mitigation (ZNE) switched on. |
| 5-Qubit GHZ Drift Test | Five entangled qubits on the drifting chip. |
| Quantum Teleportation | Mid-circuit measurement and `if` corrections (a *dynamic* circuit). |
| Grover 3Q Search | A search that boosts the probability of the marked answer, 101. |

## Where next

- [Studio](/docs/020_Using_Studio) - every control in the editor and settings panel.
- [Reading your results](/docs/030_Reading_Results) - charts, cards and the circuit diagram.
- [Pre-Flight checks](/docs/040_PreFlight_Checks) - how the verdict is reached.
