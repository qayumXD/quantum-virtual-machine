# tests/test_preflight.py

"""Unit and integration tests for src/qvm/preflight.py."""

import numpy as np

from qvm.ir import QuantumCircuit
from qvm.noise import DeviceBackend
from qvm.observable import Hamiltonian
from qvm.preflight import estimate_esp, evaluate_zne_help_vs_harm, run_preflight_advisor


def test_estimate_esp_decreases_with_deeper_noisy_circuit():
    dev = DeviceBackend.fake_5q_bowtie()
    arch = dev.to_target_architecture()
    nm = dev.to_noise_model()

    qc_clean = QuantumCircuit(3)
    qc_clean.add_operation("h", [1])
    qc_clean.add_operation("cx", [1, 2])

    qc_bad = QuantumCircuit(3)
    qc_bad.add_operation("h", [0])
    qc_bad.add_operation("cx", [0, 1])  # 14% degraded link

    assert estimate_esp(qc_clean, arch, nm) > estimate_esp(qc_bad, arch, nm)


def test_help_vs_harm_flips_with_shot_budget():
    from benchmarks.algos.q31_vqe_h2 import H, ansatz

    qc = ansatz([0.0, 0.0, 0.0, 0.22])
    nm_gate = DeviceBackend.fake_5q_bowtie(degraded_error=0.01, healthy_error=0.01, readout_error=0.0).to_noise_model()

    low_budget = evaluate_zne_help_vs_harm(
        qc, H, nm_gate, total_shots=1500, scales=(1.0, 1.5, 2.0),
        dm_exact_raw=-1.83954, dm_exact_ideal=-1.85728,
    )
    high_budget = evaluate_zne_help_vs_harm(
        qc, H, nm_gate, total_shots=15000, scales=(1.0, 1.5, 2.0),
        dm_exact_raw=-1.83954, dm_exact_ideal=-1.85728,
    )
    assert low_budget["verdict"] == "RAW_EQUAL_BUDGET_BETTER"
    assert high_budget["verdict"] == "APPLY_ZNE"
    assert low_budget["min_recommended_shots"] is not None
    assert 3000 < low_budget["min_recommended_shots"] < 12000



def test_help_vs_harm_returns_its_rmse_model_inputs():
    """The shot explorer redraws RMSE(n) = sqrt(bias^2 + m * var / n) from these fields."""
    from benchmarks.algos.q31_vqe_h2 import H, ansatz

    nm = DeviceBackend.fake_5q_bowtie().to_noise_model()
    h = evaluate_zne_help_vs_harm(
        ansatz([0.0, 0.0, 0.0, 0.22]), H, nm, total_shots=2000,
        dm_exact_raw=-1.83954, dm_exact_ideal=-1.85728,
    )
    v, n = h["single_shot_variance"], h["total_shots"]
    b_raw, b_zne = h["estimated_raw_bias"], h["estimated_zne_residual_bias"]
    assert np.sqrt(b_raw**2 + v / n) == h["predicted_raw_eq_rmse"]
    assert np.sqrt(b_zne**2 + h["eff_var_mult_eq"] * v / n) == h["predicted_zne_rmse"]
    assert np.sqrt(b_zne**2 + h["eff_var_mult_neyman"] * v / n) == h["predicted_zne_neyman_rmse"]
    assert h["eff_var_mult_neyman"] < h["eff_var_mult_eq"]  # Neyman never needs more shots

def test_run_preflight_advisor_multi_topology_and_fault_injection():
    qc = QuantumCircuit(4)
    qc.add_operation("h", [0])
    for i in range(3):
        qc.add_operation("cx", [i, i + 1])

    obs = Hamiltonian.from_dict({"ZZZZ": 1.0})
    report = run_preflight_advisor(
        qc,
        observable=obs,
        total_shots=2000,
        risk_kappa=2.0,
        staleness_hours=1.0,
        drift_draws=15,
        degraded_edge=(0, 1),
        degraded_error=0.14,
        seed=42,
    )
    assert len(report["topologies"]) == 4
    assert report["recommended_topology"] in {t["topology"] for t in report["topologies"]}
    drifting = next(t for t in report["topologies"] if t["topology"] == "fake_5q_drifting")
    assert drifting["drift_risk_p5"] >= drifting["drift_hop_p5"]


def test_preflight_auto_drift_mode_uses_dm_for_5q_and_calibrated_esp_for_7q():
    """Auto drift mode keeps exact DM baseline on 7Q while avoiding 90 heavy 7Q DM drift draws."""
    qc = QuantumCircuit(2)
    qc.add_operation("h", [0])
    qc.add_operation("cx", [0, 1])

    rep_auto = run_preflight_advisor(qc, drift_draws=10, drift_mode="auto", seed=7)
    assert rep_auto["drift_mode"] == "auto"
    row_5q = next(t for t in rep_auto["topologies"] if t["topology"] == "fake_5q_drifting")
    row_7q = next(t for t in rep_auto["topologies"] if t["topology"] == "fake_7q_hetero")
    assert row_5q["dm_verified"] is True and row_5q["drift_method"] == "dm"
    assert row_7q["dm_verified"] is True and row_7q["drift_method"] == "esp_calibrated"
    assert 0.0 <= row_7q["drift_risk_p5"] <= 1.0

    rep_ana = run_preflight_advisor(qc, drift_draws=10, drift_mode="analytical", seed=7)
    assert all(t["drift_method"] == "esp_calibrated" for t in rep_ana["topologies"])


