"""Regression tests for all Step 1 core-engine fixes from the 2026-12-27 audit."""

import math
import signal

import numpy as np
import pytest

from qvm.exceptions import QVMParseError, QVMResourceLimitError, UnsupportedGateError
from qvm.ir import QuantumCircuit
from qvm.mps_simulator import MPSSimulator
from qvm.noise import DeviceBackend, NoiseChannel
from qvm.observable import Hamiltonian, pauli_x, pauli_z, zz_interaction
from qvm.parser import OpenQASM2Parser
from qvm.preflight import run_preflight_advisor
from qvm.qaoa import QAOA
from qvm.qasm3_parser import OpenQASM3Parser
from qvm.simulator import DensityMatrixSimulator, Simulator
from qvm.transpiler import Transpiler


def _remap_probs(probs: np.ndarray, layout: dict[int, int], n_log: int, n_phys: int) -> np.ndarray:
    """Marginalize physical probability vector onto logical qubits via layout."""
    out = np.zeros(2 ** n_log, dtype=float)
    for p_idx, val in enumerate(probs):
        if val == 0.0:
            continue
        l_idx = 0
        for lq in range(n_log):
            pq = layout[lq]
            bit = (p_idx >> pq) & 1
            l_idx |= bit << lq
        out[l_idx] += float(val)
    return out


# ---------------------------------------------------------------------------
# CRIT-01: Transpiler active-gate locality, SABRE decay & stagnation guard
# ---------------------------------------------------------------------------

def test_crit01_transpiler_no_infinite_loop_and_equivalent():
    def _timeout(_sig, _frame):
        raise TimeoutError("Transpiler hung (infinite SWAP loop)")

    qc = QuantumCircuit(5)
    qc.add_operation("h", [0])
    qc.add_operation("cx", [0, 4])
    qc.add_operation("cx", [1, 2])
    qc.add_operation("cx", [1, 2])

    arch = DeviceBackend.fake_7q_heterogeneous().to_target_architecture()
    sim = Simulator()
    sv_ideal, _ = sim.simulate(qc)
    probs_ideal = np.abs(sv_ideal) ** 2

    old_handler = signal.signal(signal.SIGALRM, _timeout)
    try:
        for strategy in ("sabre", "fsabre", "risk_fsabre", "zne_aware"):
            signal.alarm(5)
            tr = Transpiler(arch, strategy=strategy, restore_mapping=False, optimize_layout=True)
            phys = tr.transpile(qc)
            signal.alarm(0)

            for op in phys.operations:
                if len(op["qubits"]) == 2:
                    u, v = op["qubits"]
                    assert arch.is_connected(u, v), f"{strategy} emitted non-adjacent {op}"

            sv_phys, _ = sim.simulate(phys)
            probs_log = _remap_probs(np.abs(sv_phys) ** 2, tr.last_final_layout, 5, arch.num_qubits)
            np.testing.assert_allclose(probs_log, probs_ideal, atol=1e-10)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old_handler)


# ---------------------------------------------------------------------------
# CRIT-02: MPSSimulator reversed-control CX (ctrl > target) exactness
# ---------------------------------------------------------------------------

def test_crit02_mps_reversed_two_qubit_gates_match_statevector():
    rng = np.random.default_rng(123)
    sim = Simulator()
    for n in (3, 4):
        qc = QuantumCircuit(n)
        for q in range(n):
            qc.add_operation("ry", [q], [float(rng.uniform(0.1, 2.5))])
        # Mix adjacent and non-adjacent reversed gates (ctrl > target)
        qc.add_operation("cx", [n - 1, 0])
        qc.add_operation("cz", [2, 0])
        qc.add_operation("cp", [n - 1, 1], [0.73])
        qc.add_operation("rzz", [2, 1], [0.51])
        qc.add_operation("rxx", [n - 1, 0], [0.37])
        qc.add_operation("cx", [1, 0])

        sv_ref, _ = sim.simulate(qc)
        mps = MPSSimulator(max_bond_dim=64)
        mps.simulate(qc)
        sv_mps = mps.get_statevector()
        # Compare up to global phase
        overlap = abs(np.vdot(sv_ref, sv_mps))
        assert overlap == pytest.approx(1.0, abs=1e-8)


