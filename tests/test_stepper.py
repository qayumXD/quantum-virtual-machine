"""Step-through inspector (F4): Simulator.simulate(on_step=...) and qvm.stepper.step_through."""

import numpy as np
import pytest

from qvm.ir import QuantumCircuit
from qvm.simulator import Simulator
from qvm.stepper import StepThroughError, bloch_vectors, pack_columns, step_through


def _qc(n, ops):
    qc = QuantumCircuit(n)
    for name, qubits, *params in ops:
        qc.add_operation(name, qubits, params[0] if params else None)
    return qc


def _random_circuit(n, depth, seed):
    rng = np.random.default_rng(seed)
    ops = []
    for _ in range(depth):
        kind = rng.integers(0, 4)
        if kind == 0:
            ops.append(("h", [int(rng.integers(n))]))
        elif kind == 1:
            ops.append(("ry", [int(rng.integers(n))], [float(rng.uniform(0, np.pi))]))
        elif kind == 2:
            a, b = rng.choice(n, size=2, replace=False)
            ops.append(("cx", [int(a), int(b)]))
        else:
            ops.append(("rz", [int(rng.integers(n))], [float(rng.uniform(0, np.pi))]))
    return _qc(n, ops)


@pytest.mark.parametrize("seed", range(5))
def test_on_step_reports_every_operation_and_never_changes_the_result(seed):
    qc = _random_circuit(4, 30, seed)
    qc.add_operation("mcx", [0, 1, 2])  # a macro: lowered into several basis gates
    plain, _ = Simulator().simulate(qc)
    seen = []
    stepped, _ = Simulator().simulate(qc, on_step=lambda i, op, st: seen.append((i, op["name"])))
    assert np.array_equal(plain, stepped)
    assert [i for i, _ in seen] == list(range(len(qc.lowered().operations)))


def test_hadamard_points_the_bloch_vector_along_x():
    r = step_through(_qc(1, [("h", [0])]))
    assert r["initial"]["bloch"] == [[0.0, 0.0, 1.0]]  # |0> is the north pole
    assert r["columns"][0]["bloch"][0] == pytest.approx([1.0, 0.0, 0.0])
    assert r["columns"][0]["magnitudes"] == pytest.approx([2**-0.5, 2**-0.5])


def test_bell_pair_halves_have_zero_length_bloch_vectors():
    r = step_through(_qc(2, [("h", [0]), ("cx", [0, 1])]))
    after_h, after_cx = (c["bloch"] for c in r["columns"])
    assert np.allclose(after_h, [[1, 0, 0], [0, 0, 1]])
    for vec in after_cx:
        assert np.linalg.norm(vec) == pytest.approx(0.0, abs=1e-12)  # maximally entangled


def test_y_rotation_and_phase_show_up_in_bloch_and_phases():
    r = step_through(_qc(1, [("h", [0]), ("s", [0])]))
    assert r["columns"][1]["bloch"][0] == pytest.approx([0.0, 1.0, 0.0])  # S·|+> = |+i>
    assert r["columns"][1]["phases"] == pytest.approx([0.0, np.pi / 2])


@pytest.mark.parametrize("seed", range(5))
def test_last_column_equals_simulate_even_when_columns_reorder_gates(seed):
    qc = _random_circuit(5, 40, seed)
    for q in range(5):
        qc.add_operation("measure", [q])  # terminal measurements are drawn but not applied
    r = step_through(qc)
    expected, _ = Simulator().simulate(Simulator._strip_terminal_measures(qc))
    last = r["columns"][-1]
    assert np.allclose(last["magnitudes"], np.abs(expected))
    assert r["final_matches_simulate"] is True


def test_written_order_differs_from_column_order():
    # x q[2] is written last but drawn in column 0, next to h q[0].
    r = step_through(_qc(3, [("h", [0]), ("cx", [0, 1]), ("x", [2])]))
    assert [c["op_indices"] for c in r["columns"]] == [[0, 2], [1]]
    assert r["columns"][0]["bloch"][2] == pytest.approx([0, 0, -1])


def test_columns_follow_the_diagram_packing():
    ops = [
        {"name": "h", "qubits": [0]},
        {"name": "cx", "qubits": [0, 2]},  # spans q[1] too, like the diagram
        {"name": "x", "qubits": [1]},
        {"name": "barrier", "qubits": [0, 1, 2]},
        {"name": "label", "qubits": [], "label": "L"},
        {"name": "measure", "qubits": [1]},
    ]
    assert pack_columns(ops, 3) == [0, 1, 2, 3, None, 4]


def test_limits_and_dynamic_circuits_are_rejected():
    with pytest.raises(StepThroughError, match="up to 6 qubits"):
        step_through(QuantumCircuit(7))
    wide = _qc(1, [("x", [0])] * 201)
    with pytest.raises(StepThroughError, match="up to 200 columns"):
        step_through(wide)
    mid = _qc(2, [("h", [0]), ("measure", [0]), ("cx", [0, 1])])
    with pytest.raises(StepThroughError, match="mid-circuit"):
        step_through(mid)
    cond = QuantumCircuit(1)
    cond.classical_registers = {"c": 1}
    cond.add_operation("x", [0], condition={"register": "c", "index": 0, "value": 1})
    with pytest.raises(StepThroughError):
        step_through(cond)


def test_bloch_vectors_of_a_product_state():
    # |0> ⊗ |1> with q[0] = |1> (index bit 0) and q[1] = |0>
    state = np.zeros(4, dtype=complex)
    state[1] = 1.0
    assert bloch_vectors(state, 2) == [[0.0, 0.0, -1.0], [0.0, 0.0, 1.0]]
