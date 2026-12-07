"""Facts quoted on the Concepts and Reference pages are checked against the code itself.

If a chip's error rate, a price, an engine limit or an API field changes, the page that quotes it
fails here instead of silently going stale (AGENTS.md: zero fabricated metrics).
"""

import inspect
import math
import re

import numpy as np
import pytest

pytest.importorskip("fastapi")

from tests.test_docs_content import _blocks, _text, _ui_run, client  # noqa: E402

ARCH, COMPILE, ROUTING, SIMS = "100_System_Architecture.md", "200_OpenQASM3_Parsing_and_AST.md", "400_Transpilation_and_Routing.md", "500_Exact_Statevector_Simulation.md"
NOISE, MITIGATION, COST, VQA, REST = "600_Noise_and_Hardware_Profiles.md", "650_Error_Mitigation.md", "680_Cost_Engine.md", "700_Variational_Quantum_Algorithms.md", "810_REST_API_Reference.md"


def _pct_text(x):
    """0.0185 -> '1.85%', 0.008 -> '0.8%', 0.14 -> '14%' (as written on the pages)."""
    s = f"{x * 100:.2f}".rstrip("0").rstrip(".")
    return f"{s}%"


def test_compile_page_facts():
    from qvm import synthesis
    from qvm.decomposer import decompose_three_qubit_gates
    from qvm.ir import QuantumCircuit
    from qvm.parser import OpenQASM2Parser
    from qvm.qasm3_parser import OpenQASM3Parser

    text = _text(COMPILE)
    mcx3 = synthesis.lower_macro("mcx", [0, 1, 2], [])
    assert sum(op["name"] == "cx" for op in mcx3) == 8 and "becomes 8 CX gates" in text
    qc = QuantumCircuit(3)
    qc.add_operation("ccx", [0, 1, 2])
    assert [op["name"] for op in decompose_three_qubit_gates(qc).operations].count("cx") == 6
    loop = OpenQASM3Parser().parse("OPENQASM 3.0;\nqubit[1] q;\nfor i in [0:4] { sx q[0]; }\n")
    assert len(loop.operations) == 5 and "runs the body **five** times" in text
    with pytest.raises(Exception, match="u3"):
        OpenQASM3Parser().parse("OPENQASM 3.0;\nqubit[1] q;\nu3(1,2,3) q[0];\n")
    qasm2 = OpenQASM2Parser.parse('OPENQASM 2.0;\nqreg q[1];\nu1(0.5) q[0];\n')
    assert qasm2.operations[0]["name"] == "p" and "`u1` is read as `p`" in text
    (code, settings), = _blocks(COMPILE)
    d = _ui_run(code, settings)
    names = [op["name"] for op in d["transpiled_operations"]]
    assert "ccx" not in names and names.count("cx") == 6


def test_routing_page_effective_errors():
    from qvm.noise import DeviceBackend

    text = _text(ROUTING)
    arch = DeviceBackend.fake_5q_drifting().to_target_architecture()
    rows = [((0, 0), "1.85%", "0.8%"), ((2, 1), "**9.95%**", "1.2%"), ((2, 4), "**18.05%**", "1.6%")]
    for (kappa, dt), bad, good in rows:
        e_bad = arch.effective_edge_error(0, 1, risk_kappa=kappa, staleness_hours=dt)
        e_good = arch.effective_edge_error(2, 3, risk_kappa=kappa, staleness_hours=dt)
        assert _pct_text(e_bad) == bad.strip("*") and _pct_text(e_good) == good
        assert f"| {bad} | {good} |" in text
    # "one CX on P0-P1 still looks cheaper than a detour with an extra SWAP" (today's calibration)
    w = lambda e: -math.log(1 - e)  # noqa: E731
    assert w(0.0185) < 3 * w(0.008)
    assert round(arch.effective_edge_error(0, 1, risk_kappa=2, staleness_hours=1) / arch.effective_edge_error(2, 3, risk_kappa=2, staleness_hours=1)) == 8


def test_simulators_page_facts():
    from qvm.mps_simulator import MPSSimulator
    from qvm.simulator import Simulator

    text = _text(SIMS)
    assert 2 ** 14 == 16384 and "16,384 amplitudes" in text
    assert 4 ** 8 == 65536 and "65,536 complex entries" in text
    assert MPSSimulator().max_bond_dim == 16 and "caps the bond size at 16" in text
    assert Simulator.default_trajectory_count(14) == 256 and Simulator.default_trajectory_count(15) < 256
    too_big = "OPENQASM 3.0;\nqubit[15] q;\nh q[0];\n"
    assert client.post("/run", json={"source_type": "qasm", "qasm": too_big, "include_plots": False}).status_code == 400
    assert client.post("/run", json={"source_type": "qasm", "qasm": too_big, "engine": "mps", "include_plots": False}).status_code == 200
    assert client.post("/run", json={"source_type": "qasm", "qasm": "OPENQASM 3.0;\nqubit[1] q;\n", "shots": 50001}).status_code == 422


