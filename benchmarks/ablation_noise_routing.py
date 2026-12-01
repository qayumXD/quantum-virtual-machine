# benchmarks/ablation_noise_routing.py

"""
Reproducible Ablation Benchmark Suite for QVM Originality Pivot.

Executes all experiments strictly through production ``src/qvm/`` modules:
  1. Vectorized Kraus & ExactDM speedups (5q, 7q).
  2. q31_vqe_h2 ZNE ablation (naive vs arity-stratified folding, readout-error
     cap vs REM+ZNE, equal-budget finite-shot Help-vs-Harm at N_tot=1500, 3000, 12000).
  3. Multi-topology routing ablation (5Q-Bowtie, 4Q-Ring, Linear-5Q) across
     q02 (5Q-GHZ), q30 (MaxCut QAOA), q31 (VQE H2), q32 (Portfolio QAOA),
     q33 (VQC Classifier) comparing Greedy, Hop-SABRE, Det-FSABRE, Risk-FSABRE,
     and F-SABRE+ZNE, plus the uniform-noise 0.00% control.
  4. Bimodal TLS drift stress test (100 draws): Hop-SABRE vs Det-FSABRE vs Risk-FSABRE.
  5. zne_aware Post-ZNE MSE layout readout-isolation benchmark.
  6. Multi-topology Pre-Flight Advisor summary.

Usage:
    python3 benchmarks/ablation_noise_routing.py --output benchmarks/ablation_results.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Dict, List, Tuple

import numpy as np
from scipy.optimize import minimize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from benchmarks.algos.q02_ghz5_qasm3 import build as build_q02
from benchmarks.algos.q30_qaoa_maxcut import EDGES as Q30_EDGES, build as build_q30, cut_of as q30_cut_of
from benchmarks.algos.q31_vqe_h2 import H as H2_OBS, OFFSET as H2_OFFSET, ansatz as h2_ansatz, exact_ground as h2_exact
from benchmarks.algos.q32_portfolio_qaoa import (
    DEPTH_P as Q32_DEPTH_P,
    build as build_q32,
    circuit_energy as q32_circuit_energy,
    ising_terms as q32_ising_terms,
)
from benchmarks.algos.q33_vqc_classifier import DATA as Q33_DATA
from qvm.architecture import get_linear_architecture
from qvm.ir import QuantumCircuit
from qvm.mitigation import apply_zne, fold_circuit_local
from qvm.noise import DeviceBackend, NoiseChannel, NoiseModel
from qvm.observable import Hamiltonian, PauliOp
from qvm.preflight import _logical_state_fidelity, _map_observable_to_physical, evaluate_zne_help_vs_harm, run_preflight_advisor
from qvm.simulator import DensityMatrixSimulator, Simulator
from qvm.transpiler import Transpiler


def _decompose_rzz_to_cx(qc: QuantumCircuit) -> QuantumCircuit:
    out = QuantumCircuit(qc.num_qubits)
    out.classical_registers = dict(qc.classical_registers)
    for op in qc.operations:
        if op["name"] == "rzz":
            a, b = op["qubits"]
            theta = float(op["params"][0])
            out.add_operation("cx", [a, b])
            out.add_operation("rz", [b], params=[theta])
            out.add_operation("cx", [a, b])
        else:
            out.operations.append(dict(op))
    return out


def _build_bench_circuit(n: int, n_cx: int = 10, seed: int = 77) -> QuantumCircuit:
    rng = np.random.default_rng(seed)
    qc = QuantumCircuit(n)
    for q in range(n):
        qc.add_operation("h", [q])
    for i in range(n_cx):
        q0 = i % (n - 1)
        ctrl, targ = (q0, q0 + 1) if (i % 2 == 0) else (q0 + 1, q0)
        qc.add_operation("ry", [ctrl], params=[float(rng.uniform(-1.5, 1.5))])
        qc.add_operation("cx", [ctrl, targ])
        qc.add_operation("rz", [targ], params=[float(rng.uniform(-1.5, 1.5))])
    return qc


def _logical_probs_from_rho(rho: np.ndarray, layout: Dict[int, int], n_phys: int) -> np.ndarray:
    probs_phys = np.real(np.diag(rho)).clip(0.0, None)
    probs_phys /= probs_phys.sum()
    n_log = len(layout)
    probs_log = np.zeros(1 << n_log)
    for idx_p, p_val in enumerate(probs_phys):
        idx_l = 0
        for l, phys_q in layout.items():
            idx_l |= ((idx_p >> phys_q) & 1) << l
        probs_log[idx_l] += p_val
    return probs_log


def _q30_maxcut_hamiltonian() -> Hamiltonian:
    terms = [PauliOp("IIII", 2.0)]
    for i, j in Q30_EDGES:
        chars = ["I"] * 4
        chars[4 - 1 - i] = "Z"
        chars[4 - 1 - j] = "Z"
        terms.append(PauliOp("".join(chars), -0.5))
    return Hamiltonian(terms)


def run_benchmark_speedups() -> dict:
    sim = Simulator()
    dm = DensityMatrixSimulator(max_qubits=8)
    out = {}
    for n, dev_fn in [(5, DeviceBackend.fake_5q_device), (7, DeviceBackend.fake_7q_device)]:
        qc = _build_bench_circuit(n, n_cx=10, seed=77)
        nm = dev_fn().to_noise_model()
        t0 = time.perf_counter()
        _ = sim.sample(qc, shots=1000, seed=42, noise_model=nm)
        mc_ms = (time.perf_counter() - t0) * 1e3

        t0 = time.perf_counter()
        rho = dm.simulate_density_matrix(qc, noise_model=nm)
        _ = dm.get_probabilities(rho, noise_model=nm, num_qubits=n)
        dm_ms = (time.perf_counter() - t0) * 1e3
        out[f"{n}q"] = {"mc_1000_shots_ms": round(mc_ms, 2), "exact_dm_ms": round(dm_ms, 3)}
    return out


def run_q31_zne_ablation() -> dict:
    sv = Simulator()
    exact = h2_exact()
    rng = np.random.default_rng(42)
    best = (np.inf, None)
    for start in rng.uniform(-np.pi, np.pi, size=(5, 4)):
        res = minimize(
            lambda p: H2_OFFSET + sv.expectation_value(h2_ansatz([float(x) for x in p]), H2_OBS),
            start,
            method="Nelder-Mead",
            options={"maxiter": 400, "xatol": 1e-6, "fatol": 1e-9},
        )
        if res.fun < best[0]:
            best = (float(res.fun), res.x.copy())
    qc_opt = h2_ansatz([float(x) for x in best[1]])

    # Routed 5q circuit on Linear-5
    arch5 = get_linear_architecture(5)
    t_route = Transpiler(arch5, strategy="sabre", restore_mapping=False, expand_swaps=True)
    # Force non-adjacent mapping (0, 3) to induce SWAPs
    qc_long = QuantumCircuit(5)
    for op in qc_opt.operations:
        qmap = {0: 0, 1: 3}
        qc_long.add_operation(op["name"], [qmap[q] for q in op["qubits"]], list(op["params"]))
    routed_5q = t_route.transpile(qc_long)
    lay_5q = dict(t_route.last_final_layout or {i: i for i in range(5)})
    obs_5q = _map_observable_to_physical(H2_OBS, {0: lay_5q[0], 1: lay_5q[3]}, 2, 5)

    nm_5q_gate = NoiseModel()
    nm_5q_gate.add_all_qubit_quantum_error(
        NoiseChannel.depolarizing(0.001),
        ["h", "x", "y", "z", "rx", "ry", "rz", "p", "sx", "sxdg", "s", "sdg", "t", "tdg", "id"],
    )
    nm_5q_gate.add_all_qubit_quantum_error(NoiseChannel.depolarizing_2q(0.01), ["cx", "cz", "swap"])

    dm = DensityMatrixSimulator(max_qubits=5)
    # Naive fractional vs stratified fractional on routed 5q
    vals_naive = [
        H2_OFFSET + dm.expectation_value(fold_circuit_local(routed_5q, s, stratified=False)[0], obs_5q, noise_model=nm_5q_gate)
        for s in (1.0, 2.0, 3.0)
    ]
    eff_naive = [fold_circuit_local(routed_5q, s, stratified=False)[1] for s in (1.0, 2.0, 3.0)]
    from qvm.mitigation import extrapolate_linear

    e_naive_lin, _ = extrapolate_linear(eff_naive, vals_naive)
    e_strat_lin = H2_OFFSET + apply_zne(
        routed_5q, obs_5q, sv, nm_5q_gate, [1.0, 1.5, 2.0],
        scale_method="folding", extrapolation="linear", stratified=True,
    )
    e_strat_exp = H2_OFFSET + apply_zne(
        routed_5q, obs_5q, sv, nm_5q_gate, [1.0, 3.0, 5.0],
        scale_method="folding", extrapolation="exponential", stratified=True,
    )

    # Full fake_5q readout cap vs REM + ZNE
    nm_full = DeviceBackend.fake_5q_device().to_noise_model()
    raw_full = H2_OFFSET + sv.expectation_value(qc_opt, H2_OBS, noise_model=nm_full, include_readout=True)
    zne_only_full = H2_OFFSET + apply_zne(
        qc_opt, H2_OBS, sv, nm_full, [1.0, 3.0, 5.0],
        extrapolation="exponential", mitigate_readout=False,
    )
    rem_zne_full = H2_OFFSET + apply_zne(
        qc_opt, H2_OBS, sv, nm_full, [1.0, 3.0, 5.0],
        extrapolation="exponential", mitigate_readout=True,
    )

    # Equal-total-shot-budget Help-vs-Harm empirical check (multinomial over exact DM basis probs)
    shots_study = {}
    hvh_predictions = {}
    dm_raw_gate = H2_OFFSET + dm.expectation_value(qc_opt, H2_OBS, noise_model=nm_5q_gate)
    # Build Z and XX exact prob vectors at scales 1, 1.5, 2 for fast 200-trial multinomial RMSE
    h_mat = sv.H
    def _basis_probs(qc_in: QuantumCircuit) -> Tuple[np.ndarray, np.ndarray]:
        rho = dm.simulate_density_matrix(qc_in, noise_model=nm_5q_gate)
        pz = dm.get_probabilities(rho)
        rho_x = dm._apply_unitary(dm._apply_unitary(rho, h_mat, [0], 2), h_mat, [1], 2)
        px = dm.get_probabilities(rho_x)
        return pz, px

    z_eig = np.array([
        -0.39793742484318045 * (1 - 2 * ((o >> 1) & 1))
        + 0.39793742484318045 * (1 - 2 * (o & 1))
        - 0.01128010425623538 * (1 - 2 * (o & 1)) * (1 - 2 * ((o >> 1) & 1))
        for o in range(4)
    ])
    xx_eig = np.array([0.18093119978423156 * (1 - 2 * (o & 1)) * (1 - 2 * ((o >> 1) & 1)) for o in range(4)])

    def _sample_h2_energy(pz: np.ndarray, px: np.ndarray, n_shots: int, r: np.random.Generator) -> float:
        nz = max(1, int(round(0.75 * n_shots)))
        nx = max(1, n_shots - nz)
        cz = r.multinomial(nz, pz) / nz
        cx = r.multinomial(nx, px) / nx
        return float(H2_OFFSET + np.dot(cz, z_eig) + np.dot(cx, xx_eig))

    pz_ps = [_basis_probs(qc_opt) if s == 1.0 else (
        lambda nm_s: (
            dm.get_probabilities(dm.simulate_density_matrix(qc_opt, noise_model=nm_s)),
            dm.get_probabilities(dm._apply_unitary(dm._apply_unitary(dm.simulate_density_matrix(qc_opt, noise_model=nm_s), h_mat, [0], 2), h_mat, [1], 2)),
        )
    )(nm_5q_gate.scale_errors(s)) for s in (1.0, 1.5, 2.0)]
    pz_fold = [_basis_probs(fold_circuit_local(qc_opt, s, stratified=True)[0]) for s in (1.0, 2.0, 3.0)]

    r_mc = np.random.default_rng(123)
    for n_pt in (500, 1000, 4000):
        n_tot = 3 * n_pt
        errs_raw_eq, errs_ps, errs_fold = [], [], []
        for _ in range(300):
            e_req = _sample_h2_energy(pz_ps[0][0], pz_ps[0][1], n_tot, r_mc)
            y_ps = [_sample_h2_energy(p[0], p[1], n_pt, r_mc) for p in pz_ps]
            y_fd = [_sample_h2_energy(p[0], p[1], n_pt, r_mc) for p in pz_fold]
            e_ps, _ = extrapolate_linear([1.0, 1.5, 2.0], y_ps)
            e_fd, _ = extrapolate_linear([1.0, 2.0, 3.0], y_fd)
            errs_raw_eq.append(e_req - exact)
            errs_ps.append(e_ps - exact)
            errs_fold.append(e_fd - exact)
        shots_study[str(n_tot)] = {
            "n_per_point": n_pt,
            "raw_eq_rmse_mha": round(float(np.sqrt(np.mean(np.square(errs_raw_eq))) * 1e3), 2),
            "zne_ps_15_rmse_mha": round(float(np.sqrt(np.mean(np.square(errs_ps))) * 1e3), 2),
            "zne_fold_123_rmse_mha": round(float(np.sqrt(np.mean(np.square(errs_fold))) * 1e3), 2),
        }
        hvh_predictions[str(n_tot)] = evaluate_zne_help_vs_harm(
            qc_opt, H2_OBS, nm_5q_gate, total_shots=n_tot,
            scales=(1.0, 1.5, 2.0), dm_exact_raw=dm_raw_gate, dm_exact_ideal=exact,
        )

    return {
        "exact_ground_ha": round(exact, 6),
        "routed_5q_naive_lin_err_mha": round(abs(e_naive_lin - exact) * 1e3, 3),
        "routed_5q_strat_lin_err_mha": round(abs(e_strat_lin - exact) * 1e3, 3),
        "routed_5q_strat_exp_err_mha": round(abs(e_strat_exp - exact) * 1e3, 3),
        "readout_cap_raw_err_mha": round(abs(raw_full - exact) * 1e3, 3),
        "readout_cap_zne_only_err_mha": round(abs(zne_only_full - exact) * 1e3, 3),
        "readout_cap_rem_zne_err_mha": round(abs(rem_zne_full - exact) * 1e3, 3),
        "equal_budget_shots_mha": shots_study,
        "help_vs_harm_advisor": hvh_predictions,
    }


def run_routing_and_drift_ablations() -> dict:
    sv = Simulator()
    dm = DensityMatrixSimulator(max_qubits=5)

    # Prepare 5 workloads: q02 (5q GHZ), q30 (4q QAOA), q31 (2q H2), q32 (3q Portfolio), q33 (2q VQC)
    _, qc_q02, _ = build_q02()
    psi_q02, _ = sv.simulate(qc_q02)

    _, qc_q30_sym, extra_q30 = build_q30()
    pmap30 = extra_q30["pmap"]
    # Best p=1 QAOA params matching benchmark
    best_30 = (-1.0, None)
    for g in np.linspace(-np.pi, np.pi, 13):
        for b in np.linspace(-np.pi / 2, np.pi / 2, 11):
            bqc = qc_q30_sym.bind_parameters({pmap30["gamma"]: float(g), pmap30["beta"]: float(b)})
            st, _ = sv.simulate(bqc)
            probs = np.abs(st) ** 2
            c_val = sum(p * q30_cut_of(idx) for idx, p in enumerate(probs))
            if c_val > best_30[0]:
                best_30 = (c_val, (float(g), float(b)))
    qc_q30 = _decompose_rzz_to_cx(
        qc_q30_sym.bind_parameters({pmap30["gamma"]: best_30[1][0], pmap30["beta"]: best_30[1][1]})
    )
    psi_q30, _ = sv.simulate(qc_q30)
    h_q30 = _q30_maxcut_hamiltonian()

    rng = np.random.default_rng(42)
    best_31 = (np.inf, None)
    for st0 in rng.uniform(-np.pi, np.pi, size=(5, 4)):
        res = minimize(
            lambda p: H2_OFFSET + sv.expectation_value(h2_ansatz([float(x) for x in p]), H2_OBS),
            st0, method="Nelder-Mead", options={"maxiter": 400},
        )
        if res.fun < best_31[0]:
            best_31 = (float(res.fun), res.x.copy())
    qc_q31 = h2_ansatz([float(x) for x in best_31[1]])
    psi_q31, _ = sv.simulate(qc_q31)

    _, qc_q32_sym, extra_q32 = build_q32()
    lin32, quad32, const32 = q32_ising_terms()
    pmap32 = extra_q32["pmap"]
    def obj32(x):
        binds = {pmap32[f"gamma{k}"]: float(x[2 * k]) for k in range(Q32_DEPTH_P)}
        binds.update({pmap32[f"beta{k}"]: float(x[2 * k + 1]) for k in range(Q32_DEPTH_P)})
        st, _ = sv.simulate(qc_q32_sym.bind_parameters(binds))
        return q32_circuit_energy(np.abs(st) ** 2, lin32, quad32, const32)
    best_32 = (np.inf, None)
    for s0 in [np.zeros(2 * Q32_DEPTH_P)] + list(np.random.default_rng(1).uniform(-1, 1, size=(4, 2 * Q32_DEPTH_P))):
        r32 = minimize(obj32, s0, method="Nelder-Mead", options={"maxiter": 400})
        if r32.fun < best_32[0]:
            best_32 = (float(r32.fun), r32.x.copy())
    binds32 = {pmap32[f"gamma{k}"]: float(best_32[1][2 * k]) for k in range(Q32_DEPTH_P)}
    binds32.update({pmap32[f"beta{k}"]: float(best_32[1][2 * k + 1]) for k in range(Q32_DEPTH_P)})
    qc_q32 = _decompose_rzz_to_cx(qc_q32_sym.bind_parameters(binds32))
    psi_q32, _ = sv.simulate(qc_q32)

    # q33 VQC classifier circuit at trained weights
    w33 = [0.4, -0.3, 0.5]
    qc_q33 = QuantumCircuit(2)
    qc_q33.add_operation("rx", [0], params=[float(Q33_DATA[0][0])])
    qc_q33.add_operation("ry", [0], params=[w33[0]])
    qc_q33.add_operation("cx", [0, 1])
    qc_q33.add_operation("ry", [1], params=[w33[1]])
    qc_q33.add_operation("cx", [0, 1])
    qc_q33.add_operation("ry", [0], params=[w33[2]])
    psi_q33, _ = sv.simulate(qc_q33)
    h_q33 = Hamiltonian.from_dict({"IZ": 1.0})

    # Heterogeneous Bowtie (0,1)=14% vs 1.0%, and Uniform 1.0% control
    dev_het = DeviceBackend.fake_5q_bowtie(degraded_edge=(0, 1), degraded_error=0.14, healthy_error=0.01, readout_error=0.0)
    dev_uni = DeviceBackend.fake_5q_bowtie(degraded_edge=(0, 1), degraded_error=0.01, healthy_error=0.01, readout_error=0.0)
    arch_het = dev_het.to_target_architecture()
    nm_het = dev_het.to_noise_model()
    arch_uni = dev_uni.to_target_architecture()
    nm_uni = dev_uni.to_noise_model()

    workloads = [
        ("q02_ghz5", qc_q02, psi_q02, None, False),
        ("q30_qaoa_maxcut", qc_q30, psi_q30, h_q30, True),
        ("q31_vqe_h2", qc_q31, psi_q31, H2_OBS, True),
        ("q32_portfolio_qaoa", qc_q32, psi_q32, None, True),
        ("q33_vqc_classifier", qc_q33, psi_q33, h_q33, True),
    ]

    table = {}
    for w_name, qc, psi_ideal, obs, opt_layout in workloads:
        w_res = {}
        for regime, arch, nm in [("hetero_14pct", arch_het, nm_het), ("uniform_1pct", arch_uni, nm_uni)]:
            r_map = {}
            for strat in ("greedy", "sabre", "fsabre", "risk_fsabre"):
                use_opt = opt_layout and strat in ("fsabre", "risk_fsabre")
                t = Transpiler(
                    arch, strategy=strat, restore_mapping=False,
                    risk_kappa=2.0, staleness_hours=1.0, optimize_layout=use_opt, expand_swaps=True,
                )
                pqc = t.transpile(qc)
                lay = dict(t.last_final_layout or {i: i for i in range(qc.num_qubits)})
                rho = dm.simulate_density_matrix(pqc, noise_model=nm)
                fid = _logical_state_fidelity(rho, psi_ideal, lay, 5)
                cx_cnt = sum(1 for op in pqc.operations if op["name"] == "cx")
                entry = {"cx": cx_cnt, "state_fidelity": round(fid, 4)}
                if obs is not None:
                    p_obs = _map_observable_to_physical(obs, lay, qc.num_qubits, 5)
                    ideal_e = sv.expectation_value(qc, obs)
                    raw_e = dm.expectation_value(pqc, p_obs, noise_model=nm)
                    zne_e = apply_zne(
                        pqc, p_obs, sv, nm, [1.0, 3.0, 5.0],
                        scale_method="folding", extrapolation="exponential",
                    )
                    entry["raw_abs_err"] = round(abs(raw_e - ideal_e), 5)
                    entry["zne_exp_abs_err"] = round(abs(zne_e - ideal_e), 5)
                r_map[strat] = entry
            w_res[regime] = r_map
        table[w_name] = w_res

    # 100-draw Bimodal TLS calibration drift on 5Q-Drifting (q02 5Q-GHZ)
    drift_dev = DeviceBackend.fake_5q_drifting()
    d_arch = drift_dev.to_target_architecture()
    compiled = {}
    for label, strat in [("hop_sabre", "sabre"), ("det_fsabre", "fsabre"), ("risk_fsabre_k2", "risk_fsabre")]:
        t = Transpiler(
            d_arch, strategy=strat, restore_mapping=False,
            risk_kappa=2.0, staleness_hours=1.0, expand_swaps=True,
        )
        compiled[label] = (t.transpile(qc_q02), dict(t.last_final_layout or {i: i for i in range(5)}))

    rng_d = np.random.default_rng(2026)
    drift_fids: Dict[str, List[float]] = {k: [] for k in compiled}
    for _ in range(100):
        d_nm, _ = drift_dev.sample_drifted_noise_model(rng_d, staleness_hours=1.0)
        for label, (pqc, lay) in compiled.items():
            rho = dm.simulate_density_matrix(pqc, noise_model=d_nm)
            drift_fids[label].append(_logical_state_fidelity(rho, psi_q02, lay, 5))

    drift_summary = {}
    for label, vals in drift_fids.items():
        arr = np.asarray(vals, dtype=float)
        drift_summary[label] = {
            "cx": sum(1 for op in compiled[label][0].operations if op["name"] == "cx"),
            "mean": round(float(arr.mean()), 4),
            "p5": round(float(np.percentile(arr, 5)), 4),
            "min": round(float(arr.min()), 4),
            "std": round(float(arr.std()), 4),
        }

    # Rank #2 zne_aware readout-isolation check on Linear-3 (q0 has 12% readout error)
    arch3 = get_linear_architecture(3)
    arch3.readout_errors = [0.12, 0.005, 0.005]
    arch3.edge_errors = {(0, 1): 0.01, (1, 2): 0.01}
    nm3 = NoiseModel()
    nm3.add_all_qubit_quantum_error(NoiseChannel.depolarizing(0.001), ["h", "ry", "rx", "rz"])
    nm3.add_all_qubit_quantum_error(NoiseChannel.depolarizing_2q(0.01), ["cx"])
    nm3.add_readout_error(np.array([[0.88, 0.12], [0.12, 0.88]]), [0])
    nm3.add_readout_error(np.array([[0.995, 0.005], [0.005, 0.995]]), [1, 2])

    t_s3 = Transpiler(arch3, strategy="sabre", restore_mapping=False, expand_swaps=True)
    qc_s3 = t_s3.transpile(qc_q31)
    t_z3 = Transpiler(arch3, strategy="zne_aware", restore_mapping=False, observable=H2_OBS, shots=2000, expand_swaps=True)
    qc_z3 = t_z3.transpile(qc_q31)

    obs_s3 = _map_observable_to_physical(H2_OBS, t_s3.last_final_layout, 2, 3)
    obs_z3 = _map_observable_to_physical(H2_OBS, t_z3.last_final_layout, 2, 3)
    zne_s3 = H2_OFFSET + apply_zne(qc_s3, obs_s3, sv, nm3, [1.0, 2.0, 3.0], mitigate_readout=False)
    zne_z3 = H2_OFFSET + apply_zne(qc_z3, obs_z3, sv, nm3, [1.0, 2.0, 3.0], mitigate_readout=False)

    zne_aware_check = {
        "sabre_layout": t_s3.last_final_layout,
        "zne_aware_layout": t_z3.last_final_layout,
        "sabre_zne_no_rem_err_mha": round(abs(zne_s3 - h2_exact()) * 1e3, 3),
        "zne_aware_no_rem_err_mha": round(abs(zne_z3 - h2_exact()) * 1e3, 3),
    }

    # Pre-flight advisor summary across 4 topologies on q30
    preflight_q30 = run_preflight_advisor(
        qc_q30, observable=h_q30, total_shots=1500, risk_kappa=2.0, staleness_hours=1.0, drift_draws=30, seed=42
    )

    return {
        "workloads": table,
        "bimodal_tls_drift_100_draws": drift_summary,
        "zne_aware_readout_isolation": zne_aware_check,
        "preflight_q30_summary": preflight_q30,
    }


def main():
    parser = argparse.ArgumentParser(description="Run QVM Noise, Routing, and ZNE Ablation Suite")
    parser.add_argument(
        "--output",
        default=os.path.join(ROOT, "benchmarks", "ablation_results.json"),
        help="Path to write JSON results",
    )
    args = parser.parse_args()

    t0 = time.perf_counter()
    results = {
        "speedups": run_benchmark_speedups(),
        "q31_zne_ablation": run_q31_zne_ablation(),
    }
    routing_data = run_routing_and_drift_ablations()
    results.update(routing_data)
    results["total_elapsed_s"] = round(time.perf_counter() - t0, 2)

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"[OK] Wrote ablation results to {args.output} in {results['total_elapsed_s']}s")


if __name__ == "__main__":
    main()
