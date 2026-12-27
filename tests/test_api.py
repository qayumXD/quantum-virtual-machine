import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

# Only a missing optional dependency may skip this module; any other import error is a real failure
# (a blanket skip here once hid every API test in CI).
from api.app import app  # noqa: E402

client = TestClient(app)


def test_health():
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.headers.get("cache-control") == "no-store"
    assert resp.json()["status"] == "ok"


def test_run_json_bell_state():
    payload = {
        "source_type": "json",
        "circuit": [
            {"name": "h", "qubits": [0]},
            {"name": "cx", "qubits": [0, 1]},
        ],
        "nqubits": 2,
        "transpile": False,
        "shots": 0,
    }
    resp = client.post("/run", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    probs = data["probabilities"]
    assert pytest.approx(probs[0], rel=1e-6) == 0.5
    assert pytest.approx(probs[3], rel=1e-6) == 0.5
    assert data["counts"] is None
    assert data["openqasm2"].startswith("OPENQASM")


def test_run_qasm():
    qasm = """OPENQASM 2.0;
    include "qelib1.inc";
    qreg q[2];
    h q[0];
    cx q[0],q[1];
    """
    payload = {
        "source_type": "qasm",
        "qasm": qasm,
        "transpile": False,
        "shots": 0,
    }
    resp = client.post("/run", json=payload)
    assert resp.status_code == 200
    probs = resp.json()["probabilities"]
    assert pytest.approx(probs[0], rel=1e-6) == 0.5
    assert pytest.approx(probs[3], rel=1e-6) == 0.5


def test_run_json_with_shots_and_noise():
    payload = {
        "source_type": "json",
        "circuit": [
            {"name": "h", "qubits": [0]},
            {"name": "cx", "qubits": [0, 1]},
        ],
        "nqubits": 2,
        "transpile": True,
        "routing": "sabre",
        "shots": 200,
        "noise_depol": 0.05,
        "noise_readout": 0.01,
    }
    resp = client.post("/run", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    counts = data["counts"]
    assert counts is not None
    total = sum(counts.values())
    assert total == 200


def test_root():
    from qvm import __version__

    resp = client.get("/")
    assert resp.status_code == 200
    data = resp.json()
    assert "version" in data
    assert data["version"] == __version__
    assert "frontend" in data


def test_static_client_served():
    import os
    if not (os.path.exists("web/index.html") or os.path.exists("web/out")):
        pytest.skip("Static web client not present locally")
    resp = client.get("/web/index.html")
    assert resp.status_code == 200
    assert "QVM" in resp.text


def test_run_with_expectation_pauli():
    payload = {
        "source_type": "json",
        "nqubits": 2,
        "circuit": [
            {"name": "h", "qubits": [0]},
            {"name": "cx", "qubits": [0, 1]},
        ],
        "expectation_pauli": {"ZZ": 1.0, "XX": 1.0},
    }
    resp = client.post("/run", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["expectation_value"] is not None
    assert pytest.approx(data["expectation_value"], rel=1e-5) == 2.0


def test_run_openqasm3():
    qasm3 = """OPENQASM 3.0;
    include "stdgates.inc";
    qubit[2] q;
    h q[0];
    cx q[0], q[1];
    """
    payload = {
        "source_type": "qasm",
        "qasm": qasm3,
        "shots": 0,
    }
    resp = client.post("/run", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    probs = data["probabilities"]
    assert pytest.approx(probs[0], rel=1e-6) == 0.5
    assert pytest.approx(probs[3], rel=1e-6) == 0.5


def test_run_device_backend():
    payload = {
        "source_type": "json",
        "nqubits": 2,
        "circuit": [
            {"name": "h", "qubits": [0]},
            {"name": "cx", "qubits": [0, 1]},
        ],
        "device_backend": "fake_5q",
        "shots": 100,
    }
    resp = client.post("/run", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["noise_summary"] is not None


def test_run_missing_circuit_raises_400():
    payload = {
        "source_type": "json",
        "circuit": None,
        "nqubits": None,
    }
    resp = client.post("/run", json=payload)
    assert resp.status_code == 400
    assert "Parse error" in resp.json()["detail"]


def test_run_invalid_engine_raises_422():
    payload = {
        "source_type": "json",
        "circuit": [{"name": "h", "qubits": [0]}],
        "nqubits": 1,
        "engine": "invalid_engine",
    }
    resp = client.post("/run", json=payload)
    assert resp.status_code == 422


def test_run_density_matrix_with_risk_fsabre_and_zne():
    payload = {
        "source_type": "json",
        "nqubits": 2,
        "circuit": [
            {"name": "h", "qubits": [0]},
            {"name": "cx", "qubits": [0, 1]},
        ],
        "engine": "density_matrix",
        "transpile": True,
        "routing": "risk_fsabre",
        "device_backend": "fake_5q_bowtie",
        "expectation_pauli": {"ZZ": 1.0, "XX": 1.0},
        "enable_zne": True,
        "zne_extrapolation": "exponential",
        "mitigate_readout": True,
        "shots": 1000,
    }
    resp = client.post("/run", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["expectation_value"] is not None
    assert data["mitigated_expectation"] is not None
    assert abs(data["mitigated_expectation"] - 2.0) < abs(data["expectation_value"] - 2.0)
    assert data["esp_estimate"] is not None
    assert data["zne_details"] is not None
    assert data["help_vs_harm"] is not None

    zd = data["zne_details"]
    assert zd["fit_model"] == "exponential" and len(zd["fit_params"]) == 3
    c, a, b = zd["fit_params"]
    assert c + a == pytest.approx(zd["mitigated_value"], abs=1e-9)
    # ideal_value is the noise-free <H> of the same circuit: <ZZ> + <XX> = 2 for a Bell pair.
    ideal = client.post("/run", json={**payload, "device_backend": None, "enable_zne": False}).json()
    assert zd["ideal_value"] == pytest.approx(2.0, abs=1e-9)
    assert zd["ideal_value"] == pytest.approx(ideal["expectation_value"], abs=1e-9)


def test_preflight_endpoint():
    payload = {
        "source_type": "json",
        "nqubits": 3,
        "circuit": [
            {"name": "h", "qubits": [0]},
            {"name": "cx", "qubits": [0, 1]},
            {"name": "cx", "qubits": [1, 2]},
        ],
        "total_shots": 1500,
        "risk_kappa": 2.0,
        "staleness_hours": 1.0,
        "drift_draws": 10,
        "degraded_edge": [0, 1],
        "degraded_error": 0.14,
        "expectation_pauli": {"ZZZ": 1.0},
    }
    resp = client.post("/preflight", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["topologies"]) == 4
    assert data["recommended_topology"]
    assert "help_vs_harm" in data
    assert "cost_analysis" in data
    assert len(data["cost_analysis"]["vendors"]) >= 5


def test_bell_state_pre_measurement_probs_and_mps_no_nan():
    bell_qasm = """OPENQASM 3.0;
    qubit[2] q;
    bit[2] c;
    h q[0];
    cx q[0], q[1];
    c[0] = measure q[0];
    c[1] = measure q[1];
    """
    # AUD-01: analytical probs are 50/50 even with terminal measurements
    r_sv = client.post("/run", json={"source_type": "qasm", "qasm": bell_qasm, "shots": 200, "seed": 42, "include_plots": False})
    assert r_sv.status_code == 200
    d_sv = r_sv.json()
    assert pytest.approx(d_sv["probabilities"][0], rel=1e-5) == 0.5
    assert pytest.approx(d_sv["probabilities"][3], rel=1e-5) == 0.5
    assert d_sv["counts"] is not None
    assert d_sv["execution_time_ms"] > 0

    # NEW-01: MPS Bell State runs cleanly without NaN HTTP 500
    r_mps = client.post("/run", json={"source_type": "qasm", "qasm": bell_qasm, "engine": "mps", "shots": 200, "seed": 42, "include_plots": False})
    assert r_mps.status_code == 200
    d_mps = r_mps.json()
    assert pytest.approx(d_mps["probabilities"][0], rel=1e-5) == 0.5
    assert pytest.approx(d_mps["probabilities"][3], rel=1e-5) == 0.5
    assert set(d_mps["counts"].keys()).issubset({"00", "11"})


def test_mps_noise_rejected_and_api4_bounds_and_safe_docs():
    # NEW-04: MPS rejects noisy simulation instead of silently ignoring noise
    r_noisy_mps = client.post(
        "/run",
        json={
            "source_type": "json",
            "nqubits": 2,
            "circuit": [{"name": "h", "qubits": [0]}, {"name": "cx", "qubits": [0, 1]}],
            "engine": "mps",
            "device_backend": "fake_5q",
        },
    )
    assert r_noisy_mps.status_code == 400

    # AUD-05: OWASP API4 bounds reject negative shots
    r_neg = client.post(
        "/run",
        json={"source_type": "json", "nqubits": 1, "circuit": [{"name": "h", "qubits": [0]}], "shots": -5},
    )
    assert r_neg.status_code == 422

    # NEW-03: /api/docs works on valid slug and rejects path traversal
    assert client.get("/api/pricing").status_code == 200
    assert len(client.get("/api/devices").json()["devices"]) >= 6
    assert len(client.get("/api/docs").json()["docs"]) >= 1
    assert client.get("/api/docs/000_QVM_Home").status_code == 200
    assert client.get("/api/docs/..%2F..%2FREADME").status_code in (400, 404)


def test_preflight_dynamic_dm_honesty_and_large_circuit():
    teleport = """OPENQASM 3.0;
    qubit[3] q;
    bit[2] c;
    h q[0];
    h q[1];
    cx q[1], q[2];
    cx q[0], q[1];
    h q[0];
    c[0] = measure q[0];
    c[1] = measure q[1];
    if (c[1] == 1) { x q[2]; }
    if (c[0] == 1) { z q[2]; }
    """
    r_tel = client.post("/preflight", json={"source_type": "qasm", "qasm": teleport, "drift_draws": 6})
    assert r_tel.status_code == 200
    topos = r_tel.json()["topologies"]
    assert all(t["dm_verified"] is False and t["dm_fidelity_risk_fsabre"] is None for t in topos)

    # NEW-05(b): >7Q circuit succeeds using scalable analytical topology
    ops_8q = [{"name": "h", "qubits": [0]}] + [{"name": "cx", "qubits": [i, i + 1]} for i in range(7)]
    r_8q = client.post("/preflight", json={"source_type": "json", "nqubits": 8, "circuit": ops_8q, "drift_draws": 6})
    assert r_8q.status_code == 200
    assert len(r_8q.json()["topologies"]) >= 1
    assert r_8q.json()["topologies"][0]["dm_verified"] is False


BELL_QASM3 = """OPENQASM 3.0;
include "stdgates.inc";
qubit[2] q;
bit[2] c;
h q[0];
cx q[0], q[1];
c[0] = measure q[0];
c[1] = measure q[1];
"""


def test_ideal_landing_run_is_exact_and_reports_no_esp():
    """UI checklist §2: the ideal Bell landing run is exact 50/50 and carries no ESP (nothing to estimate)."""
    resp = client.post("/run", json={
        "source_type": "qasm", "qasm": BELL_QASM3, "engine": "statevector", "shots": 1000,
        "seed": 42, "transpile": True, "routing": "risk_fsabre", "device_backend": None, "include_plots": False,
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["esp_estimate"] is None
    assert data["logical_probabilities"] == pytest.approx([0.5, 0.0, 0.0, 0.5], abs=1e-9)


def test_noisy_device_run_marginalizes_to_logical_register():
    """Physical 5Q probabilities are traced back onto the 2 logical qubits via the final routing layout."""
    resp = client.post("/run", json={
        "source_type": "qasm", "qasm": BELL_QASM3, "engine": "density_matrix", "shots": 0,
        "seed": 42, "transpile": True, "routing": "risk_fsabre", "device_backend": "fake_5q_drifting",
        "include_plots": False,
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["nqubits"] == 5 and len(data["probabilities"]) == 32
    lp = data["logical_probabilities"]
    assert len(lp) == 4
    assert sum(lp) == pytest.approx(1.0, abs=1e-9)
    assert lp[0] + lp[3] > 0.85  # noisy, but Bell support dominates
    assert data["esp_estimate"] is not None


def test_marginalize_to_logical_matches_unrouted_ideal_under_swaps():
    """Noiseless routed simulation, marginalized through the final layout, equals the unrouted statevector."""
    import numpy as np
    from api.app import _marginalize_to_logical
    from qvm.noise import DeviceBackend
    from qvm.qasm3_parser import OpenQASM3Parser
    from qvm.simulator import Simulator
    from qvm.transpiler import Transpiler

    qasm = "OPENQASM 3.0;\nqubit[4] q;\nx q[0];\nry(0.7) q[3];\ncx q[0], q[3];\ncx q[3], q[1];\nh q[2];\ncx q[2], q[0];"
    qc = OpenQASM3Parser().parse(qasm)
    sim = Simulator()
    ideal = np.abs(sim.simulate(qc)[0]) ** 2
    for restore in (False, True):
        tr = Transpiler(DeviceBackend.fake_5q_device().to_target_architecture(), strategy="sabre", restore_mapping=restore)
        routed = tr.transpile(qc)
        assert any(op["name"] == "swap" for op in routed.operations)
        phys = np.abs(sim.simulate(routed)[0]) ** 2
        logical = _marginalize_to_logical(phys, tr.last_final_layout, routed.num_qubits, qc.num_qubits)
        assert np.allclose(logical, ideal, atol=1e-12)


def test_unmeasured_routed_run_projects_logical_counts():
    """Unmeasured routed circuits expose both physical counts and logical_counts projected via layout."""
    qasm = """OPENQASM 3.0;
qubit[3] q;
bit[3] c;
x q[0];
h q[1];
cx q[1], q[2];
"""
    resp = client.post("/run", json={
        "source_type": "qasm", "qasm": qasm, "engine": "density_matrix", "shots": 256,
        "seed": 42, "transpile": True, "routing": "risk_fsabre", "device_backend": "fake_5q_drifting",
        "include_plots": False,
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["nqubits"] == 5
    assert {len(k) for k in data["counts"]} == {5}
    assert {len(k) for k in data["logical_counts"]} == {3}
    assert sum(data["logical_counts"].values()) == 256
    # Logical q[0]=1, q[1]==q[2] dominates ("100" and "111" in q0..q2 sample order)
    assert data["logical_counts"].get("100", 0) + data["logical_counts"].get("111", 0) > 190


def test_teleportation_statevector_with_device_noise_succeeds():
    """Dynamic QASM 3 control flow runs cleanly under statevector Monte Carlo noise trajectories."""
    teleport = """OPENQASM 3.0;
qubit[3] q;
bit[2] c;
h q[0];
h q[1];
cx q[1], q[2];
cx q[0], q[1];
h q[0];
c[0] = measure q[0];
c[1] = measure q[1];
if (c[1] == 1) { x q[2]; }
if (c[0] == 1) { z q[2]; }
"""
    resp = client.post("/run", json={
        "source_type": "qasm", "qasm": teleport, "engine": "statevector", "shots": 64,
        "seed": 42, "transpile": True, "routing": "risk_fsabre", "device_backend": "fake_5q_drifting",
        "include_plots": False,
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["esp_estimate"] is not None
    assert data["noise_summary"] is not None


def test_semantic_ir_errors_return_exact_line_headers():
    """Semantic/IR errors (unknown gate, out-of-range qubit) return exact 1-based X-QVM-Error-Line headers."""
    bad_gate_qasm3 = (
        "OPENQASM 3.0;\n"
        'include "stdgates.inc";\n'
        "qubit[2] q;\n"
        "h q[0];\n"
        "bogus_gate q[0];\n"
    )
    r1 = client.post("/run", json={"source_type": "qasm", "qasm": bad_gate_qasm3, "include_plots": False})
    assert r1.status_code == 400
    assert r1.headers.get("X-QVM-Error-Line") == "5"
    assert "line 5" in r1.json()["detail"].lower()

    oob_qasm3 = (
        "OPENQASM 3.0;\n"
        'include "stdgates.inc";\n'
        "qubit[2] q;\n"
        "h q[9];\n"
    )
    r2 = client.post("/run", json={"source_type": "qasm", "qasm": oob_qasm3, "include_plots": False})
    assert r2.status_code == 400
    assert r2.headers.get("X-QVM-Error-Line") == "4"

    bad_gate_qasm2 = (
        "OPENQASM 2.0;\n"
        'include "qelib1.inc";\n'
        "qreg q[2];\n"
        "mystery q[0];\n"
    )
    r3 = client.post("/run", json={"source_type": "qasm", "qasm": bad_gate_qasm2, "include_plots": False})
    assert r3.status_code == 400
    assert r3.headers.get("X-QVM-Error-Line") == "4"


def test_remote_persistence_fails_closed_and_sanitizes_upstream_errors(monkeypatch):
    """Remote /history and /circuits default to local mode, require Bearer auth when enabled, and sanitize 503s."""
    import api.app as app_mod

    # 1. Disabled by default -> returns empty list with local-storage notice, no upstream DNS error
    monkeypatch.delenv("QVM_ENABLE_REMOTE_PERSISTENCE", raising=False)
    r_hist = client.get("/history")
    assert r_hist.status_code == 200
    assert r_hist.json()["history"] == []
    assert "Errno" not in r_hist.text

    # 2. Enabled with mock failing Supabase -> requires valid Bearer token (401 without)
    class _BrokenQuery:
        def select(self, *a, **k): return self
        def order(self, *a, **k): return self
        def limit(self, *a, **k): return self
        def eq(self, *a, **k): return self
        def insert(self, *a, **k): return self
        def execute(self): raise OSError("[Errno -2] Name or service not known: secret.supabase.co")

    class _BrokenSupabase:
        def table(self, name): return _BrokenQuery()

    monkeypatch.setattr(app_mod, "supabase", _BrokenSupabase())
    monkeypatch.setenv("QVM_ENABLE_REMOTE_PERSISTENCE", "true")
    monkeypatch.setenv("QVM_API_TOKEN", "test-secret-token")

    assert client.get("/history").status_code == 401
    assert client.get("/circuits").status_code == 401
    assert client.get("/history", headers={"Authorization": "Bearer wrong"}).status_code == 401

    # 3. With valid token, upstream DNS failure returns sanitized 503 (never leaks Errno or host)
    r_503 = client.get("/history", headers={"Authorization": "Bearer test-secret-token"})
    assert r_503.status_code == 503
    assert "Errno" not in r_503.text
    assert "supabase.co" not in r_503.text


TELEPORT_QASM3 = """OPENQASM 3.0;
qubit[3] q;
bit[2] c;
h q[0];
h q[1];
cx q[1], q[2];
cx q[0], q[1];
h q[0];
c[0] = measure q[0];
c[1] = measure q[1];
if (c[1] == 1) { x q[2]; }
if (c[0] == 1) { z q[2]; }
"""

FEEDFORWARD_QASM3 = """OPENQASM 3.0;
qubit[2] q;
bit[2] c;
x q[0];
c[0] = measure q[0];
if (c[0] == 1) { x q[1]; }
c[1] = measure q[1];
"""


def test_dynamic_circuit_probabilities_average_trajectories_not_one_run():
    """Mid-circuit measurement: probabilities are a run average (teleporting |+> -> ~1/8 each), not one collapse."""
    data = client.post("/run", json={
        "source_type": "qasm", "qasm": TELEPORT_QASM3, "engine": "statevector",
        "shots": 0, "seed": 1, "include_plots": False,
    }).json()
    runs = data["probability_trajectories"]
    assert runs == 256
    lp = data["logical_probabilities"]
    assert len(lp) == 8
    assert abs(sum(lp) - 1.0) < 1e-9
    # 256 runs: each entry ~ 1/8 with std ~0.014; a single collapsed run would put 0.5 on two states.
    assert max(abs(p - 0.125) for p in lp) < 0.06


def test_dynamic_circuit_noise_reaches_probabilities():
    """R1 regression: a 'Noisy' dynamic run must not plot the noiseless distribution."""
    base = {"source_type": "qasm", "qasm": FEEDFORWARD_QASM3, "engine": "statevector",
            "shots": 0, "seed": 7, "include_plots": False}
    ideal = client.post("/run", json=base).json()
    noisy = client.post("/run", json={**base, "noise_depol": 0.2}).json()
    assert ideal["noise_summary"] is None and noisy["noise_summary"] is not None
    assert ideal["logical_probabilities"][3] == pytest.approx(1.0)
    assert noisy["probability_trajectories"] == 256
    assert abs(sum(noisy["logical_probabilities"]) - 1.0) < 1e-9
    assert noisy["logical_probabilities"][3] < 0.95


def test_static_circuit_reports_exact_probabilities_without_trajectories():
    data = client.post("/run", json={"source_type": "qasm", "qasm": BELL_QASM3, "engine": "statevector",
                                     "include_plots": False}).json()
    assert data["probability_trajectories"] is None


def test_preflight_rejects_exact_dm_drift_above_cap():
    """R2 / OWASP API4: drift_mode='dm' is bounded before any work starts."""
    from api.app import MAX_DM_DRIFT_DRAWS

    resp = client.post("/preflight", json={"qasm": BELL_QASM3, "drift_mode": "dm",
                                           "drift_draws": MAX_DM_DRIFT_DRAWS + 1})
    assert resp.status_code == 422
    assert "drift_draws" in resp.text


def test_preflight_returns_429_while_another_check_holds_the_slot():
    import api.app as app_module

    assert app_module._PREFLIGHT_SLOTS.acquire(blocking=False)
    try:
        resp = client.post("/preflight", json={"qasm": BELL_QASM3, "drift_draws": 5})
    finally:
        app_module._PREFLIGHT_SLOTS.release()
    assert resp.status_code == 429
    assert resp.headers.get("retry-after") == "5"
    # Slot is free again afterwards
    assert client.post("/preflight", json={"qasm": BELL_QASM3, "drift_draws": 5}).status_code == 200


def test_preflight_stops_at_wall_clock_budget(monkeypatch):
    monkeypatch.setenv("QVM_PREFLIGHT_BUDGET_S", "0.000001")
    resp = client.post("/preflight", json={"qasm": BELL_QASM3, "drift_draws": 5})
    assert resp.status_code == 503
    assert "compute budget" in resp.json()["detail"]
    # The slot is released even when the sweep aborts
    monkeypatch.delenv("QVM_PREFLIGHT_BUDGET_S")
    assert client.post("/preflight", json={"qasm": BELL_QASM3, "drift_draws": 5}).status_code == 200


def test_preflight_checkpoint_aborts_when_client_disconnects():
    import threading

    from fastapi import HTTPException

    from api.app import _make_preflight_checkpoint

    cancel = threading.Event()
    checkpoint = _make_preflight_checkpoint(60.0, cancel)
    checkpoint()  # no-op while connected and within budget
    cancel.set()
    with pytest.raises(HTTPException) as info:
        checkpoint()
    assert info.value.status_code == 499


def test_compare_routing_endpoint_returns_both_arms_and_prices():
    resp = client.post("/compare-routing", json={"qasm": BELL_QASM3, "device": "fake_5q_drifting", "drift_draws": 20})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["verdict"] in ("A_BETTER", "B_BETTER", "NO_CLEAR_DIFFERENCE")
    for arm in ("a", "b"):
        assert data[arm]["operations"] and data[arm]["num_qubits"] == 5
        assert data[arm]["cost"]["provider_id"] == "braket_iqm_garnet"
    # IQM Garnet bills per task and per shot, so routing cannot change the price.
    assert data["a"]["cost"]["cost_usd"] == data["b"]["cost"]["cost_usd"]


def test_compare_routing_rejects_bad_input():
    assert client.post("/compare-routing", json={"qasm": BELL_QASM3, "router_a": "bogus"}).status_code == 422
    assert client.post("/compare-routing", json={"qasm": BELL_QASM3, "drift_mode": "dm", "drift_draws": 31}).status_code == 422
    assert client.post("/compare-routing", json={"qasm": BELL_QASM3, "drift_draws": 401}).status_code == 422
    unknown = client.post("/compare-routing", json={"qasm": BELL_QASM3, "device": "no_such_chip"})
    assert unknown.status_code == 400 and "Unknown device" in unknown.json()["detail"]
    ghz5 = "OPENQASM 3.0;\nqubit[5] q;\nh q[0];\ncx q[0], q[1];\ncx q[1], q[2];\ncx q[2], q[3];\ncx q[3], q[4];\n"
    too_big = client.post("/compare-routing", json={"qasm": ghz5, "device": "fake_4q_ring"})
    assert too_big.status_code == 400 and "needs 5 qubits" in too_big.json()["detail"]


def test_compare_routing_shares_the_preflight_slot():
    import api.app as app_module

    assert app_module._PREFLIGHT_SLOTS.acquire(blocking=False)
    try:
        resp = client.post("/compare-routing", json={"qasm": BELL_QASM3, "drift_draws": 10})
    finally:
        app_module._PREFLIGHT_SLOTS.release()
    assert resp.status_code == 429


def test_logical_counts_follow_classical_bit_order_after_routing():
    """Routed teleportation puts Bob's q[2] on P1; counts must still be keyed c[0], c[1], c[2]."""
    teleport_one = (
        "OPENQASM 3.0;\nqubit[3] q;\nbit[3] c;\nx q[0];\nh q[1];\ncx q[1], q[2];\ncx q[0], q[1];\nh q[0];\n"
        "c[0] = measure q[0];\nc[1] = measure q[1];\nif (c[1] == 1) { x q[2]; }\nif (c[0] == 1) { z q[2]; }\n"
        "c[2] = measure q[2];\n"
    )
    data = client.post("/run", json={
        "source_type": "qasm", "qasm": teleport_one, "engine": "statevector", "shots": 1000, "seed": 42,
        "transpile": True, "routing": "risk_fsabre", "restore_mapping": False, "device_backend": "fake_5q_drifting",
        "include_plots": False,
    }).json()
    layout = {int(k): int(v) for k, v in data["routing_layout"].items()}
    assert layout[2] < layout[1], "test needs a routing that reorders q[1] and q[2]"
    bob = sum(v for k, v in data["logical_counts"].items() if k[2] == "1")
    assert bob > 950  # Bob always receives |1>; only readout errors flip a few shots
    assert data["logical_counts"] != data["counts"]


def test_counts_use_one_bit_order_across_engines_and_measure_targets():
    x_q0 = "OPENQASM 3.0;\nqubit[2] q;\nbit[2] c;\nx q[0];\nc[0] = measure q[0];\nc[1] = measure q[1];\n"
    for engine in ("statevector", "density_matrix", "mps"):
        data = client.post("/run", json={"source_type": "qasm", "qasm": x_q0, "engine": engine, "shots": 50, "include_plots": False}).json()
        assert data["logical_counts"] == {"10": 50}, engine  # character i = c[i]
    swapped = "OPENQASM 3.0;\nqubit[2] q;\nbit[2] c;\nx q[0];\nc[1] = measure q[0];\nc[0] = measure q[1];\n"
    data = client.post("/run", json={"source_type": "qasm", "qasm": swapped, "shots": 50, "include_plots": False}).json()
    assert data["logical_counts"] == {"01": 50}  # q[0]=1 was recorded in c[1]


def test_observable_larger_than_circuit_is_a_clear_400():
    one_qubit = "OPENQASM 3.0;\nqubit[1] q;\nbit[1] c;\nh q[0];\nc[0] = measure q[0];\n"
    resp = client.post("/run", json={"source_type": "qasm", "qasm": one_qubit, "expectation_pauli": {"ZZ": 1.0}, "include_plots": False})
    assert resp.status_code == 400
    assert "covers 2 qubits but the circuit has 1" in resp.json()["detail"]


def test_toffoli_gates_pick_up_chip_noise():
    """BL-015: a Toffoli used to run noise-free on simulated chips (1 and 11 gave the same result)."""
    def run(n_ccx, **extra):
        qasm = "OPENQASM 3.0;\nqubit[3] q;\nx q[0];\nx q[1];\n" + "ccx q[0], q[1], q[2];\n" * n_ccx
        payload = {"source_type": "qasm", "qasm": qasm, "engine": "density_matrix", "shots": 0, "include_plots": False}
        payload.update(extra)
        resp = client.post("/run", json=payload)
        assert resp.status_code == 200, resp.text
        return resp.json()

    chip = {"device_backend": "fake_5q_drifting", "transpile": True, "routing": "risk_fsabre"}
    one, eleven = run(1, **chip), run(11, **chip)
    assert all(op["name"] != "ccx" for op in eleven["transpiled_operations"])
    assert [op["name"] for op in eleven["transpiled_operations"]].count("cx") == 66
    assert eleven["logical_probabilities"][7] < one["logical_probabilities"][7] - 0.1
    # Manual noise channels without routing must not skip Toffolis either.
    m1, m11 = run(1, noise_depol=0.02), run(11, noise_depol=0.02)
    assert m11["logical_probabilities"][7] < m1["logical_probabilities"][7] - 0.05
    # Ideal runs keep the exact answer.
    assert run(11)["logical_probabilities"][7] == pytest.approx(1.0)


class _RecordingSupabase:
    """Minimal stand-in for the Supabase client that records inserts."""

    def __init__(self):
        self.inserts = []
        self._table = None

    def table(self, name):
        self._table = name
        return self

    def insert(self, row):
        self.inserts.append(self._table)
        return self

    def select(self, *a, **k):
        return self

    def order(self, *a, **k):
        return self

    def limit(self, *a, **k):
        return self

    def execute(self):
        class _Res:
            data = []

        return _Res()


def test_run_persists_only_authenticated_calls(monkeypatch):
    """BL-007: anonymous /run must not write to the shared simulation_runs table."""
    import api.app as app_module

    fake = _RecordingSupabase()
    monkeypatch.setattr(app_module, "supabase", fake)
    monkeypatch.setenv("QVM_ENABLE_REMOTE_PERSISTENCE", "1")
    monkeypatch.setenv("QVM_API_TOKEN", "s3cret-token")
    body = {"source_type": "qasm", "qasm": "OPENQASM 3.0;\nqubit[1] q;\nh q[0];\n", "include_plots": False}
    assert client.post("/run", json=body).status_code == 200
    assert client.post("/run", json=body, headers={"Authorization": "Bearer wrong"}).status_code == 200
    assert fake.inserts == []
    assert client.post("/run", json=body, headers={"Authorization": "Bearer s3cret-token"}).status_code == 200
    assert fake.inserts == ["simulation_runs"]


def test_non_ascii_bearer_token_is_401_not_500(monkeypatch):
    """BL-011: hmac.compare_digest on non-ASCII str raised TypeError (HTTP 500)."""
    import api.app as app_module

    monkeypatch.setattr(app_module, "supabase", _RecordingSupabase())
    monkeypatch.setenv("QVM_ENABLE_REMOTE_PERSISTENCE", "1")
    monkeypatch.setenv("QVM_API_TOKEN", "s3cret-token")
    resp = client.get("/history", headers={"Authorization": "Bearer café".encode("latin-1")})
    assert resp.status_code == 401


def test_security_headers_and_workbench_csp():
    """Audit L6: security headers everywhere; a strict-script CSP on the Workbench pages."""
    import json
    from pathlib import Path

    from api.app import WORKBENCH_CSP

    health = client.get("/health")
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["referrer-policy"] == "no-referrer"
    assert health.headers["x-frame-options"] == "DENY"
    assert "content-security-policy" not in health.headers
    page = client.get("/web/index.html")
    assert page.status_code == 200
    csp = page.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp and "'unsafe-eval'" not in csp
    # The Vercel deployment must send the very same policy.
    vercel = json.loads((Path(__file__).resolve().parent.parent / "web" / "vercel.json").read_text())
    sent = {h["key"]: h["value"] for h in vercel["headers"][0]["headers"]}
    assert sent["Content-Security-Policy"] == WORKBENCH_CSP


def test_devices_report_the_router_drift_model_and_tls_profiles():
    """F3: /api/devices returns the drift spread the router uses (no made-up 0.002 default) and TLS profiles."""
    from api.app import _device_registry

    devices = {d["id"]: d for d in client.get("/api/devices").json()["devices"]}
    reg = _device_registry()
    for dev_id, spec in devices.items():
        arch = reg[dev_id]().to_target_architecture()
        for key, std in spec["edge_error_stds"].items():
            u, v = map(int, key.split("-"))
            assert std == pytest.approx(arch.edge_error_stds[(u, v)], abs=1e-6), (dev_id, key)
        assert set(spec["tls_profiles"]) == set(spec["tls_edges"])
    assert set(devices["fake_5q"]["edge_error_stds"].values()) == {0.0}  # no drift data, so no drift
    assert devices["fake_5q_drifting"]["tls_profiles"] == {"0-1": {"p_spike": 0.1, "err_spike": 0.14, "err_calm": 0.005}}


def test_inspect_steps_through_an_ideal_circuit():
    """F4: POST /inspect returns a snapshot per diagram column, with the same operations /run draws."""
    qasm = 'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[2] q;\nbit[2] c;\nh q[0];\ncx q[0], q[1];\nc[0] = measure q[0];\nc[1] = measure q[1];\n'
    resp = client.post("/inspect", json={"source_type": "qasm", "qasm": qasm})
    assert resp.status_code == 200
    data = resp.json()
    assert (data["num_qubits"], data["num_columns"]) == (2, 3)
    assert [op["name"] for op in data["operations"]] == ["h", "cx", "measure", "measure"]
    run = client.post("/run", json={"source_type": "qasm", "qasm": qasm}).json()
    assert [op["name"] for op in run["logical_operations"]] == [op["name"] for op in data["operations"]]
    after_cx = data["columns"][1]
    assert after_cx["magnitudes"] == pytest.approx([2**-0.5, 0, 0, 2**-0.5])
    assert all(abs(x) < 1e-12 for vec in after_cx["bloch"] for x in vec)


def test_inspect_enforces_size_limits_and_rejects_dynamic_circuits():
    big = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[7];\nh q[0];\n'
    r = client.post("/inspect", json={"source_type": "qasm", "qasm": big})
    assert r.status_code == 422 and "up to 6 qubits" in r.json()["detail"]
    assert client.post("/inspect", json={"source_type": "json", "nqubits": 7, "circuit": []}).status_code == 422
    long_ops = [{"name": "x", "qubits": [0]}] * 201
    r = client.post("/inspect", json={"source_type": "json", "nqubits": 1, "circuit": long_ops})
    assert r.status_code == 422 and "up to 200 columns" in r.json()["detail"]
    too_many = [{"name": "x", "qubits": [0]}] * 2001
    assert client.post("/inspect", json={"source_type": "json", "nqubits": 1, "circuit": too_many}).status_code == 422
    mid = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\ncreg c[2];\nh q[0];\nmeasure q[0] -> c[0];\ncx q[0], q[1];\n'
    r = client.post("/inspect", json={"source_type": "qasm", "qasm": mid})
    assert r.status_code == 422 and "mid-circuit" in r.json()["detail"]
    bad = 'OPENQASM 3.0;\nqubit[1] q;\nfoo q[0];\n'
    r = client.post("/inspect", json={"source_type": "qasm", "qasm": bad})
    assert r.status_code == 400 and r.headers.get("X-QVM-Error-Line") == "3"


def test_run_accepts_register_wide_qasm3():
    """BL-018: a Bell pair written with register-wide statements runs like the indexed one."""
    qasm = 'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[2] q;\nbit[2] c;\nh q[0];\ncx q[0], q[1];\nbarrier q;\nc = measure q;\n'
    data = client.post("/run", json={"source_type": "qasm", "qasm": qasm, "shots": 1000, "seed": 42}).json()
    assert data["logical_probabilities"] == pytest.approx([0.5, 0.0, 0.0, 0.5])
    assert set(data["logical_counts"]) == {"00", "11"} and sum(data["logical_counts"].values()) == 1000


def test_api_qasm_qubit_cap_and_circuit_max_length():
    """HIGH-06/HIGH-07/MED-01: API enforces qubit caps at parse time and JSON list max_length."""
    qasm_32 = "OPENQASM 3.0;\nqubit[32] q;\nh q[0];\n"
    assert client.post("/run", json={"source_type": "qasm", "qasm": qasm_32}).status_code == 400
    assert client.post("/preflight", json={"source_type": "qasm", "qasm": qasm_32}).status_code == 400
    qasm_loop = "OPENQASM 3.0;\nqubit[1] q;\nfor i in [0:500000] {\n  h q[0];\n}\n"
    assert client.post("/run", json={"source_type": "qasm", "qasm": qasm_loop}).status_code == 400

    too_big = [{"name": "x", "qubits": [0]}] * 10_001
    for path in ("/run", "/preflight", "/compare-routing"):
        resp = client.post(path, json={"source_type": "json", "nqubits": 1, "circuit": too_big})
        assert resp.status_code == 422, path


def test_api_sanitizes_unexpected_500_errors(monkeypatch):
    """MED-02: Unexpected internal exceptions never leak raw tracebacks or secrets to clients."""
    import api.app as app_mod

    def _boom(*_args, **_kwargs):
        raise RuntimeError("SECRET_INTERNAL_PATH=/etc/shadow")

    monkeypatch.setattr(app_mod.Simulator, "simulate", _boom)
    resp = client.post("/run", json={"source_type": "qasm", "qasm": BELL_QASM3, "include_plots": False})
    assert resp.status_code == 500
    assert resp.json()["detail"] == "Internal simulation error."
    assert "SECRET_INTERNAL_PATH" not in resp.text


def test_api_hsts_header_when_forwarded_https():
    """LOW-06: HSTS is emitted behind HTTPS reverse proxies."""
    r_https = client.get("/health", headers={"x-forwarded-proto": "https"})
    assert r_https.headers.get("Strict-Transport-Security") == "max-age=63072000; includeSubDomains"
    r_http = client.get("/health")
    assert "Strict-Transport-Security" not in r_http.headers
