"""Every number quoted in tutorials 1-7 (web/docs-content/7*.md) is reproduced here.

Requests mirror the Workbench exactly ("Open in Studio & run", Pre-Flight, Router A/B Compare),
so a tutorial cannot promise a result the app does not show (AGENTS.md: zero fabricated metrics).
"""

import re

import numpy as np
import pytest

pytest.importorskip("fastapi")

from tests.test_docs_content import (  # noqa: E402
    _blocks,
    _display_counts,
    _pct,
    _text,
    _ui_preflight,
    _ui_run,
    client,
)

T1, T2, T3 = "710_Tutorial_Quantum_Circuit_Basics.md", "720_Tutorial_Quantum_Entanglement.md", "730_Tutorial_Grovers_Algorithm.md"
T4, T5 = "740_Tutorial_Quantum_Teleportation.md", "750_Tutorial_VQE_Ground_State.md"
T6, T7 = "760_Tutorial_First_PreFlight.md", "770_Tutorial_Should_I_Use_ZNE.md"


def test_tutorial_1_circuit_basics():
    text, (h, x, ry) = _text(T1), _blocks(T1)
    d = _ui_run(*h)
    assert [_pct(p) for p in d["logical_probabilities"]] == [50.0, 50.0]
    assert _display_counts(d) == {"0": 503, "1": 497} and "**503 × |0⟩ and 497 × |1⟩**" in text
    d = _ui_run(*x)
    assert _pct(d["logical_probabilities"][1]) == 100.0 and _display_counts(d) == {"1": 1000}
    d = _ui_run(*ry)
    assert [_pct(p) for p in d["logical_probabilities"]] == [75.0, 25.0]
    assert _display_counts(d) == {"0": 743, "1": 257} and "**743 × |0⟩ and 257 × |1⟩**" in text
    assert f"{d['expectation_value']:.4f}" == "0.5000" and "**0.5000**" in text


def test_tutorial_2_entanglement():
    text, (bell, psi, product, noisy) = _text(T2), _blocks(T2)
    d = _ui_run(*bell)
    assert [_pct(p) for p in d["logical_probabilities"]] == [50.0, 0.0, 0.0, 50.0]
    assert f"{d['expectation_value']:.4f}" == "1.0000"
    d = _ui_run(*psi)
    assert [_pct(p) for p in d["logical_probabilities"]] == [0.0, 50.0, 50.0, 0.0]
    assert f"{d['expectation_value']:.4f}" == "-1.0000"
    d = _ui_run(*product)
    assert [_pct(p) for p in d["logical_probabilities"]] == [25.0] * 4
    assert sorted(_display_counts(d).values(), reverse=True) == [263, 257, 240, 240] and "263 / 257 / 240 / 240" in text
    assert f"{d['expectation_value']:.4f}" in ("0.0000", "-0.0000")
    d = _ui_run(*noisy)
    lp = [_pct(p) for p in d["logical_probabilities"]]
    assert lp == [47.6, 2.4, 2.4, 47.6] and "**2.4% each for |01⟩ and |10⟩**" in text and "**47.6%**" in text
    assert f"{d['expectation_value']:.4f}" == "0.9047" and "**0.9047**" in text
    assert round(d["esp_estimate"] * 100) == 95 and "about **95%**" in text
    assert {int(k): v for k, v in d["routing_layout"].items()} == {0: 0, 1: 2} and "`P0` and `P2`" in text
    # Exercise: ry(pi/3) instead of h keeps perfect agreement but 3:1 odds
    code, settings = bell
    d = _ui_run(code.replace("h q[0];", "ry(pi/3) q[0];"), settings)
    assert [_pct(p) for p in d["logical_probabilities"]] == [75.0, 0.0, 0.0, 25.0]
    assert f"{d['expectation_value']:.4f}" == "1.0000"


