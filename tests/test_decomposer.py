# tests/test_decomposer.py

import pytest
from qvm.ir import QuantumCircuit
from qvm.decomposer import Decomposer

def test_decompose_native_gate():
    """Tests that a native gate is not decomposed."""
    native_gates = {"h", "cx"}
    decomposer = Decomposer(native_gates)
    
    op = {"name": "h", "qubits": [0], "params": []}
    decomposed_ops = decomposer.decompose_operation(op)
    
    assert decomposed_ops == [op] # Should return the original operation

def test_decompose_toffoli():
    """Tests the decomposition of a Toffoli gate."""
    native_gates = {"h", "cx", "rz"}
    decomposer = Decomposer(native_gates)
    
    op = {"name": "toffoli", "qubits": [0, 1, 2], "params": []}
    decomposed_ops = decomposer.decompose_operation(op)
    
    # Check that it was decomposed into multiple operations
    assert isinstance(decomposed_ops, list)
    assert len(decomposed_ops) > 1
    
    # Check that all decomposed gates are native
    for new_op in decomposed_ops:
        assert new_op["name"] in native_gates

    # Check the number of gates (specific to our decomposition)
    assert len(decomposed_ops) == 15

def test_decompose_unsupported_gate():
    """Tests that an error is raised for a gate with no decomposition rule."""
    native_gates = {"h"}
    decomposer = Decomposer(native_gates)
    
    op = {"name": "fredkin", "qubits": [0, 1, 2], "params": []}
    with pytest.raises(ValueError, match="No decomposition rule available"):
        decomposer.decompose_operation(op)

def test_full_circuit_decomposition():
    """Tests decomposition of a full circuit."""
    qc = QuantumCircuit(3)
    qc.add_operation("h", [0])
    qc.add_operation("toffoli", [0, 1, 2])
    
    native_gates = {"h", "cx", "rz"}
    decomposer = Decomposer(native_gates)
    
    decomposed_qc = decomposer.decompose_circuit(qc)
    
    # Original circuit had 2 ops, decomposed should have 1 (H) + 15 (Toffoli) = 16 ops
    assert len(decomposed_qc.operations) == 16
    
    # Check that 'toffoli' is no longer in the circuit
    op_names = {op["name"] for op in decomposed_qc.operations}
    assert "toffoli" not in op_names
    assert "h" in op_names
    assert "cx" in op_names
    assert "rz" in op_names


def test_decompose_three_qubit_gates_is_exact_and_keeps_conditions():
    import numpy as np

    from qvm.decomposer import decompose_three_qubit_gates
    from qvm.ir import QuantumCircuit
    from qvm.simulator import Simulator

    rng = np.random.default_rng(7)
    qc = QuantumCircuit(3)
    for q in range(3):
        qc.add_operation("ry", [q], [float(rng.uniform(0, 3))])
    qc.add_operation("ccx", [2, 0, 1])
    qc.add_operation("mcx", [0, 1, 2])
    out = decompose_three_qubit_gates(qc)
    assert max(len(op["qubits"]) for op in out.operations) == 2
    a, _ = Simulator().simulate(qc)
    b, _ = Simulator().simulate(out)
    assert abs(np.vdot(a, b)) ** 2 == pytest.approx(1.0)

    cond = QuantumCircuit(3)
    cond.add_classical_register("c", 1)
    cond.add_operation("ccx", [0, 1, 2], condition={"register": "c", "index": 0, "value": 1})
    sub = decompose_three_qubit_gates(cond).operations
    assert len(sub) == 15 and all(op["condition"] == {"register": "c", "index": 0, "value": 1} for op in sub)
    plain = QuantumCircuit(2)
    plain.add_operation("cx", [0, 1])
    assert decompose_three_qubit_gates(plain) is plain
