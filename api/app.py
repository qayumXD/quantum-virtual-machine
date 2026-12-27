# FastAPI backend for QVM with OpenQASM 3.0, MPS, Density Matrix, Drift Routing, ZNE/REM, and QPU Cost Engine

import asyncio
import base64
import hmac
import importlib.metadata
import io
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional, Tuple

import numpy as np
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from lark.exceptions import UnexpectedInput
from pydantic import BaseModel, Field, model_validator

from qvm.architecture import get_linear_architecture
from qvm.cost import estimate_circuit_cost, estimate_preflight_cost_analysis, load_pricing_catalog
from qvm.exceptions import QVMError, QVMResourceLimitError, UnsupportedGateError
from qvm.mitigation import apply_zne
from qvm.mps_simulator import MPSSimulator
from qvm.noise import DeviceBackend, NoiseChannel, NoiseModel
from qvm.observable import Hamiltonian
from qvm.parser import OpenQASM2Parser, QASMParser
from qvm.decomposer import decompose_three_qubit_gates
from qvm.ir import QuantumCircuit
from qvm.preflight import (
    _apply_degraded_override,
    _map_observable_to_physical,
    compare_routers,
    estimate_esp,
    evaluate_zne_help_vs_harm,
    run_preflight_advisor,
)
from qvm.qasm3_parser import OpenQASM3Parser
from qvm.simulator import DensityMatrixSimulator, Simulator
from qvm.stepper import StepThroughError, step_through
from qvm.transpiler import Transpiler
from qvm.util.export import to_openqasm2

try:
    from supabase import Client, create_client
except ImportError:
    create_client = None
    Client = None

load_dotenv()

logger = logging.getLogger("qvm.api")

# Pre-Flight compute bounds (OWASP API4:2023 Unrestricted Resource Consumption; Twelve-Factor config).
MAX_DM_DRIFT_DRAWS = 30
# Step-through inspector bounds (OWASP API4): 2^6 amplitudes x 200 snapshots stays small.
MAX_INSPECT_QUBITS = 6
MAX_INSPECT_COLUMNS = 200
_PREFLIGHT_SLOTS = threading.BoundedSemaphore(
    max(1, int(os.environ.get("QVM_PREFLIGHT_MAX_CONCURRENT", "1") or "1"))
)
_RUN_SLOTS = threading.BoundedSemaphore(
    max(1, int(os.environ.get("QVM_RUN_MAX_CONCURRENT", "4") or "4"))
)


def _preflight_budget_s() -> float:
    """Wall-clock budget per Pre-Flight request (seconds), read per request so ops can tune it."""
    try:
        return max(1e-6, float(os.environ.get("QVM_PREFLIGHT_BUDGET_S", "180")))
    except ValueError:
        return 180.0


def _run_budget_s() -> float:
    """Wall-clock budget per /run request (seconds)."""
    try:
        return max(1e-6, float(os.environ.get("QVM_RUN_BUDGET_S", "60")))
    except ValueError:
        return 60.0


try:
    QVM_VERSION = importlib.metadata.version("quantum-virtual-machine")
except importlib.metadata.PackageNotFoundError:
    QVM_VERSION = "0.5.2"
_REPO_ROOT = Path(__file__).resolve().parent.parent
_DOCS_DIR = (_REPO_ROOT / "web" / "docs-content").resolve()
_DOC_SLUG_RE = re.compile(r"^[0-9A-Za-z_-]+$")

supabase_url: str = os.environ.get("SUPABASE_URL", "")
supabase_key: str = os.environ.get("SUPABASE_KEY", "")
# Optional extra: `Client` is None when supabase is not installed, so keep this annotation lazy
# (a runtime `Client | None` crashes the import on Python 3.10-3.13).
supabase: "Optional[Client]" = None

if supabase_url and supabase_key and create_client is not None:
    supabase = create_client(supabase_url, supabase_key)


def _is_remote_persistence_enabled() -> bool:
    """Remote Supabase persistence is opt-in so hosted demos default to local browser storage."""
    return os.environ.get("QVM_ENABLE_REMOTE_PERSISTENCE", "").strip().lower() in ("1", "true", "yes")


def _require_persistence_auth(authorization: Optional[str]) -> None:
    """Enforce Bearer token auth (fail-closed, OWASP A01) whenever remote persistence is active."""
    expected = os.environ.get("QVM_API_TOKEN", "").strip()
    if not expected:
        raise HTTPException(
            status_code=401,
            detail="Remote persistence requires QVM_API_TOKEN authentication to be configured.",
        )
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer authentication token.")
    provided = authorization[len("Bearer ") :].strip()
    # Compare bytes: hmac.compare_digest raises TypeError on non-ASCII str (was an HTTP 500, BL-011).
    if not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Invalid authentication token.")


def _has_persistence_auth(authorization: Optional[str]) -> bool:
    """Non-raising form of :func:`_require_persistence_auth`, for optional writes such as run logging."""
    try:
        _require_persistence_auth(authorization)
    except HTTPException:
        return False
    return True


class RunRequest(BaseModel):
    source_type: Literal["json", "qasm"] = Field("json", description="Input format")
    circuit: Optional[List[dict]] = Field(None, max_length=10_000, description="Gate list when source_type=json")
    qasm: Optional[str] = Field(None, max_length=100_000, description="OpenQASM text when source_type=qasm")
    nqubits: Optional[int] = Field(None, ge=1, le=24, description="Number of qubits")
    transpile: bool = False
    routing: Literal["greedy", "sabre", "fsabre", "risk_fsabre", "zne_aware"] = "greedy"
    restore_mapping: bool = True
    engine: Literal["statevector", "density_matrix", "mps"] = "statevector"
    seed: Optional[int] = None
    shots: int = Field(0, ge=0, le=50_000, description="Measurement samples (0 = analytical probabilities only).")
    noise_depol: float = Field(0.0, ge=0.0, le=1.0, description="Depolarizing noise probability [0, 1]")
    noise_readout: float = Field(0.0, ge=0.0, le=1.0, description="Readout flip probability [0, 1]")
    noise_amp_damp: float = Field(0.0, ge=0.0, le=1.0, description="Amplitude damping gamma [0, 1]")
    noise_phase_damp: float = Field(0.0, ge=0.0, le=1.0, description="Phase damping gamma [0, 1]")
    device_backend: Optional[str] = Field(
        None,
        description="Device profile: fake_5q, fake_7q, fake_5q_bowtie, fake_5q_drifting, fake_4q_ring, fake_7q_hetero, qiskit_generic_5q_v2, heavy_hex_7q_drift, ideal",
    )
    expectation_pauli: Optional[Dict[str, float]] = Field(None, description="Pauli string dict, e.g. {'ZZ': -1.0, 'XI': 0.5}")
    risk_kappa: float = Field(2.0, ge=0.0, le=10.0, description="Uncertainty multiplier kappa for risk_fsabre")
    staleness_hours: float = Field(1.0, ge=0.0, le=168.0, description="Calibration staleness in hours")
    enable_zne: bool = Field(False, description="Apply Zero-Noise Extrapolation (ZNE) to expectation_pauli")
    zne_extrapolation: Literal["linear", "richardson", "exponential"] = "linear"
    mitigate_readout: bool = True
    neyman_shots: bool = Field(False, description="Use optimal OLS Neyman shot allocation across ZNE scales")
    degraded_edge: Optional[List[int]] = Field(None, description="Optional [u, v] edge for live fault injection")
    degraded_error: Optional[float] = Field(None, ge=0.0, le=1.0, description="Error rate [0, 1] for degraded_edge")
    provider_id: Optional[str] = Field(None, description="Optional QPU pricing catalog id for cost estimation")
    vqa_evals_reference: int = Field(1, ge=1, le=10_000, description="Reference evaluations for offload cost comparison")
    include_plots: bool = Field(True, description="Include base64 Matplotlib PNG plots")


