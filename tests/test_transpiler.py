# tests/test_transpiler.py

import pytest
from qvm.ir import QuantumCircuit
from qvm.parser import QASMParser
from qvm.architecture import get_linear_architecture
from qvm.transpiler import Transpiler
from qvm.simulator import Simulator
import numpy as np

def test_transpile_on_connected_arch():
    """Tests transpilation on a fully connected architecture where no SWAPs are needed."""
    circuit_desc = [
        {"name": "h", "qubits": [0]},
        {"name": "cx", "qubits": [0, 2]}
    ]
    logical_qc = QASMParser.parse(circuit_desc, 3)
    
    # On a fully connected architecture, the physical circuit should be identical
    from qvm.architecture import get_fully_connected_architecture
    arch = get_fully_connected_architecture(3)
    transpiler = Transpiler(arch)
    physical_qc = transpiler.transpile(logical_qc)
    
    assert len(physical_qc.operations) == 2
    assert physical_qc.operations[0]["name"] == "h"
    assert physical_qc.operations[1]["name"] == "cx"
    assert physical_qc.operations[1]["qubits"] == [0, 2]

def test_transpile_with_swap_insertion():
    """Tests that the transpiler correctly inserts a SWAP gate."""
    # CNOT(0, 2) on a 3-qubit linear chain 0-1-2 requires a SWAP
    circuit_desc = [
        {"name": "cx", "qubits": [0, 2]}
    ]
    logical_qc = QASMParser.parse(circuit_desc, 3)
    
    arch = get_linear_architecture(3) # Connectivity: {(0, 1), (1, 2)}
    transpiler = Transpiler(arch)
    physical_qc = transpiler.transpile(logical_qc)
    
    # Expected output: SWAP(0,1), CNOT(1,2) (if we move logical 0 to physical 1)
    # or SWAP(1,2), CNOT(0,1) (if we move logical 2 to physical 1)
    # Our BFS-based implementation will choose one path. Let's trace it:
    # Path from 0 to 2 is [0, 1, 2]. Loop runs for len-2 = 1 time.
    # Swaps path[0] (0) and path[1] (1).
    # So we expect: SWAP(0, 1), then CNOT on the new positions.
    # After SWAP(0,1): logical 0 is on physical 1, logical 1 is on physical 0.
    # The CNOT's logical qubits are 0 and 2.
    # Logical 0 is now on physical 1.
    # Logical 2 is still on physical 2.
    # So the CNOT should be on physical qubits [1, 2].
    
    op_names = [op["name"] for op in physical_qc.operations]
    # With swap-back enabled we expect swap, cx, swap
    assert op_names == ["swap", "cx", "swap"]
    
    assert physical_qc.operations[0]["qubits"] == [0, 1]
    assert physical_qc.operations[1]["qubits"] == [1, 2]
    assert physical_qc.operations[2]["qubits"] == [0, 1]

def test_transpile_no_path():
    """Tests that the transpiler raises an error if no path exists."""
    circuit_desc = [{"name": "cx", "qubits": [0, 3]}]
    logical_qc = QASMParser.parse(circuit_desc, 4)
    
    # A disconnected architecture
    from qvm.architecture import TargetArchitecture
    arch = TargetArchitecture("Disconnected-4", 4, {(0, 1), (2, 3)}, {"cx"})
    transpiler = Transpiler(arch)
    
    with pytest.raises(RuntimeError, match="No path between qubits"):
        transpiler.transpile(logical_qc)


def test_transpilation_is_logically_correct():
    """
    Tests that the transpiled circuit is logically equivalent to the original
    by comparing the final statevectors of both. This is the ultimate test of correctness.
    """
    # 1. Define the scenario
    logical_circuit_desc = [
        {"name": "h", "qubits": [0]},
        {"name": "cx", "qubits": [0, 2]}
    ]
    logical_qc = QASMParser.parse(logical_circuit_desc, 3)
    arch = get_linear_architecture(3)
    simulator = Simulator()

    # 2. Get the expected statevector by simulating the LOGICAL circuit
    # The simulator doesn't care about connectivity, so this gives the "correct" answer.
    expected_state, _ = simulator.simulate(logical_qc)

    # 3. Get the actual statevector by transpiling and then simulating the PHYSICAL circuit
    transpiler = Transpiler(arch)
    physical_qc = transpiler.transpile(logical_qc)
    actual_state, _ = simulator.simulate(physical_qc)

    # 4. Assert that the results are the same (up to floating point tolerance)
    # This test will FAIL with the current transpiler implementation, proving the bug.
    assert np.allclose(expected_state, actual_state)


def test_sabre_reduces_swaps_for_repeated_far_gates():
    """
    SABRE strategy with restore_mapping=False should reuse routing and emit fewer swaps
    for consecutive distant gates.
    """
    circuit_desc = [
        {"name": "cx", "qubits": [0, 2]},
        {"name": "cx", "qubits": [0, 2]},
    ]
    logical_qc = QASMParser.parse(circuit_desc, 3)
    arch = get_linear_architecture(3)

    greedy = Transpiler(arch, strategy="greedy", restore_mapping=True).transpile(logical_qc)
    sabre = Transpiler(arch, strategy="sabre", restore_mapping=False).transpile(logical_qc)

    greedy_swaps = sum(1 for op in greedy.operations if op["name"] == "swap")
    sabre_swaps = sum(1 for op in sabre.operations if op["name"] == "swap")

    assert sabre_swaps < greedy_swaps
    # sanity: sabre should produce expected concise sequence swap, cx, cx
    assert [op["name"] for op in sabre.operations][0] == "swap"


