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
