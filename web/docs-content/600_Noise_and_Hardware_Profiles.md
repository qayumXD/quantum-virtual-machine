---
title: Noise, drift and chip profiles
group: Concepts
order: 60
summary: How QVM models gate and readout errors, how calibrations drift and spike, what ESP estimates, and what each simulated chip is like.
---
# Noise, drift and chip profiles

Real quantum chips make mistakes: every gate is slightly off, measurements are sometimes misread, and the error rates themselves change between calibrations. QVM models all three, so you can see what they would do to your circuit before running it on hardware.

## Three kinds of error

| Error | What happens | How QVM models it |
| --- | --- | --- |
| **One-qubit gate error** | After a gate, the qubit is randomly disturbed | A *depolarizing* channel: with probability $p$ the qubit's state is scrambled |
| **Two-qubit gate error** | After a CX, CZ or SWAP, both qubits are disturbed | A two-qubit depolarizing channel with the error rate of *that specific link* |
| **Readout error** | A 0 is recorded as 1, or the other way round | A 2×2 *confusion matrix* per qubit, applied to the recorded bits |

Each error is a *Kraus channel*, $\rho \to \sum_i K_i \rho K_i^\dagger$: a precise mathematical recipe for "what can go wrong, and how often". The density-matrix engine applies it exactly. The statevector engine picks one outcome at random per gate (see [Simulators](/docs/500_Exact_Statevector_Simulation)). The noise library also has amplitude damping, phase damping and thermal relaxation; the first two are available in Studio as **Custom Manual Noise Channels** when **Device Profile** is Ideal.

Errors attach to one- and two-qubit gates, so every bigger gate is broken down first: a Toffoli becomes six CX gates, and each picks up its link's error.

## The simulated chips

| Chip | Qubits | Layout | Two-qubit error per link | Readout error | Drift |
| --- | --- | --- | --- | --- | --- |
| `fake_5q` | 5 | line | 1.0% everywhere | 1.5–2.5% | none |
| `fake_5q_drifting` | 5 | bow-tie | 0.8%, P0–P1 1.85% | 1.5–2.5% | yes; P0–P1 can spike |
| `fake_5q_bowtie` | 5 | bow-tie | 1.0%, P0–P1 **14%** | 2.0% | yes |
| `fake_4q_ring` | 4 | ring | 1.0%, P0–P1 **14%** | 2.0% | yes |
| `fake_7q_hetero` | 7 | T-shape | 0.8–4%, P1–P4 **12%** | 1.8–2.5% | yes; P1–P4 can spike |
| `fake_7q` | 7 | T-shape | 1.2% everywhere | 1.8–2.5% | none |
| `qiskit_generic_5q_v2` | 5 | line | 0.08–0.39% | 0–0.3% | yes |
| `heavy_hex_7q_drift` | 7 | heavy-hex patch | 0.8–1.2% | 1.5–3.2% | yes; P1–P2 can spike |

One-qubit gate errors are much smaller, between 0.01% and 0.1%. `qiskit_generic_5q_v2` is copied from Qiskit's generic test backend; `heavy_hex_7q_drift` is a synthetic profile in the same file format, so you can replace it with a real device's calibration snapshot.

## Calibration drift

Error rates are measured during calibration and then wander until the next one. QVM's drift model, used by Pre-Flight and Router A/B Compare, draws a fresh "what the chip might look like now" for every drift draw:

- **Slow wandering.** Each link's error is drawn from a bell curve around its calibrated value $\mu$, with spread $\sigma\sqrt{\Delta t}$, which grows with **Calibration Age** $\Delta t$ in hours.
- **Sudden spikes.** Some links have a *two-level-system (TLS) defect*, a tiny flaw in the chip material that occasionally couples to the qubit. On those links, each draw has a chance of a spike. On `fake_5q_drifting`, P0–P1 spikes to **14%** error with probability **10%** once the calibration is at least an hour old, and otherwise sits at a calm 0.5%.

That is why the *average* error of a link can look harmless while its *worst case* is not, and why Pre-Flight judges circuits by their 5th-percentile (worst-case) fidelity. [Routing and SWAPs](/docs/400_Transpilation_and_Routing) shows how Risk-FSABRE uses $\sigma$ to steer away from such links.

To see both effects at once, drag **Time since calibration Δt** under the coupling map in Pre-Flight mode: link labels grow by $\kappa\sigma\sqrt{\Delta t}$ and defect-prone links show their spike chance. You can also add a defect yourself by clicking a link (see [Pre-Flight checks](/docs/040_PreFlight_Checks)).

## ESP: a quick reliability estimate

The **ESP Reliability** card shows the *estimated success probability*: the chance that no error happens at all while the circuit runs. It is the product of the success chances of every step:

$$\text{ESP} = \prod_{\text{1q gates}} (1-p_1) \times \prod_{\text{2q gates}} (1-\varepsilon_{\text{link}}) \times \prod_{\text{SWAPs}} (1-\varepsilon_{\text{link}})^3 \times \prod_{\text{measured qubits}} (1-r_q)$$

ESP is fast and easy to explain, and Pre-Flight uses it for large circuits. But it is only an estimate: some errors cancel or do not affect the answer, so the exact density-matrix fidelity is usually somewhat higher. Pre-Flight checks ESP against the exact value whenever the chip has seven qubits or fewer and the circuit has no mid-circuit measurements.
