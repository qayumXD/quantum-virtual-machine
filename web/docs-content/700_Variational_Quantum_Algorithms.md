---
title: Variational algorithms (VQE, QAOA)
group: Concepts
order: 70
summary: How hybrid quantum-classical algorithms work, what QVM provides for VQE and QAOA, and why simulating the loop locally saves QPU money.
---
# Variational algorithms (VQE, QAOA)

Most algorithms that today's noisy hardware can run are *variational*: a short quantum circuit with adjustable angles is run over and over, while a classical optimiser tunes the angles to make a measured quantity as small as possible. QVM supports the two best known, and it can run the whole loop locally before you pay for hardware.

## The loop

1. Choose starting angles $\theta$.
2. Run the circuit and measure the *cost*, the expectation value $\langle H \rangle$ of an observable.
3. Let a classical optimiser propose new angles that should lower the cost.
4. Repeat until the cost stops improving.

Each pass needs a fresh batch of shots on the QPU, and a real run takes dozens to hundreds of passes. That is why **Est. Offload** in Pre-Flight's cost table counts the money saved by debugging the loop on the simulator: set **VQA/Debug Evals** to the number of passes you expect. See [The cost engine](/docs/680_Cost_Engine).

## VQE: lowest energies

The **Variational Quantum Eigensolver** looks for the lowest energy (the *ground state*) of a physical system written as a sum of Pauli terms. The *variational principle* guarantees no trial state goes below the true ground state, so the lowest value found is the best estimate. [Tutorial 5](/docs/750_Tutorial_VQE_Ground_State) does this by hand for the hydrogen molecule, and the **VQE H₂** preset loads the same circuit.

## QAOA: good answers to optimisation problems

The **Quantum Approximate Optimization Algorithm** tackles problems such as *MaxCut*: split a graph's nodes into two groups so that as many edges as possible cross between them. The problem becomes a cost made of $Z_iZ_j$ terms, one per edge. Each QAOA *layer* has two angles:
- $\gamma$ applies the cost;
- $\beta$ mixes the qubits with $R_x$ rotations.

With $p$ layers there are $2p$ angles to tune.

The **QAOA MaxCut 4Q** preset is one layer on a four-node ring, with fixed angles $\gamma = \beta = \pi/4$, on the noisy drifting chip. For a ring, one layer can at best reach an expected cut of 3 of the 4 edges; adding layers can push it higher.

## In the QVM library

- **Circuits with parameters.** Build an *ansatz*, a circuit with symbolic angles (`qvm.parameter.Parameter`), and bind values on each pass.
- **`qvm.vqe.VQE`.** Takes your ansatz and a `Hamiltonian`, and optimises with SciPy (`cobyla` by default; also `nelder-mead`, `powell`, `bfgs`, `l-bfgs-b`). It can run with a noise model and with mitigation: `"rem"`, `"zne"` or `"rem+zne"`.
- **`qvm.qaoa.QAOA`.** Builds the layered QAOA circuit for a cost Hamiltonian, optimises the angles, and returns the best bitstring. `QAOA.maxcut_hamiltonian(edges, n)` builds the MaxCut cost.
- **Gradients.** Gradient-based optimisers can use the *parameter-shift rule* (`qvm.gradient.parameter_shift_gradient`): it evaluates each angle at ±π/2 to get exact derivatives, the same way hardware would.

```python
from qvm.qaoa import QAOA

# MaxCut on a four-node ring, one QAOA layer
cost = QAOA.maxcut_hamiltonian([(0, 1), (1, 2), (2, 3), (3, 0)], num_qubits=4)
result = QAOA(cost_hamiltonian=cost, num_layers=1).run(max_iterations=60, shots=1000)
print("best cut:", result.best_bitstring, "after", result.num_circuit_evaluations, "circuit evaluations")
```

The best bitstring alternates, such as `0101`: neighbouring nodes land in opposite groups, so all four edges are cut.

## Noise and variational loops

Noise biases every cost evaluation, and the optimiser then chases the wrong minimum. Three things in QVM help:
- **Pre-Flight**, to pick a chip and router where the bias stays small;
- **error mitigation**, to correct the remaining bias (see [Error mitigation](/docs/650_Error_Mitigation));
- **Neyman shot allocation**, to keep that correction affordable.

[Tutorial 7](/docs/770_Tutorial_Should_I_Use_ZNE) shows when the correction pays off.
