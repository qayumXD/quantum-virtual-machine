"""Unit tests for browser modules, run with Node (no bundler, no test framework needed).

Each test imports a real ES module from web/js with a minimal stub ``window`` and checks a pure
function's behaviour. Skipped only when Node is not installed.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")


def run_node(script: str, origin: str = "http://example.test", search: str = ""):
    """Run an ES-module snippet with a stub window; the snippet must print JSON on its last line."""
    prelude = (
        "const logs = [];\n"
        f"globalThis.window = {{ location: {{ search: {json.dumps(search)}, hostname: new URL({json.dumps(origin)}).hostname, "
        f"protocol: new URL({json.dumps(origin)}).protocol, origin: {json.dumps(origin)} }} }};\n"
        "console.warn = (m) => logs.push(String(m));\n"
    )
    proc = subprocess.run(
        [NODE, "--input-type=module", "-e", prelude + script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_api_override_only_allows_loopback_or_same_origin():
    """Audit M11: a crafted ?api= link must not redirect the Workbench to someone else's server."""
    out = run_node(
        """
        const { isAllowedApiOverride } = await import("./web/js/api.js");
        const page = "https://qvm.example.app";
        const cases = ["http://127.0.0.1:8000", "http://localhost:9000/", "http://[::1]:8000",
                       "https://qvm.example.app", "https://evil.example.com", "javascript:alert(1)",
                       "http://user:pw@127.0.0.1:8000", "not a url"];
        console.log(JSON.stringify(cases.map((c) => isAllowedApiOverride(c, page))));
        """
    )
    assert out == [True, True, False, True, False, False, False, False]  # [::1] is not expressible in CSP


def test_resolve_api_base_ignores_external_override_and_warns():
    out = run_node(
        """
        const { API_BASE } = await import("./web/js/api.js");
        console.log(JSON.stringify({ base: API_BASE, warned: logs.length }));
        """,
        origin="http://127.0.0.1:8000",
        search="?api=https://evil.example.com",
    )
    assert out == {"base": "http://127.0.0.1:8000", "warned": 1}
    out = run_node(
        """
        const { API_BASE } = await import("./web/js/api.js");
        console.log(JSON.stringify({ base: API_BASE }));
        """,
        origin="http://127.0.0.1:8000",
        search="?api=http://localhost:8011/",
    )
    assert out == {"base": "http://localhost:8011"}


def test_zne_chart_model_matches_numpy_and_draws_the_fitted_curve():
    """Audit M8: the ZNE chart plots the fitted model, not straight lines between the points."""
    import numpy as np

    poly = [0.05, -0.4, 1.9]  # numpy.polyfit order: highest degree first
    expo = [0.2, 1.7, 0.35]  # c + a * exp(-b * x)
    out = run_node(
        f"""
        const {{ zneModelValue, renderZneCurveSvg }} = await import("./web/js/charts-svg.js");
        const xs = [0, 1, 2.5];
        const container = {{ innerHTML: "" }};
        renderZneCurveSvg(container, {{
          effective_scales: [1, 3, 5], expectation_values: [1.55, 0.94, 0.55], mitigated_value: 1.9,
          extrapolation: "richardson", fit_model: "polynomial", fit_params: {json.dumps(poly)},
          ideal_value: 2.0, variance_amplification: 4.1, shots_per_scale: [400, 300, 300],
        }});
        const pts = container.innerHTML.match(/<polyline points="([^"]+)"/)[1].trim().split(" ");
        console.log(JSON.stringify({{
          poly: xs.map((x) => zneModelValue("polynomial", {json.dumps(poly)}, x)),
          expo: xs.map((x) => zneModelValue("exponential", {json.dumps(expo)}, x)),
          missing: Number.isNaN(zneModelValue("polynomial", null, 1)),
          curvePoints: pts.length,
          hasIdeal: container.innerHTML.includes("ideal 2.0000"),
        }}));
        """
    )
    xs = np.array([0, 1, 2.5])
    assert out["poly"] == pytest.approx(np.polyval(poly, xs).tolist(), abs=1e-12)
    assert out["expo"] == pytest.approx((expo[0] + expo[1] * np.exp(-expo[2] * xs)).tolist(), abs=1e-12)
    assert out["missing"] is True
    assert out["curvePoints"] == 61  # sampled model curve, not the 4-point zig-zag
    assert out["hasIdeal"] is True


