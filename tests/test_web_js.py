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


FIXTURES = ROOT / "tests" / "fixtures"


def test_share_link_round_trips_circuit_and_settings():
    """F2: encode -> decode returns exactly what was shared, compressed or not."""
    code = 'OPENQASM 3.0;\nqubit[2] q;\n// θ = π/4, "quotes" & <tags>\nh q[0];\ncx q[0], q[1];\n'
    settings = {"engine": "density_matrix", "device": "fake_5q_drifting", "shots": 2000, "seed": 7, "kappa": 2.4,
                "staleness": 3.5, "pauli": '{"ZZ": 1.0}', "zne": True, "rem": False, "degradedEdge": "0,1", "seed2": 1}
    script = f"""
        const m = await import("./web/js/share.js");
        const token = await m.encodeShare({{ code: {json.dumps(code)}, settings: {json.dumps(settings)} }});
        const back = await m.decodeShare(token);
        console.log(JSON.stringify({{ token, back }}));
    """
    out = run_node(script)
    assert out["token"].startswith("z") and all(ch.isalnum() or ch in "-_" for ch in out["token"][1:])
    expected = {k: v for k, v in settings.items() if k != "seed2"}
    assert out["back"] == {"code": code, "settings": expected, "dropped": 1}  # unknown key dropped
    # Browsers without CompressionStream fall back to plain base64url JSON ("j…"), still decodable.
    plain = run_node("delete globalThis.CompressionStream; delete globalThis.DecompressionStream;\n" + script)
    assert plain["token"].startswith("j") and plain["back"] == out["back"]


def test_share_link_rejects_bad_values_and_malformed_links():
    out = run_node(
        """
        const m = await import("./web/js/share.js");
        const s = m.sanitizeSettings({
          shots: 60000, kappa: -1, depol: 0.02, device: "<img src=x>", engine: "statevector",
          pauli: '{"ZQ": 1}', degradedEdge: "0,1;alert(1)", zne: "yes", seed: "", vqaEvals: 2.5, __proto__x: 1,
        });
        const errors = [];
        for (const t of ["z!!!", "zAAAA", "jeyJ2IjoyLCJjb2RlIjoiIn0", "x123"]) {
          try { await m.decodeShare(t); errors.push(null); } catch (e) { errors.push(e.message); }
        }
        const bomb = await m.encodeShare({ code: "h q[0];\\n".repeat(20000), settings: {} });
        let bombErr = null;
        try { await m.decodeShare(bomb); } catch (e) { bombErr = e.message; }
        const hashes = ["#s=zAbc_-9", "#s=", "#s=qAbc", "#doc-x", "#s=zA b"].map(m.shareTokenFromHash);
        console.log(JSON.stringify({ s, errors, bombErr, bombLen: bomb.length, hashes }));
        """
    )
    assert out["s"] == {"settings": {"depol": 0.02, "engine": "statevector", "seed": ""}, "dropped": 8}
    assert out["errors"] == [
        "The link is not valid base64url.",
        "The link is damaged or incomplete.",
        "Unsupported link version.",
        "Unknown link format.",
    ]
    assert out["bombLen"] < 1000 and out["bombErr"] == "The shared circuit is too large."  # tiny link, 160 kB inside
    assert out["hashes"] == ["zAbc_-9", None, None, None, None]


def test_typical_share_links_fit_in_a_url():
    """The 5-qubit GHZ and the docs' QAOA example both stay far below the 8,000-character limit."""
    ghz = "OPENQASM 3.0;\nqubit[5] q;\nbit[5] c;\n\nh q[0];\n" + "".join(f"cx q[{i}], q[{i+1}];\n" for i in range(4))
    out = run_node(
        f"""
        const m = await import("./web/js/share.js");
        const settings = {{ engine: "density_matrix", device: "fake_5q_drifting", routing: "risk_fsabre", shots: 1000,
          seed: 42, kappa: 2, staleness: 1, pauli: '{{"ZZZZZ": 1.0}}', zne: false, rem: true, neyman: true, transpile: true }};
        const t = await m.encodeShare({{ code: {json.dumps(ghz)}, settings }});
        const url = m.buildShareUrl("https://quantum-virtual-machine.vercel.app/", t);
        console.log(JSON.stringify({{ len: url.length, max: m.MAX_LINK_LENGTH }}));
        """
    )
    assert out["max"] == 8000 and out["len"] < 600
    page = (ROOT / "web" / "docs-content" / "050_History_and_Sharing.md").read_text()
    assert "over 8,000 characters once packed" in page and "links of a few hundred characters" in page


