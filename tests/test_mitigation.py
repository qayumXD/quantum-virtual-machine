# tests/test_mitigation.py

"""Unit and integration tests for src/qvm/mitigation.py and noisy VQA wiring."""

import numpy as np
import pytest

from qvm.ir import QuantumCircuit
from qvm.mitigation import (
    ReadoutMitigator,
    apply_zne,
    extrapolate_exponential,
    extrapolate_linear,
    extrapolate_richardson,
    fold_circuit_global,
    fold_circuit_local,
    neyman_shot_allocation,
    ols_extrapolation_weights,
    variance_amplification,
    verify_symmetry_postselect,
)
from qvm.noise import DeviceBackend, NoiseChannel, NoiseModel
from qvm.observable import Hamiltonian
from qvm.parameter import Parameter
from qvm.qaoa import QAOA
from qvm.simulator import DensityMatrixSimulator, Simulator
from qvm.vqe import VQE


def _h2_hamiltonian_and_opt():
    from benchmarks.algos.q31_vqe_h2 import H, OFFSET, ansatz, exact_ground

    # Optimal params found via noiseless VQE (or direct small opt)
    from scipy.optimize import minimize

    sv = Simulator()
    res = minimize(
        lambda p: OFFSET + sv.expectation_value(ansatz([float(x) for x in p]), H),
        [0.1, 0.1, 0.1, 0.1],
        method="Nelder-Mead",
        options={"maxiter": 400, "xatol": 1e-6, "fatol": 1e-9},
    )
    return H, OFFSET, ansatz([float(x) for x in res.x]), exact_ground()


def test_unitary_folding_preserves_ideal_statevector():
    qc = QuantumCircuit(2)
    qc.add_operation("h", [0])
    qc.add_operation("rx", [0], params=[0.7])
    qc.add_operation("ry", [1], params=[-0.4])
    qc.add_operation("s", [0])
    qc.add_operation("t", [1])
    qc.add_operation("sx", [0])
    qc.add_operation("cx", [0, 1])
    qc.add_operation("rzz", [0, 1], params=[0.3])

    sv = Simulator()
    ref, _ = sv.simulate(qc)

    for scale in (1.0, 1.5, 2.0, 3.0):
        folded_loc, eff = fold_circuit_local(qc, scale, stratified=True)
        assert eff >= 1.0
        psi_loc, _ = sv.simulate(folded_loc)
        assert abs(np.vdot(ref, psi_loc)) ** 2 == pytest.approx(1.0, abs=1e-12)

    for odd in (1, 3, 5):
        folded_glob = fold_circuit_global(qc, odd)
        psi_glob, _ = sv.simulate(folded_glob)
        assert abs(np.vdot(ref, psi_glob)) ** 2 == pytest.approx(1.0, abs=1e-12)


def test_ols_weights_variance_amp_and_neyman_allocation():
    w_15 = ols_extrapolation_weights([1.0, 1.5, 2.0], degree=1)
    np.testing.assert_allclose(w_15, [11 / 6, 1 / 3, -7 / 6], atol=1e-10)
    assert variance_amplification([1.0, 1.5, 2.0], degree=1) == pytest.approx(29 / 6, abs=1e-10)
    assert variance_amplification([1.0, 2.0, 3.0], degree=1) == pytest.approx(7 / 3, abs=1e-10)

    alloc = neyman_shot_allocation([1.0, 1.5, 2.0], total_shots=1000, degree=1)
    assert sum(alloc) == 1000
    assert alloc[0] > alloc[2] > alloc[1]


def test_extrapolators_recover_noiseless_limit():
    scales = [1.0, 2.0, 3.0]
    true_zero = -1.857
    c, a, b = -0.5, true_zero - (-0.5), 0.12
    vals = [c + a * np.exp(-b * s) for s in scales]

    val_lin, _ = extrapolate_linear(scales, vals)
    val_rich, _ = extrapolate_richardson(scales, vals)
    val_exp, _ = extrapolate_exponential(scales, vals)

    assert abs(val_exp - true_zero) < 1e-10
    assert abs(val_rich - true_zero) < abs(val_lin - true_zero) < 0.05


