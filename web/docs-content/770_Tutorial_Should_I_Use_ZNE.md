---
title: 7 · Should I use ZNE?
group: Tutorials
order: 70
summary: Use zero-noise extrapolation to correct a noisy VQE energy, and let Pre-Flight tell you when it helps and when it hurts.
---
# Tutorial 7: Should I use ZNE?

Noise pushes measured values away from the truth. *Zero-noise extrapolation* (ZNE) is a popular fix that needs no extra hardware: run the circuit at *more* noise on purpose, see how the result changes, and extrapolate back to zero noise. But ZNE is not free, and with too few shots it makes results worse. This tutorial shows both sides and how Pre-Flight tells them apart.

**You will learn to:**

1. explain how ZNE amplifies noise and extrapolates it away;
2. read the **ZNE fit** chart and the mitigated vs. raw energy;
3. understand the bias-versus-variance trade-off;
4. use Pre-Flight's **ZNE Help-vs-Harm** panel to decide whether to use ZNE.

## How ZNE works

![Zero-noise extrapolation: run the circuit as written and with folded gates at higher noise, fit a curve through the results, and read it off at zero noise.](diagram:zne-extrapolation)

QVM amplifies noise by *unitary folding*: each gate $G$ is replaced by $G\,G^\dagger G$. In a perfect world that does nothing, because $G^\dagger G = I$. On real hardware it runs three times as many gates and so roughly triples the noise. Measuring at noise ×1, ×2 and ×3 and fitting a curve lets you estimate the ×0 value no real chip can reach.

## Correct a noisy VQE energy

This is the hydrogen-molecule circuit from [Tutorial 5](/docs/750_Tutorial_VQE_Ground_State), on the noisy chip `fake_5q_bowtie`, with ZNE switched on and 2,000 shots:

```qasm device=fake_5q_bowtie engine=density_matrix observable=II:-1.052373,IZ:0.397937,ZI:-0.397937,ZZ:-0.011280,XX:0.180931 zne=on shots=2000
OPENQASM 3.0;
include "stdgates.inc";
qubit[2] q;
bit[2] c;

// Hartree-Fock start |01>, then one tunable rotation
x q[0];
ry(-0.223) q[1];
cx q[1], q[0];
```

The **Expectation ⟨H⟩** card now shows two numbers:

| | Energy (Ha) | Error vs. exact (−1.8573) |
| --- | --- | --- |
| Raw noisy value | −1.8157 | 0.0416 too high |
| ZNE-mitigated value | **−1.8579** | 0.0006 too low |

The **Zero-Noise Extrapolation (ZNE) Fit** chart below the circuit shows the three measured points, at noise ×1, ×2 and ×3 (−1.8486, −1.8483 and −1.8316 Ha), and the fitted exponential curve that is read off at zero noise. A dashed line marks the noise-free value of the same circuit, **−1.8573 Ha**, so you can see how close the extrapolation lands. These points are already corrected for readout errors, because **Readout REM** is on by default, which is why the ×1 point is lower than the raw value.

The chart's x-axis reads λ = 1.00, 1.17 and 3.00, not 1, 2 and 3. Folding can only repeat whole gates, and this circuit has just three of them, so "fold half the gates" for ×2 adds less noise than asked for. QVM reports the noise scale each folded circuit actually reached and fits the curve to those values.

> [!NOTE]
> QVM computes these noisy values exactly, so the chart shows no shot-to-shot scatter. On real hardware each point carries shot noise, and that is exactly what decides whether ZNE is worth it.

## The catch: bias versus variance

Extrapolating amplifies uncertainty. A line through three wobbly points wobbles even more at the far end. So ZNE trades a smaller **bias** (systematic error) for a larger **variance** (random error):

- With **many shots**, each point is precise and removing bias wins.
- With **few shots**, the extra variance can be larger than the bias you removed, and the "mitigated" answer is worse than doing nothing.

## Ask Pre-Flight

Pre-Flight's **ZNE Help-vs-Harm & Neyman Shot Budget** panel predicts the total error (RMSE) with and without ZNE for your shot budget.

1. With this circuit loaded (2,000 shots), click **Pre-Flight & Cost Check**. The panel says **"Use readout correction + ZNE"**.
2. In Studio, set **Shots** to **500** and run Pre-Flight again. The panel now says **"Skip ZNE: plain shots win"**, and the verdict card explains: *Skip ZNE at 500 shots (it only pays off from about 648 shots)*.

| Shots | Expected error without ZNE | Expected error with ZNE | Advice |
| --- | --- | --- | --- |
| 500 | 0.0480 | 0.0536 | Skip ZNE |
| 2,000 | 0.0451 | 0.0272 | Use readout correction + ZNE |

The break-even point, about **648 shots**, assumes a *Neyman* split, which gives each noise level the share of shots that reduces the final error most. With an even split you would need about 859. The Neyman split here puts most shots on ×1 and the fewest on ×2, saving **22%** of the shots for the same precision.

You do not have to re-run Pre-Flight for every shot count. Drag the **Shot budget** slider under the panel: it redraws both error curves from 50 to 100,000 shots, and they cross at the 648-shot break-even point. Set it to 500 and the readout shows the first row of the table above (0.0480 without ZNE, 0.0536 with it); set it to 2,000 and it shows the second. It also prices one run at that budget on the vendor picked in Studio.

## Rules of thumb

- Try readout correction (REM) first: it is cheap and often removes much of the bias.
- Use ZNE when you can afford enough shots, and check the break-even point before paying for hardware.
- Mitigation corrects averages, like energies and expectation values. It does not make individual shots more reliable.

## Do it in Python

```python
from qvm.ir import QuantumCircuit
from qvm.mitigation import apply_zne
from qvm.noise import DeviceBackend
from qvm.observable import Hamiltonian
from qvm.simulator import Simulator

h2 = Hamiltonian.from_dict({"II": -1.052373, "IZ": 0.397937, "ZI": -0.397937, "ZZ": -0.011280, "XX": 0.180931})
qc = QuantumCircuit(2)
qc.add_operation("x", [0])
qc.add_operation("ry", [1], [-0.223])
qc.add_operation("cx", [1, 0])

noise = DeviceBackend.fake_5q_bowtie().to_noise_model()
result = apply_zne(qc, h2, Simulator(), noise, extrapolation="exponential", mitigate_readout=True,
                   method="density_matrix", shots=2000, seed=42, return_details=True)
print("raw", round(result.raw_value, 4), "-> mitigated", round(result.mitigated_value, 4))
```

This prints worse numbers than the Workbench (raw −1.7441, mitigated −1.8452). The snippet skips routing, so `q[0]` and `q[1]` sit on the chip's broken P0–P1 link (14% error). The Workbench routes the circuit onto better links first. Even ZNE cannot fully rescue a circuit placed on a bad link, which is one more reason to run Pre-Flight.

**Back to:** [Pre-Flight checks](/docs/040_PreFlight_Checks) for the full panel reference.
