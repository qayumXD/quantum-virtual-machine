---
title: Routing and SWAPs
group: Concepts
order: 40
summary: How QVM places your qubits on a chip, when it adds SWAP gates, and how the five routing strategies decide.
---
# Routing and SWAPs

On a real chip, a two-qubit gate can only act on qubits joined by a physical link (a *coupler*). The map of those links is the chip's *coupling map*, which Pre-Flight draws. *Routing* (also called transpiling) turns your circuit into one the chip can actually run. It happens whenever you pick a chip in **Device Profile** with **Transpile to Topology** on.

## Two jobs: placement and SWAPs

1. **Placement.** Choose which chip qubit (P0, P1, …) holds each of your qubits (`q[0]`, `q[1]`, …). Good placement puts qubits that interact a lot on good links next to each other.
2. **SWAPs.** When a gate needs two qubits that are not linked, insert SWAP gates to move one next to the other. A SWAP is three CX gates, so it triples the noise of a single link. Fewer and better-placed SWAPs mean a more reliable circuit.

After routing, a qubit may sit somewhere else than where it started. QVM records the final placement and uses it to translate results back to your own qubit names, which is the **Logical** view of the chart. Turn on **Restore Identity Map** to add SWAPs at the end that move every qubit back. That is rarely needed, and it costs extra gates.

Gates on three or more qubits are first broken into one- and two-qubit gates (see [From text to circuit](/docs/200_OpenQASM3_Parsing_and_AST)), so every gate that reaches the router fits on a single link.

## How QVM scores a route

Each link has a calibrated error rate $\mu$ and, on chips that drift, an uncertainty $\sigma$. QVM's fidelity-aware routers use an *effective* error that grows with how stale the calibration is:

$$\varepsilon_{\text{eff}} = \mu + \kappa\,\sigma\,\sqrt{\Delta t}$$

Here $\Delta t$ is **Calibration Age** (hours) and $\kappa$ is **Risk Multiplier** (default 2). A route is scored by adding up $-\ln(1-\varepsilon_{\text{eff}})$ over its two-qubit gates, with each SWAP counted as three CX. The lowest total is the route most likely to run without error.

### A worked example: why Risk-FSABRE avoids P0–P1

On `fake_5q_drifting`, the link P0–P1 has $\mu = 1.85\%$ but a large $\sigma = 4.05\%$: it is usually fine, but it occasionally jumps when a defect appears. The other links have $\mu = 0.8\%$ and $\sigma = 0.2\%$.

| Router setting | P0–P1 counts as | A typical link counts as |
| --- | --- | --- |
| Today's calibration only (F-SABRE: $\kappa = 0$) | 1.85% | 0.8% |
| Drift-aware, 1 hour old ($\kappa = 2$, $\Delta t = 1$) | **9.95%** | 1.2% |
| Drift-aware, 4 hours old ($\kappa = 2$, $\Delta t = 4$) | **18.05%** | 1.6% |

With today's calibration only, one CX on P0–P1 still looks cheaper than a detour with an extra SWAP. Once drift is priced in, P0–P1 looks about eight times worse than a typical link, so Risk-FSABRE routes around it. [Pre-Flight checks](/docs/040_PreFlight_Checks) shows that this pays off in the worst case.

## The five strategies

| Strategy | Placement | How it picks SWAPs | Best for |
| --- | --- | --- | --- |
| **Greedy (BFS)** | Your qubit *i* on chip qubit *i* | For each gate, moves one qubit along the shortest path, runs the gate, then moves it back | A simple, predictable baseline; uses the most SWAPs |
| **SABRE (Hop Count)** | Your qubit *i* on chip qubit *i* | Looks ahead at the next gates and picks SWAPs that shorten the total distance | Few SWAPs when all links are equally good |
| **F-SABRE (Static Fidelity)** | Tries the most promising placements | Picks the path with the best fidelity under today's calibration | Chips with uneven but stable links |
| **Risk-FSABRE (Drift-Aware)** | Tries the most promising placements | Same, but with the drift-adjusted error above | Real hardware, where calibrations age; the default |
| **ZNE-Aware** | Tries candidate placements | Picks the placement with the smallest predicted error *after* zero-noise extrapolation | Circuits you will run with ZNE |

## See it for yourself

This four-qubit ring needs `q[3]` and `q[0]` to interact, but on the five-qubit *line* `fake_5q` they are not neighbours. Routing has to insert SWAPs:

```qasm device=fake_5q engine=density_matrix routing=sabre
OPENQASM 3.0;
qubit[4] q;
bit[4] c;

// A ring of interactions on a chip whose qubits form a line
h q[0]; h q[1]; h q[2]; h q[3];
cx q[0], q[1];
cx q[1], q[2];
cx q[2], q[3];
cx q[3], q[0];
```

Open it in Studio and look at the **Circuit Diagram** in **Physical (Routed)** view: SWAPs are the amber boxes, and the **Routing Overhead** card says how many were added. Then change **Routing Strategy** to Greedy, and to Risk-FSABRE, and run again to compare. For a fair, statistical comparison on drifting chips, use **Router A/B Compare** in Pre-Flight mode.