def _hvh_fixture(total_shots=1000):
    """A realistic Help-vs-Harm result (H2 VQE ansatz on the bowtie chip, readout errors on)."""
    from benchmarks.algos.q31_vqe_h2 import H, ansatz
    from qvm.noise import DeviceBackend
    from qvm.preflight import evaluate_zne_help_vs_harm

    nm = DeviceBackend.fake_5q_bowtie().to_noise_model()
    return lambda shots: evaluate_zne_help_vs_harm(
        ansatz([0.0, 0.0, 0.0, 0.22]), H, nm, total_shots=shots,
        dm_exact_raw=-1.83954, dm_exact_ideal=-1.85728,
    )


def test_shot_explorer_rmse_matches_python_at_every_shot_count():
    hvh_at = _hvh_fixture()
    hvh = hvh_at(1000)
    shot_counts = [50, 137, 1000, 4096, 100000]
    be = hvh["min_recommended_shots_neyman"]
    out = run_node(
        f"""
        const m = await import("./web/js/shot-slider.js");
        const hvh = {json.dumps(hvh)};
        const be = {be};
        console.log(JSON.stringify({{
          has: m.hasRmseModel(hvh), old: m.hasRmseModel({{ verdict: "APPLY_ZNE" }}),
          at: {json.dumps(shot_counts)}.map((n) => m.zneRmseAt(hvh, n)),
          beWins: m.zneRmseAt(hvh, be).zneNeyman <= m.zneRmseAt(hvh, be).raw,
          beMinus1Loses: m.zneRmseAt(hvh, be - 1).zneNeyman > m.zneRmseAt(hvh, be - 1).raw,
        }}));
        """
    )
    assert out["has"] is True and out["old"] is False
    for n, js in zip(shot_counts, out["at"]):
        py = hvh_at(n)
        assert js["raw"] == pytest.approx(py["predicted_raw_eq_rmse"], rel=1e-12)
        assert js["zne"] == pytest.approx(py["predicted_zne_rmse"], rel=1e-12)
        assert js["zneNeyman"] == pytest.approx(py["predicted_zne_neyman_rmse"], rel=1e-12)
    # The curves cross exactly at the break-even shot count the panel quotes.
    assert out["beWins"] is True and out["beMinus1Loses"] is True


def test_shot_explorer_price_matches_the_cost_engine_for_every_vendor():
    from qvm.cost import (
        count_pauli_measurement_groups,
        estimate_circuit_cost,
        estimate_preflight_cost_analysis,
        extract_circuit_billing_counts,
        load_pricing_catalog,
    )
    from qvm.ir import QuantumCircuit
    from qvm.observable import Hamiltonian

    # 3 one-qubit and 5 two-qubit gates: with λ = 1, 1.5, 2 the folded counts land on .5 (4.5, 7.5),
    # which Python rounds half-to-even.
    qc = QuantumCircuit(3)
    for q in range(3):
        qc.add_operation("h", [q])
    for a, b in [(0, 1), (1, 2), (0, 1), (1, 2), (0, 2)]:
        qc.add_operation("cx", [a, b])
    obs = Hamiltonian.from_dict({"ZZI": 1.0, "XXI": 0.5, "IYY": 0.25})
    counts = {**extract_circuit_billing_counts(qc), "pauli_groups": count_pauli_measurement_groups(obs)}
    catalog = load_pricing_catalog()
    cases = [
        (p["id"], shots, scales)
        for p in catalog["providers"]
        for shots in (1, 50, 999, 4097, 100000)
        for scales in (None, [1.0, 2.0, 3.0], [1.0, 1.5, 2.0])
    ]
    analysis = estimate_preflight_cost_analysis(qc, shots=1000, observable=obs)
    out = run_node(
        f"""
        const m = await import("./web/js/shot-slider.js");
        const catalog = {json.dumps(catalog)};
        const spec = (id) => catalog.providers.find((p) => p.id === id);
        const counts = {json.dumps(counts)};
        const cases = {json.dumps(cases)};
        const rows = {json.dumps(analysis["vendors"])};
        console.log(JSON.stringify({{
          cases: cases.map(([id, shots, scales]) => m.estimateRunCost(spec(id), counts, {{ shots, zneScales: scales }})),
          rows: rows.map((r) => [
            m.estimateRunCost(spec(r.provider_id), r, {{ shots: 1000 }}).cost,
            m.estimateRunCost(spec(r.provider_id), r, {{ shots: m.zneShotsPerScale(1000, 3), zneScales: [1, 2, 3] }}).cost,
          ]),
          round: [0.5, 1.5, 2.5, 4.5, 7.5, 2.4999, 3.2].map(m.pyRound),
        }}));
        """
    )
    assert out["round"] == [round(x) for x in (0.5, 1.5, 2.5, 4.5, 7.5, 2.4999, 3.2)]
    for (pid, shots, scales), js in zip(cases, out["cases"]):
        py = estimate_circuit_cost(qc, shots=shots, provider_id=pid, observable=obs, zne_scales=scales)
        assert js["circuits"] == py["total_circuits"], (pid, shots, scales)
        assert js["cost"] == pytest.approx(py["cost_usd"], abs=1e-4), (pid, shots, scales)
        assert js["low"] == pytest.approx(py["cost_usd_low"], abs=1e-4), (pid, shots, scales)
        assert js["high"] == pytest.approx(py["cost_usd_high"], abs=1e-4), (pid, shots, scales)
    # At the Pre-Flight shot count the explorer shows exactly the cost table's numbers.
    for row, (plain, zne) in zip(analysis["vendors"], out["rows"]):
        assert plain == pytest.approx(row["cost_usd"], abs=1e-4)
        assert zne == pytest.approx(row["equal_budget_zne_cost_usd"], abs=1e-4)


