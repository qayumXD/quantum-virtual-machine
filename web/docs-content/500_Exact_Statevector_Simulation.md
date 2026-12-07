---
title: Simulators
group: Concepts
order: 50
summary: The three engines (statevector, density matrix and MPS), what each is exact for, how big they go, and how shots and dynamic circuits are handled.
---
# Simulators

QVM has three simulation engines. You pick one under **Engine** in Studio. They differ in what they can represent exactly, and in how fast the cost grows with the number of qubits.

| Engine | Workbench limit | Exact for | Cost grows like |
| --- | --- | --- | --- |
| **Statevector** | 14 qubits | Any ideal circuit | $2^n$ numbers |
| **Density Matrix** | 8 qubits | Noisy circuits, exactly | $4^n$ numbers |
| **MPS Tensor Network** | 24 qubits | Circuits with little entanglement (approximate otherwise) | qubits × bond size² |

## Statevector

A register of $n$ qubits is described by $2^n$ complex *amplitudes*, one per outcome. Each gate is a small matrix applied to the qubits it touches, and the probability of an outcome is the squared size of its amplitude. This is exact, and it is how every ideal result in the Workbench is computed.

The cost doubles with every qubit: 14 qubits means 16,384 amplitudes per step, which is why the Workbench stops there.

**Bit order.** Amplitude number $k$, written in binary, gives the outcome with `q[0]` as the *rightmost* bit. That is why the chart labels list the highest qubit first. See [Reading your results](/docs/030_Reading_Results).

**Noise with the statevector engine.** A statevector cannot hold the "blur" that noise causes. With noise switched on, QVM uses *stochastic trajectories* instead: after each gate it randomly picks one error (or none) with the right probability, so each run is one possible history. Averaging many runs reproduces the noisy result, but only approximately. For exact noisy probabilities on small circuits, use Density Matrix. (On ≤ 8 qubits, QVM quietly switches the *analytical* noisy probabilities to the density-matrix method for you.)

## Density matrix

A density matrix $\rho$ is a $2^n \times 2^n$ table that can describe mixtures, "probably this state, sometimes that one", which is exactly what noise produces. Each noise process is a *Kraus channel*, $\rho \to \sum_i K_i \rho K_i^\dagger$, applied after the gate it belongs to. The result is the exact noisy answer, with no sampling error.

The price is size: $4^n$ numbers, so 8 qubits already needs 65,536 complex entries per step. This is the engine **Add realistic noise** and Pre-Flight use for small circuits.

## MPS tensor network

A *matrix product state* stores the circuit as a chain of small tensors, one per qubit. The links between them have a *bond size* that grows with entanglement. QVM caps the bond size at 16 and keeps only the 16 strongest components when a gate would exceed it. This truncation is what makes 24 qubits feasible, but it is approximate whenever the circuit entangles more than the cap allows.

- Gates between distant qubits are handled by moving states along the chain, which is exact.
- MPS is noise-free in QVM; choosing a noisy chip or noise channels with MPS is refused with a clear message.
- Above 14 qubits the full probability list would be too long, so the Workbench shows **Sampled Counts** only.

## Shots, seeds and counts

**Analytical Probs** are computed from the final state. **Sampled Counts** draw `Shots` random measurement outcomes from it, the way hardware does. The **Seed** fixes the random numbers, so the same run gives the same counts. Counts are keyed by your classical bits, `c[0]` first in the API and rightmost in the chart.

## Dynamic circuits

When a circuit measures part-way through and reacts with `if`, each run can follow a different path, so there is no single final state. QVM then:

- for **Sampled Counts**, re-runs the circuit from scratch for every shot, so each shot takes its own path;
- for **Analytical Probs**, averages the final-state probabilities of many independent runs: 256 for registers up to 14 qubits, fewer for bigger ones. The chart badge says **N-run average**.

With a noise model, each of those runs also draws its own random errors. See [Tutorial 4: Quantum teleportation](/docs/740_Tutorial_Quantum_Teleportation) for a worked example.

## Safety limits

Every run is bounded: at most 24 qubits, 50,000 shots, and a cap on executed operations so a runaway `while` loop cannot hang the server. Exceeding a limit returns a clear error instead of a long wait.
