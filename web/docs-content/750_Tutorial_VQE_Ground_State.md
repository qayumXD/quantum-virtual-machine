---
title: 5 · VQE ground state
group: Tutorials
order: 50
summary: Find the ground-state energy of the hydrogen molecule by tuning one angle, then see how noise shifts the answer.
---
# Tutorial 5: VQE ground state

The *Variational Quantum Eigensolver* (VQE) estimates the lowest energy of a molecule, its *ground state*, which is what chemists need to predict how it bonds and reacts. A quantum computer prepares trial states and measures their energy; a classical computer adjusts the trial until the energy stops dropping. In this tutorial you will play the classical part yourself for the hydrogen molecule H₂.

**You will learn to:**

1. write a molecule's energy as a Pauli observable;
2. read the energy of a trial state from the **Expectation ⟨H⟩** card;
3. tune a circuit parameter to minimise that energy;
4. see how hardware noise biases the result.

## How VQE works

![VQE loop: a classical optimiser picks an angle θ, the quantum circuit prepares a trial state, its energy is measured, and the loop repeats until the energy stops dropping.](diagram:vqe-loop)

The *variational principle* guarantees that no trial state can have an energy below the true ground state. So the lowest energy you can reach is the best estimate, and getting lower always means getting closer.

## The hydrogen molecule on two qubits

At its usual bond length, the electronic energy of H₂ (in the minimal STO-3G basis, reduced to two qubits) is

$$H = -1.052373\,II + 0.397937\,IZ - 0.397937\,ZI - 0.011280\,ZZ + 0.180931\,XX$$

in Hartree (Ha). Each term is a Pauli string over the two qubits; this is exactly what goes into Studio's **Pauli Observable JSON**.

The trial circuit starts from the *Hartree-Fock* state $|01\rangle$ (`x q[0]`), the simple chemistry guess, and mixes in $|10\rangle$ by an amount set by one angle $\theta$:

```qasm observable=II:-1.052373,IZ:0.397937,ZI:-0.397937,ZZ:-0.011280,XX:0.180931
OPENQASM 3.0;
include "stdgates.inc";
qubit[2] q;
bit[2] c;

// Hartree-Fock start |01>, then one tunable rotation
x q[0];
ry(-0.223) q[1];
cx q[1], q[0];
```

The **Expectation ⟨H⟩** card shows **−1.8573** Ha. The chart shows the state is mostly $|01\rangle$ (98.8%) with a little $|10\rangle$ (1.2%): electrons spend a small part of their time in the higher orbital, and that lowers the energy.

## Be the optimiser

Change the angle in `ry(...)` and run again (`Ctrl+Enter`). Here is what you should find:

| θ | Energy ⟨H⟩ (Ha) |
| --- | --- |
| 0 (Hartree-Fock only) | −1.8370 |
| −0.1 | −1.8511 |
| −0.223 | **−1.8573** |
| −0.3 | −1.8549 |
| −0.5 | −1.8263 |
| +0.223 | −1.7772 |

The energy is lowest near θ = −0.223, and −1.8573 Ha matches the exact ground-state energy of this Hamiltonian to four decimals. Notice two things:

- Hartree-Fock alone (θ = 0) misses about **0.020 Ha**. That gap is the *correlation energy*, and capturing it is the whole point of VQE.
- The sign of θ matters: +0.223 gives a much *higher* energy, because it mixes in $|10\rangle$ with the wrong phase.

## Add noise

Real hardware shifts the measured energy. This example runs the same circuit on `fake_5q_bowtie` with the noisy density-matrix engine:

```qasm device=fake_5q_bowtie engine=density_matrix observable=II:-1.052373,IZ:0.397937,ZI:-0.397937,ZZ:-0.011280,XX:0.180931
OPENQASM 3.0;
include "stdgates.inc";
qubit[2] q;
bit[2] c;

// Hartree-Fock start |01>, then one tunable rotation
x q[0];
ry(-0.223) q[1];
cx q[1], q[0];
```

The energy rises to **−1.8157** Ha, about **0.042 Ha too high**. That is twice the correlation energy you were trying to capture: noise can wipe out the very effect VQE is meant to measure. [Tutorial 7: Should I use ZNE?](/docs/770_Tutorial_Should_I_Use_ZNE) shows how error mitigation pulls the estimate back.

## Do it in Python

```python
from qvm.ir import QuantumCircuit
from qvm.observable import Hamiltonian
from qvm.simulator import Simulator
import numpy as np

h2 = Hamiltonian.from_dict({"II": -1.052373, "IZ": 0.397937, "ZI": -0.397937, "ZZ": -0.011280, "XX": 0.180931})

def energy(theta):
    qc = QuantumCircuit(2)
    qc.add_operation("x", [0])
    qc.add_operation("ry", [1], [theta])
    qc.add_operation("cx", [1, 0])
    return Simulator().expectation_value(qc, h2)

thetas = np.linspace(-0.6, 0.2, 81)
best = min(thetas, key=energy)
print(f"best theta = {best:.2f}, energy = {energy(best):.4f} Ha")   # about -0.22 and -1.8573
```

**Next:** [Tutorial 6: Your first Pre-Flight](/docs/760_Tutorial_First_PreFlight).
