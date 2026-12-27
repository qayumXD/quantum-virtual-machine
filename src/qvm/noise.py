# src/qvm/noise.py

"""
Advanced noise model system using Kraus operators.

Provides:
  - NoiseChannel: individual noise channels (depolarizing, amplitude/phase damping, thermal relaxation)
  - NoiseModel: composable per-gate noise configuration
  - DeviceBackend: predefined hardware-like noise profiles

Noise is applied via stochastic trajectories (Monte Carlo) within the
statevector framework — no density matrix conversion needed.
"""

from __future__ import annotations
import math
import numpy as np
from typing import Any, Dict, Iterable, List, Optional, Tuple


class NoiseChannel:
    """A quantum noise channel defined by Kraus operators {Kᵢ}: ρ → Σ Kᵢ ρ Kᵢ†

    For statevector (stochastic trajectory) simulation:
      1. Compute pᵢ = ‖Kᵢ|ψ⟩‖²
      2. Sample Kᵢ with probability pᵢ
      3. Apply |ψ⟩ → Kᵢ|ψ⟩ / √pᵢ
    """

    def __init__(
        self,
        name: str,
        kraus_ops: List[np.ndarray],
        *,
        params: Optional[Dict[str, float]] = None,
    ):
        if not kraus_ops:
            raise ValueError("At least one Kraus operator is required.")
        self.name = name
        self.kraus_ops = [np.asarray(k, dtype=complex) for k in kraus_ops]
        self.num_qubits = int(np.log2(self.kraus_ops[0].shape[0]))
        self._params: Dict[str, float] = dict(params) if params else {}
        self._k_stack = np.stack(self.kraus_ops, axis=0)
        self._superop: Optional[np.ndarray] = None

    def superoperator(self) -> np.ndarray:
        """Return cached Liouville superoperator S = Σ_m K_m ⊗ K_m^* of shape (d^2, d^2)."""
        if self._superop is None:
            d = 2 ** self.num_qubits
            self._superop = np.einsum(
                "mai,mbj->abij", self._k_stack, self._k_stack.conj()
            ).reshape(d * d, d * d)
        return self._superop

    def scale(self, scale_factor: float) -> NoiseChannel:
        """Return a new NoiseChannel with noise strength scaled by ``scale_factor``."""
        if scale_factor < 0:
            raise ValueError(f"scale_factor must be non-negative, got {scale_factor}")
        if scale_factor == 0:
            dim = 2 ** self.num_qubits
            return NoiseChannel(
                self.name,
                [np.eye(dim, dtype=complex)],
                params={},
            )
        if np.isclose(scale_factor, 1.0):
            return NoiseChannel(
                self.name,
                [k.copy() for k in self.kraus_ops],
                params=self._params,
            )

        if self.name == "depolarizing" and "p" in self._params:
            return NoiseChannel.depolarizing(min(1.0, max(0.0, self._params["p"] * scale_factor)))
        if self.name == "depolarizing_2q" and "p" in self._params:
            return NoiseChannel.depolarizing_2q(min(1.0, max(0.0, self._params["p"] * scale_factor)))
        if self.name == "amplitude_damping" and "gamma" in self._params:
            return NoiseChannel.amplitude_damping(min(1.0, max(0.0, self._params["gamma"] * scale_factor)))
        if self.name == "phase_damping" and "gamma" in self._params:
            return NoiseChannel.phase_damping(min(1.0, max(0.0, self._params["gamma"] * scale_factor)))
        if self.name == "thermal_relaxation" and {"t1", "t2", "gate_time"} <= set(self._params):
            return NoiseChannel.thermal_relaxation(
                self._params["t1"],
                self._params["t2"],
                self._params["gate_time"] * scale_factor,
            )

        raise ValueError(
            f"Cannot scale custom NoiseChannel '{self.name}' without stored error parameters; "
            f"use unitary gate folding instead."
        )

    def validate(self, atol: float = 1e-8) -> bool:
        """Check completeness relation: Σ Kᵢ†Kᵢ = I."""
        dim = self.kraus_ops[0].shape[0]
        total = np.zeros((dim, dim), dtype=complex)
        for k in self.kraus_ops:
            total += k.conj().T @ k
        return np.allclose(total, np.eye(dim), atol=atol)

    def apply_to_statevector(self, state: np.ndarray, target_qubits: List[int],
                             num_qubits: int, rng: np.random.Generator) -> np.ndarray:
        """Apply this noise channel stochastically to a statevector using O(M·2^N)
        vectorized tensor contractions.

        If the channel is single-qubit but the gate acts on multiple qubits,
        the channel is applied independently to each target qubit.
        """
        # Handle dimension mismatch: single-qubit channel on multi-qubit gate
        if self.num_qubits == 1 and len(target_qubits) > 1:
            for q in target_qubits:
                state = self.apply_to_statevector(state, [q], num_qubits, rng)
            return state

        n = num_qubits
        m_count = self._k_stack.shape[0]

        if len(target_qubits) == 1:
            q = target_qubits[0]
            sv = state.reshape(2 ** (n - 1 - q), 2, 2 ** q)
            new_states = np.einsum("mij,kjl->mkil", self._k_stack, sv).reshape(m_count, -1)
            probs = np.sum(new_states.real ** 2 + new_states.imag ** 2, axis=1)
            p_sum = probs.sum()
            probs = probs / p_sum if p_sum > 0 else np.full(m_count, 1.0 / m_count)
            idx = int(rng.choice(m_count, p=probs))
            result = new_states[idx]
            norm = np.linalg.norm(result)
            return result / norm if norm > 0 else result

        elif len(target_qubits) == 2:
            q0, q1 = target_qubits
            a0, a1 = n - 1 - q0, n - 1 - q1
            psi_t = state.reshape([2] * n)
            psi_m = np.moveaxis(psi_t, [a0, a1], [0, 1]).reshape(4, -1)
            new_m = self._k_stack @ psi_m
            probs = np.sum(new_m.real ** 2 + new_m.imag ** 2, axis=(1, 2))
            p_sum = probs.sum()
            probs = probs / p_sum if p_sum > 0 else np.full(m_count, 1.0 / m_count)
            idx = int(rng.choice(m_count, p=probs))
            chosen = new_m[idx].reshape((2, 2) + (2,) * (n - 2))
            result = np.moveaxis(chosen, [0, 1], [a0, a1]).reshape(-1)
            norm = np.linalg.norm(result)
            return result / norm if norm > 0 else result

        else:
            raise ValueError("Only 1-qubit and 2-qubit noise channels are supported.")

    @staticmethod
    def _embed_operator(op: np.ndarray, target_qubits: List[int],
                        num_qubits: int) -> np.ndarray:
        """Embed a local operator into the full Hilbert space via Kronecker product.

        Uses the convention where qubit 0 is the most significant bit (leftmost in kron).
        Note: The simulator uses a different convention internally (qubit 0 = LSB),
        so we reverse the target position to match.
        """
        n = num_qubits
        if len(target_qubits) == 1:
            q = target_qubits[0]
            eye = np.eye(2, dtype=complex)
            mats = [eye] * n
            mats[n - 1 - q] = op  # Match simulator's qubit ordering
            result = mats[0]
            for m in mats[1:]:
                result = np.kron(result, m)
            return result
        elif len(target_qubits) == 2:
            # For 2-qubit operators, construct the full permutation
            # This is a simplified version that works for our use case
            q0, q1 = target_qubits
            dim = 2 ** n
            full_op = np.eye(dim, dtype=complex)
            for i in range(dim):
                for j in range(dim):
                    # Extract the bits for target qubits
                    bi0 = (i >> q0) & 1
                    bi1 = (i >> q1) & 1
                    bj0 = (j >> q0) & 1
                    bj1 = (j >> q1) & 1
                    # Check that all other bits match
                    other_mask = ~((1 << q0) | (1 << q1)) & ((1 << n) - 1)
                    if (i & other_mask) != (j & other_mask):
                        continue
                    # Map to local operator indices
                    local_i = bi0 * 2 + bi1
                    local_j = bj0 * 2 + bj1
                    full_op[i, j] = op[local_i, local_j]
            return full_op
        else:
            raise ValueError("Only 1-qubit and 2-qubit noise channels are supported.")

    # ---- Built-in noise channels ----

    @classmethod
    def depolarizing(cls, p: float) -> NoiseChannel:
        """Single-qubit depolarizing channel.

        With probability p, replaces the qubit state with the maximally mixed state.
        Kraus operators: {√(1-3p/4) I, √(p/4) X, √(p/4) Y, √(p/4) Z}
        """
        if not 0 <= p <= 1:
            raise ValueError(f"Depolarizing probability must be in [0,1], got {p}")
        I = np.eye(2, dtype=complex)
        X = np.array([[0, 1], [1, 0]], dtype=complex)
        Y = np.array([[0, -1j], [1j, 0]], dtype=complex)
        Z = np.array([[1, 0], [0, -1]], dtype=complex)
        return cls("depolarizing", [
            np.sqrt(1 - 3 * p / 4) * I,
            np.sqrt(p / 4) * X,
            np.sqrt(p / 4) * Y,
            np.sqrt(p / 4) * Z,
        ], params={"p": float(p)})

    @classmethod
    def amplitude_damping(cls, gamma: float) -> NoiseChannel:
        """Amplitude damping channel (T1 relaxation / energy decay).

        Models spontaneous emission: |1⟩ → |0⟩ with probability γ.

        Kraus operators:
            K₀ = [[1, 0], [0, √(1-γ)]]
            K₁ = [[0, √γ], [0, 0]]
        """
        if not 0 <= gamma <= 1:
            raise ValueError(f"Gamma must be in [0,1], got {gamma}")
        K0 = np.array([[1, 0], [0, np.sqrt(1 - gamma)]], dtype=complex)
        K1 = np.array([[0, np.sqrt(gamma)], [0, 0]], dtype=complex)
        return cls("amplitude_damping", [K0, K1], params={"gamma": float(gamma)})

    @classmethod
    def phase_damping(cls, gamma: float) -> NoiseChannel:
        """Phase damping channel (T2 dephasing / decoherence).

        Destroys off-diagonal elements of the density matrix without energy loss.

        Kraus operators:
            K₀ = [[1, 0], [0, √(1-γ)]]
            K₁ = [[0, 0], [0, √γ]]
        """
        if not 0 <= gamma <= 1:
            raise ValueError(f"Gamma must be in [0,1], got {gamma}")
        K0 = np.array([[1, 0], [0, np.sqrt(1 - gamma)]], dtype=complex)
        K1 = np.array([[0, 0], [0, np.sqrt(gamma)]], dtype=complex)
        return cls("phase_damping", [K0, K1], params={"gamma": float(gamma)})

    @classmethod
    def thermal_relaxation(cls, t1: float, t2: float, gate_time: float) -> NoiseChannel:
        """Combined T1 + T2 thermal relaxation channel.

        Converts physical relaxation times into Kraus operators.

        Args:
            t1: T1 relaxation time (energy decay) in nanoseconds.
            t2: T2 dephasing time in nanoseconds. Must satisfy t2 <= 2*t1.
            gate_time: Duration of the gate in nanoseconds.
        """
        if t2 > 2 * t1:
            raise ValueError(f"T2 ({t2}) must be <= 2*T1 ({2*t1})")
        if gate_time <= 0:
            raise ValueError("Gate time must be positive")

        # Compute damping probabilities
        p_amplitude = 1 - np.exp(-gate_time / t1) if t1 > 0 else 1.0
        p_phase = 1 - np.exp(-gate_time / t2) if t2 > 0 else 1.0

        # If T2 << T1, the dominant effect is pure dephasing
        # We decompose into amplitude damping followed by phase damping
        # p_phase_residual accounts for dephasing beyond what amplitude damping provides
        if t1 > 0 and t2 > 0:
            denom = max(1e-15, 1.0 - p_amplitude)
            p_phase_residual = float(np.clip(1.0 - ((1.0 - p_phase) ** 2) / denom, 0.0, 1.0))
        else:
            p_phase_residual = p_phase

        # Build composite channel: apply amplitude damping then phase damping
        # For simplicity we use the amplitude damping channel with the combined effect
        gamma_ad = p_amplitude
        gamma_pd = min(p_phase_residual, 1.0)

        # Combine into effective Kraus operators
        K0_ad = np.array([[1, 0], [0, np.sqrt(1 - gamma_ad)]], dtype=complex)
        K1_ad = np.array([[0, np.sqrt(gamma_ad)], [0, 0]], dtype=complex)
        K0_pd = np.array([[1, 0], [0, np.sqrt(1 - gamma_pd)]], dtype=complex)
        K1_pd = np.array([[0, 0], [0, np.sqrt(gamma_pd)]], dtype=complex)

        # Combined Kraus: {K0_pd @ K0_ad, K0_pd @ K1_ad, K1_pd @ K0_ad, K1_pd @ K1_ad}
        combined = []
        for kp in [K0_pd, K1_pd]:
            for ka in [K0_ad, K1_ad]:
                k = kp @ ka
                if np.linalg.norm(k) > 1e-15:
                    combined.append(k)

        return cls(
            "thermal_relaxation",
            combined,
            params={"t1": float(t1), "t2": float(t2), "gate_time": float(gate_time)},
        )

    @classmethod
    def depolarizing_2q(cls, p: float) -> NoiseChannel:
        """Two-qubit depolarizing channel.

        With probability p, replaces the 2-qubit state with the maximally mixed state.
        """
        if not 0 <= p <= 1:
            raise ValueError(f"Depolarizing probability must be in [0,1], got {p}")

        I = np.eye(2, dtype=complex)
        X = np.array([[0, 1], [1, 0]], dtype=complex)
        Y = np.array([[0, -1j], [1j, 0]], dtype=complex)
        Z = np.array([[1, 0], [0, -1]], dtype=complex)

        paulis_1q = [I, X, Y, Z]
        kraus = []
        for p1 in paulis_1q:
            for p2 in paulis_1q:
                kraus.append(np.kron(p1, p2))

        # Scale: K_0 = √(1-15p/16) * II, rest = √(p/16) * PiPj
        scaled = [np.sqrt(1 - 15 * p / 16) * kraus[0]]
        for k in kraus[1:]:
            scaled.append(np.sqrt(p / 16) * k)

        return cls("depolarizing_2q", scaled, params={"p": float(p)})

    def __repr__(self):
        return f"NoiseChannel('{self.name}', num_kraus={len(self.kraus_ops)})"