def test_degraded_device_scopes_fault_to_target_chip_only():
    """Injecting a TLS fault with degraded_device only mutates that chip, never sibling topologies."""
    qc = QuantumCircuit(3)
    qc.add_operation("h", [0])
    qc.add_operation("cx", [0, 1])
    qc.add_operation("cx", [1, 2])

    rep = run_preflight_advisor(
        qc,
        drift_draws=12,
        drift_mode="analytical",
        degraded_edge=(0, 1),
        degraded_error=0.25,
        degraded_device="fake_5q_drifting",
        seed=42,
    )
    by_name = {t["topology"]: t for t in rep["topologies"]}
    assert by_name["fake_5q_drifting"]["fault_injected"] is True
    assert by_name["fake_5q_drifting"]["edge_errors"]["0-1"] == 0.25
    assert by_name["fake_5q"]["fault_injected"] is False
    assert by_name["fake_5q"]["edge_errors"]["0-1"] < 0.1
    assert by_name["fake_4q_ring"]["fault_injected"] is False


def test_preflight_bootstrap_p5_ci_is_valid_and_reproducible():
    """Every topology row reports a valid, reproducible 95% bootstrap CI around drift p5."""
    qc = QuantumCircuit(3)
    qc.add_operation("h", [0])
    qc.add_operation("cx", [0, 1])
    qc.add_operation("cx", [1, 2])

    r1 = run_preflight_advisor(qc, drift_draws=20, drift_mode="analytical", seed=99)
    r2 = run_preflight_advisor(qc, drift_draws=20, drift_mode="analytical", seed=99)
    for row1, row2 in zip(r1["topologies"], r2["topologies"]):
        lo, hi = row1["drift_risk_p5_ci"]
        assert 0.0 <= lo <= hi <= 1.0
        assert lo <= row1["drift_risk_p5"] + 1e-9
        assert row1["drift_risk_p5"] <= hi + 1e-9
        assert row1["drift_risk_p5_ci"] == row2["drift_risk_p5_ci"]


def test_preflight_checkpoint_can_abort_the_sweep_early():
    """The checkpoint hook runs before each topology and drift draw, so a raise stops work promptly."""
    qc = QuantumCircuit(2)
    qc.add_operation("h", [0])
    qc.add_operation("cx", [0, 1])
    calls = {"n": 0}

    class Stop(Exception):
        pass

    def checkpoint():
        calls["n"] += 1
        if calls["n"] > 3:
            raise Stop()

    try:
        run_preflight_advisor(qc, drift_draws=30, checkpoint=checkpoint)
    except Stop:
        pass
    else:  # pragma: no cover
        raise AssertionError("checkpoint raise did not propagate")
    assert calls["n"] == 4


def _ghz(n):
    qc = QuantumCircuit(n)
    qc.add_operation("h", [0])
    for i in range(n - 1):
        qc.add_operation("cx", [i, i + 1])
    return qc


def test_compare_routers_same_strategy_is_an_exact_tie():
    from qvm.preflight import compare_routers

    r = compare_routers(_ghz(3), DeviceBackend.fake_5q_drifting(), "risk_fsabre", "risk_fsabre", drift_draws=20)
    p = r["paired"]
    assert r["verdict"] == "NO_CLEAR_DIFFERENCE" and p["verdict_typical"] == "NO_CLEAR_DIFFERENCE"
    assert p["mean_diff"] == 0.0 and p["p5_diff"] == 0.0 and p["ties"] == 20
    assert r["a"]["drift_samples"] == r["b"]["drift_samples"]


def test_compare_routers_paired_statistics_are_consistent():
    from qvm.preflight import compare_routers

    r = compare_routers(_ghz(5), DeviceBackend.fake_7q_heterogeneous(), "sabre", "risk_fsabre", drift_draws=60)
    p, a, b = r["paired"], r["a"], r["b"]
    diffs = np.asarray(p["diffs"])
    assert len(diffs) == r["drift_draws"] == 60
    assert np.allclose(diffs, np.asarray(b["drift_samples"]) - np.asarray(a["drift_samples"]))
    assert p["b_wins"] + p["a_wins"] + p["ties"] == 60
    assert np.isclose(p["mean_diff"], diffs.mean())
    assert np.isclose(p["p5_diff"], b["drift_p5"] - a["drift_p5"])
    assert p["mean_diff_ci"][0] <= p["mean_diff"] <= p["mean_diff_ci"][1]
    assert p["p5_diff_ci"][0] <= p["p5_diff"] <= p["p5_diff_ci"][1]
    # Drift-aware routing avoids the poor P1-P4 link on the T-shaped chip: fewer SWAPs, clear win.
    assert b["swaps"] < a["swaps"] and r["verdict"] == "B_BETTER"
    assert r["drift_method"] == "esp_calibrated" and a["dm_fidelity"] is not None


