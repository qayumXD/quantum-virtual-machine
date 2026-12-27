---
title: 6 · Your first Pre-Flight
group: Tutorials
order: 60
summary: Check a 5-qubit GHZ circuit on every simulated chip, break a link on purpose, and compare two routers.
---
# Tutorial 6: Your first Pre-Flight

You have a circuit that works perfectly in the ideal simulator. Before paying for time on a real quantum computer, you want to know three things: *which chip should I use, how badly could calibration drift hurt me, and does the routing method matter?* **Pre-Flight** answers all three. In this tutorial you will run your first check, break a chip on purpose, and compare two routers.

**You will learn to:**

1. run a Pre-Flight check and read the GO / CAUTION / BLOCK verdict;
2. read the worst-case (p5) fidelity and its confidence range;
3. inject a fault and watch drift-aware routing avoid it;
4. use Router A/B Compare to measure how much routing matters.

## Step 1: Load the circuit

A *GHZ state* entangles all five qubits so that they always agree. Each `cx` needs its two qubits to be connected on the chip, so the chip's layout matters.

```qasm
OPENQASM 3.0;
qubit[5] q;
bit[5] c;

// 5-qubit GHZ state: all five qubits agree
h q[0];
cx q[0], q[1];
cx q[1], q[2];
cx q[2], q[3];
cx q[3], q[4];
```

The ideal chart shows **50.0% for |00000⟩ and 50.0% for |11111⟩**.

## Step 2: Run Pre-Flight

Click **Pre-Flight & Cost Check** under the editor. QVM tests the circuit on every built-in chip with at least five qubits: `fake_5q`, `fake_5q_drifting` and `fake_7q_hetero`. The four-qubit ring is skipped because the circuit does not fit.

The verdict card reads **GO on fake_5q — 96.6% worst-case drift fidelity (p5)**. `fake_5q` has its five qubits in a line, exactly the shape of this circuit, so no SWAPs are needed.

Now read the **Multi-Topology Drift Tail Comparison** table:

| Chip | Hop p5 (SABRE) | Risk p5 (Risk-FSABRE) | What it tells you |
| --- | --- | --- | --- |
| `fake_5q` | 96.6% | 96.6% | A perfect fit; both routers agree. |
| `fake_5q_drifting` | 87.5% | 94.8% | Drift-aware routing gains 7.3 points by avoiding the unreliable P0–P1 link. |
| `fake_7q_hetero` | 52.6% | 83.0% | Plain routing needs SWAPs on the 4%-error P2–P3 link; drift-aware routing gains 30.4 points. |

*p5* is the worst case: in 95% of the simulated calibration drifts, fidelity was at least this high. The small **95% CI** under each value shows how precise that worst case is.

## Step 3: Break a link on purpose

Real chips sometimes develop a sudden defect on one link. In Studio the device is still **Ideal**, so the **Interactive Hardware Coupling Map** shows `fake_5q_drifting · preview`: that is the chip a fault will be injected on.

1. Click the link between **P2 and P3** (or Tab to it and press Enter). It turns red at 14% error.
2. Click **Re-run Pre-Flight**.

The `fake_5q_drifting` row now carries a **FAULT** badge. With plain SABRE routing its worst case falls from 87.5% to **75.9%**, because SABRE routes straight through the broken link. Risk-FSABRE stays at **94.6%**, because it places the qubits so the circuit avoids that link. `fake_5q` is still the best chip, since the fault is only on the drifting chip.

Click the link again to clear the fault.

## Step 4: Does routing matter? Compare two routers

Scroll to **Router A/B Compare**. Set **Chip** to `fake_7q_hetero`, keep **Router A** = SABRE and **Router B** = Risk-FSABRE with **200** drift draws, and press **Compare**.

- The verdict reads **"Worst case: Risk-FSABRE is better by 31.5 points"**, with a 95% confidence range of +30.2 to +32.9 points.
- Risk-FSABRE wins **all 200** paired drift draws.
- The two columns show why: SABRE inserts **2 SWAPs** and pushes extra gates through the 4%-error P2–P3 link. Risk-FSABRE lays the five qubits along P0–P1–P4–P5–P6 with **no SWAPs**. Both still cross the weak P1–P4 bridge once, because any five-qubit chain on this T-shaped chip must.
- Both cost the same per run on IQM Garnet ($1.75). The price stays the same, but the results are much better.

## What you just learned

- The best chip is the one whose *layout* fits your circuit, not the one with the most qubits.
- Calibration drift and occasional defects matter as much as average error rates, which is why Pre-Flight judges the worst case.
- Routing is not a detail: on the T-shaped chip it moves the worst case from 52.6% to 83%.

## Do it in Python

```python
from qvm.ir import QuantumCircuit
from qvm.preflight import run_preflight_advisor

ghz = QuantumCircuit(5)
ghz.add_operation("h", [0])
for i in range(4):
    ghz.add_operation("cx", [i, i + 1])

report = run_preflight_advisor(ghz, drift_draws=25, seed=42)
for row in report["topologies"]:
    print(f"{row['topology']:<18} SABRE p5 {row['drift_hop_p5']:.1%}   Risk-FSABRE p5 {row['drift_risk_p5']:.1%}")
print("Best chip:", report["recommended_topology"])
```

**Next:** [Tutorial 7: Should I use ZNE?](/docs/770_Tutorial_Should_I_Use_ZNE)
