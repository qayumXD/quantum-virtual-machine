---
title: 3 · Grover's search
group: Tutorials
order: 30
summary: Find a marked answer among eight with Grover's algorithm, and see why one iteration too many makes things worse.
---
# Tutorial 3: Grover's search

Suppose one of eight possible answers is "marked" and the only way to check an answer is to ask an oracle. A classical computer needs four and a half guesses on average. Grover's algorithm makes the marked answer by far the most likely result after just **two** rounds, and you can watch it happen in the Workbench.

**You will learn to:**

1. explain the two building blocks of Grover's algorithm, the oracle and the diffusion step;
2. watch the probability of the marked answer grow round by round;
3. see why the number of rounds matters, and that more is not always better;
4. see what noise does to a deeper circuit.

## How it works

![Grover's search: put all eight answers in equal superposition, then repeat oracle and diffusion about (π/4)·√N times before measuring.](diagram:grover-loop)

1. **Superposition.** A Hadamard on each of the three qubits gives all $N = 8$ answers the same amplitude, $1/\sqrt{8}$.
2. **Oracle.** Flips the *sign* of the marked answer's amplitude. Its probability is unchanged, so measuring now would not help yet.
3. **Diffusion.** Reflects every amplitude about the average. Because the marked amplitude is now negative, it ends up much larger than the rest.

Each oracle + diffusion round rotates the state a fixed angle towards the marked answer. After $k$ rounds the chance of measuring it is

$$P_k = \sin^2((2k+1)\theta), \qquad \sin\theta = \frac{1}{\sqrt{N}}.$$

## One round

The marked answer here is **101** (`q[2]`=1, `q[1]`=0, `q[0]`=1). The oracle uses a Toffoli (`ccx`) between two `x` gates on `q[1]`, so it fires exactly on 101.

```qasm
OPENQASM 3.0;
qubit[3] q;
bit[3] c;

// Start in an equal superposition of all 8 states
h q[0]; h q[1]; h q[2];

// Oracle: flip the sign of |101>
x q[1];
h q[2];
ccx q[0], q[1], q[2];
h q[2];
x q[1];

// Diffusion: reflect every amplitude about the average
h q[0]; h q[1]; h q[2];
x q[0]; x q[1]; x q[2];
h q[2];
ccx q[0], q[1], q[2];
h q[2];
x q[0]; x q[1]; x q[2];
h q[0]; h q[1]; h q[2];

c[0] = measure q[0];
c[1] = measure q[1];
c[2] = measure q[2];
```

After one round, **|101⟩ has 78.1%** and each of the other seven answers has 3.1%. In **Sampled Counts**, 768 of the 1,000 shots find it.

## Two rounds

Repeat the oracle and diffusion once more:

```qasm
OPENQASM 3.0;
qubit[3] q;
bit[3] c;

// Start in an equal superposition of all 8 states
h q[0]; h q[1]; h q[2];

// Round 1: oracle, then diffusion
x q[1]; h q[2]; ccx q[0], q[1], q[2]; h q[2]; x q[1];
h q[0]; h q[1]; h q[2]; x q[0]; x q[1]; x q[2];
h q[2]; ccx q[0], q[1], q[2]; h q[2];
x q[0]; x q[1]; x q[2]; h q[0]; h q[1]; h q[2];

// Round 2: oracle, then diffusion
x q[1]; h q[2]; ccx q[0], q[1], q[2]; h q[2]; x q[1];
h q[0]; h q[1]; h q[2]; x q[0]; x q[1]; x q[2];
h q[2]; ccx q[0], q[1], q[2]; h q[2];
x q[0]; x q[1]; x q[2]; h q[0]; h q[1]; h q[2];

c[0] = measure q[0];
c[1] = measure q[1];
c[2] = measure q[2];
```

Now **|101⟩ has 94.5%**, and 944 of 1,000 shots find it.

## Too many rounds

Paste the two "Round" blocks a third time and run again. The marked answer **drops to 33.0%**. Each round rotates the state by the same angle, so after the best number of rounds it rotates *past* the answer. The best choice is about

$$k \approx \frac{\pi}{4}\sqrt{N} \approx 2.2 \text{ for } N = 8,$$

which rounds to two.

| Rounds | Chance of measuring 101 |
| --- | --- |
| 0 (just the Hadamards) | 12.5% |
| 1 | 78.1% |
| 2 | 94.5% |
| 3 | 33.0% |

## On a noisy chip

The two-round circuit uses four Toffoli gates, and each one breaks down into several two-qubit gates on real hardware. Run it on `fake_5q_drifting`:

```qasm device=fake_5q_drifting engine=density_matrix
OPENQASM 3.0;
qubit[3] q;
bit[3] c;

h q[0]; h q[1]; h q[2];

x q[1]; h q[2]; ccx q[0], q[1], q[2]; h q[2]; x q[1];
h q[0]; h q[1]; h q[2]; x q[0]; x q[1]; x q[2];
h q[2]; ccx q[0], q[1], q[2]; h q[2];
x q[0]; x q[1]; x q[2]; h q[0]; h q[1]; h q[2];

x q[1]; h q[2]; ccx q[0], q[1], q[2]; h q[2]; x q[1];
h q[0]; h q[1]; h q[2]; x q[0]; x q[1]; x q[2];
h q[2]; ccx q[0], q[1], q[2]; h q[2];
x q[0]; x q[1]; x q[2]; h q[0]; h q[1]; h q[2];

c[0] = measure q[0];
c[1] = measure q[1];
c[2] = measure q[2];
```

The marked answer falls from 94.5% to **88.0%**, and **ESP Reliability** shows about **83%**. Deeper circuits give noise more chances to strike, which is why [Pre-Flight checks](/docs/040_PreFlight_Checks) matter.

> [!WARNING]
> Treat 88.0% as optimistic. QVM's simulated chips currently run each Toffoli (`ccx`) as one noise-free gate. Real hardware breaks every Toffoli into six CX gates plus single-qubit gates, and each of those adds error. **ESP Reliability** does count the Toffolis, so here its lower figure (about 83%) is the more cautious guide.

## Do it in Python

```python
from qvm.ir import QuantumCircuit
from qvm.simulator import Simulator
import numpy as np

def grover_round(qc):
    # Oracle for |101>, then diffusion
    qc.add_operation("x", [1]); qc.add_operation("h", [2])
    qc.add_operation("ccx", [0, 1, 2])
    qc.add_operation("h", [2]); qc.add_operation("x", [1])
    for q in range(3): qc.add_operation("h", [q])
    for q in range(3): qc.add_operation("x", [q])
    qc.add_operation("h", [2]); qc.add_operation("ccx", [0, 1, 2]); qc.add_operation("h", [2])
    for q in range(3): qc.add_operation("x", [q])
    for q in range(3): qc.add_operation("h", [q])

for rounds in (1, 2, 3):
    qc = QuantumCircuit(3)
    for q in range(3): qc.add_operation("h", [q])
    for _ in range(rounds): grover_round(qc)
    state, _ = Simulator().simulate(qc)
    print(rounds, "round(s): P(101) =", round(float(np.abs(state[0b101]) ** 2), 3))
```

**Next:** [Tutorial 4: Quantum teleportation](/docs/740_Tutorial_Quantum_Teleportation).