def test_noise_page_chip_table_matches_device_profiles():
    from qvm.noise import DeviceBackend as D

    text = _text(NOISE)
    chips = {
        "fake_5q": D.fake_5q_device(), "fake_5q_drifting": D.fake_5q_drifting(), "fake_5q_bowtie": D.fake_5q_bowtie(),
        "fake_4q_ring": D.fake_4q_ring(), "fake_7q_hetero": D.fake_7q_heterogeneous(), "fake_7q": D.fake_7q_device(),
        "qiskit_generic_5q_v2": D.load_builtin_calibration("qiskit_generic_5q_v2"),
        "heavy_hex_7q_drift": D.load_builtin_calibration("heavy_hex_7q_drift"),
    }
    for name, dev in chips.items():
        row = next(line for line in text.splitlines() if line.startswith(f"| `{name}` |"))
        assert f"| {dev.num_qubits} |" in row, name
        ro_lo, ro_hi = min(dev.readout_errors), max(dev.readout_errors)
        ro = f"{ro_lo * 100:.1f}%" if ro_lo == ro_hi else f"{ro_lo * 100:.1f}–{ro_hi * 100:.1f}%"
        assert ro.replace("0.0–", "0–") in row, (name, ro, row)
        links = dev.edge_two_gate_errors or {}
        if not links:
            cx = dev.two_gate_errors.get("cx", dev.two_gate_errors.get("default"))
            assert f"{cx * 100:.1f}% everywhere" in row, name
        else:
            worst = max(links.values())
            if worst >= 0.1:
                assert f"**{_pct_text(worst)}**" in row, name
        for (u, v), p in (dev.tls_spike_profiles or {}).items():
            assert f"P{u}–P{v} can spike" in row, name
    p_spike, err_spike, err_calm = D.fake_5q_drifting().tls_spike_profiles[(0, 1)]
    assert (_pct_text(err_spike), _pct_text(p_spike), _pct_text(err_calm)) == ("14%", "10%", "0.5%")
    assert "spikes to **14%** error with probability **10%**" in text and "calm 0.5%" in text
    one_q = [dev.single_gate_errors.get("default") for dev in chips.values()]
    assert min(one_q) >= 0.00009 and max(one_q) <= 0.001 and "between 0.01% and 0.1%" in text


def test_mitigation_page_worked_example():
    from qvm.mitigation import neyman_shot_allocation, neyman_variance_factor, ols_extrapolation_weights, variance_amplification

    text = _text(MITIGATION)
    s = [1.0, 2.0, 3.0]
    assert np.allclose(ols_extrapolation_weights(s), [4 / 3, 1 / 3, -2 / 3])
    assert len(s) * variance_amplification(s) == pytest.approx(7) and "times larger" in text and "= 7" in text
    assert neyman_variance_factor(s) == pytest.approx(49 / 9) and "49/9 \\approx 5.44" in text
    shares = [round(n / 1000 * 100) for n in neyman_shot_allocation(s, 1000)]
    assert shares == [57, 14, 29] and "57% of the shots at ×1, 14% at ×2 and 29% at ×3" in text
    assert round((1 - (49 / 9) / 7) * 100) == 22 and "about **22%**" in text


