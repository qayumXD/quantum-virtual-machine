# src/qvm/mitigation.py

"""
Quantum Error Mitigation (QEM) for QVM.

Provides:
  - Digital unitary gate folding (arity-stratified local folding & global folding)
  - Zero-Noise Extrapolation (ZNE): Linear, Richardson polynomial, and Exponential
  - Analytical OLS extrapolation weights, variance amplification, and Neyman shot allocation
  - Tensor-factorized readout confusion-matrix inversion (ReadoutMitigator)
  - Classical symmetry / feasible-subspace post-selection
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple, Union

import numpy as np

from qvm.ir import QuantumCircuit
from qvm.noise import NoiseModel
from qvm.observable import Hamiltonian
from qvm.parameter import is_parameterized, resolve_param
from qvm.simulator import DensityMatrixSimulator, Simulator

_SELF_INVERSE = {"h", "x", "y", "z", "id", "cx", "cz", "swap", "ccx", "toffoli"}
_NAMED_INVERSE = {
    "s": "sdg",
    "sdg": "s",
    "t": "tdg",
    "tdg": "t",
    "sx": "sxdg",
    "sxdg": "sx",
}
_NEG_PARAM_GATES = {"rx", "ry", "rz", "p", "rxx", "rzz", "cp"}


def invert_operation(op: dict) -> dict:
    """Return the exact unitary inverse of a circuit operation dictionary."""
    name = op["name"]
    if op.get("condition") or name in ("measure", "label", "jump", "classical_op"):
        raise ValueError(f"Cannot invert non-unitary or conditional operation: '{name}'")

    new_op = dict(op)
    new_op["qubits"] = list(op["qubits"])

    if name in _SELF_INVERSE or name in ("barrier", "delay"):
        new_op["params"] = list(op.get("params") or [])
        return new_op
    if name in _NAMED_INVERSE:
        new_op["name"] = _NAMED_INVERSE[name]
        new_op["params"] = list(op.get("params") or [])
        return new_op
    if name in _NEG_PARAM_GATES:
        params = op.get("params") or []
        neg_params = []
        for p in params:
            if is_parameterized(p):
                neg_params.append(-p)
            else:
                neg_params.append(-float(resolve_param(p)))
        new_op["params"] = neg_params
        return new_op

    raise ValueError(f"No unitary inverse rule defined for gate '{name}'")


def decompose_swaps_to_cx(circuit: QuantumCircuit) -> QuantumCircuit:
    """Replace each ``swap(a, b)`` with three CNOTs: ``cx(a,b); cx(b,a); cx(a,b)``."""
    out = QuantumCircuit(circuit.num_qubits)
    out.classical_registers = dict(circuit.classical_registers)
    for op in circuit.operations:
        if op["name"] == "swap":
            a, b = op["qubits"]
            cond = op.get("condition")
            out.add_operation("cx", [a, b], condition=cond)
            out.add_operation("cx", [b, a], condition=cond)
            out.add_operation("cx", [a, b], condition=cond)
        else:
            out.operations.append(dict(op))
    return out


def fold_circuit_local(
    circuit: QuantumCircuit,
    scale_factor: float,
    *,
    stratified: bool = True,
    two_qubit_only: bool = False,
    two_qubit_weight: float = 10.0,
) -> Tuple[QuantumCircuit, float]:
    """Local unitary gate folding ``U -> U (U^dag U)^k``.

    Args:
        circuit: Input QuantumCircuit (must be unitary except terminal measures).
        scale_factor: Target noise scale ``>= 1.0``.
        stratified: If True, folds 1-qubit and multi-qubit gates in separate
            proportional subsets so heterogeneous circuits retain balanced 1q/2q
            noise ratios under fractional scale factors.
        two_qubit_only: If True, only folds multi-qubit gates.
        two_qubit_weight: Weight ratio of 2q vs 1q gate error used to report
            the effective noise scale factor.

    Returns:
        ``(folded_circuit, effective_scale_factor)``.
    """
    if scale_factor < 1.0:
        raise ValueError(f"scale_factor must be >= 1.0 for unitary folding, got {scale_factor}")

    lowered = circuit.lowered()
    for op in lowered.operations:
        if op["name"] in ("label", "jump", "classical_op") or op.get("condition"):
            raise ValueError("Dynamic control flow is not supported by unitary gate folding.")

    if Simulator._is_dynamic(lowered):
        raise ValueError("Mid-circuit measurements are not supported by unitary gate folding.")

    unitary_indices = [
        i
        for i, op in enumerate(lowered.operations)
        if op["name"] not in ("barrier", "delay", "measure")
    ]
    target_indices = [
        i
        for i in unitary_indices
        if (not two_qubit_only) or (len(lowered.operations[i]["qubits"]) >= 2)
    ]

    k_base = int(np.floor((scale_factor - 1.0) / 2.0 + 1e-12))
    rem_frac = (scale_factor - (1.0 + 2.0 * k_base)) / 2.0  # in [0, 1)

    def _op_weight(idx: int) -> float:
        return two_qubit_weight if len(lowered.operations[idx]["qubits"]) >= 2 else 1.0

    extra_indices: set[int] = set()
    if rem_frac > 1e-12 and target_indices:
        if stratified and not two_qubit_only:
            groups = (
                [i for i in target_indices if len(lowered.operations[i]["qubits"]) >= 2],
                [i for i in target_indices if len(lowered.operations[i]["qubits"]) < 2],
            )
            for group in groups:
                if group:
                    n_extra = int(round(rem_frac * len(group)))
                    if n_extra > 0:
                        pos = np.linspace(0, len(group) - 1, n_extra, dtype=int).tolist()
                        extra_indices.update(group[p] for p in pos)
        else:
            n_extra = int(round(rem_frac * len(target_indices)))
            if n_extra > 0:
                pos = np.linspace(0, len(target_indices) - 1, n_extra, dtype=int).tolist()
                extra_indices = {target_indices[p] for p in pos}

        if len(target_indices) >= 2 and (
            len(extra_indices) == 0 or len(extra_indices) == len(target_indices)
        ):
            w_total = sum(_op_weight(i) for i in target_indices)
            target_delta = rem_frac * w_total
            if len(extra_indices) == 0:
                best_idx = min(target_indices, key=lambda idx: abs(_op_weight(idx) - target_delta))
                extra_indices.add(best_idx)
            else:
                drop_idx = min(
                    target_indices,
                    key=lambda idx: abs((w_total - _op_weight(idx)) - target_delta),
                )
                extra_indices.discard(drop_idx)

    out = QuantumCircuit(lowered.num_qubits)
    out.classical_registers = dict(lowered.classical_registers)
    target_set = set(target_indices)

    for i, op in enumerate(lowered.operations):
        out.operations.append(dict(op))
        if i in target_set:
            repeats = k_base + (1 if i in extra_indices else 0)
            for _ in range(repeats):
                out.operations.append(invert_operation(op))
                out.operations.append(dict(op))

    def _weighted_cost(ops: list[dict]) -> float:
        total = 0.0
        for op in ops:
            if op["name"] in ("barrier", "delay", "measure"):
                continue
            total += two_qubit_weight if len(op["qubits"]) >= 2 else 1.0
        return total

    w_orig = _weighted_cost(lowered.operations)
    w_fold = _weighted_cost(out.operations)
    eff_scale = (w_fold / w_orig) if w_orig > 0 else 1.0
    return out, float(eff_scale)


def fold_circuit_global(circuit: QuantumCircuit, odd_scale: int) -> QuantumCircuit:
    """Global unitary folding ``C -> C (C^dag C)^k`` for positive odd integer ``odd_scale``."""
    if not isinstance(odd_scale, (int, np.integer)) or odd_scale < 1 or int(odd_scale) % 2 == 0:
        raise ValueError(f"odd_scale must be a positive odd integer, got {odd_scale}")

    lowered = circuit.lowered()
    if Simulator._is_dynamic(lowered):
        raise ValueError("Dynamic/mid-circuit circuits are not supported by global folding.")

    k = (int(odd_scale) - 1) // 2
    unitary_ops = [op for op in lowered.operations if op["name"] != "measure"]
    meas_ops = [op for op in lowered.operations if op["name"] == "measure"]
    inv_ops = [invert_operation(op) for op in reversed(unitary_ops)]

    out = QuantumCircuit(lowered.num_qubits)
    out.classical_registers = dict(lowered.classical_registers)
    for op in unitary_ops:
        out.operations.append(dict(op))
    for _ in range(k):
        for op in inv_ops:
            out.operations.append(dict(op))
        for op in unitary_ops:
            out.operations.append(dict(op))
    for op in meas_ops:
        out.operations.append(dict(op))
    return out


# ---------------------------------------------------------------------------
# Extrapolators & Analytical OLS Variance Math
# ---------------------------------------------------------------------------

def _validate_scales_and_values(scales: Sequence[float], values: Sequence[float]) -> Tuple[np.ndarray, np.ndarray]:
    s = np.asarray(scales, dtype=float)
    v = np.asarray(values, dtype=float)
    if s.ndim != 1 or v.ndim != 1 or len(s) != len(v):
        raise ValueError("scales and values must be 1D sequences of equal length.")
    if len(s) < 2:
        raise ValueError("At least 2 scale factors are required for extrapolation.")
    if np.any(s <= 0):
        raise ValueError("All scale factors must be strictly positive.")
    if len(np.unique(np.round(s, 12))) != len(s):
        raise ValueError("Scale factors must be distinct.")
    return s, v


def ols_extrapolation_weights(scales: Sequence[float], degree: int = 1) -> np.ndarray:
    """Return OLS weights ``w`` such that ``E_hat(0) = sum_j w_j * y(scale_j)``."""
    s = np.asarray(scales, dtype=float)
    if s.ndim != 1 or len(s) < 2:
        raise ValueError("scales must be a 1D sequence with at least 2 elements.")
    if degree < 1 or degree >= len(s):
        raise ValueError(f"degree must satisfy 1 <= degree < len(scales), got degree={degree}, n={len(s)}")
    if len(np.unique(np.round(s, 12))) != len(s):
        raise ValueError("Scale factors must be distinct.")

    vandermonde = np.vander(s, N=degree + 1, increasing=True)  # shape (k, degree + 1)
    weights = np.linalg.pinv(vandermonde)[0, :]
    return np.asarray(weights, dtype=float)


def variance_amplification(scales: Sequence[float], degree: int = 1) -> float:
    """Return ``Gamma = sum_j w_j^2``: OLS variance inflation factor at ``lambda = 0``."""
    w = ols_extrapolation_weights(scales, degree=degree)
    return float(np.sum(w ** 2))


def neyman_variance_factor(scales: Sequence[float], degree: int = 1) -> float:
    """Return ``(sum_j |w_j|)^2``: equal-budget variance multiplier under Neyman shot allocation."""
    w = ols_extrapolation_weights(scales, degree=degree)
    return float(np.sum(np.abs(w)) ** 2)


def neyman_shot_allocation(
    scales: Sequence[float],
    total_shots: int,
    degree: int = 1,
) -> List[int]:
    """Allocate ``total_shots`` proportionally to ``|w_j|`` with >=1 shot per scale."""
    k = len(scales)
    if total_shots < k:
        raise ValueError(f"total_shots ({total_shots}) must be >= number of scales ({k}).")

    weights = np.abs(ols_extrapolation_weights(scales, degree=degree))
    w_sum = float(np.sum(weights))
    probs = (weights / w_sum) if w_sum > 0 else np.full(k, 1.0 / k)

    alloc = np.ones(k, dtype=int)
    rem = int(total_shots - k)
    if rem > 0:
        ideal = probs * rem
        floors = np.floor(ideal).astype(int)
        alloc += floors
        leftover = rem - int(np.sum(floors))
        if leftover > 0:
            order = np.argsort(-(ideal - floors))
            for idx in order[:leftover]:
                alloc[idx] += 1
    return [int(x) for x in alloc]


def extrapolate_linear(scales: Sequence[float], values: Sequence[float]) -> Tuple[float, np.ndarray]:
    """Ordinary least-squares linear extrapolation back to zero noise."""
    s, v = _validate_scales_and_values(scales, values)
    coeffs = np.polyfit(s, v, deg=1)
    return float(np.polyval(coeffs, 0.0)), coeffs


def extrapolate_richardson(scales: Sequence[float], values: Sequence[float]) -> Tuple[float, np.ndarray]:
    """Richardson polynomial extrapolation of degree ``len(scales) - 1``."""
    s, v = _validate_scales_and_values(scales, values)
    coeffs = np.polyfit(s, v, deg=len(s) - 1)
    return float(np.polyval(coeffs, 0.0)), coeffs


def extrapolate_exponential(scales: Sequence[float], values: Sequence[float]) -> Tuple[float, np.ndarray]:
    """Exponential extrapolation ``y(x) = c + a * exp(-b * x)``, returning ``(c + a, params)``."""
    s, v = _validate_scales_and_values(scales, values)
    order = np.argsort(s)
    s_ord, v_ord = s[order], v[order]

    # Exact closed form for 3 equally spaced scale points
    if len(s_ord) == 3 and np.isclose(s_ord[2] - s_ord[1], s_ord[1] - s_ord[0]):
        d1 = v_ord[1] - v_ord[0]
        d2 = v_ord[2] - v_ord[1]
        if abs(d1) > 1e-12:
            ratio = d2 / d1
            if 0.0 < ratio < 1.0:
                h = s_ord[1] - s_ord[0]
                b = -np.log(ratio) / h
                denom = np.exp(-b * s_ord[1]) - np.exp(-b * s_ord[0])
                if abs(denom) > 1e-12:
                    a = d1 / denom
                    c = v_ord[0] - a * np.exp(-b * s_ord[0])
                    return float(c + a), np.array([c, a, b], dtype=float)

    try:
        from scipy.optimize import curve_fit, OptimizeWarning

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", OptimizeWarning)
            p0 = [v_ord[-1], v_ord[0] - v_ord[-1], 0.1]
            popt, _ = curve_fit(
                lambda x, c, a, b: c + a * np.exp(-b * x),
                s_ord,
                v_ord,
                p0=p0,
                bounds=([-np.inf, -np.inf, 1e-6], [np.inf, np.inf, 10.0]),
                maxfev=5000,
            )
            return float(popt[0] + popt[1]), np.asarray(popt, dtype=float)
    except Exception:
        return extrapolate_linear(s, v)


# ---------------------------------------------------------------------------
# Readout Error Mitigation (Tensor-Factorized Confusion Matrix Inversion)
# ---------------------------------------------------------------------------

class ReadoutMitigator:
    """Tensor-product confusion-matrix readout error mitigation."""

    def __init__(self, inv_matrices: Dict[int, np.ndarray], num_qubits: int):
        self.inv_matrices = dict(inv_matrices)
        self.num_qubits = int(num_qubits)

    @classmethod
    def from_noise_model(cls, noise_model: NoiseModel, num_qubits: int) -> ReadoutMitigator:
        """Build inverse 2x2 readout matrices ``(M_q^T)^-1`` for all noisy readout qubits."""
        inv_mats: Dict[int, np.ndarray] = {}
        for q in range(num_qubits):
            cm = noise_model.get_readout_error(q)
            if cm is not None:
                mat = cm.T.astype(float)
                if abs(np.linalg.det(mat)) > 1e-12:
                    inv_mats[q] = np.linalg.inv(mat)
                else:
                    inv_mats[q] = np.linalg.pinv(mat)
        return cls(inv_mats, num_qubits)

    def has_readout_errors(self) -> bool:
        return bool(self.inv_matrices)

    def mitigate_probabilities(self, probs: np.ndarray) -> np.ndarray:
        """Apply tensor-factorized ``(M_q^T)^-1`` to a full ``2^n`` probability vector.

        Note: Preserves negative quasi-probabilities so expectation values remain unbiased.
        """
        arr = np.asarray(probs, dtype=float)
        if not self.inv_matrices:
            return arr.copy()

        p_t = arr.reshape([2] * self.num_qubits)
        for q, inv_m in self.inv_matrices.items():
            ax = self.num_qubits - 1 - q
            p_t = np.moveaxis(np.tensordot(inv_m, p_t, axes=([1], [ax])), 0, ax)
        return p_t.reshape(-1)

    def mitigate_counts(self, counts: Dict[str, int], qubits: Sequence[int]) -> Dict[str, float]:
        """Convert sampled bitstring counts on ``qubits`` to readout-mitigated quasi-probabilities."""
        k = len(qubits)
        total_shots = sum(counts.values())
        if total_shots <= 0:
            raise ValueError("counts must contain at least one shot.")

        probs = np.zeros(2 ** k, dtype=float)
        for bitstring, cnt in counts.items():
            if len(bitstring) != k:
                raise ValueError(f"Expected bitstring length {k}, got '{bitstring}'")
            idx = int(bitstring, 2)
            probs[idx] += cnt / total_shots

        p_t = probs.reshape([2] * k)
        for ax, q in enumerate(qubits):
            inv_m = self.inv_matrices.get(q)
            if inv_m is not None:
                p_t = np.moveaxis(np.tensordot(inv_m, p_t, axes=([1], [ax])), 0, ax)
        mitigated = p_t.reshape(-1)

        return {
            format(idx, f"0{k}b"): float(val)
            for idx, val in enumerate(mitigated)
            if abs(val) > 1e-12
        }

    def mitigate_expectation_dm(
        self,
        dm_sim: DensityMatrixSimulator,
        circuit: QuantumCircuit,
        observable: Hamiltonian,
        noise_model: NoiseModel,
    ) -> float:
        """Evaluate ``<H>`` from density matrix with readout error inverted per Pauli basis."""
        n = circuit.num_qubits
        rho = dm_sim.simulate_density_matrix(circuit, noise_model=noise_model)

        groups: dict[tuple, list] = {}
        total = 0.0
        for term in observable.terms:
            if term.is_identity():
                total += float(term.coeff)
                continue
            rot_ops = tuple(
                (n - 1 - i, ch)
                for i, ch in enumerate(term.pauli_string)
                if ch in ("X", "Y")
            )
            groups.setdefault(rot_ops, []).append(term)

        h_mat = dm_sim._sv_sim.H
        sdg_mat = dm_sim._sv_sim.S.conj().T
        for rot_ops, terms in groups.items():
            rho_rot = rho
            for q, pauli in rot_ops:
                if pauli == "X":
                    rho_rot = dm_sim._apply_unitary(rho_rot, h_mat, [q], n)
                elif pauli == "Y":
                    rho_rot = dm_sim._apply_unitary(rho_rot, sdg_mat, [q], n)
                    rho_rot = dm_sim._apply_unitary(rho_rot, h_mat, [q], n)

            probs_ro = dm_sim.get_probabilities(rho_rot, noise_model=noise_model, num_qubits=n)
            probs_mit = self.mitigate_probabilities(probs_ro)
            indices = np.arange(len(probs_mit))
            for term in terms:
                eig = np.ones(len(probs_mit), dtype=float)
                for i, pauli_char in enumerate(term.pauli_string):
                    if pauli_char in ("X", "Y", "Z"):
                        q = n - 1 - i
                        bits = (indices >> q) & 1
                        eig *= np.where(bits == 1, -1.0, 1.0)
                total += float(term.coeff) * float(np.dot(probs_mit, eig))

        return float(total)


# ---------------------------------------------------------------------------
# Zero-Noise Extrapolation (ZNE) & Symmetry Post-Selection
# ---------------------------------------------------------------------------

@dataclass
class ZNEResult:
    """Detailed output from Zero-Noise Extrapolation."""

    mitigated_value: float
    raw_value: float
    scale_factors: List[float]
    effective_scales: List[float]
    expectation_values: List[float]
    extrapolation: str
    scale_method: str
    variance_amplification: float
    readout_mitigated: bool
    shots_per_scale: List[int]
    # The fitted model, so plots can draw the real curve: "polynomial" (numpy.polyfit
    # coefficients, highest degree first) or "exponential" ([c, a, b] for c + a*exp(-b*x)).
    fit_model: Optional[str] = None
    fit_params: Optional[List[float]] = None


def _mc_expectation_with_readout(
    simulator: Simulator,
    circuit: QuantumCircuit,
    observable: Hamiltonian,
    noise_model: NoiseModel,
    shots: int,
    seed: Optional[int],
    mitigator: Optional[ReadoutMitigator],
) -> float:
    """Monte Carlo Pauli-basis expectation with optional confusion-matrix inversion."""
    if mitigator is None or not mitigator.has_readout_errors():
        return simulator.estimate_expectation(
            circuit, observable, shots=shots, seed=seed, noise_model=noise_model
        )

    n = circuit.num_qubits
    base_circuit = Simulator._strip_terminal_measures(circuit)
    rng = np.random.default_rng(seed)
    groups: dict[tuple, list] = {}
    total = 0.0
    for term in observable.terms:
        if term.is_identity():
            total += float(term.coeff)
            continue
        rot_ops = tuple(
            (n - 1 - i, ch)
            for i, ch in enumerate(term.pauli_string)
            if ch in ("X", "Y")
        )
        groups.setdefault(rot_ops, []).append(term)

    for rot_ops, terms in groups.items():
        rot_qc = QuantumCircuit(n)
        rot_qc.classical_registers = dict(base_circuit.classical_registers)
        rot_qc.operations = [dict(op) for op in base_circuit.operations]
        for q, pauli in rot_ops:
            if pauli == "X":
                rot_qc.add_operation("h", [q])
            elif pauli == "Y":
                rot_qc.add_operation("sdg", [q])
                rot_qc.add_operation("h", [q])

        g_seed = int(rng.integers(0, 2**31 - 1)) if seed is not None else None
        counts = simulator.sample(rot_qc, shots=shots, seed=g_seed, noise_model=noise_model)
        measured_qubits = Simulator._extract_measured_qubits(rot_qc)
        if not measured_qubits:
            measured_qubits = list(range(n))

        mit_probs = mitigator.mitigate_counts(counts, measured_qubits)
        q_to_pos = {q: idx for idx, q in enumerate(measured_qubits)}
        for term in terms:
            t_exp = 0.0
            for bitstring, prob in mit_probs.items():
                eig = 1.0
                for i, pauli_char in enumerate(term.pauli_string):
                    if pauli_char in ("X", "Y", "Z"):
                        pos = q_to_pos.get(n - 1 - i)
                        if pos is not None and bitstring[pos] == "1":
                            eig = -eig
                t_exp += prob * eig
            total += float(term.coeff) * t_exp
    return float(total)


def apply_zne(
    circuit: QuantumCircuit,
    observable: Hamiltonian,
    simulator: Simulator,
    noise_model: NoiseModel,
    scale_factors: Optional[Sequence[float]] = None,
    *,
    scale_method: str = "folding",
    extrapolation: str = "linear",
    stratified: bool = True,
    mitigate_readout: bool = True,
    shots: int = 1024,
    neyman_shots: bool = False,
    method: str = "auto",
    seed: Optional[int] = None,
    return_details: bool = False,
) -> Union[float, ZNEResult]:
    """Apply Zero-Noise Extrapolation (ZNE) to recover a noisy expectation value.

    Supports both hardware-faithful arity-stratified unitary gate folding
    (``scale_method="folding"``) and simulator-level noise parameter scaling
    (``scale_method="noise_model"``).
    """
    if scale_method not in ("folding", "noise_model"):
        raise ValueError(f"Unknown scale_method '{scale_method}'. Use 'folding' or 'noise_model'.")
    if extrapolation not in ("linear", "richardson", "exponential"):
        raise ValueError(
            f"Unknown extrapolation '{extrapolation}'. Use 'linear', 'richardson', or 'exponential'."
        )

    if scale_factors is None:
        scales = [1.0, 2.0, 3.0] if scale_method == "folding" else [1.0, 1.5, 2.0]
    else:
        scales = [float(s) for s in scale_factors]

    if len(scales) < 2:
        raise ValueError("At least 2 scale factors are required for ZNE.")
    if len(set(round(s, 12) for s in scales)) != len(scales):
        raise ValueError("scale_factors must be distinct.")
    if any(s <= 0 for s in scales):
        raise ValueError("scale_factors must be strictly positive.")
    if scale_method == "folding" and any(s < 1.0 for s in scales):
        raise ValueError("Unitary gate folding requires all scale_factors >= 1.0.")

    if noise_model is None or not noise_model.has_noise():
        exact_val = float(simulator.expectation_value(circuit, observable, seed=seed))
        if not return_details:
            return exact_val
        return ZNEResult(
            mitigated_value=exact_val,
            raw_value=exact_val,
            scale_factors=scales,
            effective_scales=list(scales),
            expectation_values=[exact_val for _ in scales],
            extrapolation=extrapolation,
            scale_method=scale_method,
            variance_amplification=1.0,
            readout_mitigated=False,
            shots_per_scale=[shots for _ in scales],
        )

    deg = (len(scales) - 1) if extrapolation == "richardson" else 1
    n = circuit.num_qubits
    has_ro = bool(noise_model._readout_errors)
    mitigator = ReadoutMitigator.from_noise_model(noise_model, n) if (mitigate_readout and has_ro) else None
    use_dm = (
        method == "density_matrix"
        or (method == "auto" and n <= 8 and not Simulator._is_dynamic(circuit))
    )
    dm_sim = DensityMatrixSimulator(max_qubits=max(8, n)) if use_dm else None

    # Prepare folded/scaled circuits first so effective_scales are known before Neyman shot allocation.
    prepared: List[Tuple[QuantumCircuit, NoiseModel, float]] = []
    effective_scales: List[float] = []
    for scale in scales:
        if scale_method == "folding":
            eval_circuit, eff_scale = fold_circuit_local(
                circuit, scale, stratified=stratified
            )
            eval_noise = noise_model
        else:
            eval_circuit = circuit
            eff_scale = float(scale)
            eval_noise = noise_model.scale_errors(scale, include_readout=False)
        prepared.append((eval_circuit, eval_noise, eff_scale))
        effective_scales.append(eff_scale)

    if neyman_shots:
        shot_budget = neyman_shot_allocation(
            effective_scales,
            total_shots=max(len(effective_scales), shots * len(effective_scales)),
            degree=deg,
        )
    else:
        shot_budget = [shots for _ in effective_scales]

    rng = np.random.default_rng(seed)
    values: List[float] = []

    for idx, (eval_circuit, eval_noise, _eff_scale) in enumerate(prepared):
        scale_shots = shot_budget[idx]
        step_seed = int(rng.integers(0, 2**31 - 1)) if seed is not None else None

        if use_dm and dm_sim is not None:
            if mitigator is not None:
                val = mitigator.mitigate_expectation_dm(dm_sim, eval_circuit, observable, eval_noise)
            else:
                val = dm_sim.expectation_value(
                    eval_circuit, observable, noise_model=eval_noise, include_readout=has_ro
                )
        else:
            if has_ro:
                val = _mc_expectation_with_readout(
                    simulator, eval_circuit, observable, eval_noise, scale_shots, step_seed, mitigator
                )
            else:
                val = simulator.run_with_noise(
                    eval_circuit, observable, eval_noise, shots=scale_shots, seed=step_seed, method="monte_carlo"
                )
        values.append(float(val))

    if extrapolation == "linear":
        mitigated_val, fit = extrapolate_linear(effective_scales, values)
    elif extrapolation == "richardson":
        mitigated_val, fit = extrapolate_richardson(effective_scales, values)
    else:
        mitigated_val, fit = extrapolate_exponential(effective_scales, values)
    # extrapolate_exponential falls back to a straight line when the exponential fit fails.
    fit_model = "exponential" if (extrapolation == "exponential" and len(fit) == 3) else "polynomial"

    if not return_details:
        return float(mitigated_val)

    gamma_var = variance_amplification(effective_scales, degree=deg)
    return ZNEResult(
        mitigated_value=float(mitigated_val),
        raw_value=float(values[0]),
        scale_factors=scales,
        effective_scales=effective_scales,
        expectation_values=values,
        extrapolation=extrapolation,
        scale_method=scale_method,
        variance_amplification=gamma_var,
        readout_mitigated=mitigator is not None,
        shots_per_scale=shot_budget,
        fit_model=fit_model,
        fit_params=[float(x) for x in fit],
    )


def verify_symmetry_postselect(
    counts: Dict[str, int],
    symmetry_pauli: str,
    expected_eigenvalue: int = -1,
    qubits: Optional[Sequence[int]] = None,
) -> Tuple[Dict[str, int], float]:
    """Post-select bitstring counts preserving a conserved Pauli Z symmetry.

    Args:
        counts: Sampled counts dictionary.
        symmetry_pauli: MSB-first Pauli string (e.g. ``"ZZ"`` where index 0 is highest qubit).
        expected_eigenvalue: Target eigenvalue ``+1`` (even parity) or ``-1`` (odd parity).
        qubits: Physical/logical qubit index corresponding to each bit position in ``counts``.
            Defaults to ``[0, 1, ..., len(bitstring)-1]`` matching ``Simulator.sample()``.

    Returns:
        ``(filtered_counts, survival_fraction)``.
    """
    if expected_eigenvalue not in (-1, 1):
        raise ValueError(f"expected_eigenvalue must be +1 or -1, got {expected_eigenvalue}")
    sym = symmetry_pauli.upper()
    if not all(c in "IZ" for c in sym):
        raise ValueError("verify_symmetry_postselect supports diagonal I/Z Pauli symmetries.")

    total_shots = sum(counts.values())
    if total_shots == 0:
        return {}, 0.0

    n = len(sym)
    filtered: Dict[str, int] = {}
    kept_shots = 0

    for bitstring, cnt in counts.items():
        q_order = list(qubits) if qubits is not None else list(range(len(bitstring)))
        q_to_pos = {q: pos for pos, q in enumerate(q_order)}
        eig = 1
        for i, ch in enumerate(sym):
            if ch == "Z":
                pos = q_to_pos.get(n - 1 - i)
                if pos is not None and bitstring[pos] == "1":
                    eig = -eig
        if eig == expected_eigenvalue:
            filtered[bitstring] = cnt
            kept_shots += cnt

    return filtered, float(kept_shots / total_shots)


def evaluate_expectation(
    circuit: QuantumCircuit,
    observable: Hamiltonian,
    simulator: Simulator,
    noise_model: Optional[NoiseModel] = None,
    *,
    mitigation: Optional[str] = None,
    zne_kwargs: Optional[dict] = None,
    shots: int = 1024,
    sim_method: str = "auto",
    seed: Optional[int] = None,
) -> float:
    """Shared expectation evaluator supporting raw noisy, REM, and ZNE modes."""
    if mitigation not in (None, "zne", "rem", "rem+zne"):
        raise ValueError(f"Unsupported mitigation mode '{mitigation}'")

    if noise_model is None or not noise_model.has_noise():
        return float(simulator.expectation_value(circuit, observable, seed=seed))

    if mitigation in ("zne", "rem+zne"):
        res = apply_zne(
            circuit,
            observable,
            simulator,
            noise_model,
            mitigate_readout=(mitigation == "rem+zne"),
            shots=shots,
            method=sim_method,
            seed=seed,
            **(zne_kwargs or {}),
        )
        return float(res.mitigated_value if isinstance(res, ZNEResult) else res)

    if mitigation == "rem":
        n = circuit.num_qubits
        use_dm = (
            sim_method == "density_matrix"
            or (sim_method == "auto" and n <= 8 and not Simulator._is_dynamic(circuit))
        )
        mit = ReadoutMitigator.from_noise_model(noise_model, n)
        if use_dm:
            dm = DensityMatrixSimulator(max_qubits=max(8, n))
            return float(mit.mitigate_expectation_dm(dm, circuit, observable, noise_model))
        return float(
            _mc_expectation_with_readout(
                simulator, circuit, observable, noise_model, shots, seed, mit
            )
        )

    return float(
        simulator.expectation_value(
            circuit,
            observable,
            seed=seed,
            noise_model=noise_model,
            method=sim_method,
            shots=shots,
            include_readout=bool(noise_model._readout_errors),
        )
    )

