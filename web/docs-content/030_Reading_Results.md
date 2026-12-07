---
title: Reading your results
group: Use the Workbench
order: 20
summary: The four result cards, the probability chart, bit order, logical vs. physical qubits and the circuit diagram.
---
# Reading your results

After every run, the right-hand side of **Studio** shows four cards, a chart of outcomes and a drawing of the circuit that actually ran. This page explains each of them, using the Bell state from [Getting started](/docs/010_Getting_Started) as the example.

## The four cards

| Card | What it tells you |
| --- | --- |
| **ESP Reliability** | *Estimated success probability*: the chance the whole circuit runs without a single gate or readout error on the chosen chip. It only exists for noisy runs, so ideal runs show **N/A**. The small line underneath names the chip and how old its calibration is. |
| **Expectation ⟨H⟩** | The average value of the observable you set in **Pauli Observable JSON**. For the Bell state and `{"ZZ": 1.0}` it is 1.0000 when ideal, because both qubits always agree. With ZNE on, it shows the mitigated value and the raw value underneath. |
| **Routing Overhead** | Two-qubit CX gates in your circuit → CX gates after fitting it to the chip, plus how many SWAPs were inserted. Fewer is better: every SWAP costs three CX gates. |
| **Cloud QPU Equiv.** | What this run would cost on the cloud QPU picked in **Target Cloud QPU Vendor**, from the vendor's published price formula. It is an estimate; you are not charged anything. |

## The outcome chart

The chart titled *Quantum State & Measurement Distribution* has two switches.

**Analytical Probs / Sampled Counts.** *Analytical* shows the exact probability of every outcome, computed from the quantum state. *Sampled* shows what you would actually record: how many of your shots gave each result. Sampled counts wobble around the exact probabilities, the same way 1,000 coin flips rarely give exactly 500 heads.

**Logical / Physical.** *Logical* shows outcomes over your own qubits. *Physical* shows them over every qubit of the chip, including ones your circuit never touched. **Physical** is greyed out when the two views would be identical, for example on an ideal run.

### Reading the labels

Outcome labels list the highest-numbered qubit first, so **the rightmost bit is `q[0]`**. A circuit with only `x q[0];` on two qubits gives **|01⟩**: `q[1]` is 0 and `q[0]` is 1. Both chart views use this order, so an outcome keeps its label when you switch between them.

Strictly, **Sampled Counts** report your *classical bits*, with the rightmost character being `c[0]`, because that is what a real device records. When you measure `q[i]` into `c[i]`, as every example in these docs does, the two orders are the same.

```qasm
OPENQASM 3.0;
qubit[2] q;
bit[2] c;

// Flip only q[0]; the chart shows |01⟩ (rightmost bit = q[0])
x q[0];

c[0] = measure q[0];
c[1] = measure q[1];
```

### The badge next to the title

- **Ideal · exact** - a noiseless run; the probabilities are exact.
- **Ideal · 256-run average** - a noiseless run of a circuit that measures part-way through and reacts to the result (a *dynamic* circuit, like teleportation). Each run can end differently, so QVM averages many runs. Expect small wobbles of a percent or so.
- **Noisy · fake_5q_drifting** (or another chip) - the run included that chip's errors.

### Small outcomes

Outcomes below 0.5% each are grouped into one line under the chart, for example *+22 other states below 0.5% each (0.3% total)*, so a noisy run does not drown in tiny bars. Nothing is hidden: the line tells you how much probability those states hold together.

### Ideal ↔ noisy in one click

Under the chart, **Add realistic noise** re-runs the same circuit on a simulated chip (`fake_5q_drifting` for up to five qubits, a seven-qubit chip for six or seven). **Back to ideal** returns to the noiseless simulator. Comparing the two is the quickest way to see what hardware errors would do to your circuit.

## Logical and physical qubits

A chip only connects certain pairs of qubits. Before running on a chip, QVM *places* each of your qubits on one of the chip's qubits and, if two qubits that must interact are not connected, inserts SWAP gates to bring them together.

![Placement of the noisy Bell state on fake_5q_drifting: q[0] runs on P0 and q[1] on P2; P1, P3 and P4 are not used.](diagram:logical-physical)

The **Logical** view of the chart adds up the physical results so they are reported in your own qubit names again; qubits the circuit never used are left out. That is why the noisy Bell state still shows four bars, not 32.

## The circuit diagram

The **Circuit Diagram** panel has two views:

- **Logical (Input)** - your circuit as you wrote it, with wires `q[0]`, `q[1]`, ….
- **Physical (Routed)** - the circuit that actually ran on the chip. Each wire is a chip qubit `P0`, `P1`, …; a tag such as `· q1` shows which of your qubits it carries at the end. Unused chip qubits are drawn faint and dashed.

In the diagram, **amber boxes with an ×** are SWAPs added by routing, boxes with a number underneath are rotation gates with their angle, and a small `if c[1]=1` label marks a gate that only runs when a classical bit has that value.

## Step through a circuit

The outcome chart only shows the end result. **Step through**, above the circuit diagram, shows what happens on the way: the state after every column of the diagram, on the ideal simulator.

- Drag the slider, use the arrow keys on it, or press **Prev** / **Next**. A line on the diagram marks where you are; the columns to its left have been applied.
- **Amplitudes** shows every basis state: bar height is the probability, colour is the phase (the angle of the complex amplitude), and the list underneath gives the exact numbers.
- **Each qubit on its own** draws one *Bloch sphere* per qubit. Straight up is $|0\rangle$, straight down is $|1\rangle$, and points on the equator are equal mixes that differ only in phase. The arrow's length tells you whether the qubit has a state of its own: length 1 means yes, shorter means it is entangled with the others, and 0 means it carries no information by itself.

For the Bell circuit that opens the Workbench, `q[0]`'s arrow swings from straight up to the equator after the `h` (x = 1.00), and after the `cx` both arrows shrink to length **0.00**, although the amplitudes are still a clean 50/50 between |00⟩ and |11⟩.

Step-through works on circuits of up to 6 qubits and 200 columns, without mid-circuit measurements or classical conditions. Measurements at the end are drawn but not applied, so the last step is the state just before you measure. Editing the circuit closes it.

## Other things you may see

- **Classical Memory** (under the chart) - the classical bits after one example run, for example `c=[1,0]` meaning `c[0]=1` and `c[1]=0`.
- **Zero-Noise Extrapolation (ZNE) Fit** - appears when ZNE is switched on for a noisy run with an observable. It plots the measured value at each amplified noise level, the fitted curve (the same model that produced the mitigated value) extrapolated back to zero noise, and a dashed line at the noise-free value the extrapolation is trying to reach. The caption says how far the λ = 1 point and the zero-noise estimate are from that noise-free value.
- **Warnings** - an amber list above the cards, for example when a circuit cannot be exported to OpenQASM 2.
