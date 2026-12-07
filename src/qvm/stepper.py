# src/qvm/stepper.py

"""
Step-through inspection of an ideal circuit: the statevector and every qubit's Bloch vector
after each column of the circuit diagram.

Columns are packed exactly like the Workbench diagram (``web/js/circuit-svg.js``
``packColumns``): each operation goes in the first column after every wire it spans is free,
and a multi-qubit gate blocks the wires between its qubits too. Operations that share a column
act on disjoint qubits, so they commute, and running the circuit column by column gives the
same final state as running it in written order.
"""

from typing import Any, Dict, List, Optional

import numpy as np

from qvm.exceptions import QVMError
from qvm.ir import QuantumCircuit
from qvm.simulator import Simulator

_NOT_DRAWN = ("label", "jump", "classical_op")
_NO_STATE_CHANGE = ("measure", "barrier", "delay", "id")


class StepThroughError(QVMError):
    """The circuit cannot be stepped through (too large, or uses dynamic features)."""


def pack_columns(operations: List[dict], num_qubits: int) -> List[Optional[int]]:
    """Diagram column of each operation (``None`` for operations the diagram does not draw)."""
    next_col = [0] * max(1, num_qubits)
    cols: List[Optional[int]] = []
    for op in operations:
        qubits = [int(q) for q in (op.get("qubits") or [])]
        if op["name"] in _NOT_DRAWN or not qubits:
            cols.append(None)
            continue
        lo, hi = min(qubits), max(qubits)
        col = max(next_col[lo : hi + 1])
        cols.append(col)
        for q in range(lo, hi + 1):
            next_col[q] = col + 1
    return cols


def bloch_vectors(state: np.ndarray, num_qubits: int) -> List[List[float]]:
    """Bloch vector ``(x, y, z)`` of every qubit's reduced density matrix (qubit q = bit q of the index).

    A vector of length 1 means the qubit is in a pure state of its own; a shorter one means it is
    entangled with the other qubits (length 0: maximally mixed, as in each half of a Bell pair).
    """
    out = []
    for q in range(num_qubits):
        psi = state.reshape(2 ** (num_qubits - 1 - q), 2, 2**q)
        rho = np.einsum("aic,ajc->ij", psi, psi.conj())
        x = 2.0 * float(rho[0, 1].real)
        y = -2.0 * float(rho[0, 1].imag)
        z = float((rho[0, 0] - rho[1, 1]).real)
        out.append([x + 0.0, y + 0.0, z + 0.0])  # + 0.0 turns -0.0 into 0.0
    return out


def _snapshot(state: np.ndarray, num_qubits: int) -> Dict[str, Any]:
    return {
        "magnitudes": [float(a) for a in np.abs(state)],
        "phases": [float(a) for a in np.angle(np.where(np.abs(state) > 1e-12, state, 0.0))],
        "bloch": bloch_vectors(state, num_qubits),
    }


def step_through(
    circuit: QuantumCircuit,
    *,
    max_qubits: int = 6,
    max_columns: int = 200,
) -> Dict[str, Any]:
    """Statevector snapshots before the first column and after every diagram column.

    Ideal (noise-free) only. Measurements at the end of the circuit are drawn but do not collapse
    the state, so the last snapshot is the state just before measuring. Raises
    :class:`StepThroughError` for circuits that are too large or dynamic.
    """
    n = circuit.num_qubits
    if n > max_qubits:
        raise StepThroughError(f"Step-through supports up to {max_qubits} qubits; this circuit has {n}.")
    if Simulator._is_dynamic(circuit) or any(op.get("condition") for op in circuit.operations):
        raise StepThroughError(
            "Step-through needs a circuit without mid-circuit measurements, classical conditions or loops."
        )

    ops = circuit.operations
    cols = pack_columns(ops, n)
    num_columns = max([c for c in cols if c is not None], default=-1) + 1
    if num_columns > max_columns:
        raise StepThroughError(f"Step-through supports up to {max_columns} columns; this circuit has {num_columns}.")

    # Column order (stable within a column), dropping operations that never change the state.
    order = sorted((c, i) for i, c in enumerate(cols) if c is not None)
    runnable = [(c, i) for c, i in order if ops[i]["name"] not in _NO_STATE_CHANGE]
    reordered = QuantumCircuit(n)
    reordered.classical_registers = dict(circuit.classical_registers)
    last_lowered_index: Dict[int, int] = {}  # column -> index in reordered.lowered() of its last op
    position = -1
    for c, i in runnable:
        reordered.operations.append(dict(ops[i]))
        single = QuantumCircuit(n)
        single.operations.append(dict(ops[i]))
        position += len(single.lowered().operations)  # macros such as mcx lower to several gates
        last_lowered_index[c] = position

    wanted = {idx: col for col, idx in last_lowered_index.items()}
    after_column: Dict[int, np.ndarray] = {}

    def record(index: int, _op: dict, state: np.ndarray) -> None:
        if index in wanted:
            after_column[wanted[index]] = state.copy()

    state0 = np.zeros(2**n, dtype=complex)
    state0[0] = 1.0
    final, _ = Simulator().simulate(reordered, on_step=record)

    columns = []
    current = state0
    for c in range(num_columns):
        current = after_column.get(c, current)  # a column of barriers or measurements changes nothing
        columns.append(
            {
                "column": c,
                "op_indices": [i for i, col in enumerate(cols) if col == c],
                **_snapshot(current, n),
            }
        )
    return {
        "num_qubits": n,
        "num_columns": num_columns,
        "operations": [dict(op) for op in ops],
        "initial": _snapshot(state0, n),
        "columns": columns,
        "final_matches_simulate": bool(np.allclose(current, final)),
    }
