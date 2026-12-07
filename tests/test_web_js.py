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