class NoiseModel:
    """Composable noise model: maps gate names and qubit indices to noise channels.

    Usage:
        model = NoiseModel()
        model.add_all_qubit_quantum_error(NoiseChannel.depolarizing(0.01), ["h", "x"])
        model.add_quantum_error(NoiseChannel.depolarizing(0.05), ["cx"], [0, 1])
        model.add_readout_error(np.array([[0.95, 0.05], [0.05, 0.95]]), [0])
    """

    def __init__(self):
        # gate_name → list of (qubits_or_None, NoiseChannel)
        self._gate_errors: Dict[str, List[Tuple[Optional[Tuple[int, ...]], NoiseChannel]]] = {}
        # qubit → 2x2 confusion matrix
        self._readout_errors: Dict[int, np.ndarray] = {}

    def add_all_qubit_quantum_error(self, channel: NoiseChannel, gate_names: List[str]):
        """Apply a noise channel after the given gates on ALL qubits."""
        for gate in gate_names:
            if gate not in self._gate_errors:
                self._gate_errors[gate] = []
            self._gate_errors[gate].append((None, channel))

    def add_quantum_error(self, channel: NoiseChannel, gate_names: List[str],
                          qubits: List[int]):
        """Apply a noise channel after the given gates on SPECIFIC qubits only."""
        qubits_key = tuple(sorted(qubits))
        for gate in gate_names:
            if gate not in self._gate_errors:
                self._gate_errors[gate] = []
            self._gate_errors[gate].append((qubits_key, channel))

    def add_readout_error(self, confusion_matrix: np.ndarray, qubits: List[int]):
        """Set a readout error confusion matrix for specific qubits.

        confusion_matrix[i][j] = P(measure j | true state is i)
        E.g. [[0.95, 0.05], [0.03, 0.97]] means:
          - P(measure 0 | state 0) = 0.95
          - P(measure 1 | state 0) = 0.05
          - P(measure 0 | state 1) = 0.03
          - P(measure 1 | state 1) = 0.97
        """
        cm = np.asarray(confusion_matrix, dtype=float)
        if cm.shape != (2, 2):
            raise ValueError("Confusion matrix must be 2x2")
        for q in qubits:
            self._readout_errors[q] = cm

    def get_noise_for(self, gate_name: str, qubits: List[int]) -> Optional[NoiseChannel]:
        """Look up the noise channel for a specific gate + qubit combination.

        Returns the first matching channel (specific qubits take priority over all-qubit).
        """
        if gate_name not in self._gate_errors:
            return None

        qubits_key = tuple(sorted(qubits))
        # First check qubit-specific errors
        for target_qubits, channel in self._gate_errors[gate_name]:
            if target_qubits is not None and target_qubits == qubits_key:
                return channel
        # Then check all-qubit errors
        for target_qubits, channel in self._gate_errors[gate_name]:
            if target_qubits is None:
                return channel
        return None

    def get_readout_error(self, qubit: int) -> Optional[np.ndarray]:
        """Get the readout confusion matrix for a qubit, or None."""
        return self._readout_errors.get(qubit, None)

    def has_noise(self) -> bool:
        """True if any noise is configured."""
        return bool(self._gate_errors) or bool(self._readout_errors)

    def scale_errors(self, scale_factor: float, *, include_readout: bool = False) -> NoiseModel:
        """Return a new NoiseModel with gate (and optionally readout) noise scaled."""
        if scale_factor < 0:
            raise ValueError(f"scale_factor must be non-negative, got {scale_factor}")
        scaled = NoiseModel()
        for gate, entries in self._gate_errors.items():
            for qubits_key, channel in entries:
                scaled_ch = channel.scale(scale_factor)
                if qubits_key is None:
                    scaled.add_all_qubit_quantum_error(scaled_ch, [gate])
                else:
                    scaled.add_quantum_error(scaled_ch, [gate], list(qubits_key))

        for q, cm in self._readout_errors.items():
            if include_readout:
                p01 = min(0.5, max(0.0, float(cm[0, 1]) * scale_factor))
                p10 = min(0.5, max(0.0, float(cm[1, 0]) * scale_factor))
                scaled.add_readout_error(
                    np.array([[1.0 - p01, p01], [p10, 1.0 - p10]], dtype=float),
                    [q],
                )
            else:
                scaled.add_readout_error(cm.copy(), [q])
        return scaled

    def get_error_rate(self, gate_name: str, qubits: List[int]) -> float:
        """Estimate scalar error rate in [0, 1] for a gate on specific qubits."""
        ch = self.get_noise_for(gate_name, qubits)
        if ch is None:
            return 0.0
        if "p" in ch._params:
            return float(min(1.0, max(0.0, ch._params["p"])))
        if "gamma" in ch._params:
            return float(min(1.0, max(0.0, ch._params["gamma"])))
        d = 2 ** ch.num_qubits
        if ch.kraus_ops:
            fid_proxy = abs(np.trace(ch.kraus_ops[0])) ** 2 / (d * d)
            return float(min(1.0, max(0.0, 1.0 - fid_proxy)))
        return 0.0

    def get_readout_error_rate(self, qubit: int) -> float:
        """Return mean bit-flip readout probability for ``qubit``."""
        cm = self.get_readout_error(qubit)
        if cm is None:
            return 0.0
        return float(0.5 * (cm[0, 1] + cm[1, 0]))

    def edge_error_map(
        self,
        edges: Iterable[Tuple[int, int]],
        gate_name: str = "cx",
    ) -> Dict[Tuple[int, int], float]:
        """Build a normalized ``{(u, v): error_rate}`` map for a set of edges."""
        return {
            tuple(sorted(edge)): self.get_error_rate(gate_name, list(edge))
            for edge in edges
        }

    def summary(self) -> str:
        """Human-readable summary of the noise model."""
        lines = ["NoiseModel:"]
        if not self.has_noise():
            lines.append("  (ideal, no noise)")
            return "\n".join(lines)
        for gate, entries in self._gate_errors.items():
            for qubits, channel in entries:
                q_str = f"qubits={list(qubits)}" if qubits else "all qubits"
                lines.append(f"  {gate}: {channel.name} on {q_str}")
        for q, cm in self._readout_errors.items():
            lines.append(f"  readout q{q}: P(0|0)={cm[0,0]:.3f}, P(1|1)={cm[1,1]:.3f}")
        return "\n".join(lines)

    def __repr__(self):
        return self.summary()