def test_tutorial_3_grover():
    text, (one, two, noisy) = _text(T3), _blocks(T3)
    d = _ui_run(*one)
    lp = [_pct(p) for p in d["logical_probabilities"]]
    assert lp[5] == 78.1 and set(lp[:5] + lp[6:]) == {3.1} and d["logical_counts"]["101"] == 768
    assert "**|101⟩ has 78.1%**" in text and "768 of the 1,000 shots" in text
    d = _ui_run(*two)
    assert _pct(d["logical_probabilities"][5]) == 94.5 and d["logical_counts"]["101"] == 944
    assert "**|101⟩ has 94.5%**" in text and "944 of 1,000 shots" in text
    # Three rounds: paste the two Round blocks a third time
    code, settings = two
    rounds = re.search(r"(// Round 1.*?)(?=\nc\[0\])", code, flags=re.S).group(1)
    three = code.replace(rounds, rounds + "\n" + rounds.split("// Round 2")[0])
    d = _ui_run(three, settings)
    assert _pct(d["logical_probabilities"][5]) == 33.0 and "**drops to 33.0%**" in text
    d = _ui_run(*noisy)
    assert _pct(d["logical_probabilities"][5]) == 74.9 and "**74.9%**" in text
    assert abs(d["esp_estimate"] * 100 - 75) < 1 and "about **75%**" in text
    # BL-015: every Toffoli is broken into six CX gates before it meets the chip's noise.
    names = [op["name"] for op in d["transpiled_operations"]]
    assert "ccx" not in names and names.count("cx") == 24 and "24 CX gates" in text
    theta = np.arcsin(1 / np.sqrt(8))
    assert [round(np.sin((2 * k + 1) * theta) ** 2 * 100, 1) for k in range(4)] == [12.5, 78.1, 94.5, 33.0]


def test_tutorial_4_teleportation():
    text, (tele, no_fix, noisy) = _text(T4), _blocks(T4)
    d = _ui_run(*tele)
    assert d["probability_trajectories"] == 256
    assert _display_counts(d) == {"101": 263, "110": 251, "100": 244, "111": 242}
    assert "**|101⟩ 263, |110⟩ 251, |100⟩ 244 and |111⟩ 242**" in text
    assert sum(d["logical_probabilities"][4:]) == pytest.approx(1.0)
    d = _ui_run(*no_fix)
    assert [_pct(p) for p in d["logical_probabilities"]] == [0.0, 0.0, 25.0, 25.0, 25.0, 25.0, 0.0, 0.0]
    d = _ui_run(*noisy)
    assert _pct(sum(d["logical_probabilities"][4:])) == 99.6 and "**99.6%**" in text
    bob_ones = sum(v for k, v in d["logical_counts"].items() if k[2] == "1")
    assert bob_ones == 981 and "**981 of 1,000**" in text
    # Exercise answer: teleport |+> and undo it with h before Bob's measurement -> always 0
    code, settings = tele
    plus = code.replace("x q[0];", "h q[0];").replace("c[2] = measure q[2];", "h q[2];\nc[2] = measure q[2];")
    d = _ui_run(plus, settings)
    assert all(k[2] == "0" for k in d["logical_counts"])


def test_tutorial_5_vqe():
    text, (ideal, noisy) = _text(T5), _blocks(T5)
    code, settings = ideal
    d = _ui_run(code, settings)
    assert f"{d['expectation_value']:.4f}" == "-1.8573" and "**−1.8573** Ha" in text
    lp = [_pct(p) for p in d["logical_probabilities"]]
    assert lp[1] == 98.8 and lp[2] == 1.2 and "(98.8%)" in text and "(1.2%)" in text
    table = {"0": "−1.8370", "-0.1": "−1.8511", "-0.223": "**−1.8573**", "-0.3": "−1.8549", "-0.5": "−1.8263", "0.223": "−1.7772"}
    for theta, shown in table.items():
        e = _ui_run(code.replace("ry(-0.223)", f"ry({theta})"), settings)["expectation_value"]
        assert f"{e:.4f}".replace("-", "−") == shown.strip("*"), theta
        assert shown in text
    from qvm.observable import Hamiltonian

    exact = min(np.linalg.eigvalsh(Hamiltonian.from_dict(settings["observable"]).to_matrix(2)))
    assert f"{exact:.4f}" == "-1.8573"
    assert "about **0.020 Ha**" in text and round(-1.836967 - exact, 3) == pytest.approx(0.020, abs=5e-4)
    d = _ui_run(*noisy)
    assert f"{d['expectation_value']:.4f}" == "-1.8157" and "**−1.8157** Ha" in text
    assert round(d["expectation_value"] - exact, 3) == 0.042 and "about **0.042 Ha too high**" in text


