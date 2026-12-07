"""Checks on the in-app documentation (web/docs-content), so the docs cannot drift from the app.

- Every internal ``/docs/<slug>`` link and ``diagram:<name>`` reference resolves.
- Every diagram SVG is rebuilt from its current Graphviz source.
- Every ``qasm`` example in a current (non-legacy) page runs through the API with the
  settings its "Open in Studio & run" button would use.
- Numbers quoted in the Getting started guide are reproduced by the simulator
  (AGENTS.md: zero fabricated metrics).
"""

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "web" / "docs-content"
DIAGRAMS = DOCS / "diagrams"

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from api.app import DOC_GROUPS, _parse_doc, app  # noqa: E402

client = TestClient(app)


def _pages():
    return sorted(DOCS.glob("*.md"))


def _current_pages():
    out = []
    for p in _pages():
        info, body = _parse_doc(p.stem, p.read_text(encoding="utf-8"))
        if info["status"] == "current":
            out.append((p, info, body))
    return out


def _load_build_script():
    spec = importlib.util.spec_from_file_location("build_doc_diagrams", ROOT / "scripts" / "build_doc_diagrams.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_page_declares_a_known_group():
    for p in _pages():
        info, _ = _parse_doc(p.stem, p.read_text(encoding="utf-8"))
        assert info["group"] in DOC_GROUPS, p.name
        assert info["title"], p.name


def test_docs_index_is_grouped_and_starts_with_welcome():
    data = client.get("/api/docs").json()
    assert data["groups"] == DOC_GROUPS
    docs = data["docs"]
    assert docs[0]["slug"] == "000_QVM_Home" and docs[0]["title"] == "Welcome to QVM"
    group_positions = [DOC_GROUPS.index(d["group"]) for d in docs]
    assert group_positions == sorted(group_positions), "sidebar must list groups in reading order"
    assert {d["group"] for d in docs} >= {"Start here", "Use the Workbench", "Tutorials", "Concepts", "Reference"}


def test_doc_endpoint_returns_metadata_and_strips_front_matter():
    doc = client.get("/api/docs/040_PreFlight_Checks").json()
    assert doc["title"] == "Pre-Flight checks"
    assert doc["group"] == "Use the Workbench"
    assert doc["status"] == "current"
    assert not doc["content"].startswith("---")
    info, body = _parse_doc("999_Old_Page", "---\ntitle: Old page\nstatus: legacy\n---\n# 🏗️ Old page\ntext\n")
    assert info["status"] == "legacy" and info["group"] == "Concepts" and body.startswith("# ")
    info, _ = _parse_doc("998_No_Front_Matter", "# 🏗️ System Architecture\n")
    assert info["title"] == "System Architecture" and info["order"] == 998


def test_no_page_is_left_legacy():
    """All four docs phases are complete: every page is current."""
    legacy = [p.name for p in _pages() if _parse_doc(p.stem, p.read_text(encoding="utf-8"))[0]["status"] == "legacy"]
    assert legacy == [], f"pages still marked legacy: {legacy}"


def test_internal_doc_links_resolve():
    slugs = {p.stem for p in _pages()}
    for p in _pages():
        for slug in re.findall(r"\]\(/docs/([0-9A-Za-z_-]+)(?:\.md)?\)", p.read_text(encoding="utf-8")):
            assert slug in slugs, f"{p.name} links to missing page {slug}"


def test_diagram_references_exist_and_svgs_are_fresh():
    build = _load_build_script()
    referenced = set()
    for p in _pages():
        referenced |= set(re.findall(r"\]\(diagram:([a-z0-9-]+)\)", p.read_text(encoding="utf-8")))
    assert referenced, "expected at least one diagram in the docs"
    for name in referenced:
        assert (DIAGRAMS / "src" / f"{name}.dot").is_file(), f"missing source for diagram {name}"
    for src in (DIAGRAMS / "src").glob("*.dot"):
        svg = DIAGRAMS / f"{src.stem}.svg"
        assert svg.is_file(), f"{svg.name} not built: run scripts/build_doc_diagrams.py"
        sha = build.source_sha(src.read_text(encoding="utf-8"))
        text = svg.read_text(encoding="utf-8")
        assert f'data-source-sha256="{sha}"' in text, f"{svg.name} is stale: run scripts/build_doc_diagrams.py"
        assert "<script" not in text.lower()


def _parse_observable(spec):
    """Compact fence form 'ZZII:-0.5,IZZI:-0.5' (as parsed by docs-history.js parseRunSettings)."""
    if not spec:
        return None
    out = {}
    for term in spec.split(","):
        pauli, _, coeff = term.partition(":")
        out[pauli] = float(coeff) if coeff else 1.0
    return out


def _qasm_blocks(body):
    """Yield (code, settings) for every qasm fence, with the settings 'Open in Studio & run' applies."""
    for m in re.finditer(r"```(qasm[^\n]*)\n(.*?)```", body, flags=re.S):
        info, code = m.group(1), m.group(2)
        settings = {"device": "", "engine": "statevector", "observable": None, "zne": False, "routing": "risk_fsabre", "shots": 1000}
        for token in info.split()[1:]:
            key, _, value = token.partition("=")
            if key in ("device", "engine", "routing"):
                settings[key] = value
            elif key == "shots":
                settings["shots"] = int(value)
            elif key == "zne":
                settings["zne"] = value == "on"
            elif key == "observable":
                settings["observable"] = _parse_observable(value)
        yield code, settings


def _ui_run(code, settings, **overrides):
    """POST /run exactly as the Workbench does after 'Open in Studio & run' (openQasmInStudio + buildRunPayload)."""
    payload = {
        "source_type": "qasm",
        "qasm": code,
        "engine": settings["engine"],
        "shots": settings["shots"],
        "seed": 42,
        "transpile": bool(settings["device"]),
        "routing": settings["routing"],
        "restore_mapping": False,
        "risk_kappa": 2.0,
        "staleness_hours": 1.0,
        "device_backend": settings["device"] or None,
        "noise_depol": 0,
        "noise_readout": 0,
        "noise_amp_damp": 0,
        "noise_phase_damp": 0,
        "expectation_pauli": settings["observable"],
        "enable_zne": settings["zne"],
        "zne_extrapolation": "exponential",
        "mitigate_readout": True,
        "neyman_shots": True,
        "vqa_evals_reference": 1,
        "include_plots": False,
    }
    payload.update(overrides)
    resp = client.post("/run", json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _ui_preflight(code, settings, shots=None, **overrides):
    """POST /preflight exactly as handlePreflight() does (auto drift mode, 25 draws)."""
    payload = {
        "source_type": "qasm",
        "qasm": code,
        "total_shots": max(10, shots or settings["shots"]),
        "risk_kappa": 2.0,
        "staleness_hours": 1.0,
        "drift_draws": 25,
        "drift_mode": "auto",
        "expectation_pauli": settings["observable"],
        "degraded_edge": None,
        "degraded_error": None,
        "degraded_device": None,
        "vqa_evals_reference": 1,
        "seed": 42,
    }
    payload.update(overrides)
    resp = client.post("/preflight", json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _blocks(name):
    return list(_qasm_blocks((DOCS / name).read_text(encoding="utf-8")))


def _text(name):
    return (DOCS / name).read_text(encoding="utf-8")


def _pct(p):
    return round(p * 100, 1)


def _display_counts(data):
    """Counts as the chart labels them: highest bit first (rightmost = bit 0)."""
    return {k[::-1]: v for k, v in (data["logical_counts"] or data["counts"]).items()}


def test_every_current_qasm_example_runs():
    ran = 0
    for p, _info, body in _current_pages():
        for code, settings in _qasm_blocks(body):
            _ui_run(code, settings, shots=100, enable_zne=False)
            ran += 1
    assert ran >= 20


GETTING_STARTED_BELL = re.search(
    r"```qasm\n(.*?)```", (DOCS / "010_Getting_Started.md").read_text(encoding="utf-8"), flags=re.S
).group(1)


def _bell_run(**overrides):
    # Mirror web/js/app.js buildRunPayload() with the Bell preset's defaults, so the quoted
    # numbers are exactly what a student sees in the Workbench (note restore_mapping=False).
    payload = {
        "source_type": "qasm",
        "qasm": GETTING_STARTED_BELL,
        "engine": "statevector",
        "shots": 1000,
        "seed": 42,
        "transpile": True,
        "routing": "risk_fsabre",
        "restore_mapping": False,
        "risk_kappa": 2.0,
        "staleness_hours": 1.0,
        "device_backend": None,
        "noise_depol": 0,
        "noise_readout": 0,
        "noise_amp_damp": 0,
        "noise_phase_damp": 0,
        "expectation_pauli": {"ZZ": 1.0},
        "enable_zne": False,
        "zne_extrapolation": "exponential",
        "mitigate_readout": True,
        "neyman_shots": True,
        "vqa_evals_reference": 1,
        "include_plots": False,
    }
    payload.update(overrides)
    resp = client.post("/run", json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_getting_started_ideal_numbers_are_reproduced():
    text = (DOCS / "010_Getting_Started.md").read_text(encoding="utf-8")
    data = _bell_run()
    lp = data["logical_probabilities"]
    assert round(lp[0] * 100, 1) == 50.0 and round(lp[3] * 100, 1) == 50.0
    assert data["esp_estimate"] is None
    counts = data["logical_counts"]
    assert "503 × |00⟩ and 497 × |11⟩" in text
    assert counts == {"00": 503, "11": 497}


def test_getting_started_noisy_numbers_are_reproduced():
    text = (DOCS / "010_Getting_Started.md").read_text(encoding="utf-8")
    # "Add realistic noise" switches to fake_5q_drifting on the density-matrix engine.
    data = _bell_run(engine="density_matrix", device_backend="fake_5q_drifting")
    lp = [round(p * 100, 1) for p in data["logical_probabilities"]]
    assert "about **47.6% for |00⟩ and |11⟩**" in text and lp[0] == 47.6 and lp[3] == 47.6
    assert "about **2.4% for |01⟩ and |10⟩**" in text and lp[1] == 2.4 and lp[2] == 2.4
    assert "(about 95%)" in text and round(data["esp_estimate"] * 100) == 95
    layout = {int(k): int(v) for k, v in data["routing_layout"].items()}
    assert "`P0 · q0` and `P2 · q1`" in text and layout == {0: 0, 1: 2}
    reading = (DOCS / "030_Reading_Results.md").read_text(encoding="utf-8")
    assert "q[0] runs on P0 and q[1] on P2" in reading
    dot = (DIAGRAMS / "src" / "logical-physical.dot").read_text(encoding="utf-8")
    assert "q0 -> P0" in dot and "q1 -> P2" in dot


def test_bit_order_example_in_reading_results():
    """'x q[0]' on two qubits is |01⟩: index 1 in the little-endian probability vector."""
    body = (DOCS / "030_Reading_Results.md").read_text(encoding="utf-8")
    code, _ = next(_qasm_blocks(body))
    data = client.post("/run", json={"source_type": "qasm", "qasm": code, "shots": 0, "include_plots": False}).json()
    assert data["logical_probabilities"] == pytest.approx([0.0, 1.0, 0.0, 0.0])


def test_preflight_router_compare_example_is_reproduced():
    """The QAOA A/B example in the Pre-Flight guide, sent exactly as the Workbench sends it."""
    from collections import Counter

    text = (DOCS / "040_PreFlight_Checks.md").read_text(encoding="utf-8")
    code = re.search(r"```qasm device=fake_5q_drifting engine=density_matrix\n(.*?)```", text, flags=re.S).group(1)
    payload = {
        "source_type": "qasm",
        "qasm": code,
        "device": "fake_5q_drifting",
        "router_a": "sabre",
        "router_b": "risk_fsabre",
        "risk_kappa": 2.0,
        "staleness_hours": 1.0,
        "drift_draws": 200,
        "expectation_pauli": {"ZZII": -0.5, "IZZI": -0.5, "IIZZ": -0.5, "ZIIZ": -0.5},
        "degraded_edge": None,
        "degraded_error": None,
        "shots": 1500,
        "provider_id": "braket_iqm_garnet",
        "seed": 42,
    }
    data = client.post("/compare-routing", json=payload).json()
    p = data["paired"]
    assert data["verdict"] == "B_BETTER"
    assert '"Worst case: Risk-FSABRE is better by 13.7 points"' in text and round(p["p5_diff"] * 100, 1) == 13.7
    assert "SABRE wins **181 of the 200**" in text and p["a_wins"] == 181 and data["drift_draws"] == 200
    edges = {k: Counter(tuple(sorted(op["qubits"])) for op in data[k]["operations"] if len(op["qubits"]) == 2) for k in ("a", "b")}
    assert "two CX gates through link P0–P1" in text and edges["a"][(0, 1)] == 2 and edges["b"][(0, 1)] == 0
    assert "one extra SWAP" in text and data["b"]["swaps"] == data["a"]["swaps"] + 1