class DeviceBackend:
    """Predefined hardware-like noise profiles.

    Encapsulates topology, T1/T2 times, gate error rates, and readout errors
    to generate a realistic NoiseModel.
    """

    def __init__(self, name: str, num_qubits: int,
                 topology: Dict[Tuple[int, int], bool],
                 t1_times: List[float],
                 t2_times: List[float],
                 single_gate_errors: Dict[str, float],
                 two_gate_errors: Dict[str, float],
                 readout_errors: List[float],
                 gate_times: Dict[str, float],
                 edge_two_gate_errors: Optional[Dict[Tuple[int, int], float]] = None,
                 edge_error_stds: Optional[Dict[Tuple[int, int], float]] = None,
                 tls_spike_profiles: Optional[Dict[Tuple[int, int], Tuple[float, float, float]]] = None,
                 calibration_age_hours: float = 0.0):
        self.name = name
        self.num_qubits = num_qubits
        self.topology = {tuple(sorted(k)): v for k, v in topology.items()}
        self.t1_times = t1_times
        self.t2_times = t2_times
        self.single_gate_errors = single_gate_errors
        self.two_gate_errors = two_gate_errors
        self.readout_errors = readout_errors
        self.gate_times = gate_times
        self.edge_two_gate_errors: Dict[Tuple[int, int], float] = (
            {tuple(sorted(k)): float(v) for k, v in edge_two_gate_errors.items()}
            if edge_two_gate_errors is not None
            else {}
        )
        self.edge_error_stds: Dict[Tuple[int, int], float] = (
            {tuple(sorted(k)): float(v) for k, v in edge_error_stds.items()}
            if edge_error_stds is not None
            else {}
        )
        self.tls_spike_profiles: Dict[Tuple[int, int], Tuple[float, float, float]] = (
            {tuple(sorted(k)): (float(v[0]), float(v[1]), float(v[2])) for k, v in tls_spike_profiles.items()}
            if tls_spike_profiles is not None
            else {}
        )
        self.calibration_age_hours = float(calibration_age_hours)

    def to_noise_model(self) -> NoiseModel:
        """Generate a NoiseModel from this device's calibration data."""
        model = NoiseModel()

        # Single-qubit gate errors as depolarizing noise
        single_gates = ["h", "x", "y", "z", "rx", "ry", "rz", "p",
                        "sx", "sxdg", "s", "sdg", "t", "tdg", "id"]
        for gate in single_gates:
            error_rate = self.single_gate_errors.get(gate,
                         self.single_gate_errors.get("default", 0.0))
            if error_rate > 0:
                channel = NoiseChannel.depolarizing(error_rate)
                model.add_all_qubit_quantum_error(channel, [gate])

        # Edge-specific two-qubit gate errors (if calibrated per coupler).
        # rzz/rxx synthesize as 2 CX and unexpanded swap as 3 CX.
        direct_2q = ["cx", "cz", "cp"]
        double_2q = ["rzz", "rxx"]
        swap_2q = ["swap"]
        all_2q_gates = direct_2q + double_2q + swap_2q
        for edge, err in self.edge_two_gate_errors.items():
            if err >= 0:
                e1 = min(1.0, float(err))
                e2 = min(1.0, 1.0 - (1.0 - e1) ** 2)
                e3 = min(1.0, 1.0 - (1.0 - e1) ** 3)
                model.add_quantum_error(NoiseChannel.depolarizing_2q(e1), direct_2q, list(edge))
                model.add_quantum_error(NoiseChannel.depolarizing_2q(e2), double_2q, list(edge))
                model.add_quantum_error(NoiseChannel.depolarizing_2q(e3), swap_2q, list(edge))

        # Default two-qubit gate errors (all qubits fallback)
        for gate in all_2q_gates:
            if gate in self.two_gate_errors:
                error_rate = float(self.two_gate_errors[gate])
            else:
                base_err = float(self.two_gate_errors.get("default", 0.0))
                if gate in double_2q:
                    error_rate = 1.0 - (1.0 - base_err) ** 2
                elif gate in swap_2q:
                    error_rate = 1.0 - (1.0 - base_err) ** 3
                else:
                    error_rate = base_err
            if error_rate > 0:
                channel = NoiseChannel.depolarizing_2q(min(1.0, error_rate))
                model.add_all_qubit_quantum_error(channel, [gate])

        # Readout errors
        for q, error in enumerate(self.readout_errors):
            if error > 0:
                cm = np.array([[1 - error, error], [error, 1 - error]])
                model.add_readout_error(cm, [q])

        return model

    def to_target_architecture(self):
        """Build a TargetArchitecture carrying this device's connectivity and noise telemetry."""
        from qvm.architecture import TargetArchitecture

        default_2q = float(self.two_gate_errors.get("cx", self.two_gate_errors.get("default", 0.01)))
        edge_errors = {
            edge: self.edge_two_gate_errors.get(edge, default_2q)
            for edge in self.topology
        }
        edge_stds = {
            edge: self.edge_error_stds.get(edge, 0.0)
            for edge in self.topology
        }
        single_err = float(self.single_gate_errors.get("default", 0.0))
        native_gates = {
            "h", "x", "y", "z", "rx", "ry", "rz", "p",
            "sx", "sxdg", "s", "sdg", "t", "tdg", "id",
            "cx", "cz", "swap",
        }
        return TargetArchitecture(
            name=self.name,
            num_qubits=self.num_qubits,
            connectivity=set(self.topology.keys()),
            native_gates=native_gates,
            edge_errors=edge_errors,
            edge_error_stds=edge_stds,
            readout_errors=list(self.readout_errors),
            single_gate_error=single_err,
        )

    def sample_drifted_noise_model(
        self,
        rng: np.random.Generator,
        staleness_hours: float = 1.0,
        mode: str = "auto",
    ) -> Tuple[NoiseModel, Dict[Tuple[int, int], float]]:
        """Sample a drifted NoiseModel and per-edge 2q error map under calibration drift."""
        default_2q = float(self.two_gate_errors.get("cx", self.two_gate_errors.get("default", 0.01)))
        drawn_edges: Dict[Tuple[int, int], float] = {}
        eff_staleness = max(0.0, float(staleness_hours))

        for edge in sorted(self.topology.keys()):
            if edge in self.tls_spike_profiles and mode in ("auto", "bimodal_tls"):
                p_spike, err_spike, err_calm = self.tls_spike_profiles[edge]
                prob = p_spike * min(1.0, eff_staleness)
                drawn_edges[edge] = float(err_spike if rng.random() < prob else err_calm)
            else:
                mu = self.edge_two_gate_errors.get(edge, default_2q)
                sigma = self.edge_error_stds.get(edge, 0.0) * math.sqrt(eff_staleness)
                if sigma > 0:
                    drawn_edges[edge] = float(np.clip(rng.normal(mu, sigma), 0.001, 0.35))
                else:
                    drawn_edges[edge] = float(mu)

        model = NoiseModel()
        single_gates = ["h", "x", "y", "z", "rx", "ry", "rz", "p",
                        "sx", "sxdg", "s", "sdg", "t", "tdg", "id"]
        for gate in single_gates:
            error_rate = self.single_gate_errors.get(
                gate, self.single_gate_errors.get("default", 0.0)
            )
            if error_rate > 0:
                model.add_all_qubit_quantum_error(NoiseChannel.depolarizing(error_rate), [gate])

        direct_2q = ["cx", "cz", "cp"]
        double_2q = ["rzz", "rxx"]
        swap_2q = ["swap"]
        for edge, err in drawn_edges.items():
            if err > 0:
                e1 = min(1.0, float(err))
                e2 = min(1.0, 1.0 - (1.0 - e1) ** 2)
                e3 = min(1.0, 1.0 - (1.0 - e1) ** 3)
                model.add_quantum_error(NoiseChannel.depolarizing_2q(e1), direct_2q, list(edge))
                model.add_quantum_error(NoiseChannel.depolarizing_2q(e2), double_2q, list(edge))
                model.add_quantum_error(NoiseChannel.depolarizing_2q(e3), swap_2q, list(edge))

        for q, error in enumerate(self.readout_errors):
            if error > 0:
                cm = np.array([[1 - error, error], [error, 1 - error]])
                model.add_readout_error(cm, [q])

        return model, drawn_edges

    @classmethod
    def fake_5q_device(cls) -> DeviceBackend:
        """A 5-qubit device resembling IBM Manila.

        Topology: linear chain 0—1—2—3—4
        """
        topology = {(i, i+1): True for i in range(4)}
        return cls(
            name="fake_5q",
            num_qubits=5,
            topology=topology,
            t1_times=[100e3, 110e3, 95e3, 105e3, 98e3],      # ~100 μs in ns
            t2_times=[80e3, 85e3, 75e3, 82e3, 78e3],         # ~80 μs in ns
            single_gate_errors={"default": 0.001},             # 0.1% per gate
            two_gate_errors={"default": 0.01},                 # 1% per 2q gate
            readout_errors=[0.02, 0.015, 0.025, 0.02, 0.018], # ~2% readout error
            gate_times={"single": 35, "cx": 300, "measure": 1000},  # nanoseconds
        )

    @classmethod
    def fake_7q_device(cls) -> DeviceBackend:
        """A 7-qubit device resembling IBM Lagos.

        Topology: T-shape
          0—1—2—3
              |
              4—5—6
        """
        topology = {
            (0, 1): True, (1, 2): True, (2, 3): True,
            (1, 4): True, (4, 5): True, (5, 6): True,
        }
        return cls(
            name="fake_7q",
            num_qubits=7,
            topology=topology,
            t1_times=[95e3, 105e3, 100e3, 90e3, 110e3, 98e3, 102e3],
            t2_times=[75e3, 82e3, 78e3, 70e3, 85e3, 76e3, 80e3],
            single_gate_errors={"default": 0.0008},
            two_gate_errors={"default": 0.012},
            readout_errors=[0.022, 0.018, 0.02, 0.025, 0.019, 0.021, 0.023],
            gate_times={"single": 35, "cx": 280, "measure": 950},
        )

    @classmethod
    def fake_5q_bowtie(
        cls,
        degraded_edge: Tuple[int, int] = (0, 1),
        degraded_error: float = 0.14,
        healthy_error: float = 0.01,
        readout_error: float = 0.02,
    ) -> DeviceBackend:
        """A 5-qubit bowtie device with a degraded coupler (0-1, 0-2, 1-2, 2-3, 2-4, 3-4)."""
        edges = [(0, 1), (0, 2), (1, 2), (2, 3), (2, 4), (3, 4)]
        topology = {e: True for e in edges}
        deg_key = tuple(sorted(degraded_edge))
        edge_errs = {e: (degraded_error if e == deg_key else healthy_error) for e in edges}
        is_hetero = abs(float(degraded_error) - float(healthy_error)) > 1e-12
        edge_stds = {e: (0.04 if (e == deg_key and is_hetero) else 0.002) for e in edges}
        return cls(
            name="fake_5q_bowtie",
            num_qubits=5,
            topology=topology,
            t1_times=[100e3, 110e3, 95e3, 105e3, 98e3],
            t2_times=[80e3, 85e3, 75e3, 82e3, 78e3],
            single_gate_errors={"default": 0.0005},
            two_gate_errors={"default": healthy_error},
            readout_errors=[readout_error] * 5,
            gate_times={"single": 35, "cx": 300, "measure": 1000},
            edge_two_gate_errors=edge_errs,
            edge_error_stds=edge_stds,
        )

    @classmethod
    def fake_5q_drifting(cls) -> DeviceBackend:
        """A 5-qubit bowtie device with an unstable bimodal TLS coupler on (0, 1)."""
        edges = [(0, 1), (0, 2), (1, 2), (2, 3), (2, 4), (3, 4)]
        topology = {e: True for e in edges}
        edge_errs = {e: (0.0185 if e == (0, 1) else 0.008) for e in edges}
        edge_stds = {e: (0.0405 if e == (0, 1) else 0.002) for e in edges}
        return cls(
            name="fake_5q_drifting",
            num_qubits=5,
            topology=topology,
            t1_times=[100e3, 110e3, 95e3, 105e3, 98e3],
            t2_times=[80e3, 85e3, 75e3, 82e3, 78e3],
            single_gate_errors={"default": 0.0005},
            two_gate_errors={"default": 0.008},
            readout_errors=[0.02, 0.015, 0.025, 0.02, 0.018],
            gate_times={"single": 35, "cx": 300, "measure": 1000},
            edge_two_gate_errors=edge_errs,
            edge_error_stds=edge_stds,
            tls_spike_profiles={(0, 1): (0.10, 0.14, 0.005)},
            calibration_age_hours=1.0,
        )

    @classmethod
    def fake_4q_ring(
        cls,
        degraded_edge: Tuple[int, int] = (0, 1),
        degraded_error: float = 0.14,
        healthy_error: float = 0.01,
        readout_error: float = 0.02,
    ) -> DeviceBackend:
        """A 4-qubit ring topology (0-1-2-3-0) with a degraded coupler."""
        edges = [(0, 1), (1, 2), (2, 3), (0, 3)]
        topology = {e: True for e in edges}
        deg_key = tuple(sorted(degraded_edge))
        edge_errs = {e: (degraded_error if e == deg_key else healthy_error) for e in edges}
        is_hetero = abs(float(degraded_error) - float(healthy_error)) > 1e-12
        edge_stds = {e: (0.04 if (e == deg_key and is_hetero) else 0.002) for e in edges}
        return cls(
            name="fake_4q_ring",
            num_qubits=4,
            topology=topology,
            t1_times=[95e3, 100e3, 105e3, 98e3],
            t2_times=[75e3, 80e3, 82e3, 77e3],
            single_gate_errors={"default": 0.0005},
            two_gate_errors={"default": healthy_error},
            readout_errors=[readout_error] * 4,
            gate_times={"single": 35, "cx": 290, "measure": 950},
            edge_two_gate_errors=edge_errs,
            edge_error_stds=edge_stds,
        )

    @classmethod
    def fake_7q_heterogeneous(cls) -> DeviceBackend:
        """A 7-qubit T-shape device with heterogeneous link errors and TLS drift on (1, 4)."""
        edges = [(0, 1), (1, 2), (2, 3), (1, 4), (4, 5), (5, 6)]
        topology = {e: True for e in edges}
        edge_errs = {
            (0, 1): 0.009,
            (1, 2): 0.010,
            (2, 3): 0.040,
            (1, 4): 0.120,
            (4, 5): 0.011,
            (5, 6): 0.008,
        }
        edge_stds = {
            (0, 1): 0.002,
            (1, 2): 0.002,
            (2, 3): 0.010,
            (1, 4): 0.045,
            (4, 5): 0.002,
            (5, 6): 0.002,
        }
        return cls(
            name="fake_7q_hetero",
            num_qubits=7,
            topology=topology,
            t1_times=[95e3, 105e3, 100e3, 90e3, 110e3, 98e3, 102e3],
            t2_times=[75e3, 82e3, 78e3, 70e3, 85e3, 76e3, 80e3],
            single_gate_errors={"default": 0.0008},
            two_gate_errors={"default": 0.012},
            readout_errors=[0.022, 0.018, 0.02, 0.025, 0.019, 0.021, 0.023],
            gate_times={"single": 35, "cx": 280, "measure": 950},
            edge_two_gate_errors=edge_errs,
            edge_error_stds=edge_stds,
            tls_spike_profiles={(1, 4): (0.15, 0.16, 0.015)},
            calibration_age_hours=1.0,
        )

    @classmethod
    def ideal(cls, num_qubits: int) -> DeviceBackend:
        """An ideal device with no noise (for baseline comparisons)."""
        topology = {(i, j): True for i in range(num_qubits) for j in range(num_qubits) if i < j}
        return cls(
            name="ideal",
            num_qubits=num_qubits,
            topology=topology,
            t1_times=[float('inf')] * num_qubits,
            t2_times=[float('inf')] * num_qubits,
            single_gate_errors={"default": 0.0},
            two_gate_errors={"default": 0.0},
            readout_errors=[0.0] * num_qubits,
            gate_times={"single": 0, "cx": 0, "measure": 0},
        )

    @classmethod
    def from_calibration_json(cls, source) -> DeviceBackend:
        """Load a DeviceBackend from a QVM calibration JSON file/dict or IBM properties dict."""
        import json
        from pathlib import Path

        if isinstance(source, (str, Path)):
            data = json.loads(Path(source).read_text(encoding="utf-8"))
        elif isinstance(source, dict):
            data = source
        else:
            raise TypeError("source must be a file path or calibration dictionary")

        # Support IBM / Qiskit backend.properties().to_dict() structure
        if "qubits" in data and "gates" in data and "topology" not in data:
            n_q = len(data["qubits"])
            t1_times = [100e3] * n_q
            t2_times = [80e3] * n_q
            ro_errs = [0.02] * n_q
            for q_idx, q_props in enumerate(data["qubits"]):
                for item in q_props:
                    pname = str(item.get("name", "")).lower()
                    val = float(item.get("value", 0.0))
                    unit = str(item.get("unit", "")).lower()
                    if pname == "t1":
                        t1_times[q_idx] = val * (1e3 if unit == "us" else 1.0)
                    elif pname == "t2":
                        t2_times[q_idx] = val * (1e3 if unit == "us" else 1.0)
                    elif pname in ("readout_error", "meas_error"):
                        ro_errs[q_idx] = val
            edge_errs: Dict[Tuple[int, int], float] = {}
            sq_errs: List[float] = []
            for g in data["gates"]:
                gname = str(g.get("gate", "")).lower()
                qs = [int(x) for x in g.get("qubits", [])]
                err = None
                for p in g.get("parameters", []):
                    if str(p.get("name", "")).lower() == "gate_error":
                        err = float(p.get("value", 0.0))
                if err is None:
                    continue
                if len(qs) == 2 and gname in ("cx", "cz", "ecr"):
                    key = (min(qs[0], qs[1]), max(qs[0], qs[1]))
                    edge_errs[key] = min(edge_errs.get(key, err), err)
                elif len(qs) == 1 and gname in ("sx", "x", "rx", "rz", "id"):
                    sq_errs.append(err)
            topo = {e: True for e in edge_errs} or {(i, i + 1): True for i in range(max(0, n_q - 1))}
            mean_2q = float(np.mean(list(edge_errs.values()))) if edge_errs else 0.01
            mean_1q = float(np.mean(sq_errs)) if sq_errs else 0.001
            return cls(
                name=str(data.get("backend_name", "ibm_calibration")),
                num_qubits=n_q,
                topology=topo,
                t1_times=t1_times,
                t2_times=t2_times,
                single_gate_errors={"default": mean_1q},
                two_gate_errors={"default": mean_2q},
                readout_errors=ro_errs,
                gate_times={"single": 35, "cx": 280, "measure": 950},
                edge_two_gate_errors=edge_errs,
                edge_error_stds={e: max(0.001, 0.15 * v) for e, v in edge_errs.items()},
                calibration_age_hours=float(data.get("calibration_age_hours", 1.0)),
            )

        # Native QVM calibration JSON format
        n_q = int(data["num_qubits"])
        raw_topo = data.get("topology", [])
        topo: Dict[Tuple[int, int], bool] = {}
        for edge in raw_topo:
            u, v = int(edge[0]), int(edge[1])
            topo[(min(u, v), max(u, v))] = True

        def _parse_edge_map(raw: Optional[dict]) -> Dict[Tuple[int, int], float]:
            out: Dict[Tuple[int, int], float] = {}
            for k, v in (raw or {}).items():
                parts = str(k).replace(",", "-").split("-")
                u, v_q = int(parts[0].strip()), int(parts[1].strip())
                out[(min(u, v_q), max(u, v_q))] = float(v)
            return out

        ro_raw = data.get("readout_errors", [0.02] * n_q)
        if isinstance(ro_raw, dict):
            ro_list = [float(ro_raw.get(str(q), ro_raw.get(q, 0.02))) for q in range(n_q)]
        else:
            ro_list = [float(x) for x in ro_raw]

        edge_errs = _parse_edge_map(data.get("edge_two_gate_errors"))
        edge_stds = _parse_edge_map(data.get("edge_error_stds"))

        tls_profiles: Dict[Tuple[int, int], Tuple[float, float, float]] = {}
        for k, spec in (data.get("tls_spike_profiles") or {}).items():
            parts = str(k).replace(",", "-").split("-")
            key = (min(int(parts[0]), int(parts[1])), max(int(parts[0]), int(parts[1])))
            if isinstance(spec, dict):
                calm_default = edge_errs.get(key, 0.01)
                tls_profiles[key] = (
                    float(spec.get("spike_prob", 0.2)),
                    float(spec.get("spike_error", 0.12)),
                    float(spec.get("calm_error", spec.get("spike_std", calm_default))),
                )
            else:
                tls_profiles[key] = (float(spec[0]), float(spec[1]), float(spec[2]))

        dev = cls(
            name=str(data.get("name", "custom_calibration")),
            num_qubits=n_q,
            topology=topo,
            t1_times=[float(x) for x in data.get("t1_times", [100e3] * n_q)],
            t2_times=[float(x) for x in data.get("t2_times", [80e3] * n_q)],
            single_gate_errors={str(k): float(v) for k, v in data.get("single_gate_errors", {"default": 0.001}).items()},
            two_gate_errors={str(k): float(v) for k, v in data.get("two_gate_errors", {"default": 0.01}).items()},
            readout_errors=ro_list,
            gate_times={str(k): float(v) for k, v in data.get("gate_times", {"single": 35, "cx": 280, "measure": 950}).items()},
            edge_two_gate_errors=edge_errs,
            edge_error_stds=edge_stds,
            tls_spike_profiles=tls_profiles or None,
            calibration_age_hours=float(data.get("calibration_age_hours", 1.0)),
        )
        dev.metadata = dict(data.get("metadata", {}))
        return dev

    @classmethod
    def load_builtin_calibration(cls, profile_name: str) -> DeviceBackend:
        """Load one of QVM's packaged offline calibration JSON snapshots."""
        import os

        cal_dir = os.path.join(os.path.dirname(__file__), "calibrations")
        mapping = {
            "qiskit_generic_5q_v2": "generic_5q_v2_snapshot.json",
            "heavy_hex_7q_drift": "heavy_hex_7q_drift_profile.json",
        }
        if profile_name not in mapping:
            raise ValueError(f"Unknown calibration profile '{profile_name}'. Available: {list(mapping)}")
        return cls.from_calibration_json(os.path.join(cal_dir, mapping[profile_name]))

    def to_calibration_dict(self) -> Dict[str, Any]:
        """Export this DeviceBackend as a portable QVM calibration JSON dictionary."""
        tls_dict = {
            f"{u}-{v}": {
                "spike_prob": float(p_spike),
                "spike_error": float(err_spike),
                "calm_error": float(err_calm),
            }
            for (u, v), (p_spike, err_spike, err_calm) in sorted(self.tls_spike_profiles.items())
        }
        return {
            "name": self.name,
            "num_qubits": self.num_qubits,
            "topology": [[u, v] for (u, v) in sorted(self.topology.keys())],
            "t1_times": list(self.t1_times),
            "t2_times": list(self.t2_times),
            "single_gate_errors": dict(self.single_gate_errors),
            "two_gate_errors": dict(self.two_gate_errors),
            "edge_two_gate_errors": {f"{u}-{v}": err for (u, v), err in sorted(self.edge_two_gate_errors.items())},
            "edge_error_stds": {f"{u}-{v}": std for (u, v), std in sorted(self.edge_error_stds.items())},
            "tls_spike_profiles": tls_dict,
            "readout_errors": {str(i): float(r) for i, r in enumerate(self.readout_errors)},
            "gate_times": dict(self.gate_times),
            "calibration_age_hours": self.calibration_age_hours,
            "metadata": dict(getattr(self, "metadata", {})),
        }

    def __repr__(self):
        return f"DeviceBackend('{self.name}', {self.num_qubits} qubits)"