# ---------------------------------------------------------------------------
# HIGH-04: MPSSimulator.sample() ascending measured-qubit bitstring order
# ---------------------------------------------------------------------------

def test_high04_mps_sample_endianness_matches_simulator():
    qc = QuantumCircuit(2)
    qc.add_operation("x", [0])
    assert Simulator().sample(qc, shots=20, seed=7) == {"10": 20}
    assert MPSSimulator().sample(qc, shots=20, seed=7) == {"10": 20}

    # Partial measurement subset
    qc_part = QuantumCircuit(3)
    qc_part.add_classical_register("c", 2)
    qc_part.add_operation("x", [0])
    qc_part.add_operation("measure", [0], target_bit=("c", 0))
    qc_part.add_operation("measure", [2], target_bit=("c", 1))
    assert Simulator().sample(qc_part, shots=10, seed=3) == {"10": 10}
    assert MPSSimulator().sample(qc_part, shots=10, seed=3) == {"10": 10}


# ---------------------------------------------------------------------------
# HIGH-01: Little-endian observable constructors & QAOA alignment
# ---------------------------------------------------------------------------

def test_high01_observable_and_qaoa_endianness():
    qc = QuantumCircuit(2)
    qc.add_operation("x", [0])
    sim = Simulator()
    assert sim.expectation_value(qc, pauli_z(0, 2)) == pytest.approx(-1.0, abs=1e-10)
    assert sim.expectation_value(qc, pauli_z(1, 2)) == pytest.approx(1.0, abs=1e-10)
    assert pauli_x(0, 3).terms[0].pauli_string == "IIX"
    assert zz_interaction(0, 1, 2).terms[0].pauli_string == "ZZ"
    assert zz_interaction(0, 2, 3).terms[0].pauli_string == "ZIZ"

    with pytest.raises(ValueError):
        pauli_z(2, 2)

    ham = QAOA.maxcut_hamiltonian([(0, 1)], num_qubits=3)
    assert ham.terms[0].pauli_string == "IZZ"
    qaoa = QAOA(ham, num_layers=1)
    vals = [
        sim.expectation_value(qaoa.build_circuit([g], [b]), ham)
        for g, b in ((0.1, 0.2), (0.7, 0.4), (1.3, 0.9))
    ]
    assert max(vals) - min(vals) > 0.1


# ---------------------------------------------------------------------------
# HIGH-02: cp / rzz / rxx / swap noise coverage & untranspiled ccx decomp
# ---------------------------------------------------------------------------

def test_high02_cp_rzz_rxx_and_ccx_receive_device_noise():
    dev = DeviceBackend.fake_4q_ring()
    nm = dev.to_noise_model()
    dm = DensityMatrixSimulator()
    sv_sim = Simulator()

    for gate, params in (("cp", [1.1]), ("rzz", [0.8]), ("rxx", [0.6])):
        qc = QuantumCircuit(4)
        qc.add_operation("h", [0])
        qc.add_operation("h", [1])
        for _ in range(5):
            qc.add_operation(gate, [0, 1], params)
        sv, _ = sv_sim.simulate(qc)
        rho = dm.simulate_density_matrix(qc, noise_model=nm)
        fid = float(np.real(sv.conj() @ rho @ sv))
        assert fid < 0.90, f"{gate} bypassed 2Q noise (fidelity={fid:.4f})"

    # Untranspiled Toffoli (ccx) must also be decomposed and see 2Q noise
    qc_ccx = QuantumCircuit(4)
    qc_ccx.add_operation("x", [0])
    qc_ccx.add_operation("x", [1])
    qc_ccx.add_operation("ccx", [0, 1, 2])
    sv_c, _ = sv_sim.simulate(qc_ccx)
    rho_c = dm.simulate_density_matrix(qc_ccx, noise_model=nm)
    fid_c = float(np.real(sv_c.conj() @ rho_c @ sv_c))
    assert fid_c < 0.95


