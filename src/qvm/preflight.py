# src/qvm/preflight.py

"""
Pre-Flight Fidelity Predictor & ZNE Help-vs-Harm Advisor for QVM.

Combines:
  - Analytical Estimated Success Probability (ESP) across physical topologies
  - Exact Density-Matrix calibration verification (for n <= 7)
  - Calibration-drift stress testing (p5 tail fidelity across sampled drift draws)
  - Finite-shot ZNE Help-vs-Harm break-even & Neyman shot allocation analysis
"""

from __future__ import annotations

import copy
import math
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from qvm.architecture import TargetArchitecture
from qvm.ir import QuantumCircuit
from qvm.mitigation import (
    ReadoutMitigator,
    neyman_shot_allocation,
    neyman_variance_factor,
    ols_extrapolation_weights,
    variance_amplification,
)
from qvm.noise import DeviceBackend, NoiseModel
from qvm.observable import Hamiltonian
from qvm.simulator import DensityMatrixSimulator, Simulator
from qvm.transpiler import Transpiler


def _logical_state_fidelity(
    rho: np.ndarray,
    psi_ideal: np.ndarray,
    final_layout: Dict[int, int],
    n_phys: int,
) -> float:
    """Compute ``<psi_ideal | rho_logical | psi_ideal>`` tracing unused physical qubits."""
    n_log = len(final_layout)
    if n_log == n_phys:
        phys_to_log = {p: l for l, p in final_layout.items()}
        ket_src = [0] * n_log
        for a in range(n_phys):
            p = n_phys - 1 - a
            l = phys_to_log[p]
            ket_src[n_log - 1 - l] = a
        bra_src = [n_phys + a for a in ket_src]
        rho_t = np.moveaxis(
            rho.reshape([2] * (2 * n_phys)),
            ket_src + bra_src,
            list(range(2 * n_phys)),
        )
        rho_log = rho_t.reshape(2 ** n_log, 2 ** n_log)
    else:
        used_phys = set(final_layout.values())
        rho_t = rho.reshape([2] * (2 * n_phys))
        ket_labels = list(range(n_phys))
        bra_labels = [n_phys + i for i in range(n_phys)]
        for p in range(n_phys):
            if p not in used_phys:
                ax = n_phys - 1 - p
                bra_labels[ax] = ket_labels[ax]
        out_ket = [ket_labels[n_phys - 1 - final_layout[l]] for l in reversed(range(n_log))]
        out_bra = [bra_labels[n_phys - 1 - final_layout[l]] for l in reversed(range(n_log))]
        rho_log = np.einsum(rho_t, ket_labels + bra_labels, out_ket + out_bra).reshape(
            2 ** n_log, 2 ** n_log
        )
    return float(np.real(np.conj(psi_ideal) @ rho_log @ psi_ideal))


def _map_observable_to_physical(
    observable: Hamiltonian,
    final_layout: Dict[int, int],
    n_log: int,
    n_phys: int,
) -> Hamiltonian:
    """Embed a logical ``n_log`` Hamiltonian onto physical qubits via ``final_layout``."""
    from qvm.observable import PauliOp

    terms = []
    for term in observable.terms:
        chars = ["I"] * n_phys
        for i, ch in enumerate(term.pauli_string):
            if ch != "I":
                l_q = n_log - 1 - i
                p_q = final_layout.get(l_q, l_q)
                chars[n_phys - 1 - p_q] = ch
        terms.append(PauliOp("".join(chars), term.coeff))
    return Hamiltonian(terms)