def test_cost_page_matches_pricing_catalog():
    from qvm.cost import estimate_circuit_cost, list_providers
    from qvm.ir import QuantumCircuit

    text = _text(COST)
    p = {spec["id"]: spec for spec in list_providers()}
    for pid, name in (("braket_iqm_garnet", "IQM Garnet"), ("braket_rigetti", "Rigetti Ankaa"), ("braket_ionq_forte", "IonQ Forte")):
        task, shot = p[pid]["task_fee_usd"], p[pid]["shot_fee_usd"]
        assert f"| {name} | ${task:.2f} | ${shot:g} |" in text, name
    hqc = p["azure_quantinuum_h"]
    assert (hqc["hqc_base"], hqc["weight_2q"], hqc["weight_spam"], hqc["hqc_divisor"], hqc["usd_per_hqc_nominal"]) == (5.0, 10.0, 5.0, 5000.0, 12.5)
    assert "**$12.50**" in text
    aria = p["azure_ionq_aria"]
    assert (aria["floor_mitigation_off_usd"], aria["floor_mitigation_on_usd"], aria["rate_1q_usd"], aria["rate_2q_usd"]) == (12.42, 97.5, 0.00022, 0.000975)
    assert "$97.50" in text
    assert p["ibm_quantum_payg"]["usd_per_second"] == 1.6 and p["azure_rigetti_payg"]["usd_per_second"] == 2.0
    assert "$1.60 per second" in text and "$2.00 per second" in text
    bell = QuantumCircuit(2)
    bell.add_operation("h", [0])
    bell.add_operation("cx", [0, 1])
    assert estimate_circuit_cost(bell, shots=1000, provider_id="braket_iqm_garnet")["cost_usd"] == pytest.approx(1.75)
    assert "= **$1.75**" in text
    defaults = inspect.getsource(__import__("qvm.cost", fromlist=["x"]).estimate_preflight_cost_analysis)
    assert "azure_rigetti_payg" not in defaults and "compares six vendors" in text and "azure_rigetti_payg" in p


def test_variational_page_library_facts():
    from qvm.gradient import parameter_shift_gradient
    from qvm.observable import Hamiltonian
    from qvm.vqe import VQE

    text = _text(VQA)
    assert inspect.signature(parameter_shift_gradient).parameters["shift"].default == pytest.approx(np.pi / 2)
    h = Hamiltonian.from_dict({"Z": 1.0})
    for mode in (None, "zne", "rem", "rem+zne"):
        VQE(ansatz_fn=lambda p: None, hamiltonian=h, mitigation=mode)
    assert '`"rem"`, `"zne"` or `"rem+zne"`' in text and "`cobyla` by default" in text


def test_rest_page_documents_every_route_and_field():
    from api.app import CompareRoutingRequest, PreFlightRequest, RunRequest, RunResponse, app

    text = _text(REST)
    skip = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
    for route in app.routes:
        if getattr(route, "methods", None) and route.path not in skip:
            assert f"`{route.path}`" in text, route.path
    for model in (RunRequest, PreFlightRequest, CompareRoutingRequest, RunResponse):
        for field in model.model_fields:
            assert f"`{field}`" in text, f"{model.__name__}.{field} missing from REST page"
    # API defaults that differ from what the Workbench sends are spelled out on the page.
    for field, default, shown in (("routing", "greedy", '`"greedy"`'), ("restore_mapping", True, "`true`"), ("zne_extrapolation", "linear", '`"linear"`')):
        assert RunRequest.model_fields[field].default == default
        assert f"| `{field}` | {shown} |" in text, field
    example = re.search(r"```json\n(\{.*?\})\n```", text, flags=re.S).group(1)
    import json

    data = client.post("/run", json=json.loads(example)).json()
    assert data["probabilities"] == pytest.approx([0.5, 0.0, 0.0, 0.5])
    assert data["logical_counts"] == {"00": 503, "11": 497} and '"logical_counts": {"00": 503, "11": 497}' in text


def test_openqasm3_register_wide_statements_match_the_page():
    """BL-017/018: every register-wide example on the page parses to what the page says it means."""
    from qvm.qasm3_parser import OpenQASM3Parser

    text = _text(COMPILE)
    head = "OPENQASM 3.0;\nqubit[2] q;\nqubit[2] r;\nbit[2] c;\n"

    def ops(line):
        return [(op["name"], op["qubits"], op.get("target_bit")) for op in OpenQASM3Parser().parse(head + line + "\n").operations]

    assert "`barrier q;` (a whole register)" in text and ops("barrier q;") == [("barrier", [0, 1], None)]
    assert "`h q;` (every qubit)" in text and ops("h q;") == [("h", [0], None), ("h", [1], None)]
    assert "`cx q, r;` (q[0] with r[0], q[1] with r[1], …)" in text
    assert ops("cx q, r;") == [("cx", [0, 2], None), ("cx", [1, 3], None)]
    assert "`cx q[0], r;` (q[0] controls each qubit of r)" in text
    assert ops("cx q[0], r;") == [("cx", [0, 2], None), ("cx", [0, 3], None)]
    assert "`c = measure q;` (q[i] into c[i]; same size)" in text
    assert ops("c = measure q;") == [("measure", [0], ("c", 0)), ("measure", [1], ("c", 1))]
    assert "c = measure q;`): measure one qubit" not in text  # no longer listed as unsupported
