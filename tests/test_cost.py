import math
import pytest

from qvm.cost import (
    count_pauli_measurement_groups,
    estimate_circuit_cost,
    estimate_preflight_cost_analysis,
    extract_circuit_billing_counts,
    load_pricing_catalog,
)
from qvm.ir import QuantumCircuit
from qvm.noise import DeviceBackend
from qvm.observable import Hamiltonian
from qvm.qasm3_parser import OpenQASM3Parser
from qvm.parser import OpenQASM2Parser
from qvm.util.export import to_openqasm2
from qvm.mps_simulator import MPSSimulator
from qvm.simulator import Simulator


def test_pricing_catalog_and_deterministic_formulas():
    catalog = load_pricing_catalog()
    assert catalog["verified_date"]
    assert len(catalog["providers"]) >= 6

    qc = QuantumCircuit(2)
    qc.add_operation("h", [0])
    qc.add_operation("cx", [0, 1])

    # AWS Braket Rigetti: 1 task ($0.30) + 1000 shots * $0.000425 = $0.725
    rig = estimate_circuit_cost(qc, shots=1000, provider_id="braket_rigetti")
    assert rig["is_deterministic"] is True
    assert math.isclose(rig["cost_usd"], 0.725, rel_tol=1e-6)

    # Braket Program Sets batching: 315 evals -> ceil(315/100) = 4 tasks ($1.20) + 315k * $0.000425 ($133.875) = $135.075
    rig_batched = estimate_circuit_cost(
        qc, shots=1000, provider_id="braket_rigetti", num_evals=315, batch_program_set=True
    )
    assert rig_batched["total_tasks"] == 4
    assert math.isclose(rig_batched["cost_usd"], 135.075, rel_tol=1e-6)

    # Quantinuum HQC: N_1q=1, N_2q=1, N_spam=2+2=4 -> HQC = 5 + 1000*(1 + 10 + 20)/5000 = 11.2
    qtm = estimate_circuit_cost(qc, shots=1000, provider_id="azure_quantinuum_h")
    assert qtm["connectivity_class"] == "trapped_ion_all_to_all"
    assert math.isclose(qtm["native_units"]["hqc"], 11.2, rel_tol=1e-6)


def test_trapped_ion_excludes_planar_swap_routing_overhead():
    logical = QuantumCircuit(3)
    logical.add_operation("h", [0])
    logical.add_operation("cx", [0, 2])

    routed = QuantumCircuit(3)
    routed.add_operation("h", [0])
    routed.add_operation("swap", [0, 1])
    routed.add_operation("cx", [1, 2])
    routed.add_operation("swap", [0, 1])

    ion = estimate_circuit_cost(
        routed, shots=1000, provider_id="azure_quantinuum_h", logical_circuit=logical
    )
    # Must bill logical 1 CX (not 7 CX from 2 planar SWAPs)
    assert ion["n_2q"] == 1


def test_pauli_measurement_groups_and_preflight_cost_analysis():
    h2 = Hamiltonian.from_dict({"II": -1.05, "IZ": 0.4, "ZI": -0.4, "ZZ": -0.01, "XX": 0.18})
    assert count_pauli_measurement_groups(h2) == 2

    qc = QuantumCircuit(2)
    qc.add_operation("x", [0])
    qc.add_operation("ry", [1], params=[-0.22])
    qc.add_operation("cx", [1, 0])

    analysis = estimate_preflight_cost_analysis(
        qc, qc, shots=1500, observable=h2, help_vs_harm={"zne_helps": False}, vqa_evals_reference=50
    )
    assert analysis["pauli_groups"] == 2
    assert len(analysis["vendors"]) >= 5
    for v in analysis["vendors"]:
        assert v["local_offload_saved_usd"] > 0
        assert v["zne_block_saved_usd"] > 0