def estimate_esp(
    circuit: QuantumCircuit,
    architecture: TargetArchitecture,
    noise_model: Optional[NoiseModel] = None,
    *,
    risk_kappa: float = 0.0,
    staleness_hours: float = 1.0,
    include_readout: bool = True,
    swap_cx_equiv: float = 3.0,
    active_qubits: Optional[Sequence[int]] = None,
) -> float:
    """Analytical Estimated Success Probability (ESP) for a physical circuit."""
    lowered = circuit.lowered()
    esp = 1.0
    p1_default = float(architecture.single_gate_error)

    for op in lowered.operations:
        name, qubits = op["name"], op["qubits"]
        if name in ("barrier", "delay", "measure", "label", "jump", "classical_op"):
            continue
        if name == "swap":
            u, v = qubits[0], qubits[1]
            if risk_kappa > 0.0 or architecture.edge_errors:
                err = architecture.effective_edge_error(
                    u, v, risk_kappa=risk_kappa, staleness_hours=staleness_hours
                )
            elif noise_model is not None:
                err = noise_model.get_error_rate("cx", [u, v])
            else:
                err = 0.01
            esp *= max(0.0, 1.0 - err) ** swap_cx_equiv
        elif len(qubits) >= 2:
            for idx in range(len(qubits) - 1):
                u, v = qubits[idx], qubits[idx + 1]
                if risk_kappa > 0.0 or architecture.edge_errors:
                    err = architecture.effective_edge_error(
                        u, v, risk_kappa=risk_kappa, staleness_hours=staleness_hours
                    )
                elif noise_model is not None:
                    err = noise_model.get_error_rate(name, [u, v])
                else:
                    err = 0.01
                esp *= max(0.0, 1.0 - err)
        elif len(qubits) == 1:
            p1 = p1_default
            if p1 <= 0.0 and noise_model is not None:
                p1 = noise_model.get_error_rate(name, qubits)
            esp *= max(0.0, 1.0 - p1)

    if include_readout:
        if active_qubits is not None:
            ro_qubits = list(active_qubits)
        else:
            measured = Simulator._extract_measured_qubits(lowered)
            ro_qubits = measured if measured else list(range(lowered.num_qubits))
        for q in ro_qubits:
            eps_ro = 0.0
            if noise_model is not None and noise_model.get_readout_error(q) is not None:
                eps_ro = noise_model.get_readout_error_rate(q)
            elif q < len(architecture.readout_errors):
                eps_ro = architecture.readout_errors[q]
            esp *= max(0.0, 1.0 - eps_ro)

    return float(min(1.0, max(0.0, esp)))