def test_tutorial_6_first_preflight():
    text, (ghz,) = _text(T6), _blocks(T6)
    d = _ui_run(*ghz)
    lp = [_pct(p) for p in d["logical_probabilities"]]
    assert lp[0] == 50.0 and lp[31] == 50.0
    pf = _ui_preflight(*ghz)
    rows = {r["topology"]: r for r in pf["topologies"]}
    assert pf["recommended_topology"] == "fake_5q" and set(rows) == {"fake_5q", "fake_5q_drifting", "fake_7q_hetero"}
    assert "**GO on fake_5q — 96.6% worst-case drift fidelity (p5)**" in text and _pct(rows["fake_5q"]["drift_risk_p5"]) == 96.6
    expect = {"fake_5q": (96.6, 96.6), "fake_5q_drifting": (87.5, 94.8), "fake_7q_hetero": (55.8, 83.0)}
    for name, (hop, risk) in expect.items():
        assert (_pct(rows[name]["drift_hop_p5"]), _pct(rows[name]["drift_risk_p5"])) == (hop, risk), name
        assert f"| `{name}` | {hop}% | {risk}% |" in text
    pf = _ui_preflight(*ghz, degraded_edge=[2, 3], degraded_error=0.14, degraded_device="fake_5q_drifting")
    row = {r["topology"]: r for r in pf["topologies"]}["fake_5q_drifting"]
    assert row["fault_injected"] and pf["recommended_topology"] == "fake_5q"
    assert _pct(row["drift_hop_p5"]) == 75.9 and _pct(row["drift_risk_p5"]) == 94.6
    assert "**75.9%**" in text and "**94.6%**" in text
    code, _settings = ghz
    cmp_payload = {
        "source_type": "qasm", "qasm": code, "device": "fake_7q_hetero", "router_a": "sabre", "router_b": "risk_fsabre",
        "risk_kappa": 2.0, "staleness_hours": 1.0, "drift_draws": 200, "expectation_pauli": None,
        "degraded_edge": None, "degraded_error": None, "shots": 1000, "provider_id": "braket_iqm_garnet", "seed": 42,
    }
    c = client.post("/compare-routing", json=cmp_payload).json()
    assert c["verdict"] == "B_BETTER" and _pct(c["paired"]["p5_diff"]) == 27.9
    assert [_pct(v) for v in c["paired"]["p5_diff_ci"]] == [27.3, 28.5] and "+27.3 to +28.5 points" in text
    assert c["paired"]["b_wins"] == 200 and "**all 200**" in text
    assert (c["a"]["swaps"], c["b"]["swaps"]) == (2, 0)
    assert c["a"]["cost"]["cost_usd"] == c["b"]["cost"]["cost_usd"] == 1.75 and "($1.75)" in text