def test_preflight_report_matches_snapshot():
    """F2: the Markdown report for a fixed Pre-Flight response. Regenerate with QVM_UPDATE_SNAPSHOTS=1."""
    import os

    data = json.loads((FIXTURES / "preflight_report_input.json").read_text())
    out = run_node(
        f"""
        const m = await import("./web/js/share.js");
        const data = {json.dumps(data)};
        const ctx = {{ generatedAt: new Date("2026-12-07T12:00:00Z"), version: "0.5.1", selectedProviderId: "braket_iqm_garnet",
                      shareUrl: "https://qvm.example.app/#s=zABC" }};
        console.log(JSON.stringify({{
          md: m.buildPreflightReport(data.response, data.request, ctx),
          json: JSON.parse(m.buildPreflightJson(data.response, data.request, ctx)),
        }}));
        """
    )
    snap = FIXTURES / "preflight_report.md"
    if os.environ.get("QVM_UPDATE_SNAPSHOTS") == "1":
        snap.write_text(out["md"])
    assert out["md"] == snap.read_text()
    assert out["json"]["preflight"] == data["response"] and out["json"]["request"] == data["request"]
    assert out["json"]["generated_at"] == "2026-12-07T12:00:00.000Z"

    # The report's numbers are the response's numbers, not recomputed ones.
    md, resp = out["md"], data["response"]
    best = next(t for t in resp["topologies"] if t["topology"] == resp["recommended_topology"])
    assert f"on `{best['topology']}`: worst-case fidelity (p5) **{best['drift_risk_p5'] * 100:.1f}%**" in md
    assert all(f"| {t['topology']} |" in md for t in resp["topologies"])
    hvh = resp["help_vs_harm"]
    assert f"| With ZNE, Neyman split | {hvh['predicted_zne_neyman_rmse']:.4f} |" in md
    assert "link P0–P1 on `fake_5q_drifting` at 14.0% two-qubit error" in md


def _device_specs():
    from api.app import list_devices

    return {d["id"]: d for d in list_devices()["devices"]}


def test_drift_scrubber_matches_the_router_drift_model_on_every_device():
    """F3: the map's μ + κσ√Δt and spike chance equal effective_edge_error and the drift sampler's rule."""
    from api.app import _device_registry

    specs = _device_specs()
    grid = [(k, dt) for k in (0.0, 1.0, 2.0, 3.4) for dt in (0.0, 0.5, 1.0, 4.5, 12.0)]
    out = run_node(
        f"""
        const m = await import("./web/js/topology-svg.js");
        const specs = {json.dumps(specs)};
        const grid = {json.dumps(grid)};
        const res = {{}};
        for (const [id, s] of Object.entries(specs)) {{
          res[id] = {{
            eff: Object.keys(s.edge_errors).map((key) => grid.map(([k, dt]) => m.effectiveEdgeError(s.edge_errors[key], s.edge_error_stds[key], k, dt))),
            spike: Object.values(s.tls_profiles).map((p) => grid.map(([, dt]) => m.tlsSpikeChance(p.p_spike, dt))),
          }};
        }}
        console.log(JSON.stringify(res));
        """
    )
    reg = _device_registry()
    for dev_id, spec in specs.items():
        dev = reg[dev_id]()
        arch = dev.to_target_architecture()
        for key, js_row in zip(spec["edge_errors"], out[dev_id]["eff"]):
            u, v = map(int, key.split("-"))
            for (k, dt), js in zip(grid, js_row):
                assert js == pytest.approx(arch.effective_edge_error(u, v, risk_kappa=k, staleness_hours=dt), abs=2e-6)
        for (edge, (p, _, _)), js_row in zip(sorted(dev.tls_spike_profiles.items()), out[dev_id]["spike"]):
            assert js_row == pytest.approx([p * min(1.0, dt) for _, dt in grid])