def evaluate_zne_help_vs_harm(
    circuit: QuantumCircuit,
    observable: Optional[Hamiltonian],
    noise_model: Optional[NoiseModel],
    total_shots: int,
    *,
    scales: Sequence[float] = (1.0, 2.0, 3.0),
    extrapolation: str = "linear",
    mitigate_readout: bool = True,
    dm_exact_raw: Optional[float] = None,
    dm_exact_ideal: Optional[float] = None,
    esp_gate: Optional[float] = None,
    single_shot_variance: Optional[float] = None,
) -> Dict[str, Any]:
    """Predict whether finite-shot ZNE helps or harms MSE vs equal-budget raw sampling."""
    scales_list = [float(s) for s in scales]
    deg = (len(scales_list) - 1) if extrapolation == "richardson" else 1
    gamma = variance_amplification(scales_list, degree=deg)
    k_pts = len(scales_list)
    alloc_neyman = neyman_shot_allocation(scales_list, max(k_pts, total_shots), degree=deg)

    if single_shot_variance is not None:
        h_var_scale = max(1e-9, float(single_shot_variance))
    elif observable is not None and observable.terms:
        # Typical non-maximally-mixed Pauli variance (~0.5 * sum c_i^2; exact eigenstate has < 1)
        h_var_scale = 0.5 * sum(
            float(t.coeff) ** 2 for t in observable.terms if not t.is_identity()
        )
        h_var_scale = max(1e-9, h_var_scale)
    else:
        h_var_scale = 0.5

    ro_var_factor = 1.0
    mean_ro = 0.0
    has_ro = False
    if noise_model is not None and noise_model._readout_errors:
        has_ro = True
        ro_rates = []
        for q in range(circuit.num_qubits):
            r = noise_model.get_readout_error_rate(q)
            if r > 0:
                ro_rates.append(r)
                ro_var_factor *= max(1e-3, 1.0 - 2.0 * min(0.49, r)) ** -2
        mean_ro = float(np.mean(ro_rates)) if ro_rates else 0.0

    ro_amp_for_zne = ro_var_factor if (has_ro and mitigate_readout) else 1.0
    eff_var_mult_eq = k_pts * gamma * ro_amp_for_zne
    neyman_mult = neyman_variance_factor(scales_list, degree=deg)
    eff_var_mult_neyman = neyman_mult * ro_amp_for_zne
    neyman_savings_pct = max(0.0, (1.0 - (neyman_mult / (k_pts * gamma))) * 100.0) if gamma > 0 else 0.0
    std_ratio_per_point = math.sqrt(gamma * ro_amp_for_zne)
    std_ratio_equal_budget = math.sqrt(eff_var_mult_eq)

    if dm_exact_raw is not None and dm_exact_ideal is not None:
        bias_raw = abs(float(dm_exact_raw) - float(dm_exact_ideal))
    elif esp_gate is not None:
        bias_raw = (1.0 - esp_gate) * math.sqrt(h_var_scale)
    else:
        bias_raw = 0.05 * math.sqrt(h_var_scale)

    bias_ro = (1.0 - math.prod((1.0 - 2.0 * min(0.49, noise_model.get_readout_error_rate(q))) for q in range(circuit.num_qubits) if noise_model and noise_model.get_readout_error_rate(q) > 0)) * 0.5 * math.sqrt(h_var_scale) if has_ro else 0.0

    if has_ro and not mitigate_readout:
        bias_zne = max(bias_ro, 0.1 * bias_raw)
    elif extrapolation == "linear":
        bias_zne = 0.12 * bias_raw
    else:
        bias_zne = 0.03 * bias_raw

    n_tot = max(1, int(total_shots))
    raw_eq_rmse = math.sqrt(bias_raw ** 2 + h_var_scale / n_tot)
    zne_rmse = math.sqrt(bias_zne ** 2 + (eff_var_mult_eq * h_var_scale) / n_tot)
    zne_neyman_rmse = math.sqrt(bias_zne ** 2 + (eff_var_mult_neyman * h_var_scale) / n_tot)

    bias_gap_sq = bias_raw ** 2 - bias_zne ** 2
    if bias_gap_sq > 1e-12 and eff_var_mult_eq > 1.0:
        min_shots = int(math.ceil((eff_var_mult_eq - 1.0) * h_var_scale / bias_gap_sq))
    else:
        min_shots = None
    if bias_gap_sq > 1e-12 and eff_var_mult_neyman > 1.0:
        min_shots_neyman = int(math.ceil((eff_var_mult_neyman - 1.0) * h_var_scale / bias_gap_sq))
    else:
        min_shots_neyman = None

    # Sensitivity band (±25% residual-bias perturbation) so break-even shots convey real uncertainty
    min_shots_neyman_range: Optional[List[int]] = None
    if min_shots_neyman is not None:
        lo_gap = max(1e-12, bias_raw ** 2 - (1.25 * bias_zne) ** 2)
        hi_gap = max(1e-12, bias_raw ** 2 - (0.75 * bias_zne) ** 2)
        n_opt = int(math.ceil((eff_var_mult_neyman - 1.0) * h_var_scale / hi_gap))
        n_cons = int(math.ceil((eff_var_mult_neyman - 1.0) * h_var_scale / lo_gap))
        min_shots_neyman_range = [min(n_opt, n_cons), max(n_opt, n_cons)]

    if has_ro and not mitigate_readout and bias_ro >= 0.4 * max(bias_raw, 1e-9):
        verdict = "APPLY_REM_FIRST"
    elif zne_rmse < raw_eq_rmse:
        verdict = "APPLY_REM_AND_ZNE" if (has_ro and mitigate_readout) else "APPLY_ZNE"
    else:
        verdict = "RAW_EQUAL_BUDGET_BETTER"

    return {
        "verdict": verdict,
        "zne_helps": verdict in ("APPLY_ZNE", "APPLY_REM_AND_ZNE"),
        "total_shots": n_tot,
        "scales": scales_list,
        "extrapolation": extrapolation,
        "variance_amplification": float(gamma),
        "neyman_variance_factor": float(neyman_mult),
        "neyman_shot_savings_pct": float(round(neyman_savings_pct, 2)),
        "readout_variance_factor": float(ro_amp_for_zne),
        "std_inflation_per_point": float(std_ratio_per_point),
        "std_inflation_equal_budget": float(std_ratio_equal_budget),
        "predicted_raw_eq_rmse": float(raw_eq_rmse),
        "predicted_zne_rmse": float(zne_rmse),
        "predicted_zne_neyman_rmse": float(zne_neyman_rmse),
        "estimated_raw_bias": float(bias_raw),
        "estimated_zne_residual_bias": float(bias_zne),
        "mean_readout_error": float(mean_ro),
        "min_recommended_shots": min_shots,
        "min_recommended_shots_neyman": min_shots_neyman,
        "min_recommended_shots_neyman_range": min_shots_neyman_range,
        "neyman_shots": alloc_neyman,
    }