class RunResponse(BaseModel):
    probabilities: List[float]
    classical_memory: Optional[dict]
    logical_operations: List[dict] = []
    transpiled_operations: List[dict]
    nqubits: int
    logical_nqubits: int = 0
    circuit_plot: Optional[str] = None
    histogram_plot: Optional[str] = None
    counts: Optional[dict] = None
    logical_counts: Optional[dict] = None
    openqasm2: Optional[str] = None
    expectation_value: Optional[float] = None
    noise_summary: Optional[str] = None
    mitigated_expectation: Optional[float] = None
    zne_details: Optional[dict] = None
    routing_layout: Optional[Dict[int, int]] = None
    esp_estimate: Optional[float] = None
    logical_probabilities: List[float] = []
    # Set when probabilities are a Monte Carlo average over runs (dynamic circuits), not an exact statevector.
    probability_trajectories: Optional[int] = None
    help_vs_harm: Optional[dict] = None
    cost_analysis: Optional[dict] = None
    execution_time_ms: float = 0.0
    warnings: List[str] = []


class PreFlightRequest(BaseModel):
    source_type: Literal["json", "qasm"] = "qasm"
    circuit: Optional[List[dict]] = Field(None, max_length=10_000)
    qasm: Optional[str] = Field(None, max_length=100_000)
    nqubits: Optional[int] = Field(None, ge=1, le=24)
    total_shots: int = Field(1500, ge=10, le=100_000)
    risk_kappa: float = Field(2.0, ge=0.0, le=10.0)
    staleness_hours: float = Field(1.0, ge=0.0, le=168.0)
    drift_draws: int = Field(30, ge=5, le=200)
    drift_mode: Literal["auto", "analytical", "dm"] = "auto"
    expectation_pauli: Optional[Dict[str, float]] = None
    degraded_edge: Optional[List[int]] = None
    degraded_error: Optional[float] = Field(None, ge=0.0, le=1.0)
    degraded_device: Optional[str] = Field(None, description="Target device name/id for fault injection; scopes fault to this chip only")
    vqa_evals_reference: int = Field(100, ge=1, le=10_000)
    seed: int = 42

    @model_validator(mode="after")
    def _cap_exact_dm_drift(self) -> "PreFlightRequest":
        # Exact 7Q density-matrix draws dominate cost (OWASP API4): bound them before any work starts.
        if self.drift_mode == "dm" and self.drift_draws > MAX_DM_DRIFT_DRAWS:
            raise ValueError(
                f"drift_mode='dm' allows at most {MAX_DM_DRIFT_DRAWS} drift_draws "
                f"(got {self.drift_draws}); use drift_mode='auto' for more draws."
            )
        return self


RoutingStrategy = Literal["sabre", "fsabre", "risk_fsabre", "zne_aware", "greedy"]


class InspectRequest(BaseModel):
    """A circuit to step through, column by column, on the ideal statevector simulator."""

    source_type: Literal["json", "qasm"] = Field("json", description="Input format")
    circuit: Optional[List[dict]] = Field(None, max_length=2000, description="Gate list when source_type=json")
    qasm: Optional[str] = Field(None, max_length=100_000, description="OpenQASM text when source_type=qasm")
    nqubits: Optional[int] = Field(None, ge=1, le=MAX_INSPECT_QUBITS, description="Number of qubits")


class CompareRoutingRequest(BaseModel):
    source_type: Literal["json", "qasm"] = "qasm"
    circuit: Optional[List[dict]] = Field(None, max_length=10_000)
    qasm: Optional[str] = Field(None, max_length=100_000)
    nqubits: Optional[int] = Field(None, ge=1, le=24)
    device: str = Field("fake_5q_drifting", max_length=64, description="Simulated chip id from /api/devices")
    router_a: RoutingStrategy = "sabre"
    router_b: RoutingStrategy = "risk_fsabre"
    risk_kappa: float = Field(2.0, ge=0.0, le=10.0)
    staleness_hours: float = Field(1.0, ge=0.0, le=168.0)
    # One chip and two routers is ~8x lighter than a full Pre-Flight sweep, so more paired draws
    # are affordable; a 5th-percentile comparison needs them (about draws/20 points in the tail).
    drift_draws: int = Field(200, ge=10, le=400)
    drift_mode: Literal["auto", "analytical", "dm"] = "auto"
    expectation_pauli: Optional[Dict[str, float]] = None
    degraded_edge: Optional[List[int]] = None
    degraded_error: Optional[float] = Field(None, ge=0.0, le=1.0)
    shots: int = Field(1000, ge=1, le=100_000, description="Shots per run for the price estimate")
    provider_id: str = Field("braket_iqm_garnet", max_length=64)
    seed: int = 42

    @model_validator(mode="after")
    def _cap_exact_dm_drift(self) -> "CompareRoutingRequest":
        if self.drift_mode == "dm" and self.drift_draws > MAX_DM_DRIFT_DRAWS:
            raise ValueError(
                f"drift_mode='dm' allows at most {MAX_DM_DRIFT_DRAWS} drift_draws "
                f"(got {self.drift_draws}); use drift_mode='auto' for more draws."
            )
        return self


class CircuitSaveRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = Field(None, max_length=500)
    qasm_code: str = Field(..., min_length=1, max_length=100_000)
    category: Literal["algorithm", "error_correction", "benchmark", "educational", "custom"]
    tags: List[str] = []
    num_qubits: int = Field(..., ge=1, le=24)
    num_gates: int = Field(0, ge=0)
    expected_output: Optional[dict] = None


app = FastAPI(title="QVM API", version=QVM_VERSION)

# OWASP A05 / Fetch Spec compliant CORS: never combine wildcard '*' with allow_credentials=True
_raw_origins = os.environ.get("ALLOWED_ORIGINS", "").strip()
if _raw_origins:
    _allowed_origins = [o.strip() for o in _raw_origins.split(",") if o.strip()]
    _allow_creds = True
else:
    _allowed_origins = ["*"]
    _allow_creds = False

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=_allow_creds,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-QVM-Error-Line", "X-QVM-Error-Col"],
)

# Content-Security-Policy for the Workbench pages (audit L6, OWASP A05). Scripts are strictly
# same-origin; inline style attributes are allowed because generated SVG/HTML uses them. API calls
# may go to this server, a local dev server, or the hosted API (same list as web/vercel.json).
WORKBENCH_CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:",
        "font-src 'self'",
        "connect-src 'self' http://localhost:* http://127.0.0.1:* https://quantum-virtual-machine.onrender.com",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)