def test_sabre_handles_ancillas_and_adjacent_restore():
    """SABRE with logical_qubits < arch_qubits must not KeyError and restores via valid edges."""
    qc = QuantumCircuit(2)
    qc.add_operation("h", [0])
    qc.add_operation("cx", [0, 1])

    # Force a SWAP by placing non-adjacent gate (0, 3) on 4-qubit linear chain using 4-qubit circuit or 2q+measure
    qc4 = QuantumCircuit(3)
    qc4.add_operation("cx", [0, 2])
    arch5 = get_linear_architecture(5)
    t = Transpiler(arch5, strategy="sabre", restore_mapping=True)
    phys = t.transpile(qc4)
    for op in phys.operations:
        if op["name"] == "swap":
            assert arch5.is_connected(op["qubits"][0], op["qubits"][1])
    assert t.last_final_layout == {0: 0, 1: 1, 2: 2}


def test_risk_fsabre_detours_around_degraded_and_drifting_coupler():
    from qvm.noise import DeviceBackend
    from qvm.preflight import _logical_state_fidelity
    from qvm.simulator import DensityMatrixSimulator

    dev = DeviceBackend.fake_5q_bowtie(degraded_edge=(0, 1), degraded_error=0.14, healthy_error=0.005)
    arch = dev.to_target_architecture()
    nm = dev.to_noise_model()

    qc_ghz = QuantumCircuit(5)
    qc_ghz.add_operation("h", [0])
    for i in range(4):
        qc_ghz.add_operation("cx", [i, i + 1])

    psi_ideal, _ = Simulator().simulate(qc_ghz)
    t_hop = Transpiler(arch, strategy="sabre", restore_mapping=False, expand_swaps=True)
    qc_hop = t_hop.transpile(qc_ghz)

    t_fsabre = Transpiler(arch, strategy="fsabre", restore_mapping=False, expand_swaps=True)
    qc_fsabre = t_fsabre.transpile(qc_ghz)

    dm = DensityMatrixSimulator(max_qubits=5)
    fid_hop = _logical_state_fidelity(dm.simulate_density_matrix(qc_hop, nm), psi_ideal, t_hop.last_final_layout, 5)
    fid_fsabre = _logical_state_fidelity(dm.simulate_density_matrix(qc_fsabre, nm), psi_ideal, t_fsabre.last_final_layout, 5)
    assert fid_fsabre > fid_hop + 0.04

    # Under bimodal TLS drift (nominal mu=1.85% < 2.4% detour threshold), Risk-FSABRE holds higher p5 tail
    drift_dev = DeviceBackend.fake_5q_drifting()
    d_arch = drift_dev.to_target_architecture()
    t_det = Transpiler(d_arch, strategy="fsabre", restore_mapping=False, expand_swaps=True)
    qc_det = t_det.transpile(qc_ghz)
    t_risk = Transpiler(d_arch, strategy="risk_fsabre", risk_kappa=2.0, staleness_hours=1.0, restore_mapping=False, expand_swaps=True)
    qc_risk = t_risk.transpile(qc_ghz)

    rng = np.random.default_rng(2026)
    fids_det, fids_risk = [], []
    for _ in range(40):
        d_nm, _ = drift_dev.sample_drifted_noise_model(rng, staleness_hours=1.0)
        fids_det.append(_logical_state_fidelity(dm.simulate_density_matrix(qc_det, d_nm), psi_ideal, t_det.last_final_layout, 5))
        fids_risk.append(_logical_state_fidelity(dm.simulate_density_matrix(qc_risk, d_nm), psi_ideal, t_risk.last_final_layout, 5))
    assert np.percentile(fids_risk, 5) > np.percentile(fids_det, 5)


def test_zne_aware_isolates_high_readout_qubit_from_observable():
    from qvm.architecture import get_linear_architecture
    from qvm.observable import Hamiltonian

    # Linear-3 where physical qubit 0 has 12% readout error, qubits 1 & 2 have 0.5% readout error
    arch = get_linear_architecture(3)
    arch.readout_errors = [0.12, 0.005, 0.005]
    arch.edge_errors = {(0, 1): 0.01, (1, 2): 0.01}

    qc = QuantumCircuit(2)
    qc.add_operation("h", [0])
    qc.add_operation("cx", [0, 1])
    obs = Hamiltonian.from_dict({"ZZ": 1.0})

    t_zne = Transpiler(arch, strategy="zne_aware", restore_mapping=False, observable=obs, shots=2000)
    _ = t_zne.transpile(qc)
    # zne_aware should place logical {0, 1} onto physical {1, 2}, isolating noisy readout qubit 0
    assert set(t_zne.last_final_layout.values()) == {1, 2}