# ---------------------------------------------------------------------------
# HIGH-03: thermal_relaxation T1/T2 residual dephasing rate
# ---------------------------------------------------------------------------

def test_high03_thermal_relaxation_coherence_decay():
    t1, t2, t = 100.0, 50.0, 50.0
    ch = NoiseChannel.thermal_relaxation(t1=t1, t2=t2, gate_time=t)
    assert ch.validate()
    rho0 = np.array([[0.5, 0.5], [0.5, 0.5]], dtype=complex)
    rho1 = sum(k @ rho0 @ k.conj().T for k in ch.kraus_ops)
    assert abs(rho1[0, 1]) / 0.5 == pytest.approx(math.exp(-t / t2), abs=1e-6)

    # Pure T1 limit (T2 = 2*T1) must produce a valid CPTP channel with zero excess dephasing
    ch_lim = NoiseChannel.thermal_relaxation(t1=100.0, t2=200.0, gate_time=30.0)
    assert ch_lim.validate()
    rho_lim = sum(k @ rho0 @ k.conj().T for k in ch_lim.kraus_ops)
    assert abs(rho_lim[0, 1]) / 0.5 == pytest.approx(math.exp(-30.0 / 200.0), abs=1e-6)


# ---------------------------------------------------------------------------
# HIGH-05: Strict to_qasm(), arity distinctness & DM mid-circuit dephasing
# ---------------------------------------------------------------------------

def test_high05_to_qasm_strict_and_dm_mid_circuit_dephasing():
    qc = QuantumCircuit(2)
    qc.add_classical_register("c", 1)
    qc.add_operation("h", [0])
    qc.add_operation("measure", [0], target_bit=("c", 0))
    qc.add_operation("x", [1], condition={"register": "c", "index": 0, "value": 1})
    qc.add_operation("delay", [1], duration="50ns")
    qasm = qc.to_qasm()
    assert "if (c[0] == 1) x q[1];" in qasm
    assert "delay[50ns] q[1];" in qasm

    qc_untargeted = QuantumCircuit(1)
    qc_untargeted.add_operation("measure", [0])
    with pytest.raises(UnsupportedGateError):
        qc_untargeted.to_qasm()

    qc_jump = QuantumCircuit(1)
    qc_jump.add_operation("label", [], label="L0")
    with pytest.raises(UnsupportedGateError):
        qc_jump.to_qasm()

    # 3Q distinctness check
    qc_ccx = QuantumCircuit(3)
    with pytest.raises(ValueError, match="distinct"):
        qc_ccx.add_operation("ccx", [0, 0, 1])

    # Unconditioned mid-circuit measure in DM simulator must dephase |+> -> I/2 -> H -> I/2
    qc_mid = QuantumCircuit(1)
    qc_mid.add_classical_register("c", 1)
    qc_mid.add_operation("h", [0])
    qc_mid.add_operation("measure", [0], target_bit=("c", 0))
    qc_mid.add_operation("h", [0])
    rho_mid = DensityMatrixSimulator().simulate_density_matrix(qc_mid)
    np.testing.assert_allclose(rho_mid, 0.5 * np.eye(2), atol=1e-12)


# ---------------------------------------------------------------------------
# HIGH-07: Parser qubit/for-loop caps & while non-binary validation
# ---------------------------------------------------------------------------

