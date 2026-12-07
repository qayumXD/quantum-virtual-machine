# QVM Pre-Flight report

Generated 2026-12-07 12:00 UTC with QVM 0.5.1. Every number below comes from simulated chips, not live hardware.

[Open this circuit in QVM](https://qvm.example.app/#s=zABC)

## Verdict

**GO · QPU Ready** on `fake_5q_drifting`: worst-case fidelity (p5) **98.5%**, 95% range 98.2–98.6%.

- Statistically tied with `fake_5q`, `fake_7q_hetero` (overlapping 95% ranges).
- Error mitigation: Use readout correction + ZNE.
- One run on AWS Braket IQM Garnet: $1.75.

## Inputs

| Setting | Value |
| --- | --- |
| Shots | 1,000 |
| Observable | `{"IZZ":1,"ZZI":1}` |
| Calibration age Δt | 1.0 h |
| Drift risk κ | 2.0 |
| Drift draws | 25 (auto) |
| Injected fault | link P0–P1 on `fake_5q_drifting` at 14.0% two-qubit error |

## Circuit

```qasm
OPENQASM 3.0;
qubit[3] q;
bit[3] c;

// GHZ state
h q[0];
cx q[0], q[1];
cx q[1], q[2];
```

## Chips

| Chip | CX (SABRE → Risk-FSABRE) | p5, SABRE | p5, Risk-FSABRE | 95% range | Check | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| fake_5q | 2 → 2 | 98.3% | 98.3% | 98.3–98.3% | DM 98.3% | GO (tie) |
| fake_5q_drifting | 2 → 2 | 88.8% | 98.5% | 98.2–98.6% | DM 98.7% | GO (best, fault) |
| fake_4q_ring | 2 → 2 | 82.5% | 97.9% | 97.9–98.2% | DM 98.4% | GO |
| fake_7q_hetero | 2 → 2 | 98.0% | 98.0% | 98.0–98.2% | DM 98.4% · cal-ESP | GO (tie) |

## Error mitigation (ZNE)

**Use readout correction + ZNE** at 1,000 shots.

| | Expected error (RMSE) |
| --- | --- |
| Without ZNE | 0.1910 |
| With ZNE, even split | 0.1047 |
| With ZNE, Neyman split | 0.0929 |

ZNE pays off from about **204 shots** with a Neyman split (203 to 206 if ZNE's leftover bias is 25% smaller or larger), or 270 with an even split.

Neyman split of the shots: λ=1: 571 · λ=2: 143 · λ=3: 286.

## Cost of one run

List prices from QVM's offline catalog, verified 2026-12-01. 1,000 shots.

| Vendor | Device | One run | Basis | Saved by a Neyman split with ZNE |
| --- | --- | --- | --- | --- |
| AWS Braket | Rigetti Ankaa / Cepheus | $0.73 | exact formula | $0.09 |
| AWS Braket | IQM Garnet | $1.75 | exact formula | $0.32 |
| AWS Braket | IonQ Forte / Forte Enterprise | $80.30 | exact formula | $17.76 |
| Azure Quantum | Quantinuum H-Series (H1 / H2) | $190.00 | exact formula | $39.96 |
| Azure Quantum | IonQ Aria (PAYG) | $12.42 | exact formula | $0.00 |
| IBM Quantum | IBM Heron / Eagle (PAYG) | ≈$1.12 ($0.64–$2.08) | estimated runtime | $0.13 |

## How to read this

- Fidelities come from QVM's simulated chips (built-in calibration snapshots), not from live hardware.
- **p5** is the 5th percentile over the drift draws: in 95% of the simulated calibrations, fidelity was at least this high. The 95% range is a bootstrap confidence interval on that number.
- **GO** needs p5 of at least 75%, **CAUTION** 70% to 75%, **BLOCK** is below 70%.
- **DM** means fidelity was checked with an exact density-matrix simulation; **ESP** is a fast estimate.
- ZNE errors are model predictions for this circuit at this shot count, not measurements.