def test_tutorial_7_zne():
    text, (vqe,) = _text(T7), _blocks(T7)
    code, settings = vqe
    assert settings["zne"] and settings["shots"] == 2000
    d = _ui_run(code, settings)
    assert f"{d['expectation_value']:.4f}" == "-1.8157" and f"{d['mitigated_expectation']:.4f}" == "-1.8579"
    assert "| ZNE-mitigated value | **−1.8579** |" in text and "| Raw noisy value | −1.8157 |" in text
    pts = [f"{v:.4f}".replace("-", "−") for v in d["zne_details"]["expectation_values"]]
    assert pts == ["−1.8486", "−1.8483", "−1.8316"] and "(−1.8486, −1.8483 and −1.8316 Ha)" in text
    assert d["zne_details"]["fit_model"] == "exponential"
    assert [f"{x:.2f}" for x in d["zne_details"]["effective_scales"]] == ["1.00", "1.17", "3.00"]
    assert "λ = 1.00, 1.17 and 3.00" in text
    assert f"{d['zne_details']['ideal_value']:.4f}" == "-1.8573" and "**−1.8573 Ha**" in text
    for shots, raw, zne, advice in ((500, "0.0480", "0.0536", "RAW_EQUAL_BUDGET_BETTER"), (2000, "0.0451", "0.0272", "APPLY_REM_AND_ZNE")):
        h = _ui_preflight(code, settings, shots=shots)["help_vs_harm"]
        assert h["verdict"] == advice and h["total_shots"] == shots
        assert f"{h['predicted_raw_eq_rmse']:.4f}" == raw and f"{h['predicted_zne_neyman_rmse']:.4f}" == zne
        assert f"| {shots:,} | {raw} | {zne} |" in text
        assert (h["min_recommended_shots_neyman"], h["min_recommended_shots"]) == (648, 859)
        assert round(h["neyman_shot_savings_pct"]) == 22
    assert "about **648 shots**" in text and "about 859" in text and "**22%**" in text
    # The shot slider redraws RMSE(n) from the 2,000-shot check; at 500 it reproduces the first row.
    h = _ui_preflight(code, settings, shots=2000)["help_vs_harm"]
    for n, raw, zne in ((500, "0.0480", "0.0536"), (2000, "0.0451", "0.0272")):
        r = (h["estimated_raw_bias"] ** 2 + h["single_shot_variance"] / n) ** 0.5
        z = (h["estimated_zne_residual_bias"] ** 2 + h["eff_var_mult_neyman"] * h["single_shot_variance"] / n) ** 0.5
        assert (f"{r:.4f}", f"{z:.4f}") == (raw, zne)
    assert "the 648-shot break-even point" in text and "(0.0480 without ZNE, 0.0536 with it)" in text
    # The Python snippet's numbers (no routing: the bad P0-P1 link)
    from qvm.ir import QuantumCircuit
    from qvm.mitigation import apply_zne
    from qvm.noise import DeviceBackend
    from qvm.observable import Hamiltonian
    from qvm.simulator import Simulator

    qc = QuantumCircuit(2)
    qc.add_operation("x", [0])
    qc.add_operation("ry", [1], [-0.223])
    qc.add_operation("cx", [1, 0])
    r = apply_zne(qc, Hamiltonian.from_dict(settings["observable"]), Simulator(), DeviceBackend.fake_5q_bowtie().to_noise_model(),
                  extrapolation="exponential", mitigate_readout=True, method="density_matrix", shots=2000, seed=42, return_details=True)
    assert (round(r.raw_value, 4), round(r.mitigated_value, 4)) == (-1.7441, -1.8452)
    assert "raw −1.7441, mitigated −1.8452" in text


def test_step_through_claims_in_the_docs():
    """F4: the Bloch-vector numbers quoted in Tutorials 1-2 and Reading your results."""
    from qvm.qasm3_parser import OpenQASM3Parser
    from qvm.stepper import step_through

    t1, t2 = _text(T1), _text(T2)
    results = _text("030_Reading_Results.md")
    bell_code = _blocks(T2)[0][0]
    bell = step_through(OpenQASM3Parser().parse(bell_code))
    after_h, after_cx = bell["columns"][0], bell["columns"][1]
    assert f"{after_h['bloch'][0][0]:.2f}" == "1.00" and "(x = 1.00)" in results
    lengths = [f"{np.linalg.norm(v):.2f}" for v in after_cx["bloch"]]
    assert lengths == ["0.00", "0.00"] and "both arrows shrink to length **0.00**" in results
    assert "**both arrows have length 0.00**" in t2
    probs = [round(m * m, 3) for m in after_cx["magnitudes"]]
    assert probs == [0.5, 0.0, 0.0, 0.5] and "a clean 50/50 between |00⟩ and |11⟩" in results

    ry = step_through(OpenQASM3Parser().parse("OPENQASM 3.0;\nqubit[1] q;\nry(2*pi/3) q[0];\n"))
    x, _, z = ry["columns"][0]["bloch"][0]
    assert f"{z:.2f}" == "-0.50" and "**z = −0.50**" in t1
    assert round(ry["columns"][0]["magnitudes"][1] ** 2, 2) == 0.75 and "75% to 25%" in t1