_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
}


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    response = await call_next(request)
    for name, value in _SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if request.headers.get("x-forwarded-proto", "").lower() == "https":
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=63072000; includeSubDomains"
        )
    # Only the Workbench gets the CSP; FastAPI's /docs and /redoc pages load their own CDN assets.
    if request.url.path.startswith("/web"):
        response.headers.setdefault("Content-Security-Policy", WORKBENCH_CSP)
    return response

# Mount zero-build static web UI (prefer web/index.html; fallback to web/out)
_web_root = _REPO_ROOT / "web"
_web_out = _web_root / "out"
if (_web_root / "index.html").is_file():
    app.mount("/web", StaticFiles(directory=str(_web_root), html=True), name="web")
elif _web_out.is_dir():
    app.mount("/web", StaticFiles(directory=str(_web_out), html=True), name="web")


def _device_registry(num_qubits: int = 5) -> Dict[str, Any]:
    return {
        "fake_5q": DeviceBackend.fake_5q_device,
        "fake_7q": DeviceBackend.fake_7q_device,
        "fake_5q_bowtie": DeviceBackend.fake_5q_bowtie,
        "fake_5q_drifting": DeviceBackend.fake_5q_drifting,
        "fake_4q_ring": DeviceBackend.fake_4q_ring,
        "fake_7q_hetero": DeviceBackend.fake_7q_heterogeneous,
        "qiskit_generic_5q_v2": lambda: DeviceBackend.load_builtin_calibration("qiskit_generic_5q_v2"),
        "heavy_hex_7q_drift": lambda: DeviceBackend.load_builtin_calibration("heavy_hex_7q_drift"),
        "ideal": lambda: DeviceBackend.ideal(num_qubits),
    }


@app.get("/")
def root():
    return {
        "status": "Quantum Virtual Machine (QVM) API is active",
        "version": QVM_VERSION,
        "frontend": "/web/index.html",
        "endpoints": {
            "/health": "GET - check API health & version",
            "/run": "POST - run simulation, transpilation, ZNE/REM & QPU cost estimation",
            "/preflight": "POST - multi-topology Pre-Flight Viability, Drift & QPU Cost Gatekeeper",
            "/compare-routing": "POST - paired A/B comparison of two routing strategies on one chip",
            "/api/devices": "GET - hardware device coupling graphs & calibration profiles",
            "/api/pricing": "GET - versioned cloud QPU pricing catalog",
            "/inspect": "POST - step through an ideal circuit: statevector and Bloch vectors per column",
            "/api/docs": "GET - bundled QVM documentation & tutorial index",
            "/circuits": "GET/POST - circuit library (optional Supabase)",
            "/history": "GET - execution logs (optional Supabase)",
        },
    }


@app.get("/health")
def health(response: Response):
    # Never cache health probes so browsers/proxies cannot reuse stale 502s or non-CORS responses
    response.headers["Cache-Control"] = "no-store"
    return {
        "status": "ok",
        "version": QVM_VERSION,
        "supabase_configured": supabase is not None,
        "remote_persistence_enabled": bool(supabase is not None and _is_remote_persistence_enabled()),
    }


@app.get("/api/pricing")
def get_pricing():
    """Return the versioned offline cloud QPU pricing catalog."""
    return load_pricing_catalog()


@app.get("/api/devices")
def list_devices():
    """Return coupling graphs, error rates, and provenance metadata for built-in devices."""
    reg = _device_registry()
    out = []
    for key in (
        "fake_5q",
        "fake_5q_bowtie",
        "fake_5q_drifting",
        "fake_4q_ring",
        "fake_7q_hetero",
        "fake_7q",
        "qiskit_generic_5q_v2",
        "heavy_hex_7q_drift",
    ):
        dev = reg[key]()
        arch = dev.to_target_architecture()
        out.append(
            {
                "id": key,
                "name": dev.name,
                "num_qubits": dev.num_qubits,
                "edges": [[u, v] for (u, v) in sorted(dev.topology.keys())],
                "edge_errors": {
                    f"{u}-{v}": round(float(arch.edge_errors.get((min(u, v), max(u, v)), 0.01)), 6)
                    for (u, v) in sorted(dev.topology.keys())
                },
                # The same drift spread the router uses (0 when a link has no drift data).
                "edge_error_stds": {
                    f"{u}-{v}": round(float(arch.edge_error_stds.get((min(u, v), max(u, v)), 0.0)), 6)
                    for (u, v) in sorted(dev.topology.keys())
                },
                "readout_errors": [round(float(r), 6) for r in dev.readout_errors],
                "tls_edges": [f"{u}-{v}" for (u, v) in sorted(dev.tls_spike_profiles.keys())],
                # Two-level-system defects: chance of a spike per hour since calibration (capped at 1 h),
                # the spiked error, and the calm error otherwise (see DeviceBackend.sample_drifted_noise_model).
                "tls_profiles": {
                    f"{u}-{v}": {"p_spike": float(p), "err_spike": float(spike), "err_calm": float(calm)}
                    for (u, v), (p, spike, calm) in sorted(dev.tls_spike_profiles.items())
                },
                "metadata": getattr(dev, "metadata", {}),
            }
        )
    return {"devices": out}


# Sidebar groups in reading order (student / UI-first information architecture).
DOC_GROUPS = ["Start here", "Use the Workbench", "Tutorials", "Concepts", "Reference"]
_FRONTMATTER_RE = re.compile(r"^---\r?\n([\s\S]*?)\r?\n---\r?\n*")


def _parse_doc(slug: str, raw: str) -> Tuple[Dict[str, Any], str]:
    """Split a docs page into (metadata, body). Front matter is flat ``key: value`` lines.

    Recognised keys: ``title``, ``group`` (one of DOC_GROUPS), ``order`` (int), ``summary``,
    ``status`` (``current`` or ``legacy``). Missing keys fall back to the first ``# heading``
    and the numeric filename prefix so older pages still list sensibly.
    """
    meta: Dict[str, Any] = {}
    m = _FRONTMATTER_RE.match(raw)
    body = raw[m.end():] if m else raw
    if m:
        for line in m.group(1).splitlines():
            key, sep, value = line.partition(":")
            if sep and key.strip() and not key.startswith((" ", "\t")):
                meta[key.strip().lower()] = value.strip().strip('"').strip("'")
    prefix_match = re.match(r"^(\d+)_", slug)
    prefix = int(prefix_match.group(1)) if prefix_match else 999
    title = meta.get("title")
    if not title:
        h1 = re.search(r"^#\s+(.+)$", body, flags=re.M)
        # Drop leading emoji / symbols from legacy headings ("🏗️ System Architecture").
        title = re.sub(r"^[^\w(]+", "", h1.group(1)).strip() if h1 else ""
        title = title or re.sub(r"^\d+_", "", slug).replace("_", " ")
    group = meta.get("group") if meta.get("group") in DOC_GROUPS else "Concepts"
    try:
        order = int(meta.get("order", prefix))
    except ValueError:
        order = prefix
    info = {
        "slug": slug,
        "prefix": f"{prefix:03d}",
        "title": title,
        "group": group,
        "order": order,
        "summary": meta.get("summary", ""),
        "status": "legacy" if meta.get("status") == "legacy" else "current",
    }
    return info, body