def test_coupling_map_labels_follow_the_drift_scrubber():
    spec = _device_specs()["fake_5q_drifting"]
    out = run_node(
        f"""
        const m = await import("./web/js/topology-svg.js");
        const spec = {json.dumps(spec)};
        const draw = (opts) => {{ const c = {{ innerHTML: "", querySelectorAll: () => [] }}; m.renderTopologySvg(c, spec, opts); return c.innerHTML; }};
        const group = (html, edge) => html.split(`<g class="topo-edge-group" data-edge="${{edge}}"`)[1].split("</g>")[0];
        const label = (html, edge) => group(html, edge).match(/font-size="9.5" font-weight="700" pointer-events="none">([^<]+)</)[1];
        const fresh = draw({{ kappa: 2, stalenessHours: 0 }});
        const hour = draw({{ kappa: 2, stalenessHours: 1 }});
        const late = draw({{ kappa: 2, stalenessHours: 9 }});
        const six = draw({{ kappa: 2, stalenessHours: 6 }});
        const calibrated = draw({{}});
        console.log(JSON.stringify({{
          fresh: [label(fresh, "0,1"), label(fresh, "2,3")], hour: [label(hour, "0,1"), label(hour, "2,3")],
          late: [label(late, "0,1"), label(late, "2,3")], calibrated: label(calibrated, "0,1"),
          six: [label(six, "0,1"), label(six, "2,3")],
          spikes: [fresh, hour, late].map((h) => (h.match(/spike (\\d+)%/) || [])[1]),
          title: (hour.match(/<title>([^<]+)<\\/title>/) || [])[1],
        }}));
        """
    )
    # Right after calibration the label is μ; then μ + 2σ√Δt (P0-P1: μ 1.85%, σ 4.05%; P2-P3: μ 0.8%, σ 0.2%).
    assert out["calibrated"] == out["fresh"][0] == "1.85%"
    assert out["hour"] == ["9.95%", "1.20%"]
    assert out["late"] == ["26.15%", "2.00%"]  # Δt = 9 h, so √Δt = 3
    assert out["spikes"] == ["0", "10", "10"]  # p·min(1, Δt) with p = 10%
    assert out["title"].startswith("Link P0 to P1, 9.95% two-qubit error after 1.0 h (calibrated 1.85%), 10% chance of a defect spike to 14.00%")
    # The numbers quoted on the Pre-Flight docs page, which match the Routing page's table (1.85% / 9.95%).
    assert out["six"] == ["21.69%", "1.78%"]
    page = (ROOT / "web" / "docs-content" / "040_PreFlight_Checks.md").read_text()
    assert "link P0–P1 reads **1.85%** right after calibration, **9.95%** after one hour and **21.69%** after six" in page
    assert "its well-behaved neighbours only reach 1.78%" in page
    routing = (ROOT / "web" / "docs-content" / "400_Transpilation_and_Routing.md").read_text()
    assert "| Drift-aware, 1 hour old ($\\kappa = 2$, $\\Delta t = 1$) | **9.95%** | 1.2% |" in routing
    assert "it is 0% right after calibration and **10%** from one hour on" in page


def test_circuit_columns_match_the_step_through_packing():
    """F4: the diagram (JS packColumns) and /inspect (Python pack_columns) agree on every column."""
    from qvm.stepper import pack_columns

    circuits = [
        (3, [{"name": "h", "qubits": [0]}, {"name": "cx", "qubits": [0, 2]}, {"name": "x", "qubits": [1]},
             {"name": "barrier", "qubits": [0, 1, 2]}, {"name": "label", "qubits": [], "label": "L"},
             {"name": "measure", "qubits": [1]}]),
        (4, [{"name": "h", "qubits": [q]} for q in range(4)] + [{"name": "cx", "qubits": [3, 0]}, {"name": "rz", "qubits": [1], "params": [0.5]},
             {"name": "swap", "qubits": [1, 2]}, {"name": "ccx", "qubits": [0, 1, 3]}]),
    ]
    out = run_node(
        f"""
        const m = await import("./web/js/circuit-svg.js");
        const circuits = {json.dumps(circuits)};
        console.log(JSON.stringify(circuits.map(([n, ops]) => {{
          const {{ placed }} = m.packColumns(ops, n);
          const byOp = new Map(placed.map((p) => [p.op, p.col]));
          return ops.map((op) => (byOp.has(op) ? byOp.get(op) : null));
        }})));
        """
    )
    for (n, ops), js in zip(circuits, out):
        assert js == pack_columns(ops, n)


def test_inspector_renders_amplitudes_bloch_vectors_and_labels():
    from qvm.ir import QuantumCircuit
    from qvm.stepper import step_through

    qc = QuantumCircuit(2)
    qc.add_operation("h", [0])
    qc.add_operation("cx", [0, 1])
    qc.add_operation("rz", [1], [0.5])
    data = step_through(qc)
    out = run_node(
        f"""
        const m = await import("./web/js/inspector.js");
        const data = {json.dumps(data)};
        console.log(JSON.stringify({{
          labels: [0, 1, 2, 3].map((i) => m.basisLabel(i, 2)),
          ops: [0, 1, 2, 3].map((p) => m.columnOpsText(data, p)),
          start: m.snapshotAt(data, 0).bloch, end: m.snapshotAt(data, 99).bloch,
          amps: m.amplitudeHtml(m.snapshotAt(data, 2), 2),
          bellBloch: m.blochSvg(m.snapshotAt(data, 2).bloch[0], 0),
          plusBloch: m.blochSvg(m.snapshotAt(data, 1).bloch[0], 0),
        }}));
        """
    )
    assert out["labels"] == ["00", "01", "10", "11"]  # q[0] rightmost, as in every other QVM chart
    assert out["ops"] == ["", "h q[0]", "cx q[0], q[1]", "rz(0.5) q[1]"]
    assert out["start"] == [[0, 0, 1], [0, 0, 1]] and out["end"] == data["columns"][-1]["bloch"]
    assert "<span class=\"mono\">|00⟩</span> amplitude 0.707 at phase 0° (probability 0.500)" in out["amps"]
    assert "<span class=\"mono\">|11⟩</span> amplitude 0.707" in out["amps"] and "|01⟩</span>" not in out["amps"]
    assert "length 0.00, maximally mixed (entangled with other qubits)" in out["bellBloch"]
    assert "x 1.00, y 0.00, z 0.00, length 1.00, pure" in out["plusBloch"]