def _bootstrap_percentile_ci(
    samples: np.ndarray,
    *,
    q: float = 5.0,
    n_boot: int = 400,
    rng: Optional[np.random.Generator] = None,
) -> List[float]:
    """Non-parametric bootstrap 95% CI for percentile ``q`` of Monte Carlo drift samples."""
    arr = np.asarray(samples, dtype=float)
    if arr.size == 0:
        return [0.0, 0.0]
    if arr.size == 1 or float(arr.max() - arr.min()) <= 1e-12:
        val = float(arr[0])
        return [val, val]
    gen = rng if rng is not None else np.random.default_rng(0)
    idx = gen.integers(0, arr.size, size=(n_boot, arr.size))
    boot_vals = np.percentile(arr[idx], q, axis=1)
    lo, hi = np.percentile(boot_vals, [2.5, 97.5])
    return [float(min(1.0, max(0.0, lo))), float(min(1.0, max(0.0, hi)))]


def _apply_degraded_override(
    device: DeviceBackend,
    degraded_edge: Optional[Tuple[int, int]],
    degraded_error: Optional[float],
) -> DeviceBackend:
    if degraded_edge is None or degraded_error is None:
        return device
    key = (min(int(degraded_edge[0]), int(degraded_edge[1])), max(int(degraded_edge[0]), int(degraded_edge[1])))
    if key not in device.topology:
        return device
    dev_copy = copy.deepcopy(device)
    default_err = float(dev_copy.two_gate_errors.get("cx", dev_copy.two_gate_errors.get("default", 0.01)))
    if not dev_copy.edge_two_gate_errors:
        dev_copy.edge_two_gate_errors = {e: default_err for e in dev_copy.topology}
    if not dev_copy.edge_error_stds:
        dev_copy.edge_error_stds = {e: 0.002 for e in dev_copy.topology}
    dev_copy.edge_two_gate_errors[key] = float(min(0.99, max(0.0, degraded_error)))
    dev_copy.edge_error_stds[key] = max(dev_copy.edge_error_stds.get(key, 0.0), 0.04)
    return dev_copy