def test_apply_zne_both_scaling_modes_and_readout_mitigation_on_h2():
    H, offset, qc_opt, exact = _h2_hamiltonian_and_opt()
    sim = Simulator()

    # Gate-noise-only fake_5q parameters
    nm_gate = NoiseModel()
    nm_gate.add_all_qubit_quantum_error(
        NoiseChannel.depolarizing(0.001),
        ["h", "x", "y", "z", "rx", "ry", "rz", "p", "sx", "sxdg", "s", "sdg", "t", "tdg", "id"],
    )
    nm_gate.add_all_qubit_quantum_error(NoiseChannel.depolarizing_2q(0.01), ["cx", "cz", "swap"])

    raw_e = offset + sim.run_with_noise(qc_opt, H, nm_gate)
    zne_fold = offset + apply_zne(
        qc_opt, H, sim, nm_gate, [1.0, 3.0, 5.0], scale_method="folding", extrapolation="exponential"
    )
    zne_scale = offset + apply_zne(
        qc_opt, H, sim, nm_gate, [1.0, 1.5, 2.0], scale_method="noise_model", extrapolation="richardson"
    )

    assert abs(raw_e - exact) > 0.01
    assert abs(zne_fold - exact) < 1e-4
    assert abs(zne_scale - exact) < 1e-4

    # Full fake_5q_device includes readout error: ZNE without REM hits readout floor,
    # whereas mitigate_readout=True recovers exact ground energy.
    nm_full = DeviceBackend.fake_5q_device().to_noise_model()
    zne_no_rem = offset + apply_zne(
        qc_opt, H, sim, nm_full, [1.0, 3.0, 5.0],
        scale_method="folding", extrapolation="exponential", mitigate_readout=False,
    )
    zne_with_rem = offset + apply_zne(
        qc_opt, H, sim, nm_full, [1.0, 3.0, 5.0],
        scale_method="folding", extrapolation="exponential", mitigate_readout=True,
    )
    assert abs(zne_no_rem - exact) > 0.02
    assert abs(zne_with_rem - exact) < 1e-4



@pytest.mark.parametrize("model", ["linear", "richardson", "exponential"])
def test_zne_fit_params_reproduce_the_extrapolated_value(model):
    """The returned fit is the curve that produced the λ=0 estimate, so a chart can draw it."""
    _, _, qc_opt, _ = _h2_hamiltonian_and_opt()
    H = _h2_hamiltonian_and_opt()[0]
    nm = DeviceBackend.fake_5q_device().to_noise_model()
    res = apply_zne(
        qc_opt, H, Simulator(), nm, [1.0, 3.0, 5.0],
        scale_method="folding", extrapolation=model, mitigate_readout=True, return_details=True,
    )
    params = np.asarray(res.fit_params)
    if res.fit_model == "exponential":
        c, a, b = params
        model_at = lambda x: c + a * np.exp(-b * x)  # noqa: E731
    else:
        assert res.fit_model == "polynomial"
        model_at = lambda x: np.polyval(params, x)  # noqa: E731
    assert model_at(0.0) == pytest.approx(res.mitigated_value, abs=1e-9)
    # Linear and exponential are least-squares fits; Richardson interpolates every point exactly.
    if model == "richardson":
        for x, y in zip(res.effective_scales, res.expectation_values):
            assert model_at(x) == pytest.approx(y, abs=1e-9)
    if model == "exponential":
        assert res.fit_model == "exponential" and len(params) == 3