def test_shot_slider_is_log_scaled_with_two_significant_figures():
    out = run_node(
        """
        const m = await import("./web/js/shot-slider.js");
        const all = Array.from({ length: 1001 }, (_, p) => m.sliderToShots(p));
        const sig2 = all.every((n) => Number(String(n).replace(/0+$/, "")) < 100);
        const monotone = all.every((n, i) => i === 0 || n >= all[i - 1]);
        const roundTrip = Math.max(...all.map((n, p) => Math.abs(m.shotsToSlider(n) - p)));
        console.log(JSON.stringify({ first: all[0], last: all[1000], mid: m.sliderToShots(500), sig2, monotone, roundTrip,
                                     clamp: [m.shotsToSlider(1), m.shotsToSlider(1e9)] }));
        """
    )
    assert out["first"] == 50 and out["last"] == 100000 and out["mid"] == 2200  # 50·√2000 ≈ 2236
    assert out["sig2"] and out["monotone"] and out["roundTrip"] <= 15
    assert out["clamp"] == [0, 1000]


def test_shot_explorer_renders_curves_break_even_and_prices():
    from qvm.cost import load_pricing_catalog

    hvh = _hvh_fixture()(1000)
    spec = next(p for p in load_pricing_catalog()["providers"] if p["id"] == "braket_iqm_garnet")
    row = {"provider_id": spec["id"], "device": spec["device"], "n_1q": 4, "n_2q": 3, "n_spam": 2, "pauli_groups": 2}
    out = run_node(
        f"""
        const m = await import("./web/js/shot-slider.js");
        const c = {{ innerHTML: "", clientWidth: 600, querySelector: () => null }};
        m.renderShotExplorer(c, {{ hvh: {json.dumps(hvh)}, initialShots: 1000, vendorRow: {json.dumps(row)}, spec: {json.dumps(spec)} }});
        const empty = {{ innerHTML: "x", querySelector: () => null }};
        m.renderShotExplorer(empty, {{ hvh: {{ verdict: "APPLY_ZNE" }} }});
        console.log(JSON.stringify({{ html: c.innerHTML, empty: empty.innerHTML }}));
        """
    )
    html = out["html"]
    assert html.count("<polyline") == 2
    assert f"break-even ≈ {hvh['min_recommended_shots_neyman']:,}" in html
    assert f"{hvh['predicted_raw_eq_rmse']:.4f}" in html and f"{hvh['predicted_zne_neyman_rmse']:.4f}" in html
    # IQM Garnet: 2 bases × ($0.30 + 1,000 × $0.00145) plain; 6 tasks and 6 × 334 shots with ZNE.
    assert "plain <strong class=\"mono\">$3.50</strong> (2 circuits)" in html
    assert f"${6 * 0.30 + 6 * 334 * 0.00145:.2f}" in html and "(6 circuits" in html
    assert out["empty"] == ""