def test_high07_parser_resource_limits_and_while_validation():
    p3 = OpenQASM3Parser()
    with pytest.raises(QVMResourceLimitError):
        p3.parse("OPENQASM 3.0;\nqubit[1] q;\nfor i in [0:10000000] {\n  h q[0];\n}\n")

    with pytest.raises(QVMResourceLimitError):
        p3.parse("OPENQASM 3.0;\nqubit[5000000] q;\nh q[0];\n")

    with pytest.raises(QVMParseError):
        p3.parse("OPENQASM 3.0;\nqubit[1] q;\nbit[1] c;\nwhile (c[0] == 2) {\n  x q[0];\n}\n")

    with pytest.raises(QVMResourceLimitError):
        OpenQASM2Parser.parse("OPENQASM 2.0;\nqreg q[5000000];\nh q[0];\n")


# ---------------------------------------------------------------------------
# HIGH-06: Pre-Flight skips unused dense statevector for >7Q w/ no observable
# ---------------------------------------------------------------------------

def test_high06_preflight_large_circuit_skips_unused_statevector():
    qc = QuantumCircuit(16)
    qc.add_operation("h", [0])
    qc.add_operation("cx", [0, 1])
    report = run_preflight_advisor(qc, drift_draws=5, seed=42)
    assert report["topologies"]
    assert report["topologies"][0]["topology"] == "fake_16q_analytical"


# ---------------------------------------------------------------------------
# MED-09: Vectorized _measure_and_collapse matches reference boolean-mask logic
# ---------------------------------------------------------------------------

def test_med09_vectorized_measure_and_collapse_matches_reference():
    rng_state = np.random.default_rng(99)
    n = 4
    sv = rng_state.normal(size=2 ** n) + 1j * rng_state.normal(size=2 ** n)
    sv /= np.linalg.norm(sv)

    for qubits in ([0], [2], [0, 2], [3, 1], [0, 1, 2, 3]):
        # Compare empirical distribution over 2000 samples vs exact reference marginals
        counts: dict[str, int] = {}
        rng = np.random.default_rng(42)
        for _ in range(1500):
            bitstr, collapsed = Simulator._measure_and_collapse(sv, qubits, n, rng)
            assert abs(np.linalg.norm(collapsed) - 1.0) < 1e-10
            counts[bitstr] = counts.get(bitstr, 0) + 1

        indices = np.arange(2 ** n)
        for outcome in range(2 ** len(qubits)):
            mask = np.ones(2 ** n, dtype=bool)
            for i, q in enumerate(qubits):
                mask &= ((indices >> q) & 1) == ((outcome >> i) & 1)
            ref_p = float(np.sum(np.abs(sv[mask]) ** 2))
            bitstr = format(outcome, f"0{len(qubits)}b")[::-1]
            emp_p = counts.get(bitstr, 0) / 1500.0
            assert abs(emp_p - ref_p) < 0.06


# ---------------------------------------------------------------------------
# MED-10: Calibration TLS JSON round-trip preserves calm_error & profiles
# ---------------------------------------------------------------------------

def test_med10_calibration_tls_roundtrip(tmp_path):
    import json

    dev = DeviceBackend.fake_5q_drifting()
    exported = dev.to_calibration_dict()
    assert "tls_spike_profiles" in exported
    assert exported["tls_spike_profiles"]["0-1"]["calm_error"] == pytest.approx(0.005)

    p = tmp_path / "cal.json"
    p.write_text(json.dumps(exported))
    reloaded = DeviceBackend.from_calibration_json(str(p))
    assert reloaded.tls_spike_profiles == dev.tls_spike_profiles

    # Built-in heavy_hex_7q_drift must default calm_error to edge_two_gate_errors, not 0.015
    hh = DeviceBackend.load_builtin_calibration("heavy_hex_7q_drift")
    for edge, (_, _, err_calm) in hh.tls_spike_profiles.items():
        if edge in hh.edge_two_gate_errors:
            assert err_calm == pytest.approx(hh.edge_two_gate_errors[edge])