def run_preflight_advisor(
    circuit: QuantumCircuit,
    *,
    topologies: Optional[List[DeviceBackend]] = None,
    observable: Optional[Hamiltonian] = None,
    total_shots: int = 1500,
    risk_kappa: float = 2.0,
    staleness_hours: float = 1.0,
    zne_scales: Sequence[float] = (1.0, 2.0, 3.0),
    drift_draws: int = 30,
    drift_mode: str = "auto",
    degraded_edge: Optional[Tuple[int, int]] = None,
    degraded_error: Optional[float] = None,
    degraded_device: Optional[str] = None,
    seed: int = 42,
    checkpoint: Optional[Callable[[], None]] = None,
) -> Dict[str, Any]:
    """Run multi-topology Pre-Flight Viability + Calibration-Drift + ZNE Help-vs-Harm check.

    ``drift_mode`` controls the Monte Carlo drift loop (baseline exact DM verification still runs
    for all non-dynamic topologies with ``n_phys <= 7``):
      - ``"auto"`` (default): exact DM drift draws for ``n_phys <= 5``; DM-calibrated analytical
        ESP drift draws for ``n_phys >= 6`` (avoids 90+ heavy 7Q density-matrix runs on hosted CPUs).
      - ``"analytical"``: calibrated analytical ESP drift draws for every topology.
      - ``"dm"``: exact DM drift draws for all ``n_phys <= 7`` topologies.

    ``checkpoint`` is called before each topology and each drift draw; it may raise to abort the
    run (e.g. a server time budget or a client cancellation) without waiting for the full sweep.
    """
    if drift_mode not in ("auto", "analytical", "dm"):
        raise ValueError(f"Unsupported drift_mode '{drift_mode}'. Expected 'auto', 'analytical', or 'dm'.")
    if topologies is None:
        candidates = [
            DeviceBackend.fake_5q_device(),
            DeviceBackend.fake_5q_drifting(),
            DeviceBackend.fake_4q_ring(),
            DeviceBackend.fake_7q_heterogeneous(),
        ]
        if circuit.num_qubits > 7:
            n_large = max(12, circuit.num_qubits)
            edges_l = [(i, i + 1) for i in range(n_large - 1)]
            for i in range(0, n_large - 4, 4):
                edges_l.append((i, i + 4))
            topo_dict = {e: True for e in edges_l}
            edge_errs = {e: (0.045 if i % 5 == 2 else 0.011) for i, e in enumerate(edges_l)}
            edge_stds = {e: (0.025 if i % 5 == 2 else 0.0025) for i, e in enumerate(edges_l)}
            candidates.append(
                DeviceBackend(
                    name=f"fake_{n_large}q_analytical",
                    num_qubits=n_large,
                    topology=topo_dict,
                    t1_times=[100e3] * n_large,
                    t2_times=[80e3] * n_large,
                    single_gate_errors={"default": 0.0012},
                    two_gate_errors={"cx": 0.011, "cz": 0.011, "swap": 0.033},
                    readout_errors=[0.022] * n_large,
                    gate_times={"single": 35, "cx": 280, "measure": 950},
                    edge_two_gate_errors=edge_errs,
                    edge_error_stds=edge_stds,
                )
            )
    else:
        candidates = list(topologies)

    devices_with_fault: List[Tuple[DeviceBackend, bool]] = []
    deg_key = (
        (min(int(degraded_edge[0]), int(degraded_edge[1])), max(int(degraded_edge[0]), int(degraded_edge[1])))
        if degraded_edge is not None and degraded_error is not None
        else None
    )
    for d in candidates:
        if d.num_qubits < circuit.num_qubits:
            continue
        target_match = degraded_device is None or d.name == degraded_device
        if deg_key is not None and target_match and deg_key in d.topology:
            devices_with_fault.append((_apply_degraded_override(d, degraded_edge, degraded_error), True))
        else:
            devices_with_fault.append((d, False))
    if not devices_with_fault:
        raise ValueError(
            f"No topology has enough qubits for circuit ({circuit.num_qubits} qubits)."
        )

    eval_qc = Simulator._strip_terminal_measures(circuit).lowered()
    sv_sim = Simulator()
    is_dyn = sv_sim._is_dynamic(eval_qc)
    psi_ideal = None
    ideal_exp = None
    if not is_dyn:
        psi_ideal, _ = sv_sim.simulate(eval_qc)
        if observable is not None:
            ideal_exp = float(sv_sim.expectation_value(eval_qc, observable))

    rng = np.random.default_rng(seed)
    boot_rng = np.random.default_rng(int(seed) + 10_007)
    dm_sim = DensityMatrixSimulator(max_qubits=7)

    results: List[Dict[str, Any]] = []
    for dev, fault_injected in devices_with_fault:
        if checkpoint is not None:
            checkpoint()
        arch = dev.to_target_architecture()
        nm = dev.to_noise_model()
        n_phys = dev.num_qubits
        can_dm = (n_phys <= 7) and (not is_dyn) and (psi_ideal is not None)

        # Compile baseline Hop-SABRE, static F-SABRE, and Drift-Robust Risk-FSABRE
        t_sabre = Transpiler(arch, strategy="sabre", restore_mapping=False, expand_swaps=True)
        qc_sabre = t_sabre.transpile(eval_qc)
        lay_sabre = dict(t_sabre.last_final_layout or {i: i for i in range(eval_qc.num_qubits)})

        t_fsabre = Transpiler(
            arch, strategy="fsabre", restore_mapping=False, optimize_layout=True, expand_swaps=True
        )
        qc_fsabre = t_fsabre.transpile(eval_qc)
        lay_fsabre = dict(t_fsabre.last_final_layout or {i: i for i in range(eval_qc.num_qubits)})

        t_risk = Transpiler(
            arch,
            strategy="risk_fsabre",
            restore_mapping=False,
            risk_kappa=risk_kappa,
            staleness_hours=staleness_hours,
            optimize_layout=True,
            expand_swaps=True,
        )
        qc_risk = t_risk.transpile(eval_qc)
        lay_risk = dict(t_risk.last_final_layout or {i: i for i in range(eval_qc.num_qubits)})

        # Analytical ESP estimates
        esp_sabre = estimate_esp(qc_sabre, arch, nm, active_qubits=list(lay_sabre.values()))
        esp_fsabre = estimate_esp(qc_fsabre, arch, nm, active_qubits=list(lay_fsabre.values()))
        esp_risk = estimate_esp(qc_risk, arch, nm, active_qubits=list(lay_risk.values()))
        esp_risk_gate = estimate_esp(
            qc_risk, arch, nm, include_readout=False, active_qubits=list(lay_risk.values())
        )

        # Exact DM calibration check (strictly only when n_phys <= 7 and non-dynamic; never alias ESP as DM!)
        dm_fid_sabre: Optional[float] = None
        dm_fid_fsabre: Optional[float] = None
        dm_fid_risk: Optional[float] = None
        dm_raw_exp = None
        if can_dm:
            rho_s = dm_sim.simulate_density_matrix(qc_sabre, noise_model=nm)
            rho_f = dm_sim.simulate_density_matrix(qc_fsabre, noise_model=nm)
            rho_r = dm_sim.simulate_density_matrix(qc_risk, noise_model=nm)
            dm_fid_sabre = _logical_state_fidelity(rho_s, psi_ideal, lay_sabre, n_phys)
            dm_fid_fsabre = _logical_state_fidelity(rho_f, psi_ideal, lay_fsabre, n_phys)
            dm_fid_risk = _logical_state_fidelity(rho_r, psi_ideal, lay_risk, n_phys)
            if observable is not None:
                obs_phys = _map_observable_to_physical(observable, lay_risk, eval_qc.num_qubits, n_phys)
                dm_raw_exp = dm_sim.expectation_value(
                    qc_risk, obs_phys, noise_model=nm, include_readout=bool(nm._readout_errors)
                )

        # Drift stress test
        use_dm_drift = can_dm and (drift_mode == "dm" or (drift_mode == "auto" and n_phys <= 5))
        cal_s = (dm_fid_sabre / esp_sabre) if (can_dm and dm_fid_sabre is not None and esp_sabre > 1e-9) else 1.0
        cal_f = (dm_fid_fsabre / esp_fsabre) if (can_dm and dm_fid_fsabre is not None and esp_fsabre > 1e-9) else 1.0
        cal_r = (dm_fid_risk / esp_risk) if (can_dm and dm_fid_risk is not None and esp_risk > 1e-9) else 1.0
        drift_method = "dm" if use_dm_drift else ("esp_calibrated" if can_dm else "esp_analytical")

        n_draws = max(5, int(drift_draws))
        vals_s, vals_f, vals_r = [], [], []
        for _ in range(n_draws):
            if checkpoint is not None:
                checkpoint()
            drifted_nm, drawn_edges = dev.sample_drifted_noise_model(
                rng, staleness_hours=staleness_hours
            )
            if use_dm_drift:
                vals_s.append(_logical_state_fidelity(dm_sim.simulate_density_matrix(qc_sabre, drifted_nm), psi_ideal, lay_sabre, n_phys))
                vals_f.append(_logical_state_fidelity(dm_sim.simulate_density_matrix(qc_fsabre, drifted_nm), psi_ideal, lay_fsabre, n_phys))
                vals_r.append(_logical_state_fidelity(dm_sim.simulate_density_matrix(qc_risk, drifted_nm), psi_ideal, lay_risk, n_phys))
            else:
                drifted_arch = copy.copy(arch)
                drifted_arch.edge_errors = drawn_edges
                vals_s.append(min(1.0, max(0.0, cal_s * estimate_esp(qc_sabre, drifted_arch, drifted_nm, active_qubits=list(lay_sabre.values())))))
                vals_f.append(min(1.0, max(0.0, cal_f * estimate_esp(qc_fsabre, drifted_arch, drifted_nm, active_qubits=list(lay_fsabre.values())))))
                vals_r.append(min(1.0, max(0.0, cal_r * estimate_esp(qc_risk, drifted_arch, drifted_nm, active_qubits=list(lay_risk.values())))))

        arr_s = np.asarray(vals_s, dtype=float)
        arr_f = np.asarray(vals_f, dtype=float)
        arr_r = np.asarray(vals_r, dtype=float)

        p5_risk = float(np.percentile(arr_r, 5))
        p95_risk = float(np.percentile(arr_r, 95))
        p5_risk_ci = _bootstrap_percentile_ci(arr_r, q=5.0, rng=boot_rng)
        p5_hop_ci = _bootstrap_percentile_ci(arr_s, q=5.0, rng=boot_rng)
        if p5_risk >= 0.75:
            verdict = "RECOMMENDED"
        elif p5_risk >= 0.70:
            verdict = "VIABLE"
        else:
            verdict = "RISK / DO NOT RUN"

        hvh = evaluate_zne_help_vs_harm(
            qc_risk,
            observable,
            nm,
            total_shots=total_shots,
            scales=zne_scales,
            extrapolation="linear",
            mitigate_readout=True,
            dm_exact_raw=dm_raw_exp,
            dm_exact_ideal=ideal_exp,
            esp_gate=esp_risk_gate,
        )

        cx_sabre = sum(1 for op in qc_sabre.operations if op["name"] == "cx")
        cx_risk = sum(1 for op in qc_risk.operations if op["name"] == "cx")

        results.append(
            {
                "topology": dev.name,
                "num_qubits": n_phys,
                "dm_verified": bool(can_dm),
                "drift_method": drift_method,
                "fault_injected": bool(fault_injected),
                "cx_hop_sabre": cx_sabre,
                "cx_risk_fsabre": cx_risk,
                "esp_hop_sabre": float(esp_sabre),
                "esp_risk_fsabre": float(esp_risk),
                "dm_fidelity_hop_sabre": float(dm_fid_sabre) if dm_fid_sabre is not None else None,
                "dm_fidelity_fsabre": float(dm_fid_fsabre) if dm_fid_fsabre is not None else None,
                "dm_fidelity_risk_fsabre": float(dm_fid_risk) if dm_fid_risk is not None else None,
                "esp_dm_abs_error": float(abs(esp_risk - dm_fid_risk)) if dm_fid_risk is not None else None,
                "drift_hop_p5": float(np.percentile(arr_s, 5)),
                "drift_hop_p5_ci": p5_hop_ci,
                "drift_fsabre_p5": float(np.percentile(arr_f, 5)),
                "drift_risk_mean": float(arr_r.mean()),
                "drift_risk_p5": p5_risk,
                "drift_risk_p5_ci": p5_risk_ci,
                "drift_risk_p95": p95_risk,
                "drift_risk_min": float(arr_r.min()),
                "drift_risk_std": float(arr_r.std()),
                "drift_hop_std": float(arr_s.std()),
                "risk_layout": lay_risk,
                "edges": [[u, v] for (u, v) in dev.topology],
                "edge_errors": {f"{u}-{v}": float(arch.edge_errors.get((min(u, v), max(u, v)), 0.01)) for (u, v) in dev.topology},
                "verdict": verdict,
                "help_vs_harm": hvh,
            }
        )

    best = max(
        results,
        key=lambda r: (
            r["drift_risk_p5"],
            r["dm_fidelity_risk_fsabre"] if r["dm_fidelity_risk_fsabre"] is not None else r["esp_risk_fsabre"],
        ),
    )
    fid_str = (
        f"DM fid={best['dm_fidelity_risk_fsabre']*100:.2f}%"
        if best["dm_verified"] and best["dm_fidelity_risk_fsabre"] is not None
        else f"ESP={best['esp_risk_fsabre']*100:.2f}% (analytical)"
    )
    return {
        "topologies": results,
        "recommended_topology": best["topology"],
        "drift_mode": drift_mode,
        "help_vs_harm": best["help_vs_harm"],
        "summary": (
            f"Best topology: {best['topology']} "
            f"(p5 tail={best['drift_risk_p5']*100:.2f}%, "
            f"{fid_str}, "
            f"ZNE verdict={best['help_vs_harm']['verdict']})."
        ),
    }
