---
title: 1 · Circuit basics
group: Tutorials
order: 10
summary: One qubit, three gates and a measurement - superposition, bit flips and rotations in the Workbench.
---
# Tutorial 1: Circuit basics

In this tutorial you will put a single qubit through three gates and read the results in the Workbench. It takes about ten minutes, and every example has an **Open in Studio & run** button that loads and runs it for you.

**You will learn to:**

1. describe a qubit with two *amplitudes* and turn them into measurement probabilities;
2. use the `h`, `x` and `ry` gates;
3. tell exact probabilities apart from sampled shot counts;
4. read the **Expectation ⟨H⟩** card.

## A qubit in one paragraph

A classical bit is 0 or 1. A qubit is a mix of both, written

$$|\psi\rangle = \alpha|0\rangle + \beta|1\rangle, \qquad |\alpha|^2 + |\beta|^2 = 1.$$

The numbers $\alpha$ and $\beta$ are *amplitudes*. When you measure, you get 0 with probability $|\alpha|^2$ and 1 with probability $|\beta|^2$, and the qubit is left in the state you saw. Gates are what change the amplitudes before you measure.

## Step 1: Superposition with `h`

The Hadamard gate turns $|0\rangle$ into an equal mix: $H|0\rangle = (|0\rangle + |1\rangle)/\sqrt{2}$, so each outcome has probability $1/2$.

```qasm
OPENQASM 3.0;
qubit[1] q;
bit[1] c;

h q[0];

c[0] = measure q[0];
```

Run it. The chart shows **50.0% for |0⟩ and 50.0% for |1⟩**, and the badge says **Ideal · exact**: these are the exact probabilities.

Now click **Sampled Counts**. With 1,000 shots and seed 42 you get **503 × |0⟩ and 497 × |1⟩**. A real quantum computer only ever gives you counts like these. They wobble around the exact probabilities, just as 1,000 coin flips rarely give exactly 500 heads.

## Step 2: A bit flip with `x`

The `x` gate swaps the amplitudes of $|0\rangle$ and $|1\rangle$: it is the quantum NOT gate.

```qasm
OPENQASM 3.0;
qubit[1] q;
bit[1] c;

x q[0];

c[0] = measure q[0];
```

The chart shows **100.0% for |1⟩**, and every one of the 1,000 shots reads 1. No superposition here, so there is no randomness either.

## Step 3: Any mix you like with `ry`

The rotation $R_y(\theta)$ tips the qubit part of the way from $|0\rangle$ towards $|1\rangle$:

$$R_y(\theta)|0\rangle = \cos\tfrac{\theta}{2}|0\rangle + \sin\tfrac{\theta}{2}|1\rangle, \qquad P(1) = \sin^2\tfrac{\theta}{2}.$$

With $\theta = \pi/3$ you expect $P(1) = \sin^2(\pi/6) = 1/4$. This example also sets the observable to `Z`, which is +1 for outcome 0 and −1 for outcome 1.

```qasm observable=Z
OPENQASM 3.0;
qubit[1] q;
bit[1] c;

ry(pi/3) q[0];

c[0] = measure q[0];
```

The chart shows **75.0% for |0⟩ and 25.0% for |1⟩**, and the sampled counts are **743 × |0⟩ and 257 × |1⟩**. The **Expectation ⟨H⟩** card shows **0.5000**: the average of +1 and −1 weighted by 75% and 25%, that is $0.75 - 0.25$.

## Try it yourself

Edit the angle in the editor and press **Run Simulation** (`Ctrl+Enter`):

- `ry(pi/2) q[0];` - an equal mix again, like `h`.
- `ry(pi) q[0];` - all the way to $|1\rangle$, like `x`.
- `ry(2*pi/3) q[0];` - predict the probabilities before you run it.

Press **Step through** above the circuit diagram to watch the qubit move on its Bloch sphere: `ry` tilts the arrow from $|0\rangle$ (straight up) towards $|1\rangle$ by the angle you give it. For `ry(2*pi/3)` it stops at **z = −0.50**, halfway between the equator and the bottom, which is why $|1\rangle$ now wins 75% to 25%. See [Reading your results](/docs/030_Reading_Results) for what else the step-through view shows.

Then click **Add realistic noise** under the chart. Even a one-gate circuit picks up a little error on a real chip.

## Do it in Python

The same circuit can be built and run from Python with QVM's own library:

```python
from qvm.ir import QuantumCircuit
from qvm.simulator import Simulator
import numpy as np

qc = QuantumCircuit(1)
qc.add_classical_register("c", 1)
qc.add_operation("ry", [0], [np.pi / 3])
qc.add_operation("measure", [0], target_bit=("c", 0))

sim = Simulator()
state, _ = sim.simulate(qc)
print("P(0), P(1):", np.round(np.abs(state) ** 2, 3))   # [0.75 0.25]
print("1000 shots:", sim.sample(qc, shots=1000, seed=42))
```

**Next:** [Tutorial 2: Entanglement and Bell states](/docs/720_Tutorial_Quantum_Entanglement).
