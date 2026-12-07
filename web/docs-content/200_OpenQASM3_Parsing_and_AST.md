---
title: From text to circuit
group: Concepts
order: 20
summary: Which OpenQASM and JSON features QVM understands, its gate set, and how big gates are broken down before they reach a chip.
---
# From text to circuit

Before anything is simulated, QVM turns the text in the editor into its own circuit format, the *intermediate representation* (IR). This page explains what you can write, what QVM does with it, and what it refuses.

## Three input formats

QVM detects the format by itself, and the editor badge shows which one it chose:

- **OpenQASM 3** if the text contains `OPENQASM 3`;
- **JSON** if it starts with `[` or `{`;
- **OpenQASM 2** otherwise.

### OpenQASM 3

QVM reads the parts of OpenQASM 3 that describe circuits:

| You can write | Example |
| --- | --- |
| Qubit and bit registers | `qubit[3] q;` · `bit[3] c;` |
| Gate calls, with angle expressions | `ry(pi/3) q[0];` · `cx q[0], q[1];` |
| A gate on a whole register | `h q;` (every qubit) · `cx q, r;` (q[0] with r[0], q[1] with r[1], …) · `cx q[0], r;` (q[0] controls each qubit of r) |
| Measurement | `c[0] = measure q[0];` · `c = measure q;` (q[i] into c[i]; same size) |
| Conditions on one bit | `if (c[1] == 1) { x q[2]; }` |
| Loops | `for i in [0:4] { sx q[0]; }` · `while (c[0] == 0) { … }` |
| Barriers and delays | `barrier q;` (a whole register) · `barrier q[0], q[1];` · `delay[100ns] q[0];` |
| Classical bit logic (`&` and, `\|` or, `^` xor, `~` not) | `c[1] = c[0] & c[1];` |

Registers in one gate call must have the same size, and `c = measure q;` needs `c` and `q` to be the same size; anything else is an error that names the line. Angles can use `pi`, numbers, `+`, `−`, `*` and `/`. The line `include "stdgates.inc";` is accepted, and every standard gate below is already available.

Not supported yet, and reported as an error rather than ignored:
- custom `gate` definitions and subroutines;
- conditions on a whole register;
- gates outside the list below, such as `u3`.

> [!NOTE]
> As in the OpenQASM 3 standard, `for i in [a:b]` includes both ends: *a, a+1, …, b*. So `[0:4]` runs the body **five** times; write `[0:3]` for four. (QVM versions up to 0.5.1 left out *b*; see the changelog.)

### OpenQASM 2

The older dialect works too: `qreg` / `creg` declarations (several classical registers are fine), gates, `measure q[0] -> c[0];`, `barrier`, and `if (c == 1) x q[0];`. The legacy gate name `u1` is read as `p`.

### JSON

A list of gates, each with a `name`, its `qubits` and optional `params` (angles in radians), plus the qubit count:

```json
{"nqubits": 2, "circuit": [{"name": "h", "qubits": [0]}, {"name": "cx", "qubits": [0, 1]}]}
```

## The gate set

| Kind | Gates |
| --- | --- |
| One qubit, fixed | `h` `x` `y` `z` `id` `s` `sdg` `t` `tdg` `sx` `sxdg` |
| One qubit, one angle | `rx` `ry` `rz` `p` |
| Two qubits | `cx` `cz` `swap` · with one angle: `cp` `rxx` `rzz` |
| Three qubits | `ccx` (also written `toffoli`) |
| Multi-controlled shorthand | `mcx` `mcz` `mcp` `mcry` `mcrz` `mcrx` (last qubit is the target) |
| Non-gates | `measure` `barrier` `delay` |

Every gate is checked as it is read: the right number of qubits, the right number of angles, and qubit indices inside the register. A mistake stops the run with a message such as *Gate 'cx' acts on 2 qubit(s), got 1*, plus its line and column, which the editor highlights.

## What the circuit looks like inside

Each operation in the IR is a small record: the gate `name`, its `qubits`, its `params` (angles), an optional `condition` (for `if`), and for measurements the `target_bit` it writes. Loops are unrolled, so `for` produces copies of its body. A `while` loop becomes a jump that is decided while the circuit runs.

Angles can also be **symbolic parameters**, which is how variational algorithms tune a circuit without rebuilding it. See [Variational algorithms](/docs/700_Variational_Quantum_Algorithms).

## Breaking big gates down

Hardware only runs gates on one or two qubits, and real chips only connect certain pairs. So before a circuit meets a chip or a noise model, QVM rewrites it:

1. **Multi-controlled shorthand is lowered.** For example, a three-qubit `mcx` becomes 8 CX gates plus single-qubit rotations.
2. **Every Toffoli becomes six CX gates** plus single-qubit rotations, the standard exact recipe (equal to `ccx` up to an unobservable global phase). Conditions on a Toffoli are copied onto every piece.

This happens whenever you pick a chip (before routing) or add noise. An ideal run without a chip keeps `ccx` whole, because the answer is identical and the circuit stays short. The **Circuit Diagram** shows the difference: **Logical (Input)** draws your `ccx`, while **Physical (Routed)** draws the CX gates that actually ran.

```qasm device=fake_5q_drifting engine=density_matrix
OPENQASM 3.0;
qubit[3] q;
bit[3] c;

// One Toffoli: becomes 6 CX gates on the chip
x q[0];
x q[1];
ccx q[0], q[1], q[2];

c[0] = measure q[0];
c[1] = measure q[1];
c[2] = measure q[2];
```

Open it in Studio, switch the diagram to **Physical (Routed)**, and count the CX gates.

## Going the other way: export

**Export → OpenQASM 2.0 (Routed)** writes the circuit that actually ran, after routing, back out as OpenQASM 2.0 for other tools. Circuits with mid-circuit `if` logic cannot be written in OpenQASM 2.0, so QVM shows a warning instead of a wrong file.