def test_calibration_json_importer_and_ibm_properties_schema():
    dev_qiskit = DeviceBackend.load_builtin_calibration("qiskit_generic_5q_v2")
    assert dev_qiskit.num_qubits == 5
    assert (0, 1) in dev_qiskit.edge_two_gate_errors
    assert dev_qiskit.to_noise_model().has_noise()

    dev_hh = DeviceBackend.load_builtin_calibration("heavy_hex_7q_drift")
    assert dev_hh.num_qubits == 7
    assert (1, 2) in dev_hh.tls_spike_profiles

    ibm_like = {
        "backend_name": "ibm_test_3q",
        "qubits": [
            [{"name": "T1", "value": 120.0, "unit": "us"}, {"name": "readout_error", "value": 0.015}],
            [{"name": "T1", "value": 110.0, "unit": "us"}, {"name": "readout_error", "value": 0.022}],
            [{"name": "T1", "value": 130.0, "unit": "us"}, {"name": "readout_error", "value": 0.018}],
        ],
        "gates": [
            {"gate": "sx", "qubits": [0], "parameters": [{"name": "gate_error", "value": 0.0005}]},
            {"gate": "cz", "qubits": [0, 1], "parameters": [{"name": "gate_error", "value": 0.008}]},
            {"gate": "cz", "qubits": [1, 2], "parameters": [{"name": "gate_error", "value": 0.014}]},
        ],
    }
    dev_ibm = DeviceBackend.from_calibration_json(ibm_like)
    assert dev_ibm.name == "ibm_test_3q"
    assert dev_ibm.num_qubits == 3
    assert math.isclose(dev_ibm.edge_two_gate_errors[(0, 1)], 0.008)
    assert math.isclose(dev_ibm.readout_errors[1], 0.022)


def test_parsers_arithmetic_angles_and_export_conditionals_and_mps_measure():
    # NEW-06: OpenQASM 3 arithmetic angles, unary minus, OPENQASM 3;, single-stmt if
    qasm3 = """
    OPENQASM 3;
    include "stdgates.inc";
    qubit[3] q;
    bit[2] c;
    h q[0];
    rz(pi/4) q[0];
    ry(-0.5) q[1];
    cx q[1], q[2];
    cx q[0], q[1];
    h q[0];
    c[0] = measure q[0];
    c[1] = measure q[1];
    if (c[1] == 1) x q[2];
    if (c[0] == 1) { z q[2]; }
    """
    qc3 = OpenQASM3Parser().parse(qasm3)
    assert math.isclose(qc3.operations[1]["params"][0], math.pi / 4)
    assert math.isclose(qc3.operations[2]["params"][0], -0.5)

    # AUD-04 / NEW-02: to_openqasm2 preserves if conditionals & all gates
    exported = to_openqasm2(qc3)
    assert "if(c_1==1) x q[2];" in exported
    assert "if(c_0==1) z q[2];" in exported
    qc2_roundtrip = OpenQASM2Parser.parse(exported)
    assert any(op.get("condition") for op in qc2_roundtrip.operations)

    # OpenQASM 2 arithmetic angles
    qc2_ang = OpenQASM2Parser.parse("OPENQASM 2.0;\nqreg q[2];\nrz(pi/4) q[0];\ncz q[0],q[1];\n")
    assert math.isclose(qc2_ang.operations[0]["params"][0], math.pi / 4)
    assert qc2_ang.operations[1]["name"] == "cz"

    # NEW-01: MPS Bell State with terminal measurements never yields NaN & correlates 00/11
    bell = OpenQASM3Parser().parse(
        "OPENQASM 3.0;\nqubit[2] q;\nbit[2] c;\nh q[0];\ncx q[0], q[1];\nc[0] = measure q[0];\nc[1] = measure q[1];\n"
    )
    mps = MPSSimulator()
    counts = mps.sample(bell, shots=200, seed=42)
    assert set(counts.keys()).issubset({"00", "11"})
    assert counts.get("00", 0) > 60 and counts.get("11", 0) > 60
    _, mem = mps.simulate(bell, seed=7)
    assert mem["c"][0] == mem["c"][1]