@app.get("/api/docs")
def list_docs():
    """List bundled docs pages with sidebar metadata, sorted by group then order."""
    if not _DOCS_DIR.is_dir():
        return {"docs": [], "groups": DOC_GROUPS}
    docs = [_parse_doc(p.stem, p.read_text(encoding="utf-8"))[0] for p in _DOCS_DIR.glob("*.md")]
    docs.sort(key=lambda d: (DOC_GROUPS.index(d["group"]), d["order"], d["slug"]))
    return {"docs": docs, "groups": DOC_GROUPS}


@app.get("/api/docs/{slug}")
def get_doc(slug: str):
    """Return a single allowlisted documentation Markdown article (CWE-22 safe)."""
    if not _DOC_SLUG_RE.match(slug):
        raise HTTPException(status_code=400, detail="Invalid documentation slug")
    candidate = (_DOCS_DIR / f"{slug}.md").resolve()
    if not candidate.is_relative_to(_DOCS_DIR) or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Documentation article not found")
    info, content = _parse_doc(slug, candidate.read_text(encoding="utf-8"))
    return {**info, "content": content}


@app.get("/circuits")
def list_circuits(
    category: Optional[str] = None,
    authorization: Optional[str] = Header(default=None),
):
    """Retrieve circuit library from Supabase (opt-in + Bearer auth; fail-closed sanitized errors)."""
    if supabase is None or not _is_remote_persistence_enabled():
        return {"circuits": [], "warning": "Remote persistence disabled — using local browser storage"}
    _require_persistence_auth(authorization)

    query = supabase.table("circuit_library").select("*").order("created_at", desc=True)
    if category:
        query = query.eq("category", category)

    try:
        res = query.execute()
        return {"circuits": res.data}
    except Exception as exc:
        logger.warning("Remote circuit_library query failed: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="Remote circuit library is temporarily unavailable. Local browser storage remains active.",
        )