def test_compare_routers_dynamic_circuit_uses_fast_estimate_only():
    from qvm.preflight import compare_routers

    qc = QuantumCircuit(2)
    qc.add_classical_register("c", 2)
    qc.add_operation("h", [0])
    qc.add_operation("measure", [0], target_bit=("c", 0))
    qc.add_operation("x", [1], condition={"register": "c", "index": 0, "value": 1})
    r = compare_routers(qc, DeviceBackend.fake_5q_drifting(), drift_draws=10)
    assert r["dm_verified"] is False and r["drift_method"] == "esp_analytical"
    assert r["a"]["dm_fidelity"] is None and r["b"]["dm_fidelity"] is None


def test_compare_routers_validates_inputs_and_injects_faults():
    import pytest
    from qvm.preflight import compare_routers

    with pytest.raises(ValueError):
        compare_routers(_ghz(2), DeviceBackend.fake_5q_drifting(), "sabre", "bogus")
    with pytest.raises(ValueError):
        compare_routers(_ghz(5), DeviceBackend.fake_4q_ring())
    r = compare_routers(_ghz(3), DeviceBackend.fake_5q_drifting(), drift_draws=10, degraded_edge=(2, 3), degraded_error=0.2)
    assert r["fault_injected"] is True
    r = compare_routers(_ghz(3), DeviceBackend.fake_5q_device(), drift_draws=10, degraded_edge=(0, 4), degraded_error=0.2)
    assert r["fault_injected"] is False  # (0, 4) is not a link on the linear chip


def test_compare_routers_checkpoint_stops_early():
    import pytest
    from qvm.preflight import compare_routers

    calls = {"n": 0}

    class Stop(Exception):
        pass

    def checkpoint():
        calls["n"] += 1
        if calls["n"] > 4:
            raise Stop()

    with pytest.raises(Stop):
        compare_routers(_ghz(3), DeviceBackend.fake_5q_drifting(), drift_draws=200, checkpoint=checkpoint)
    assert calls["n"] == 5


def test_neyman_break_even_range_has_no_upper_limit_when_bias_gap_can_vanish():
    """BL-012: a 25% larger residual bias leaving no gap must read 'no limit', not ~1e12 shots."""
    from qvm.noise import NoiseChannel, NoiseModel

    qc = QuantumCircuit(2)
    qc.add_operation("h", [0])
    qc.add_operation("cx", [0, 1])
    nm = NoiseModel()
    nm.add_all_qubit_quantum_error(NoiseChannel.depolarizing(0.002), ["h"])
    nm.add_all_qubit_quantum_error(NoiseChannel.depolarizing_2q(0.002), ["cx"])
    for q in range(2):
        nm.add_readout_error(np.array([[0.978, 0.022], [0.022, 0.978]]), [q])
    h = evaluate_zne_help_vs_harm(qc, Hamiltonian.from_dict({"ZZ": 1.0}), nm, total_shots=1000, mitigate_readout=False)
    lo, hi = h["min_recommended_shots_neyman_range"]
    assert h["min_recommended_shots_neyman"] is not None and lo <= h["min_recommended_shots_neyman"]
    assert hi is None
    assert 1.25 * h["estimated_zne_residual_bias"] >= h["estimated_raw_bias"] > h["estimated_zne_residual_bias"]


def test_borderline_verdict_flags_ci_crossing_a_threshold():
    """BL-008: the verdict keeps its point-estimate threshold but says when the CI crosses one."""
    from qvm.preflight import _verdict_is_borderline

    assert _verdict_is_borderline("RECOMMENDED", [0.72, 0.80]) is True
    assert _verdict_is_borderline("RECOMMENDED", [0.76, 0.80]) is False
    assert _verdict_is_borderline("VIABLE", [0.71, 0.76]) is True
    assert _verdict_is_borderline("VIABLE", [0.705, 0.74]) is False
    assert _verdict_is_borderline("RISK / DO NOT RUN", [0.60, 0.71]) is True
    assert _verdict_is_borderline("RISK / DO NOT RUN", [0.50, 0.65]) is False
    qc = QuantumCircuit(2)
    qc.add_operation("h", [0])
    qc.add_operation("cx", [0, 1])
    report = run_preflight_advisor(qc, drift_draws=10)
    for row in report["topologies"]:
        assert row["verdict_borderline"] == _verdict_is_borderline(row["verdict"], row["drift_risk_p5_ci"])
