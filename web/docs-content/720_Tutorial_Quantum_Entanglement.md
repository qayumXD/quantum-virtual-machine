---
title: 2 · Entanglement and Bell states
group: Tutorials
order: 20
summary: Build a Bell state, measure perfect correlations with the ZZ observable, and see what noise does to them.
---
# Tutorial 2: Entanglement and Bell states

Two qubits are *entangled* when you cannot describe them one at a time: measuring one tells you something about the other. In this tutorial you will build the simplest entangled state, measure how strongly the two qubits agree, and compare it with qubits that are random but *not* entangled.

**You will learn to:**

1. build a Bell state with `h` and `cx`;
2. use the `ZZ` observable to measure correlation between two qubits;
3. tell entanglement apart from independent randomness;
4. see how hardware noise weakens entanglement.

## The Bell state

Start with both qubits in $|0\rangle$. A Hadamard on `q[0]` makes it an equal mix; a controlled-NOT (`cx`) then flips `q[1]` exactly when `q[0]` is 1. Step by step (first `h`, then `cx`):

$$|00\rangle \to \frac{|00\rangle + |01\rangle}{\sqrt{2}} \to \frac{|00\rangle + |11\rangle}{\sqrt{2}} = |\Phi^+\rangle.$$

(Labels list the highest qubit first, so $|01\rangle$ means `q[1]`=0 and `q[0]`=1.)

```qasm observable=ZZ
OPENQASM 3.0;
include "stdgates.inc";
qubit[2] q;
bit[2] c;

h q[0];
cx q[0], q[1];

c[0] = measure q[0];
c[1] = measure q[1];
```

The chart shows **50.0% for |00⟩ and 50.0% for |11⟩**, and nothing else. Each qubit on its own is a fair coin, but the two coins always land the same way.

The observable `ZZ` is +1 when the qubits agree and −1 when they differ, so its average measures the correlation. The **Expectation ⟨H⟩** card shows **1.0000**: perfect agreement.

Press **Step through** above the circuit diagram and move to the end. After the `h`, `q[0]`'s Bloch arrow lies on the equator; after the `cx`, **both arrows have length 0.00**. Neither qubit has a state of its own any more: everything there is to know is in how the two relate. That is what entanglement looks like from one qubit's point of view.

## Opposite answers: |Ψ+⟩

Add one `x` on `q[1]` at the end and the qubits now always *disagree*:

```qasm observable=ZZ
OPENQASM 3.0;
include "stdgates.inc";
qubit[2] q;
bit[2] c;

h q[0];
cx q[0], q[1];
x q[1];

c[0] = measure q[0];
c[1] = measure q[1];
```

You get **50.0% for |01⟩ and 50.0% for |10⟩**, and ⟨ZZ⟩ = **−1.0000**. Still perfectly correlated, just the other way round.

## Random is not the same as entangled

Here both qubits get their own Hadamard and no `cx`. Each is still a fair coin:

```qasm observable=ZZ
OPENQASM 3.0;
include "stdgates.inc";
qubit[2] q;
bit[2] c;

h q[0];
h q[1];

c[0] = measure q[0];
c[1] = measure q[1];
```

Now all four outcomes appear at **25.0%** each, and ⟨ZZ⟩ = **0.0000**: knowing one qubit tells you nothing about the other. In **Sampled Counts** the 1,000 shots split 263 / 257 / 240 / 240. That correlation, present in the Bell state and absent here, is what entanglement adds.

## What noise does to entanglement

Real chips make mistakes. This example runs the Bell state on the simulated chip `fake_5q_drifting` with the noisy density-matrix engine:

```qasm device=fake_5q_drifting engine=density_matrix observable=ZZ
OPENQASM 3.0;
include "stdgates.inc";
qubit[2] q;
bit[2] c;

h q[0];
cx q[0], q[1];

c[0] = measure q[0];
c[1] = measure q[1];
```

- The "wrong" outcomes appear: about **2.4% each for |01⟩ and |10⟩**, with **47.6%** left for |00⟩ and |11⟩.
- ⟨ZZ⟩ drops from 1.0000 to **0.9047**: the qubits now disagree about 5% of the time.
- **ESP Reliability** says about **95%**: the estimated chance that no gate or readout error happens at all.

Switch the **Circuit Diagram** to **Physical (Routed)**: your two qubits run on the chip's qubits `P0` and `P2`.

## Try it yourself

- Replace `h q[0];` with `ry(pi/3) q[0];` in the first example. The qubits still always agree, but |00⟩ is now three times as likely as |11⟩, and ⟨ZZ⟩ is still 1.0000. Correlation and equal odds are different things.
- Extend the Bell state to three qubits with `cx q[1], q[2];` (and `qubit[3]`, `bit[3]`). This is a *GHZ state*; the **5-Qubit GHZ** preset takes it to five.

## Do it in Python

```python
from qvm.ir import QuantumCircuit
from qvm.observable import Hamiltonian
from qvm.simulator import Simulator
import numpy as np

bell = QuantumCircuit(2)
bell.add_operation("h", [0])
bell.add_operation("cx", [0, 1])

sim = Simulator()
state, _ = sim.simulate(bell)
print("P(00, 01, 10, 11):", np.round(np.abs(state) ** 2, 3))   # [0.5 0.  0.  0.5]
print("<ZZ> =", round(sim.expectation_value(bell, Hamiltonian.from_dict({"ZZ": 1.0})), 4))
```

**Next:** [Tutorial 3: Grover's search](/docs/730_Tutorial_Grovers_Algorithm).
