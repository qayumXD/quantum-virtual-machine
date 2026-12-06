---
title: 4 · Quantum teleportation
group: Tutorials
order: 40
summary: Move a qubit's state using entanglement, mid-circuit measurement and classical feed-forward, and check that it arrived.
---
# Tutorial 4: Quantum teleportation

Teleportation moves the *state* of a qubit from Alice to Bob without sending the qubit itself. It uses three ingredients you will see in every serious quantum program: entanglement, measuring part-way through a circuit, and choosing later gates based on those measurement results (*classical feed-forward*).

**You will learn to:**

1. follow the teleportation protocol step by step;
2. write mid-circuit measurements and `if` statements in OpenQASM 3;
3. read results from a *dynamic* circuit, where every run can take a different path;
4. check that the protocol worked, and see why the corrections are essential.

## The protocol

![Teleportation: Alice entangles her state with her half of a shared pair, measures, and sends two classical bits; Bob applies X and/or Z to his qubit and ends up with Alice's state.](diagram:teleportation-flow)

1. Alice and Bob share an entangled pair: `q[1]` is Alice's half, `q[2]` is Bob's.
2. Alice entangles the state she wants to send (`q[0]`) with her half and measures both of her qubits. The two bits she gets are completely random.
3. She sends the two bits to Bob over an ordinary channel.
4. Depending on the bits, Bob applies `x`, `z`, both or neither to `q[2]`. His qubit now holds the original state.

To make success easy to see, Alice sends $|1\rangle$: if teleportation works, Bob's qubit is always 1.

## Teleport |1⟩

```qasm
OPENQASM 3.0;
qubit[3] q;
bit[3] c;

// The state Alice wants to send: |1> on q[0]
x q[0];

// Alice (q[1]) and Bob (q[2]) share an entangled pair
h q[1];
cx q[1], q[2];

// Alice's Bell measurement on q[0] and q[1]
cx q[0], q[1];
h q[0];
c[0] = measure q[0];
c[1] = measure q[1];

// Bob's corrections, chosen by Alice's two classical bits
if (c[1] == 1) { x q[2]; }
if (c[0] == 1) { z q[2]; }

c[2] = measure q[2];
```

Run it and look at **Sampled Counts**. All 1,000 shots fall into just four outcomes: **|101⟩ 263, |110⟩ 251, |100⟩ 244 and |111⟩ 242**. The leftmost bit is `c[2]`, Bob's result, and it is **1 in every shot**. The two right-hand bits are Alice's random measurement results.

Switch back to **Analytical Probs**. The badge reads **Ideal · 256-run average**: each run of a dynamic circuit can end differently, so QVM averages 256 runs instead of showing a single one. Every bar again has 1 as its leftmost bit.

In the **Circuit Diagram**, gates that only run under a condition carry a small `if c[1]=1` or `if c[0]=1` label.

## Without Bob's corrections

Delete the two `if` lines and run again:

```qasm
OPENQASM 3.0;
qubit[3] q;
bit[3] c;

// The state Alice wants to send: |1> on q[0]
x q[0];

// Alice (q[1]) and Bob (q[2]) share an entangled pair
h q[1];
cx q[1], q[2];

// Alice's Bell measurement on q[0] and q[1]
cx q[0], q[1];
h q[0];
c[0] = measure q[0];
c[1] = measure q[1];

// No corrections: Bob ignores Alice's bits

c[2] = measure q[2];
```

Now Bob's bit is 1 in only **half** of the outcomes: |010⟩, |011⟩, |100⟩ and |101⟩ at 25.0% each. Without Alice's two bits, Bob's qubit is a coin flip. This is why teleportation cannot send information faster than light: the classical bits are part of the message.

## On a noisy chip

Real hardware makes mistakes in the gates *and* when reading out results. Run the protocol on `fake_5q_drifting`:

```qasm device=fake_5q_drifting
OPENQASM 3.0;
qubit[3] q;
bit[3] c;

x q[0];

h q[1];
cx q[1], q[2];

cx q[0], q[1];
h q[0];
c[0] = measure q[0];
c[1] = measure q[1];

if (c[1] == 1) { x q[2]; }
if (c[0] == 1) { z q[2]; }

c[2] = measure q[2];
```

- In **Analytical Probs** (now a 256-run noisy average), Bob's qubit ends up as 1 in **99.6%** of runs.
- In **Sampled Counts**, Bob's *recorded* bit is 1 in **981 of 1,000** shots. That is a little lower, because recorded counts also include readout errors, where the chip misreads a measurement. The run average shows the qubit's state before readout.

## Try it yourself

- Teleport an equal mix instead: replace `x q[0];` with `h q[0];`. Bob's bit should now be 0 or 1 with equal odds. That is consistent with success, but not proof of it. Which gate, added to `q[2]` just before Bob's final measurement, would turn a successful teleport into "always 0"? (Hint: what undoes `h`?)
- Add `x q[2];` at the very end of the corrected circuit. What happens to Bob's bit?

## Do it in Python

```python
from qvm.qasm3_parser import OpenQASM3Parser
from qvm.simulator import Simulator

source = """OPENQASM 3.0;
qubit[3] q;
bit[3] c;
x q[0];
h q[1];
cx q[1], q[2];
cx q[0], q[1];
h q[0];
c[0] = measure q[0];
c[1] = measure q[1];
if (c[1] == 1) { x q[2]; }
if (c[0] == 1) { z q[2]; }
c[2] = measure q[2];
"""
counts = Simulator().sample(OpenQASM3Parser().parse(source), shots=1000, seed=42)
# Keys list measured qubits q[0], q[1], q[2] left to right; Bob's bit is the last character.
print("Bob received 1 in", sum(n for bits, n in counts.items() if bits[-1] == "1"), "of 1000 shots")
```

**Next:** [Tutorial 5: VQE ground state](/docs/750_Tutorial_VQE_Ground_State).
