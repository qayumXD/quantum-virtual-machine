# src/qvm/cost.py

"""
Hardware-accurate Cloud QPU Cost Estimation & Pre-Flight Savings Engine.

Separates:
  - Deterministic billing formulas (AWS Braket per-task+shot & Program Sets,
    Azure Quantum Quantinuum HQC, Azure Quantum IonQ AQT)
  - Estimated active runtime ranges (IBM Quantum PAYG, Azure Rigetti PAYG)
  - Planar superconducting QPUs (which require SWAP routing & suffer link drift)
    vs. all-to-all trapped-ion QPUs (which never require SWAP routing)
"""

from __future__ import annotations

import json
import math
import os
from functools import lru_cache
from typing import Any, Dict, List, Optional, Sequence

from qvm.ir import QuantumCircuit
from qvm.mitigation import neyman_variance_factor, variance_amplification
from qvm.observable import Hamiltonian

_CATALOG_PATH = os.path.join(os.path.dirname(__file__), "pricing_catalog.json")


@lru_cache(maxsize=1)
def load_pricing_catalog() -> Dict[str, Any]:
    """Load QVM's versioned offline QPU pricing catalog."""
    with open(_CATALOG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def list_providers() -> List[Dict[str, Any]]:
    """Return all provider billing definitions from the catalog."""
    return list(load_pricing_catalog()["providers"])


def get_provider_spec(provider_id: str) -> Dict[str, Any]:
    """Look up a provider specification by id."""
    for entry in load_pricing_catalog()["providers"]:
        if entry["id"] == provider_id:
            return entry
    valid = [p["id"] for p in load_pricing_catalog()["providers"]]
    raise ValueError(f"Unknown provider_id '{provider_id}'. Valid providers: {valid}")


def count_pauli_measurement_groups(observable: Optional[Hamiltonian]) -> int:
    """Count distinct commuting X/Y Pauli rotation bases needed to measure ``observable``."""
    if observable is None or not observable.terms:
        return 1
    groups: set[tuple] = set()
    for term in observable.terms:
        if term.is_identity():
            continue
        rot_key = tuple(
            (i, ch) for i, ch in enumerate(term.pauli_string) if ch in ("X", "Y")
        )
        groups.add(rot_key)
    return max(1, len(groups))


def extract_circuit_billing_counts(circuit: QuantumCircuit) -> Dict[str, int]:
    """Count primitive 1Q, 2Q, measurement, and SPAM operations for QPU billing."""
    lowered = circuit.lowered()
    n_1q = 0
    n_2q = 0
    n_measure = 0
    for op in lowered.operations:
        name = op["name"]
        qubits = op["qubits"]
        if name in ("barrier", "delay", "label", "jump", "classical_op"):
            continue
        if name == "measure":
            n_measure += len(qubits)
        elif name == "swap":
            n_2q += 3
        elif name in ("ccx", "toffoli"):
            n_2q += 6
            n_1q += 9
        elif name == "rzz":
            n_2q += 2
            n_1q += 1
        elif name == "rxx":
            n_2q += 2
            n_1q += 5
        elif len(qubits) >= 2:
            n_2q += 1
        elif len(qubits) == 1:
            n_1q += 1

    # Quantinuum N_m includes implicit initial state preparation on every qubit + measurements/resets.
    effective_meas = n_measure if n_measure > 0 else lowered.num_qubits
    n_spam = lowered.num_qubits + effective_meas
    return {
        "num_qubits": int(lowered.num_qubits),
        "n_1q": int(n_1q),
        "n_2q": int(n_2q),
        "n_measure": int(effective_meas),
        "n_spam": int(n_spam),
        "depth_ops": int(n_1q + n_2q + effective_meas),
    }


def _compute_single_circuit_cost(
    spec: Dict[str, Any],
    n_1q: int,
    n_2q: int,
    n_spam: int,
    shots_per_circuit: int,
    total_circuits: int,
    *,
    batch_program_set: bool = False,
    vendor_mitigation: bool = False,
) -> Dict[str, Any]:
    """Evaluate exact or bounded-range cost for one provider specification."""
    model = spec["billing_model"]
    shots = max(1, int(shots_per_circuit))
    circuits = max(1, int(total_circuits))

    min_mit = int(spec.get("min_shots_mitigated", 0))
    if vendor_mitigation and min_mit > 0:
        shots = max(shots, min_mit)

    max_batch = int(spec.get("max_circuits_per_program_set", 1))
    if batch_program_set and spec.get("supports_program_sets", False) and max_batch > 1:
        tasks = int(math.ceil(circuits / max_batch))
    else:
        tasks = circuits

    total_shots = shots * circuits
    native_units: Dict[str, Any] = {}

    if model == "per_task_shot":
        cost = tasks * float(spec["task_fee_usd"]) + total_shots * float(spec["shot_fee_usd"])
        cost_low = cost_high = cost
        formula = (
            f"{tasks} tasks × ${spec['task_fee_usd']:.2f} + "
            f"{total_shots:,} shots × ${spec['shot_fee_usd']:.6f}"
        )
    elif model == "quantinuum_hqc":
        hqc_per_circuit = float(spec["hqc_base"]) + (
            shots
            * (
                float(spec["weight_1q"]) * n_1q
                + float(spec["weight_2q"]) * n_2q
                + float(spec["weight_spam"]) * n_spam
            )
            / float(spec["hqc_divisor"])
        )
        total_hqc = circuits * hqc_per_circuit
        usd_per_hqc = float(spec["usd_per_hqc_nominal"])
        cost = total_hqc * usd_per_hqc
        cost_low = cost_high = cost
        native_units = {
            "hqc": round(total_hqc, 3),
            "hqc_per_circuit": round(hqc_per_circuit, 3),
            "usd_per_hqc_nominal": usd_per_hqc,
        }
        formula = (
            f"{circuits} × (5 + {shots:,}×({n_1q} + 10×{n_2q} + 5×{n_spam})/5000) "
            f"= {total_hqc:.2f} HQC (~${cost:,.2f} @ ${usd_per_hqc:.2f}/HQC)"
        )
    elif model == "azure_ionq_aqt":
        floor = float(
            spec["floor_mitigation_on_usd"] if vendor_mitigation else spec["floor_mitigation_off_usd"]
        )
        per_circuit = max(
            floor,
            shots * (float(spec["rate_1q_usd"]) * n_1q + float(spec["rate_2q_usd"]) * n_2q),
        )
        cost = circuits * per_circuit
        cost_low = cost_high = cost
        native_units = {"aqt": round(cost, 2), "floor_per_program_usd": floor}
        formula = (
            f"{circuits} × max(${floor:.2f}, {shots:,}×({n_1q}×$0.00022 + {n_2q}×$0.000975))"
        )
    elif model == "runtime_seconds_est":
        # Rough circuit duration + repetition delay + per-task PUB scheduling overhead
        circuit_us = (
            n_1q * float(spec["gate_1q_us"])
            + n_2q * float(spec["gate_2q_us"])
            + float(spec["meas_us"])
        )
        inc = float(spec.get("billing_increment_s", 0.0))

        def _sec(rep_key: str, ov_key: str) -> float:
            raw_s = total_shots * ((circuit_us + float(spec[rep_key])) * 1e-6) + tasks * float(spec[ov_key])
            if inc > 0:
                return math.ceil(raw_s / inc) * inc
            return raw_s

        s_low = _sec("rep_delay_us_low", "pub_overhead_s_low")
        s_mid = _sec("rep_delay_us_mid", "pub_overhead_s_mid")
        s_high = _sec("rep_delay_us_high", "pub_overhead_s_high")
        rate = float(spec["usd_per_second"])
        cost_low = s_low * rate
        cost = s_mid * rate
        cost_high = s_high * rate
        native_units = {
            "quantum_seconds_est": [round(s_low, 3), round(s_mid, 3), round(s_high, 3)],
            "usd_per_second": rate,
        }
        formula = f"est. {s_low:.2f}s–{s_high:.2f}s active QPU time × ${rate:.2f}/s ({tasks} PUB/tasks)"
    else:
        raise ValueError(f"Unsupported billing_model '{model}'")

    return {
        "tasks": int(tasks),
        "shots_per_circuit": int(shots),
        "total_shots": int(total_shots),
        "cost_usd": round(float(cost), 4),
        "cost_usd_low": round(float(cost_low), 4),
        "cost_usd_high": round(float(cost_high), 4),
        "native_units": native_units,
        "formula_summary": formula,
    }


def estimate_circuit_cost(
    circuit: QuantumCircuit,
    shots: int = 1000,
    *,
    provider_id: str = "braket_iqm_garnet",
    observable: Optional[Hamiltonian] = None,
    zne_scales: Optional[Sequence[float]] = None,
    neyman: bool = False,
    batch_program_set: bool = False,
    num_evals: int = 1,
    vendor_mitigation: bool = False,
    logical_circuit: Optional[QuantumCircuit] = None,
) -> Dict[str, Any]:
    """Estimate QPU execution cost for ``circuit`` on a specific cloud backend.

    When ``provider`` is an all-to-all trapped-ion QPU and ``logical_circuit`` is
    provided, uses ``logical_circuit`` gate counts so planar SWAP routing overhead
    is never falsely billed against all-to-all hardware.
    """
    spec = get_provider_spec(provider_id)
    catalog = load_pricing_catalog()

    use_circuit = (
        logical_circuit
        if (logical_circuit is not None and spec["connectivity_class"] == "trapped_ion_all_to_all")
        else circuit
    )
    counts = extract_circuit_billing_counts(use_circuit)
    pauli_groups = count_pauli_measurement_groups(observable)

    scales = [float(s) for s in zne_scales] if zne_scales else [1.0]
    k_zne = len(scales)
    mean_scale = sum(scales) / k_zne if k_zne > 0 else 1.0

    # When folding ZNE is enabled, average gate volume scales by mean(scales)
    eff_1q = int(round(counts["n_1q"] * mean_scale))
    eff_2q = int(round(counts["n_2q"] * mean_scale))

    effective_shots_per_circuit = max(1, int(shots))
    if neyman and k_zne >= 2:
        deg = 1
        gamma_u = k_zne * variance_amplification(scales, degree=deg)
        gamma_n = neyman_variance_factor(scales, degree=deg)
        if gamma_u > 0:
            effective_shots_per_circuit = max(1, int(math.ceil(effective_shots_per_circuit * (gamma_n / gamma_u))))

    total_circuits = max(1, int(num_evals)) * pauli_groups * k_zne
    calc = _compute_single_circuit_cost(
        spec,
        eff_1q,
        eff_2q,
        counts["n_spam"],
        effective_shots_per_circuit,
        total_circuits,
        batch_program_set=batch_program_set,
        vendor_mitigation=vendor_mitigation,
    )

    return {
        "provider_id": spec["id"],
        "provider": spec["provider"],
        "device": spec["device"],
        "connectivity_class": spec["connectivity_class"],
        "billing_model": spec["billing_model"],
        "is_deterministic": bool(spec["is_deterministic"]),
        "verified_date": catalog["verified_date"],
        "source_url": spec["source_url"],
        "notes": spec["notes"],
        "n_1q": eff_1q,
        "n_2q": eff_2q,
        "n_spam": counts["n_spam"],
        "pauli_groups": int(pauli_groups),
        "zne_scale_count": int(k_zne),
        "num_evals": int(max(1, num_evals)),
        "total_circuits": int(total_circuits),
        "total_tasks": calc["tasks"],
        "shots_per_circuit": calc["shots_per_circuit"],
        "total_shots": calc["total_shots"],
        "cost_usd": calc["cost_usd"],
        "cost_usd_low": calc["cost_usd_low"],
        "cost_usd_high": calc["cost_usd_high"],
        "native_units": calc["native_units"],
        "formula_summary": calc["formula_summary"],
    }


def estimate_preflight_cost_analysis(
    logical_circuit: QuantumCircuit,
    routed_circuit: Optional[QuantumCircuit] = None,
    *,
    shots: int = 1500,
    observable: Optional[Hamiltonian] = None,
    help_vs_harm: Optional[Dict[str, Any]] = None,
    zne_scales: Sequence[float] = (1.0, 2.0, 3.0),
    provider_ids: Optional[Sequence[str]] = None,
    vqa_evals_reference: int = 100,
) -> Dict[str, Any]:
    """Compute multi-vendor cost breakdown and concrete Pre-Flight avoided waste."""
    eval_routed = routed_circuit if routed_circuit is not None else logical_circuit
    ids = list(provider_ids) if provider_ids else [
        "braket_rigetti",
        "braket_iqm_garnet",
        "braket_ionq_forte",
        "azure_quantinuum_h",
        "azure_ionq_aria",
        "ibm_quantum_payg",
    ]
    zne_helps = bool(help_vs_harm.get("zne_helps", False)) if help_vs_harm else False
    scales = [float(s) for s in zne_scales]
    k_zne = max(1, len(scales))
    per_scale_shots = max(1, int(math.ceil(shots / k_zne)))

    vendors: List[Dict[str, Any]] = []
    for pid in ids:
        raw_single = estimate_circuit_cost(
            eval_routed,
            shots=shots,
            provider_id=pid,
            observable=observable,
            logical_circuit=logical_circuit,
        )
        # Cost if user ran naive 3x duplicated-shot folded ZNE without checking Help-vs-Harm
        naive_zne = estimate_circuit_cost(
            eval_routed,
            shots=shots,
            provider_id=pid,
            observable=observable,
            zne_scales=scales,
            logical_circuit=logical_circuit,
        )
        # Equal-budget ZNE (uniform vs Neyman variance-equivalent shots)
        eq_zne_uniform = estimate_circuit_cost(
            eval_routed,
            shots=per_scale_shots,
            provider_id=pid,
            observable=observable,
            zne_scales=scales,
            neyman=False,
            logical_circuit=logical_circuit,
        )
        eq_zne_neyman = estimate_circuit_cost(
            eval_routed,
            shots=per_scale_shots,
            provider_id=pid,
            observable=observable,
            zne_scales=scales,
            neyman=True,
            logical_circuit=logical_circuit,
        )
        # Local variational/debug loop offload (e.g. vqa_evals_reference sequential evals vs 1 final hardware check)
        vqa_cloud = estimate_circuit_cost(
            eval_routed,
            shots=shots,
            provider_id=pid,
            observable=observable,
            num_evals=vqa_evals_reference,
            batch_program_set=False,
            logical_circuit=logical_circuit,
        )

        zne_block_saved_usd = max(0.0, naive_zne["cost_usd"] - raw_single["cost_usd"]) if not zne_helps else 0.0
        neyman_saved_usd = max(0.0, eq_zne_uniform["cost_usd"] - eq_zne_neyman["cost_usd"])
        offload_saved_usd = max(0.0, vqa_cloud["cost_usd"] - raw_single["cost_usd"])

        vendors.append(
            {
                **raw_single,
                "naive_zne_cost_usd": naive_zne["cost_usd"],
                "equal_budget_zne_cost_usd": eq_zne_uniform["cost_usd"],
                "neyman_zne_cost_usd": eq_zne_neyman["cost_usd"],
                "zne_block_saved_usd": round(zne_block_saved_usd, 4),
                "neyman_saved_usd": round(neyman_saved_usd, 4),
                "local_offload_saved_usd": round(offload_saved_usd, 2),
                "vqa_evals_reference": int(vqa_evals_reference),
            }
        )

    catalog = load_pricing_catalog()
    return {
        "verified_date": catalog["verified_date"],
        "shots": int(shots),
        "pauli_groups": count_pauli_measurement_groups(observable),
        "zne_helps": zne_helps,
        "vqa_evals_reference": int(vqa_evals_reference),
        "vendors": vendors,
    }