def test_readout_mitigator_counts_and_symmetry_postselect():
    counts = {"01": 450, "10": 450, "00": 50, "11": 50}
    filtered, surv = verify_symmetry_postselect(counts, "ZZ", expected_eigenvalue=-1)
    assert filtered == {"01": 450, "10": 450}
    assert surv == pytest.approx(0.9)

    nm = NoiseModel()
    cm = np.array([[0.95, 0.05], [0.05, 0.95]])
    nm.add_readout_error(cm, [0, 1])
    mit = ReadoutMitigator.from_noise_model(nm, 2)
    qc = QuantumCircuit(2)
    qc.add_operation("h", [0])
    qc.add_operation("cx", [0, 1])
    dm = DensityMatrixSimulator()
    rho = dm.simulate_density_matrix(qc, noise_model=nm)
    p_ro = dm.get_probabilities(rho, noise_model=nm, num_qubits=2)
    p_mit = mit.mitigate_probabilities(p_ro)
    np.testing.assert_allclose(p_mit, [0.5, 0.0, 0.0, 0.5], atol=1e-10)


def test_vqe_and_qaoa_noise_and_mitigation_wiring():
    theta = Parameter("theta")

    def ansatz(bindings):
        qc = QuantumCircuit(2)
        qc.add_operation("ry", [0], params=[bindings[theta]])
        qc.add_operation("cx", [0, 1])
        return qc

    H = Hamiltonian.from_dict({"ZZ": -1.0, "ZI": 0.5})
    nm = NoiseModel()
    nm.add_all_qubit_quantum_error(NoiseChannel.depolarizing_2q(0.05), ["cx"])
    nm.add_readout_error(np.array([[0.96, 0.04], [0.04, 0.96]]), [0, 1])

    vqe_raw = VQE(ansatz, H, noise_model=nm, optimizer="cobyla")
    res_raw = vqe_raw.run([theta], initial_params=np.array([0.3]), max_iterations=40)

    vqe_mit = VQE(
        ansatz, H, noise_model=nm, optimizer="cobyla",
        mitigation="rem+zne", zne_kwargs={"scale_factors": [1.0, 3.0, 5.0], "extrapolation": "exponential"},
    )
    res_mit = vqe_mit.run([theta], initial_params=np.array([0.3]), max_iterations=40)
    # Exact ground state of -ZZ + 0.5*ZI on |00> gives -1.0 + 0.5 = -0.5, on |11> gives -1.0 - 0.5 = -1.5
    assert res_mit.optimal_energy < res_raw.optimal_energy

    cost_h = QAOA.maxcut_hamiltonian([(0, 1)], num_qubits=2)
    qaoa_mit = QAOA(
        cost_h, num_layers=1, noise_model=nm,
        mitigation="rem+zne", zne_kwargs={"scale_factors": [1.0, 3.0], "extrapolation": "linear"},
    )
    q_res = qaoa_mit.run(initial_gamma=np.array([0.5]), initial_beta=np.array([0.4]), max_iterations=15, shots=200)
    assert q_res.measurement_counts is not None
    assert sum(q_res.measurement_counts.values()) == 200


def test_terminal_multiple_measurements_not_dynamic_and_zne_compatible():
    qc = QuantumCircuit(2)
    qc.add_operation("h", [0])
    qc.add_operation("cx", [0, 1])
    qc.add_operation("measure", [0])
    qc.add_operation("measure", [1])

    sim = Simulator()
    assert not sim._is_dynamic(qc)
    counts = sim.sample(qc, shots=200, seed=42)
    assert "00" in counts and "11" in counts

    nm = NoiseModel()
    nm.add_all_qubit_quantum_error(NoiseChannel.depolarizing(0.02), ["h"])
    nm.add_all_qubit_quantum_error(NoiseChannel.depolarizing_2q(0.05), ["cx"])
    obs = Hamiltonian.from_dict({"ZZ": 1.0})
    zne_val = apply_zne(qc, obs, sim, nm, scale_factors=[1.0, 2.0, 3.0], extrapolation="exponential")
    assert zne_val > sim.expectation_value(qc, obs, noise_model=nm)
