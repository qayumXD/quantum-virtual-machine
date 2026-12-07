# tests/test_qasm3_extended.py
import numpy as np
import pytest

from qvm.exceptions import QVMParseError
from qvm.qasm3_parser import OpenQASM3Parser
from qvm.simulator import Simulator

def test_sx_gate():
    qasm = """
    OPENQASM 3.0;
    qubit[1] q;
    sx q[0];
    """
    parser = OpenQASM3Parser()
    qc = parser.parse(qasm)
    sim = Simulator()
    state, _ = sim.simulate(qc)
    # SX gate results in 0.5+0.5j for |0> and 0.5-0.5j for |1> (probabilities 0.5 each)
    probs = np.abs(state)**2
    assert np.allclose(probs, [0.5, 0.5])

def test_ccx_gate():
    qasm = """
    OPENQASM 3.0;
    qubit[3] q;
    x q[0];
    x q[1];
    ccx q[0], q[1], q[2];
    """
    parser = OpenQASM3Parser()
    qc = parser.parse(qasm)
    sim = Simulator()
    state, _ = sim.simulate(qc)
    # |110> -> |111>
    # Index 7 (111 in binary) should be 1.0
    probs = np.abs(state)**2
    assert np.allclose(probs[7], 1.0)

def test_delay_parsing():
    qasm = """
    OPENQASM 3.0;
    qubit[1] q;
    delay[100ns] q[0];
    """
    parser = OpenQASM3Parser()
    qc = parser.parse(qasm)
    assert qc.operations[0]["name"] == "delay"
    assert qc.operations[0]["duration"] == "100ns"

def test_conditional_active_feedback():
    # Verify our "Active Feedback" once more
    qasm = """
    OPENQASM 3.0;
    qubit[2] q;
    bit[1] c;
    h q[0];
    c[0] = measure q[0];
    if (c[0] == 1) {
        x q[1];
    }
    """
    parser = OpenQASM3Parser()
    qc = parser.parse(qasm)
    sim = Simulator()
    
    # We run multiple times to hit both branches
    results = []
    for _ in range(20):
        state, mem = sim.simulate(qc)
        if mem['c'][0] == 1:
            # Should be |11> (index 3)
            assert np.isclose(np.abs(state[3])**2, 1.0)
        else:
            # Should be |00> (index 0)
            assert np.isclose(np.abs(state[0])**2, 1.0)
        results.append(mem['c'][0])
    
    assert 0 in results and 1 in results # Statistical check

if __name__ == "__main__":
    import pytest
    pytest.main([__file__])


def test_unsupported_gate_keeps_its_type_and_gains_position():
    """BL-010: the parser must not hide UnsupportedGateError behind QVMParseError."""
    import pytest

    from qvm.exceptions import QVMError, UnsupportedGateError
    from qvm.qasm3_parser import OpenQASM3Parser

    with pytest.raises(UnsupportedGateError) as info:
        OpenQASM3Parser().parse("OPENQASM 3.0;\nqubit[1] q;\n\nu3(1, 2, 3) q[0];\n")
    assert isinstance(info.value, QVMError)
    assert (info.value.line, info.value.col) == (4, 1)


def test_barrier_accepts_whole_registers():
    """BL-017: `barrier q;` names every qubit of a register, as the OpenQASM 3 spec allows."""
    src = (
        "OPENQASM 3.0;\nqubit[3] q;\nqubit[2] r;\n"
        "h q[0];\nbarrier q;\nbarrier q, r[1], q[0];\nbarrier r;\nbarrier;\nbarrier q[2];\n"
    )
    qc = OpenQASM3Parser().parse(src)
    barriers = [op["qubits"] for op in qc.operations if op["name"] == "barrier"]
    # q is qubits 0-2 and r is 3-4; a qubit named twice is listed once.
    assert barriers == [[0, 1, 2], [0, 1, 2, 4], [3, 4], [0, 1, 2, 3, 4], [2]]


def test_barrier_on_an_undeclared_register_reports_its_position():
    with pytest.raises(QVMParseError, match="Undeclared qubit register 'z'") as info:
        OpenQASM3Parser().parse("OPENQASM 3.0;\nqubit[2] q;\nh q[0];\nbarrier z;\n")
    assert info.value.line == 4


def _ops(qc):
    return [(op["name"], op["qubits"], op.get("target_bit"), tuple(op.get("params") or ())) for op in qc.operations]


def test_gates_broadcast_over_registers_like_the_indexed_form():
    """BL-018: `h q;`, `cx q, r;` and `cx q[0], r;` mean the same as writing every index out."""
    head = 'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[3] q;\nqubit[3] r;\nbit[3] c;\n'
    broadcast = head + "h q;\ncx q, r;\ncx q[0], r;\nrz(pi/2) r;\nc = measure q;\n"
    explicit = head + "".join(
        [f"h q[{i}];\n" for i in range(3)]
        + [f"cx q[{i}], r[{i}];\n" for i in range(3)]
        + [f"cx q[0], r[{i}];\n" for i in range(3)]
        + [f"rz(pi/2) r[{i}];\n" for i in range(3)]
        + [f"c[{i}] = measure q[{i}];\n" for i in range(3)]
    )
    assert _ops(OpenQASM3Parser().parse(broadcast)) == _ops(OpenQASM3Parser().parse(explicit))


def test_broadcast_keeps_conditions_and_works_in_loops():
    src = (
        'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[2] q;\nbit[2] c;\n'
        "c[0] = measure q[0];\nif (c[0] == 1) { x q; }\nfor i in [0:1] { h q; }\n"
    )
    ops = OpenQASM3Parser().parse(src).operations
    assert [(op["name"], op["qubits"]) for op in ops[1:3]] == [("x", [0]), ("x", [1])]
    assert all(op["condition"] == {"register": "c", "index": 0, "value": 1} for op in ops[1:3])
    assert [(op["name"], op["qubits"]) for op in ops[3:]] == [("h", [0]), ("h", [1])] * 2


@pytest.mark.parametrize(
    "line, message",
    [
        ("cx q, s;", "same size \\(got sizes 2, 3\\)"),
        ("cx q[0], q;", "cx"),  # broadcasting would put q[0] on both ends of a CX
        ("c = measure s;", "Cannot measure 2 qubits into 'c' \\(3 bits\\)"),
        ("c[0] = measure q;", "needs a whole bit register on the left"),
        ("c = measure q[0];", "'c' has 3 bits but one qubit is measured"),
        ("d = measure q;", "Undeclared bit register 'd'"),
    ],
)
def test_register_operands_that_do_not_fit_are_positioned_errors(line, message):
    src = "OPENQASM 3.0;\nqubit[3] q;\nqubit[2] s;\nbit[3] c;\n" + line + "\n"
    with pytest.raises(QVMParseError, match=message) as info:
        OpenQASM3Parser().parse(src)
    assert info.value.line == 5


def test_single_bit_measurement_by_name_still_works():
    qc = OpenQASM3Parser().parse("OPENQASM 3.0;\nqubit[1] q;\nbit b;\nx q[0];\nb = measure q[0];\n")
    assert qc.operations[-1]["target_bit"] == ("b", 0)