@app.post("/circuits")
def save_circuit(
    req: CircuitSaveRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Save a new circuit to the remote library (opt-in + Bearer auth)."""
    if supabase is None or not _is_remote_persistence_enabled():
        raise HTTPException(
            status_code=503,
            detail="Remote circuit persistence is disabled. Circuits are stored locally in your browser.",
        )
    _require_persistence_auth(authorization)

    try:
        res = supabase.table("circuit_library").insert(req.model_dump()).execute()
        return {"status": "success", "data": res.data[0]}
    except Exception as exc:
        logger.warning("Remote circuit_library insert failed: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="Remote circuit library is temporarily unavailable.",
        )


@app.get("/history")
def list_history(
    limit: int = 20,
    authorization: Optional[str] = Header(default=None),
):
    """Retrieve recent simulation runs from Supabase (opt-in + Bearer auth; fail-closed sanitized errors)."""
    safe_limit = max(1, min(100, int(limit)))
    if supabase is None or not _is_remote_persistence_enabled():
        return {"history": [], "warning": "Remote persistence disabled — using local browser storage"}
    _require_persistence_auth(authorization)

    try:
        res = (
            supabase.table("simulation_runs")
            .select("id,created_at,engine,num_qubits,num_gates,shots,execution_time_ms")
            .order("created_at", desc=True)
            .limit(safe_limit)
            .execute()
        )
        return {"history": res.data}
    except Exception as exc:
        logger.warning("Remote simulation_runs query failed: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="Remote run history is temporarily unavailable. Local browser storage remains active.",
        )


def fig_to_base64(fig):
    import matplotlib.pyplot as plt

    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight")
    buf.seek(0)
    img_str = base64.b64encode(buf.read()).decode("utf-8")
    plt.close(fig)
    return img_str


def _raise_parse_http_error(exc: Exception) -> None:
    headers = {}
    if isinstance(exc, UnexpectedInput):
        line = getattr(exc, "line", None)
        col = getattr(exc, "column", None)
        if line is not None:
            headers["X-QVM-Error-Line"] = str(line)
        if col is not None:
            headers["X-QVM-Error-Col"] = str(col)
        msg = f"Parse error (line {line}, col {col}): {str(exc).splitlines()[0]}"
        raise HTTPException(status_code=400, detail=msg, headers=headers)
    # Any QVM error the parser located (QVMParseError, UnsupportedGateError, ...) carries line/col.
    line = getattr(exc, "line", None) if isinstance(exc, QVMError) else None
    if line is not None:
        col = getattr(exc, "col", None)
        headers["X-QVM-Error-Line"] = str(line)
        if col is not None:
            headers["X-QVM-Error-Col"] = str(col)
        loc = f"line {line}, col {col}" if col is not None else f"line {line}"
        raise HTTPException(status_code=400, detail=f"Parse error ({loc}): {exc}", headers=headers)
    raise HTTPException(status_code=400, detail=f"Parse error: {exc}")


def _make_preflight_checkpoint(budget_s: float, cancel: threading.Event) -> Callable[[], None]:
    """Abort a Pre-Flight sweep once the client has gone or the wall-clock budget is spent."""
    deadline = time.monotonic() + budget_s

    def checkpoint() -> None:
        if cancel.is_set():
            raise HTTPException(status_code=499, detail="Pre-Flight cancelled: the client disconnected.")
        if time.monotonic() > deadline:
            raise HTTPException(
                status_code=503,
                detail=(
                    f"Pre-Flight exceeded this server's {budget_s:.0f} s compute budget. "
                    "Turn off Deep 7Q DM Drift or reduce drift draws and retry."
                ),
            )

    return checkpoint


async def _watch_disconnect(request: Request, cancel: threading.Event, poll_s: float = 0.5) -> None:
    """Set ``cancel`` when the HTTP client disconnects (e.g. the UI's Cancel aborts its fetch)."""
    try:
        while not cancel.is_set():
            if await request.is_disconnected():
                cancel.set()
                return
            await asyncio.sleep(poll_s)
    except asyncio.CancelledError:
        pass


async def _run_guarded(request: Request, work: Callable[..., Dict[str, Any]], req: BaseModel) -> Dict[str, Any]:
    """Run a heavy Pre-Flight-class job under the shared compute limits (OWASP API4).

    One job per slot (429 otherwise), a wall-clock budget (503) and cooperative cancellation
    when the client disconnects (499), with the CPU work kept off the event loop.
    """
    if not _PREFLIGHT_SLOTS.acquire(blocking=False):
        raise HTTPException(
            status_code=429,
            detail="Another Pre-Flight check is still running on this server. Retry in a few seconds.",
            headers={"Retry-After": "5"},
        )
    cancel = threading.Event()
    watcher = asyncio.create_task(_watch_disconnect(request, cancel))
    try:
        checkpoint = _make_preflight_checkpoint(_preflight_budget_s(), cancel)
        return await run_in_threadpool(work, req, checkpoint)
    finally:
        cancel.set()
        watcher.cancel()
        _PREFLIGHT_SLOTS.release()


@app.post("/preflight")
async def preflight(req: PreFlightRequest, request: Request):
    return await _run_guarded(request, _run_preflight, req)


@app.post("/compare-routing")
async def compare_routing(req: CompareRoutingRequest, request: Request):
    """Paired A/B comparison of two routing strategies on one device (Pre-Flight compute limits)."""
    return await _run_guarded(request, _run_compare_routing, req)


@app.post("/inspect")
def inspect_circuit(req: InspectRequest):
    """Ideal statevector and every qubit's Bloch vector after each column of the circuit diagram.

    Up to 6 qubits and 200 columns; circuits with mid-circuit measurements, conditions or loops are
    rejected with 422. Terminal measurements are drawn but do not collapse the state.
    """
    try:
        qc = _parse_request(req)
    except Exception as e:
        _raise_parse_http_error(e)
    try:
        return step_through(qc, max_qubits=MAX_INSPECT_QUBITS, max_columns=MAX_INSPECT_COLUMNS)
    except StepThroughError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except QVMError as e:
        raise HTTPException(status_code=400, detail=str(e))


def _routed_cost(routed_ops: List[dict], n_phys: int, logical_qc: QuantumCircuit, req: "CompareRoutingRequest", obs) -> Dict[str, Any]:
    """Per-run price of one routed circuit on the selected vendor (SWAPs billed as 3 CX)."""
    routed = QuantumCircuit(n_phys)
    routed.operations = [dict(op) for op in routed_ops]
    est = estimate_circuit_cost(
        Transpiler._expand_swaps_to_cx(routed),
        shots=req.shots,
        provider_id=req.provider_id,
        observable=obs,
        logical_circuit=logical_qc,
    )
    keep = ("provider_id", "provider", "device", "connectivity_class", "is_deterministic",
            "cost_usd", "cost_usd_low", "cost_usd_high", "formula_summary", "verified_date")
    return {k: est.get(k) for k in keep}


def _run_compare_routing(req: "CompareRoutingRequest", checkpoint: Callable[[], None]) -> Dict[str, Any]:
    t0 = time.perf_counter()
    try:
        qc = _parse_request(req)
    except Exception as e:
        _raise_parse_http_error(e)

    registry = _device_registry(qc.num_qubits)
    if req.device not in registry or req.device == "ideal":
        raise HTTPException(status_code=400, detail=f"Unknown device '{req.device}'. Pick one of the simulated chips.")
    device = registry[req.device]()
    if qc.num_qubits > device.num_qubits:
        raise HTTPException(
            status_code=400,
            detail=f"The circuit needs {qc.num_qubits} qubits but {device.name} has {device.num_qubits}.",
        )
    try:
        obs = Hamiltonian.from_dict(req.expectation_pauli) if req.expectation_pauli else None
        deg_edge = (
            (int(req.degraded_edge[0]), int(req.degraded_edge[1]))
            if req.degraded_edge and len(req.degraded_edge) == 2
            else None
        )
        report = compare_routers(
            qc,
            device,
            req.router_a,
            req.router_b,
            observable=obs,
            risk_kappa=req.risk_kappa,
            staleness_hours=req.staleness_hours,
            drift_draws=req.drift_draws,
            drift_mode=req.drift_mode,
            degraded_edge=deg_edge,
            degraded_error=req.degraded_error,
            seed=req.seed,
            checkpoint=checkpoint,
        )
        logical_qc = Simulator._strip_terminal_measures(qc).lowered()
        for arm in ("a", "b"):
            report[arm]["cost"] = _routed_cost(report[arm]["operations"], report["num_qubits"], logical_qc, req, obs)
        report["logical_nqubits"] = qc.num_qubits
        report["execution_time_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        return report
    except HTTPException:
        raise  # budget / cancellation aborts keep their own status codes
    except (QVMError, ValueError) as e:
        raise HTTPException(status_code=400, detail=f"Router comparison error: {e}")
    except Exception:
        logger.exception("Unhandled error in /compare-routing")
        raise HTTPException(status_code=500, detail="Internal simulation error.")


def _run_preflight(req: PreFlightRequest, checkpoint: Callable[[], None]) -> Dict[str, Any]:
    t0 = time.perf_counter()
    try:
        qc = _parse_request(req)
    except Exception as e:
        _raise_parse_http_error(e)

    if qc.num_qubits > 24:
        raise HTTPException(
            status_code=400,
            detail=f"Circuit has {qc.num_qubits} qubits, exceeding Pre-Flight limit (24).",
        )
    if req.expectation_pauli and qc.num_qubits > 14:
        raise HTTPException(
            status_code=400,
            detail=f"Circuit has {qc.num_qubits} qubits, exceeding Pre-Flight observable limit (14).",
        )

    try:
        obs = Hamiltonian.from_dict(req.expectation_pauli) if req.expectation_pauli else None
        deg_edge = (
            (int(req.degraded_edge[0]), int(req.degraded_edge[1]))
            if req.degraded_edge and len(req.degraded_edge) == 2
            else None
        )
        report = run_preflight_advisor(
            qc,
            observable=obs,
            total_shots=req.total_shots,
            risk_kappa=req.risk_kappa,
            staleness_hours=req.staleness_hours,
            drift_draws=req.drift_draws,
            drift_mode=req.drift_mode,
            degraded_edge=deg_edge,
            degraded_error=req.degraded_error,
            degraded_device=req.degraded_device,
            seed=req.seed,
            checkpoint=checkpoint,
        )
        # Attach hardware-accurate multi-vendor QPU cost analysis
        best_row = next(
            (r for r in report["topologies"] if r["topology"] == report["recommended_topology"]),
            report["topologies"][0],
        )
        # Reconstruct approximate routed gate count using recommended topology's CX delta
        routed_proxy = qc
        try:
            reg = _device_registry(qc.num_qubits)
            if best_row["topology"] in reg:
                dev_raw = reg[best_row["topology"]]()
                dev = (
                    _apply_degraded_override(dev_raw, deg_edge, req.degraded_error)
                    if best_row.get("fault_injected")
                    else dev_raw
                )
                routed_proxy = Transpiler(
                    dev.to_target_architecture(),
                    strategy="risk_fsabre",
                    restore_mapping=False,
                    risk_kappa=req.risk_kappa,
                    staleness_hours=req.staleness_hours,
                    optimize_layout=True,
                    expand_swaps=True,
                ).transpile(Simulator._strip_terminal_measures(qc).lowered())
        except Exception:
            routed_proxy = qc

        report["cost_analysis"] = estimate_preflight_cost_analysis(
            qc,
            routed_proxy,
            shots=req.total_shots,
            observable=obs,
            help_vs_harm=report.get("help_vs_harm"),
            vqa_evals_reference=req.vqa_evals_reference,
        )
        report["execution_time_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        return report
    except HTTPException:
        raise  # budget / cancellation aborts keep their own status codes
    except (QVMError, ValueError) as e:
        raise HTTPException(status_code=400, detail=f"Pre-flight error: {e}")
    except Exception:
        logger.exception("Unhandled error in /preflight")
        raise HTTPException(status_code=500, detail="Internal simulation error.")


def _run_guarded_execute(req: RunRequest, authorization: Optional[str]) -> RunResponse:
    """Release the concurrency slot when the worker thread truly finishes, not on HTTP timeout."""
    try:
        return _execute_run(req, authorization)
    finally:
        _RUN_SLOTS.release()


@app.post("/run", response_model=RunResponse)
async def run(req: RunRequest, authorization: Optional[str] = Header(default=None)):
    if not _RUN_SLOTS.acquire(blocking=False):
        raise HTTPException(
            status_code=429,
            detail="Server is busy running other simulations. Retry shortly.",
            headers={"Retry-After": "2"},
        )
    budget = _run_budget_s()
    try:
        return await asyncio.wait_for(
            run_in_threadpool(_run_guarded_execute, req, authorization),
            timeout=budget,
        )
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=503,
            detail=f"Simulation exceeded this server's {budget:.0f} s compute budget.",
        )
    except BaseException:
        # Only release if threadpool dispatch itself failed before entering _run_guarded_execute;
        # normally _run_guarded_execute releases in its own finally block.
        raise


def _execute_run(req: RunRequest, authorization: Optional[str]) -> RunResponse:
    t0 = time.perf_counter()
    warnings_list: List[str] = []

    try:
        qc = _parse_request(req)
    except Exception as e:
        _raise_parse_http_error(e)

    logical_nqubits = qc.num_qubits
    logical_qc_copy = qc
    logical_operations = [dict(op) for op in qc.operations]

    # Engine qubit resource bounds (OWASP API4)
    engine_limits = {"statevector": 14, "density_matrix": 8, "mps": 24}
    max_q = engine_limits[req.engine]
    if logical_nqubits > max_q:
        raise HTTPException(
            status_code=400,
            detail=f"Circuit has {logical_nqubits} qubits, exceeding '{req.engine}' limit ({max_q}).",
        )

    try:
        device, noise_model = _resolve_device_and_noise(req, logical_nqubits)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Device/noise error: {e}")

    # Guard: MPS is noiseless; never silently ignore noise while reporting noise_summary
    if req.engine == "mps" and (
        (noise_model is not None and noise_model.has_noise())
        or req.noise_depol > 0
        or req.noise_readout > 0
    ):
        raise HTTPException(
            status_code=400,
            detail="MPSSimulator does not support noise models; use 'density_matrix' (<=8 qubits) or 'statevector' for noisy runs.",
        )

    obs = None
    if req.expectation_pauli:
        try:
            obs = Hamiltonian.from_dict(req.expectation_pauli)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Observable error: {e}")
        # A stale observable from a bigger circuit is an input error, not a simulator crash (was HTTP 500).
        if obs.num_qubits > logical_nqubits:
            longest = max(req.expectation_pauli, key=len)
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Observable error: Pauli string '{longest}' covers {obs.num_qubits} qubits but the circuit "
                    f"has {logical_nqubits}. Shorten it in 'Pauli Observable JSON' or press Auto Z…Z."
                ),
            )

    if req.enable_zne and obs is None:
        warnings_list.append("ZNE enabled without an expectation_pauli observable; ZNE was skipped.")

    arch = device.to_target_architecture() if device is not None else get_linear_architecture(logical_nqubits)
    routing_layout: Optional[Dict[int, int]] = None

    if req.transpile:
        if arch.num_qubits < logical_nqubits:
            raise HTTPException(
                status_code=400,
                detail=f"Selected device '{arch.name}' has {arch.num_qubits} qubits, fewer than circuit ({logical_nqubits}).",
            )
        if arch.num_qubits > max_q:
            raise HTTPException(
                status_code=400,
                detail=f"Target device '{arch.name}' ({arch.num_qubits} qubits) exceeds '{req.engine}' limit ({max_q}).",
            )
        try:
            transpiler = Transpiler(
                arch,
                strategy=req.routing,
                restore_mapping=req.restore_mapping,
                noise_model=noise_model,
                risk_kappa=req.risk_kappa,
                staleness_hours=req.staleness_hours,
                optimize_layout=(req.routing in ("fsabre", "risk_fsabre", "zne_aware")),
                observable=obs,
            )
            qc = transpiler.transpile(qc)
            routing_layout = transpiler.last_final_layout
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Transpilation error: {e}")

    # Noise models only attach errors to 1- and 2-qubit gates; a Toffoli left whole would run
    # noise-free. Routed circuits are already decomposed by the transpiler (BL-015).
    if noise_model is not None and noise_model.has_noise():
        qc = decompose_three_qubit_gates(qc)

    # Simulation
    try:
        counts = None
        noise_summary = noise_model.summary() if noise_model and noise_model.has_noise() else None
        mem: dict = {}
        probability_trajectories: Optional[int] = None
        is_dynamic = Simulator._is_dynamic(qc)
        pre_meas_qc = qc if is_dynamic else Simulator._strip_terminal_measures(qc)

        if req.engine == "mps":
            sim = MPSSimulator()
            _, mem = sim.simulate(pre_meas_qc, seed=req.seed)
            if qc.num_qubits <= 14:
                probs = np.abs(sim.get_statevector()) ** 2
                probs_sum = float(np.sum(probs))
                if probs_sum > 0:
                    probs = probs / probs_sum
            else:
                probs = np.array([], dtype=float)
                warnings_list.append(
                    f"Full 2^{qc.num_qubits} analytical statevector omitted for MPS (>14 qubits); use shot counts."
                )
            if req.shots > 0:
                counts = sim.sample(qc, shots=req.shots, seed=req.seed)
        elif req.engine == "density_matrix":
            dm = DensityMatrixSimulator(max_qubits=max(8, qc.num_qubits))
            rho = dm.simulate_density_matrix(qc, noise_model=noise_model)
            probs = dm.get_probabilities(rho, noise_model=noise_model, num_qubits=qc.num_qubits)
            if req.shots > 0:
                counts = dm.sample(qc, shots=req.shots, seed=req.seed, noise_model=noise_model)
        else:
            sim = Simulator()
            # Run full circuit once if dynamic (captures classical_memory); otherwise evaluate pre-measurement statevector
            if is_dynamic:
                # One run's collapsed final state is not the distribution: keep it for classical
                # memory, but average |psi|^2 over (noisy, when a model is set) trajectories.
                _, mem = sim.simulate(qc, seed=req.seed)
                probability_trajectories = Simulator.default_trajectory_count(qc.num_qubits)
                probs = sim.trajectory_probabilities(
                    qc, probability_trajectories, seed=req.seed, noise_model=noise_model
                )
            elif noise_model and noise_model.has_noise() and qc.num_qubits <= 8:
                dm = DensityMatrixSimulator(max_qubits=8)
                rho = dm.simulate_density_matrix(qc, noise_model=noise_model)
                probs = dm.get_probabilities(rho, noise_model=noise_model, num_qubits=qc.num_qubits)
            else:
                state, mem = sim.simulate(pre_meas_qc, seed=req.seed)
                probs = np.abs(state) ** 2

            if req.shots > 0:
                if noise_model and noise_model.has_noise():
                    counts = sim.sample(qc, shots=req.shots, seed=req.seed, noise_model=noise_model)
                else:
                    counts = sim.sample(
                        qc,
                        shots=req.shots,
                        seed=req.seed,
                        depol_prob=req.noise_depol,
                        readout_error=req.noise_readout,
                    )

        # Expectation value & optional ZNE
        exp_val = None
        mitigated_exp = None
        zne_details = None
        help_vs_harm = None
        if obs is not None and req.engine != "mps":
            phys_obs = (
                _map_observable_to_physical(obs, routing_layout, logical_nqubits, qc.num_qubits)
                if routing_layout is not None
                else obs
            )
            sv_sim = Simulator()
            sim_method = "density_matrix" if req.engine == "density_matrix" else "auto"
            shot_budget = req.shots if req.shots > 0 else 1024
            exp_val = float(
                sv_sim.expectation_value(
                    qc,
                    phys_obs,
                    seed=req.seed,
                    noise_model=noise_model,
                    method=sim_method,
                    shots=shot_budget,
                    include_readout=bool(noise_model and noise_model._readout_errors),
                )
            )
            if req.enable_zne and noise_model and noise_model.has_noise():
                z_res = apply_zne(
                    qc,
                    phys_obs,
                    sv_sim,
                    noise_model,
                    extrapolation=req.zne_extrapolation,
                    mitigate_readout=req.mitigate_readout,
                    shots=shot_budget,
                    neyman_shots=req.neyman_shots,
                    method=sim_method,
                    seed=req.seed,
                    return_details=True,
                )
                mitigated_exp = float(z_res.mitigated_value)
                zne_details = {
                    "raw_value": float(z_res.raw_value),
                    "mitigated_value": float(z_res.mitigated_value),
                    "scale_factors": list(z_res.scale_factors),
                    "effective_scales": list(z_res.effective_scales),
                    "expectation_values": list(z_res.expectation_values),
                    "extrapolation": z_res.extrapolation,
                    "variance_amplification": float(z_res.variance_amplification),
                    "readout_mitigated": bool(z_res.readout_mitigated),
                    "shots_per_scale": list(z_res.shots_per_scale),
                    "fit_model": z_res.fit_model,
                    "fit_params": z_res.fit_params,
                    # Noise-free <H> of the same routed circuit: the target ZNE is trying to reach.
                    "ideal_value": float(sv_sim.expectation_value(qc, phys_obs, seed=req.seed)),
                }
                help_vs_harm = evaluate_zne_help_vs_harm(
                    qc,
                    phys_obs,
                    noise_model,
                    total_shots=shot_budget * len(z_res.scale_factors),
                    scales=z_res.effective_scales,
                    extrapolation=req.zne_extrapolation,
                    mitigate_readout=req.mitigate_readout,
                )

        esp_estimate = (
            estimate_esp(
                qc,
                arch,
                noise_model,
                active_qubits=list(routing_layout.values()) if routing_layout else None,
            )
            # ESP is only meaningful under a noise model; ideal runs report None (UI: "N/A · ideal").
            if noise_model is not None and noise_model.has_noise()
            else None
        )

        # QPU Cost estimate for this run
        cost_shots = req.shots if req.shots > 0 else 1000
        if req.provider_id:
            cost_analysis = {
                "selected": estimate_circuit_cost(
                    qc,
                    shots=cost_shots,
                    provider_id=req.provider_id,
                    observable=obs,
                    zne_scales=zne_details["effective_scales"] if zne_details else None,
                    neyman=req.neyman_shots,
                    logical_circuit=logical_qc_copy,
                )
            }
        else:
            cost_analysis = estimate_preflight_cost_analysis(
                logical_qc_copy,
                qc,
                shots=cost_shots,
                observable=obs,
                help_vs_harm=help_vs_harm,
                vqa_evals_reference=req.vqa_evals_reference,
            )

        serializable_mem = {
            k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in mem.items()
        }

    except HTTPException:
        raise
    except (QVMError, ValueError) as e:
        raise HTTPException(status_code=400, detail=f"Simulation error: {e}")
    except Exception:
        logger.exception("Unhandled error in /run")
        raise HTTPException(status_code=500, detail="Internal simulation error.")

    # Optional OpenQASM 2.0 export (strict interop: report warning rather than crashing dynamic loops)
    openqasm2_out = None
    try:
        openqasm2_out = to_openqasm2(qc)
    except UnsupportedGateError as e:
        warnings_list.append(f"OpenQASM 2.0 export unavailable: {e}")

    # Optional server-side Matplotlib plots
    circuit_b64 = None
    hist_b64 = None
    if req.include_plots:
        try:
            import matplotlib

            matplotlib.use("Agg")
            from qvm.visual import plot_circuit, plot_histogram

            fig_c = plot_circuit(qc, title="Executed Physical Circuit")
            circuit_b64 = fig_to_base64(fig_c)
            if len(probs) > 0:
                fig_h = plot_histogram(probs, title="Simulation Probabilities")
                hist_b64 = fig_to_base64(fig_h)
            elif counts:
                fig_h = plot_histogram(counts, title="Sampled Measurement Counts")
                hist_b64 = fig_to_base64(fig_h)
        except Exception as e:
            warnings_list.append(f"Plot generation warning: {e}")

    exec_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    response = RunResponse(
        probabilities=list(map(float, probs)),
        classical_memory=serializable_mem,
        logical_operations=logical_operations,
        transpiled_operations=qc.operations,
        nqubits=qc.num_qubits,
        logical_nqubits=logical_nqubits,
        circuit_plot=circuit_b64,
        histogram_plot=hist_b64,
        counts=counts,
        logical_counts=_marginalize_counts_to_logical(
            counts,
            routing_layout,
            qc.num_qubits,
            logical_nqubits,
            has_explicit_measure=bool(Simulator._extract_measured_qubits(qc)),
            measured_circuit=qc,
        ),
        openqasm2=openqasm2_out,
        expectation_value=exp_val,
        noise_summary=noise_summary,
        mitigated_expectation=mitigated_exp,
        zne_details=zne_details,
        routing_layout=routing_layout,
        esp_estimate=esp_estimate,
        logical_probabilities=_marginalize_to_logical(probs, routing_layout, qc.num_qubits, logical_nqubits),
        probability_trajectories=probability_trajectories,
        help_vs_harm=help_vs_harm,
        cost_analysis=cost_analysis,
        execution_time_ms=exec_ms,
        warnings=warnings_list,
    )

    # Only authenticated runs are written to the shared store (BL-007, OWASP A01): anonymous
    # callers still get their results but cannot fill or poison /history for everyone else.
    if supabase is not None and _is_remote_persistence_enabled() and _has_persistence_auth(authorization):
        try:
            run_data = {
                "circuit_qasm": req.qasm if req.source_type == "qasm" else "json",
                "num_qubits": qc.num_qubits,
                "num_gates": len(qc.operations),
                "engine": req.engine,
                "shots": req.shots,
                "seed": req.seed,
                "transpiled": req.transpile,
                "device_backend": req.device_backend,
                "probabilities": list(map(float, probs)),
                "counts": counts,
                "expectation_value": exp_val,
                "classical_memory": serializable_mem,
                "execution_time_ms": exec_ms,
            }
            supabase.table("simulation_runs").insert(run_data).execute()
        except Exception as exc:
            logger.warning("Remote simulation_runs insert failed: %s", exc)

    return response


def _marginalize_to_logical(
    probs: Any, layout: Optional[Dict[int, int]], n_phys: int, n_log: int
) -> List[float]:
    """Sum physical-register probabilities onto the logical register (little-endian, qubit 0 = LSB).

    ``layout`` maps logical qubit -> physical qubit after routing; physical qubits outside it
    (ancillas / unused device qubits) are traced out. Without routing, physical == logical.
    """
    p = np.asarray(probs, dtype=float)
    if p.size == 0 or n_log <= 0:
        return []
    if not layout or n_phys == n_log and all(int(k) == int(v) for k, v in layout.items()):
        return list(map(float, p))
    out = np.zeros(2 ** n_log, dtype=float)
    pairs = [(int(lq), int(pq)) for lq, pq in layout.items()]
    idx = np.arange(p.size)
    log_idx = np.zeros(p.size, dtype=np.int64)
    for lq, pq in pairs:
        log_idx |= ((idx >> pq) & 1) << lq
    np.add.at(out, log_idx, p)
    return list(map(float, out))


def _marginalize_counts_to_logical(
    counts: Optional[Dict[str, int]],
    layout: Optional[Dict[int, int]],
    n_phys: int,
    n_log: int,
    *,
    has_explicit_measure: bool,
    measured_circuit: Optional[QuantumCircuit] = None,
) -> Optional[Dict[str, int]]:
    """Project sampled bitstrings onto the user's register, character ``i`` = bit/qubit ``i``.

    With explicit ``measure`` statements, samplers emit one character per measured qubit in
    ascending *physical* qubit order; this helper reorders them into classical-bit order using
    the circuit's own measure operations. Without measurements, a routed run samples every
    physical qubit (character ``pq`` = physical qubit ``pq``) and the bitstring is projected onto
    logical qubits ``0..n_log-1`` via ``layout[lq] -> pq``.
    """
    if not counts:
        return counts
    if has_explicit_measure:
        # Samplers key outcomes by *sorted measured qubit*; after routing (or for c[0] = measure q[1])
        # that is not classical-bit order. Re-key so character i is classical bit i.
        order = _classical_bit_order(measured_circuit) if measured_circuit is not None else None
        if not order or order == list(range(len(order))):
            return dict(counts)
        out_bits: Dict[str, int] = {}
        for bits, cnt in counts.items():
            if len(bits) != len(order):
                return dict(counts)
            key = "".join(bits[i] for i in order)
            out_bits[key] = out_bits.get(key, 0) + int(cnt)
        return out_bits
    if not layout or n_log <= 0:
        return dict(counts)
    if n_phys == n_log and all(int(k) == int(v) for k, v in layout.items()):
        return dict(counts)
    ordered_phys = [int(layout[lq]) for lq in range(n_log) if lq in layout]
    if len(ordered_phys) != n_log:
        return dict(counts)
    out: Dict[str, int] = {}
    for bits, cnt in counts.items():
        if len(bits) != n_phys:
            return dict(counts)
        log_bits = "".join(bits[pq] for pq in ordered_phys)
        out[log_bits] = out.get(log_bits, 0) + int(cnt)
    return out


def _classical_bit_order(qc: QuantumCircuit) -> Optional[List[int]]:
    """Positions in a sampled key (sorted measured qubits) listed in classical-bit order.

    Returns ``None`` when the qubit -> bit mapping is not one-to-one (a qubit measured into two
    different bits, or two qubits into one bit), in which case keys are left as sampled.
    """
    reg_rank = {name: i for i, name in enumerate(qc.classical_registers)}
    q_to_bit: Dict[int, Tuple[int, int]] = {}
    for op in qc.operations:
        if op["name"] != "measure" or not op.get("target_bit"):
            continue
        reg, idx = op["target_bit"][0], int(op["target_bit"][1])
        bit = (reg_rank.get(reg, len(reg_rank)), idx)
        for q in op["qubits"]:
            if q_to_bit.get(int(q), bit) != bit:
                return None
            q_to_bit[int(q)] = bit
    measured = Simulator._extract_measured_qubits(qc)
    if set(measured) != set(q_to_bit):
        return None
    bits = [q_to_bit[q] for q in measured]
    if len(set(bits)) != len(bits):
        return None
    return sorted(range(len(bits)), key=lambda i: bits[i])


def _resolve_device_and_noise(req: RunRequest, num_qubits: int) -> Tuple[Optional[DeviceBackend], Optional[NoiseModel]]:
    """Build optional DeviceBackend and NoiseModel from request parameters."""
    if req.device_backend:
        device_map = _device_registry(num_qubits)
        if req.device_backend not in device_map:
            raise ValueError(f"Unknown device: {req.device_backend}")
        dev = device_map[req.device_backend]()
        deg_edge = (
            (int(req.degraded_edge[0]), int(req.degraded_edge[1]))
            if req.degraded_edge and len(req.degraded_edge) == 2
            else None
        )
        dev = _apply_degraded_override(dev, deg_edge, req.degraded_error)
        return dev, dev.to_noise_model()

    # Build a full NoiseModel whenever ANY custom noise parameter is positive so
    # esp_estimate, noise_summary, probabilities, and counts remain consistent.
    if (
        req.noise_amp_damp > 0
        or req.noise_phase_damp > 0
        or req.noise_depol > 0
        or req.noise_readout > 0
    ):
        model = NoiseModel()
        all_1q = ["h", "x", "y", "z", "rx", "ry", "rz", "p", "sx", "sxdg", "s", "sdg", "t", "tdg", "id"]
        if req.noise_amp_damp > 0:
            model.add_all_qubit_quantum_error(NoiseChannel.amplitude_damping(req.noise_amp_damp), all_1q)
        if req.noise_phase_damp > 0:
            model.add_all_qubit_quantum_error(NoiseChannel.phase_damping(req.noise_phase_damp), all_1q)
        if req.noise_depol > 0:
            model.add_all_qubit_quantum_error(NoiseChannel.depolarizing(req.noise_depol), all_1q)
            model.add_all_qubit_quantum_error(NoiseChannel.depolarizing_2q(req.noise_depol), ["cx", "cz", "swap"])
        if req.noise_readout > 0:
            r = float(req.noise_readout)
            cm = np.array([[1.0 - r, r], [r, 1.0 - r]])
            model.add_readout_error(cm, list(range(num_qubits)))
        return None, model

    return None, None


def _build_noise_model(req: RunRequest, num_qubits: int) -> Optional[NoiseModel]:
    """Backwards-compatible wrapper returning only the NoiseModel."""
    _, model = _resolve_device_and_noise(req, num_qubits)
    return model


def _parse_request(req):
    if req.source_type == "json":
        if req.circuit is None or req.nqubits is None:
            raise ValueError("circuit and nqubits are required for source_type=json")
        if req.nqubits > 24:
            raise QVMResourceLimitError(f"Circuit declares {req.nqubits} qubits, exceeding API limit (24).")
        return QASMParser.parse(req.circuit, req.nqubits)
    if not req.qasm:
        raise ValueError("qasm text required for source_type=qasm")
    if "OPENQASM 3" in req.qasm.upper():
        return OpenQASM3Parser().parse(req.qasm, max_qubits=24, max_ops=100_000)
    return OpenQASM2Parser.parse(req.qasm, max_qubits=24, max_ops=100_000)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api.app:app", host="127.0.0.1", port=8000, reload=False)
