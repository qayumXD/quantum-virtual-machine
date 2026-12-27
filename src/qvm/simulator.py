# src/qvm/simulator.py

"""
Statevector simulator with integrated classical memory, conditional logic,
advanced control flow (labels/jumps), expectation values, and per-gate noise.
"""

from typing import Callable, Optional

import numpy as np
from qvm.ir import QuantumCircuit
from qvm.parameter import resolve_param, is_parameterized
from qvm.exceptions import UnsupportedGateError, QVMResourceLimitError

class Simulator:
    def __init__(self):
        # Basis gate matrices
        self.H = (1/np.sqrt(2)) * np.array([[1, 1], [1, -1]], dtype=complex)
        self.X = np.array([[0, 1], [1, 0]], dtype=complex)
        self.Y = np.array([[0, -1j], [1j, 0]], dtype=complex)
        self.Z = np.array([[1, 0], [0, -1]], dtype=complex)
        self.I = np.array([[1, 0], [0, 1]], dtype=complex)
        self.SX = 0.5 * np.array([[1+1j, 1-1j], [1-1j, 1+1j]], dtype=complex)
        self.S = np.array([[1, 0], [0, 1j]], dtype=complex)
        self.T = np.array([[1, 0], [0, np.exp(1j * np.pi / 4)]], dtype=complex)

    def _get_gate_matrix(self, name: str, params: list) -> np.ndarray:
        if name == "h": return self.H
        if name == "x": return self.X
        if name == "y": return self.Y
        if name == "z": return self.Z
        if name == "id": return self.I
        if name == "sx": return self.SX
        if name == "sxdg": return self.SX.conj().T
        if name == "s": return self.S
        if name == "sdg": return self.S.conj().T
        if name == "t": return self.T
        if name == "tdg": return self.T.conj().T
        
        # Resolve symbolic parameters to float
        angle = resolve_param(params[0]) if params else 0
        if name == "rx": return np.array([[np.cos(angle/2), -1j*np.sin(angle/2)], [-1j*np.sin(angle/2), np.cos(angle/2)]])
        if name == "ry": return np.array([[np.cos(angle/2), -np.sin(angle/2)], [np.sin(angle/2), np.cos(angle/2)]])
        if name == "rz": return np.array([[np.exp(-1j*angle/2), 0], [0, np.exp(1j*angle/2)]])
        if name == "p": return np.array([[1, 0], [0, np.exp(1j*angle)]])
        raise UnsupportedGateError(f"Unknown single-qubit gate: {name}")

    def simulate(
        self,
        circuit: QuantumCircuit,
        seed: int = None,
        max_ops: int = 1_000_000,
        on_step: Optional[Callable[[int, dict, np.ndarray], None]] = None,
    ) -> tuple[np.ndarray, dict]:
        """Run ``circuit`` on a statevector and return ``(state, classical_memory)``.

        ``on_step(index, op, state)`` is called after every operation that executes, where
        ``index`` is the position in ``circuit.lowered().operations`` (labels, jumps and gates
        skipped by a false condition are not reported). ``state`` is the live statevector:
        copy it if you keep it, and never modify it. The callback does not change the result.
        """
        circuit = circuit.lowered()   # expand mcx/mcz/mcp/mcry/mcrz/mcrx macros
        num_qubits = circuit.num_qubits
        state = np.zeros(2**num_qubits, dtype=complex)
        state[0] = 1.0
        classical_memory = {name: np.zeros(size, dtype=int) for name, size in circuit.classical_registers.items()}
        rng = np.random.default_rng(seed)

        # Pre-scan for labels
        labels = {}
        for idx, op in enumerate(circuit.operations):
            if op["name"] == "label":
                labels[op["label"]] = idx

        # Execution loop with Program Counter (PC)
        pc = 0
        ops_executed = 0
        while pc < len(circuit.operations):
            if ops_executed > max_ops:
                raise QVMResourceLimitError(
                    f"Exceeded maximum operations limit ({max_ops}). "
                    f"Potential infinite loop. Pass max_ops=<budget> to raise the limit."
                )
            
            op = circuit.operations[pc]
            ops_executed += 1
            
            try:
                # 1. Handle Control Flow
                if op["name"] == "label":
                    pc += 1
                    continue
                
                if op["name"] == "jump":
                    should_jump = True
                    if op["condition"]:
                        cond = op["condition"]
                        if classical_memory[cond["register"]][cond["index"]] != cond["value"]:
                            should_jump = False
                    
                    if should_jump:
                        pc = labels[op["jump_to"]]
                    else:
                        pc += 1
                    continue

                # 2. Handle Conditional Gates
                if op["condition"]:
                    cond = op["condition"]
                    if classical_memory[cond["register"]][cond["index"]] != cond["value"]:
                        pc += 1
                        continue

                # 3. Handle Quantum Operations
                name, qubits, params = op["name"], op["qubits"], op["params"]
                
                if name in ["h", "x", "y", "z", "rx", "ry", "rz", "p", "id", "sx", "sxdg", "s", "sdg", "t", "tdg"]:
                    if len(qubits) != 1:
                        raise ValueError(f"Gate {name} must act on a single qubit.")
                    gate_mat = self._get_gate_matrix(name, params)
                    state = self._apply_single_qubit_gate(state, gate_mat, qubits[0], num_qubits)
                elif name == "cx":
                    if len(qubits) != 2:
                        raise ValueError("Gate cx must act on two qubits.")
                    state = self._apply_cnot_gate(state, qubits[0], qubits[1], num_qubits)
                elif name == "cz":
                    if len(qubits) != 2:
                        raise ValueError("Gate cz must act on two qubits.")
                    state = self._apply_cz_gate(state, qubits[0], qubits[1], num_qubits)
                elif name == "swap":
                    if len(qubits) != 2:
                        raise ValueError("Gate swap must act on two qubits.")
                    state = self._apply_swap_gate(state, qubits[0], qubits[1], num_qubits)
                elif name in ["ccx", "toffoli"]:
                    if len(qubits) != 3:
                        raise ValueError("Gate ccx must act on three qubits.")
                    state = self._apply_ccx_gate(state, qubits[0], qubits[1], qubits[2], num_qubits)
                elif name == "rzz":
                    if len(qubits) != 2:
                        raise ValueError("Gate rzz must act on two qubits.")
                    state = self._apply_rzz_gate(state, qubits[0], qubits[1],
                                                 float(resolve_param(params[0])), num_qubits)
                elif name == "rxx":
                    if len(qubits) != 2:
                        raise ValueError("Gate rxx must act on two qubits.")
                    state = self._apply_rxx_gate(state, qubits[0], qubits[1],
                                                 float(resolve_param(params[0])), num_qubits)
                elif name == "cp":
                    if len(qubits) != 2:
                        raise ValueError("Gate cp must act on two qubits.")
                    state = self._apply_cp_gate(state, qubits[0], qubits[1],
                                                float(resolve_param(params[0])), num_qubits)
                elif name == "measure":
                    if not qubits:
                        raise ValueError("Measure requires a target qubit.")
                    bit_str, state = self._measure_and_collapse(state, qubits, num_qubits, rng)
                    if op["target_bit"]:
                        reg_name, reg_idx = op["target_bit"]
                        classical_memory[reg_name][reg_idx] = int(bit_str[0])
                elif name == "delay":
                    pass
                elif name == "barrier":
                    pass
                elif name == "classical_op":
                    self._execute_classical_op(op["classical_op"], classical_memory)
                else:
                    raise UnsupportedGateError(f"Unsupported gate operation: {name}")

                if on_step is not None:
                    on_step(pc, op, state)
                pc += 1
            except Exception:
                raise

        return state, classical_memory

    def _execute_classical_op(self, cop, mem):
        op = cop["op"]
        target_reg, target_idx = cop["target"]
        args = cop["args"]
        
        vals = []
        for arg in args:
            if isinstance(arg, tuple): # (reg, idx)
                vals.append(mem[arg[0]][arg[1]])
            else: # Literal INT
                vals.append(arg)
        
        if op == "=":   res = vals[0]
        elif op == "&": res = vals[0] & vals[1]
        elif op == "|": res = vals[0] | vals[1]
        elif op == "^": res = vals[0] ^ vals[1]
        elif op == "~": res = ~vals[0] & 1
        else: raise ValueError(f"Unknown classical operator: {op}")
        
        mem[target_reg][target_idx] = res

    def _apply_single_qubit_gate(self, state, gate, target, n):
        """Apply a single-qubit gate using in-place tensor stride — O(2^N) time, O(1) extra memory.

        Replaces the O(4^N) Kronecker product approach. Reshapes the statevector
        into (2^(n-1-target), 2, 2^target), applies the 2x2 gate over the
        middle axis, then restores the flat shape.
        """
        shape = (2 ** (n - 1 - target), 2, 2 ** target)
        sv = state.reshape(shape)
        # Batch matrix multiply: sv[:, :, :] = gate @ sv along the qubit axis
        sv = np.einsum("ij,kjl->kil", gate, sv)
        return sv.reshape(-1)

    def _apply_cnot_gate(self, state, ctrl, target, n):
        indices = np.arange(2**n)
        mask = (indices >> ctrl) & 1 == 1
        perm = indices.copy()
        perm[mask] = indices[mask] ^ (1 << target)
        return state[perm]

    def _apply_swap_gate(self, state, q1, q2, n):
        indices = np.arange(2**n)
        diff = ((indices >> q1) & 1) != ((indices >> q2) & 1)
        perm = indices.copy()
        perm[diff] = indices[diff] ^ ((1 << q1) | (1 << q2))
        return state[perm]

    def _apply_ccx_gate(self, state, c1, c2, target, n):
        indices = np.arange(2**n)
        mask = ((indices >> c1) & 1 == 1) & ((indices >> c2) & 1 == 1)
        perm = indices.copy()
        perm[mask] = indices[mask] ^ (1 << target)
        return state[perm]

    def _apply_cz_gate(self, state, ctrl, target, n):
        """Apply Controlled-Z gate using permutation (phase flip on |11⟩)."""
        indices = np.arange(2**n)
        mask = ((indices >> ctrl) & 1 == 1) & ((indices >> target) & 1 == 1)
        result = state.copy()
        result[mask] = -result[mask]
        return result

    def _apply_rzz_gate(self, state, q0, q1, theta, n):
        """Apply RZZ(θ) = exp(-iθ Z⊗Z / 2): phase e^{-iθ} on |11⟩, e^{iθ} on |10⟩/|01⟩.

        Implemented exactly as CX · RZ_target(θ) · CX (O(2^N), no dense matrix).
        """
        state = self._apply_cnot_gate(state, q0, q1, n)
        rz = self._get_gate_matrix("rz", [theta])
        state = self._apply_single_qubit_gate(state, rz, q1, n)
        return self._apply_cnot_gate(state, q0, q1, n)

    def _apply_rxx_gate(self, state, q0, q1, theta, n):
        """Apply RXX(θ) = exp(-iθ X⊗X / 2) via basis change: H⊗H · RZZ(θ) · H⊗H."""
        h = self._get_gate_matrix("h", [])
        state = self._apply_single_qubit_gate(state, h, q0, n)
        state = self._apply_single_qubit_gate(state, h, q1, n)
        state = self._apply_rzz_gate(state, q0, q1, theta, n)
        state = self._apply_single_qubit_gate(state, h, q0, n)
        return self._apply_single_qubit_gate(state, h, q1, n)

    def _apply_cp_gate(self, state, q0, q1, lam, n):
        """Apply CP(λ) = diag(1, 1, 1, e^{iλ}): phase flip on the |11⟩ subspace."""
        indices = np.arange(2**n)
        mask = ((indices >> q0) & 1 == 1) & ((indices >> q1) & 1 == 1)
        result = state.copy()
        result[mask] *= np.exp(1j * lam)
        return result

    def get_probabilities(self, statevector: np.ndarray) -> np.ndarray:
        """Calculates measurement probabilities from a statevector."""
        return np.abs(statevector)**2

    @staticmethod
    def default_trajectory_count(num_qubits: int) -> int:
        """Trajectory budget for dynamic circuits: 256 for small registers, shrinking with 2^n (min 8)."""
        return int(min(256, max(8, (1 << 22) >> max(0, int(num_qubits)))))

    def trajectory_probabilities(
        self,
        circuit: QuantumCircuit,
        trajectories: int,
        seed: int | None = None,
        noise_model=None,
    ) -> np.ndarray:
        """Monte Carlo estimate of the final-state distribution of a dynamic circuit.

        Mid-circuit measurements and classical feedback make a single run's final state
        depend on random outcomes, so one statevector is not *the* distribution. Averaging
        |psi_k|^2 over ``trajectories`` independent runs gives an unbiased estimate of
        diag(rho_final); with a noise model each run is a stochastic Kraus trajectory.
        Readout error is not applied (it acts on classical bits, not on rho).
        """
        if trajectories <= 0:
            raise ValueError("trajectories must be a positive integer")
        rng = np.random.default_rng(seed)
        noisy = noise_model is not None and noise_model.has_noise()
        acc = np.zeros(2 ** circuit.num_qubits, dtype=float)
        for _ in range(int(trajectories)):
            run_seed = int(rng.integers(0, 2**31 - 1))
            if noisy:
                state, _ = self._simulate_with_noise(circuit, noise_model, seed=run_seed)
            else:
                state, _ = self.simulate(circuit, seed=run_seed)
            acc += np.abs(state) ** 2
        acc /= float(trajectories)
        total = float(acc.sum())
        return acc / total if total > 0 else acc

    # -----------------------------------------------------------------
    # Expectation values (Phase 2)
    # -----------------------------------------------------------------
    @staticmethod
    def _strip_terminal_measures(circuit: QuantumCircuit) -> QuantumCircuit:
        """Return a copy of ``circuit`` without trailing measurement operations."""
        last_exec = -1
        for idx, op in enumerate(circuit.operations):
            if op["name"] not in ("measure", "barrier"):
                last_exec = idx
        clean = QuantumCircuit(circuit.num_qubits)
        clean.classical_registers = dict(circuit.classical_registers)
        for idx, op in enumerate(circuit.operations):
            if idx > last_exec and op["name"] == "measure":
                continue
            clean.operations.append(dict(op))
        return clean

    def expectation_value(
        self,
        circuit: QuantumCircuit,
        observable,
        seed=None,
        noise_model=None,
        method: str = "auto",
        shots: int = 1024,
        include_readout: bool = False,
    ) -> float:
        """Compute ⟨ψ|H|ψ⟩ (exact statevector, or noisy DM / Monte Carlo).

        Args:
            circuit: A QuantumCircuit (must have all parameters bound).
            observable: A Hamiltonian object from qvm.observable.
            seed: Optional RNG seed.
            noise_model: Optional NoiseModel for noisy expectation evaluation.
            method: ``"auto"``, ``"density_matrix"``, or ``"monte_carlo"``.
            shots: Number of stochastic trajectories when using Monte Carlo.
            include_readout: Whether to include readout confusion errors.

        Returns:
            The real part of the expectation value.
        """
        if noise_model is None or not noise_model.has_noise():
            eval_qc = circuit if self._is_dynamic(circuit) else self._strip_terminal_measures(circuit)
            state, _ = self.simulate(eval_qc, seed=seed)
            H_matrix = observable.to_matrix(circuit.num_qubits)
            expectation = np.real(np.conj(state) @ H_matrix @ state)
            return float(expectation)

        use_dm = (
            method == "density_matrix"
            or (method == "auto" and circuit.num_qubits <= 8 and not self._is_dynamic(circuit))
        )
        if use_dm:
            dm = DensityMatrixSimulator(max_qubits=max(8, circuit.num_qubits))
            return dm.expectation_value(
                circuit, observable, noise_model=noise_model, include_readout=include_readout
            )

        if include_readout and noise_model._readout_errors:
            return self.estimate_expectation(
                circuit, observable, shots=shots, seed=seed, noise_model=noise_model
            )

        if shots <= 0:
            raise ValueError("shots must be a positive integer")
        lowered = circuit.lowered()
        H_matrix = observable.to_matrix(lowered.num_qubits)
        rng = np.random.default_rng(seed)
        total = 0.0
        for _ in range(shots):
            run_seed = int(rng.integers(0, 2**31 - 1))
            state, _ = self._simulate_with_noise(lowered, noise_model, seed=run_seed)
            total += float(np.real(np.conj(state) @ H_matrix @ state))
        return float(total / shots)

    def run_with_noise(
        self,
        circuit: QuantumCircuit,
        observable,
        noise_model,
        shots: int = 1024,
        seed=None,
        method: str = "auto",
        include_readout: bool = False,
    ) -> float:
        """Compute noisy expectation value ⟨H⟩ under ``noise_model``."""
        return self.expectation_value(
            circuit,
            observable,
            seed=seed,
            noise_model=noise_model,
            method=method,
            shots=shots,
            include_readout=include_readout,
        )

    def estimate_expectation(
        self,
        circuit: QuantumCircuit,
        observable,
        shots: int = 1024,
        seed=None,
        noise_model=None,
    ) -> float:
        """Estimate ⟨ψ|H|ψ⟩ via basis-rotated shot-based sampling.

        Groups Pauli terms by required single-qubit basis rotations (H for X,
        Sdg + H for Y) and evaluates bitstring parities from sampled counts.
        """
        if shots <= 0:
            raise ValueError("shots must be a positive integer")

        n = circuit.num_qubits
        base_circuit = self._strip_terminal_measures(circuit)
        rng = np.random.default_rng(seed)

        # Group Hamiltonian terms by their (qubit -> X/Y basis rotation) key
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

            group_seed = int(rng.integers(0, 2**31 - 1)) if seed is not None else None
            counts = self.sample(rot_qc, shots=shots, seed=group_seed, noise_model=noise_model)

            # sample() returns bitstrings ordered over measured_qubits = [0..n-1]
            # (or subset if mid-circuit measure existed — enforce full ordering if needed)
            measured_qubits = self._extract_measured_qubits(rot_qc)
            if not measured_qubits:
                measured_qubits = list(range(n))
            q_to_pos = {q: idx for idx, q in enumerate(measured_qubits)}

            for term in terms:
                term_sum = 0.0
                for bitstring, cnt in counts.items():
                    eigenvalue = 1.0
                    for i, pauli_char in enumerate(term.pauli_string):
                        if pauli_char in ("X", "Y", "Z"):
                            q = n - 1 - i
                            pos = q_to_pos.get(q)
                            if pos is not None and bitstring[pos] == "1":
                                eigenvalue = -eigenvalue
                    term_sum += eigenvalue * cnt
                total += float(term.coeff) * (term_sum / shots)

        return float(total)

    def sample(
        self,
        circuit: QuantumCircuit,
        shots: int = 1024,
        seed: int | None = None,
        depol_prob: float = 0.0,
        readout_error: float = 0.0,
        noise_model=None,
    ) -> dict:
        """
        Draws measurement samples from the final state of the circuit.

        If a noise_model is provided, uses sample_with_collapse() for per-gate noise.
        Otherwise uses the fast single-simulation approach.
        """
        # If a noise_model is provided, delegate to shot-by-shot simulation
        if noise_model is not None and noise_model.has_noise():
            return self.sample_with_collapse(circuit, shots=shots, seed=seed,
                                             noise_model=noise_model)

        # Dynamic circuits (mid-circuit measurement, classical feedback,
        # control flow) require a fresh trajectory per shot: the fast path's
        # single collapsed state would otherwise be resampled N times.
        if self._is_dynamic(circuit):
            return self.sample_with_collapse(circuit, shots=shots, seed=seed)

        if shots <= 0:
            raise ValueError("shots must be a positive integer")
        if not 0 <= depol_prob <= 1:
            raise ValueError("depol_prob must be in [0,1]")
        if not 0 <= readout_error <= 1:
            raise ValueError("readout_error must be in [0,1]")

        measured_qubits = self._extract_measured_qubits(circuit)
        if not measured_qubits:
            measured_qubits = list(range(circuit.num_qubits))

        state, mem = self.simulate(self._strip_terminal_measures(circuit), seed=seed)
        probs = self.get_probabilities(state)

        # Apply simple depolarizing noise: mix with uniform distribution
        if depol_prob > 0:
            uniform = 1 / len(probs)
            probs = (1 - depol_prob) * probs + depol_prob * uniform

        rng = np.random.default_rng(seed)
        outcomes = rng.choice(len(probs), size=shots, p=probs)

        counts: dict[str, int] = {}
        for outcome in outcomes:
            bitstring = format(outcome, f"0{circuit.num_qubits}b")
            # Little-endian convention: qubit 0 is LSB (rightmost)
            measured_bits = "".join(bitstring[circuit.num_qubits - 1 - q] for q in measured_qubits)

            if readout_error > 0:
                measured_bits = self._apply_readout_noise(measured_bits, readout_error, rng)

            counts[measured_bits] = counts.get(measured_bits, 0) + 1

        return counts

    @staticmethod
    def _is_dynamic(circuit: QuantumCircuit) -> bool:
        """True if the circuit needs per-shot trajectories.

        A circuit is dynamic when it contains any conditional operation,
        control flow, or a measurement that is followed by further
        operations (mid-circuit measurement).
        """
        last_executable = -1
        for i, op in enumerate(circuit.operations):
            if op["name"] not in ("measure", "barrier"):
                last_executable = i
        for i, op in enumerate(circuit.operations):
            if op["name"] == "measure" and i < last_executable:
                return True
            if op.get("condition") or op["name"] in ("jump", "classical_op"):
                return True
        return False

    def sample_with_collapse(self, circuit: QuantumCircuit, shots: int = 1024,
                             seed: int | None = None, noise_model=None) -> dict:
        """
        Execute the circuit shot-by-shot, applying projective measurements
        and optional per-gate noise when encountered.

        Args:
            circuit: The quantum circuit to simulate.
            shots: Number of measurement shots.
            seed: Random seed.
            noise_model: Optional NoiseModel for per-gate noise injection.
        """
        if shots <= 0:
            raise ValueError("shots must be a positive integer")

        circuit = circuit.lowered()
        measured_qubits = self._extract_measured_qubits(circuit)
        if not measured_qubits:
            measured_qubits = list(range(circuit.num_qubits))

        rng = np.random.default_rng(seed)
        counts: dict[str, int] = {}

        for _ in range(shots):
            run_seed = int(rng.integers(0, 2**31 - 1))
            if noise_model is not None and noise_model.has_noise():
                state, mem = self._simulate_with_noise(circuit, noise_model, seed=run_seed)
            else:
                state, mem = self.simulate(circuit, seed=run_seed)
            # Final measurement of requested qubits
            measured_bits, _ = self._measure_and_collapse(state, measured_qubits, circuit.num_qubits, rng)

            # Apply readout noise from noise model
            if noise_model is not None:
                bits_list = list(measured_bits)
                for i, q in enumerate(measured_qubits):
                    cm = noise_model.get_readout_error(q)
                    if cm is not None:
                        true_bit = int(bits_list[i])
                        # Sample from confusion matrix row
                        flip_prob = cm[true_bit, 1 - true_bit]
                        if rng.random() < flip_prob:
                            bits_list[i] = str(1 - true_bit)
                measured_bits = "".join(bits_list)

            counts[measured_bits] = counts.get(measured_bits, 0) + 1

        return counts

    def _simulate_with_noise(self, circuit: QuantumCircuit, noise_model,
                             seed: int = None, max_ops: int = 1_000_000) -> tuple[np.ndarray, dict]:
        """Single-shot simulation with per-gate noise injection.

        After each gate, applies the corresponding noise channel from the
        noise model using stochastic Kraus trajectories.
        """
        circuit = circuit.lowered()   # expand multi-controlled macros
        if noise_model is not None and noise_model.has_noise():
            from qvm.decomposer import decompose_three_qubit_gates
            circuit = decompose_three_qubit_gates(circuit)
        num_qubits = circuit.num_qubits
        state = np.zeros(2**num_qubits, dtype=complex)
        state[0] = 1.0
        classical_memory = {name: np.zeros(size, dtype=int)
                           for name, size in circuit.classical_registers.items()}
        rng = np.random.default_rng(seed)

        # Pre-scan for labels
        labels = {}
        for idx, op in enumerate(circuit.operations):
            if op["name"] == "label":
                labels[op["label"]] = idx

        pc = 0
        ops_executed = 0
        while pc < len(circuit.operations):
            if ops_executed > max_ops:
                raise QVMResourceLimitError(f"Exceeded maximum operations limit ({max_ops}).")

            op = circuit.operations[pc]
            ops_executed += 1
            name, qubits, params = op["name"], op["qubits"], op["params"]

            # Control flow
            if name == "label":
                pc += 1
                continue
            if name == "jump":
                should_jump = True
                if op["condition"]:
                    cond = op["condition"]
                    if classical_memory[cond["register"]][cond["index"]] != cond["value"]:
                        should_jump = False
                pc = labels[op["jump_to"]] if should_jump else pc + 1
                continue
            if op["condition"]:
                cond = op["condition"]
                if classical_memory[cond["register"]][cond["index"]] != cond["value"]:
                    pc += 1
                    continue

            # Apply quantum gate
            if name in ["h", "x", "y", "z", "rx", "ry", "rz", "p", "id",
                        "sx", "sxdg", "s", "sdg", "t", "tdg"]:
                gate_mat = self._get_gate_matrix(name, params)
                state = self._apply_single_qubit_gate(state, gate_mat, qubits[0], num_qubits)
            elif name == "cx":
                state = self._apply_cnot_gate(state, qubits[0], qubits[1], num_qubits)
            elif name == "cz":
                state = self._apply_cz_gate(state, qubits[0], qubits[1], num_qubits)
            elif name == "swap":
                state = self._apply_swap_gate(state, qubits[0], qubits[1], num_qubits)
            elif name in ["ccx", "toffoli"]:
                state = self._apply_ccx_gate(state, qubits[0], qubits[1], qubits[2], num_qubits)
            elif name == "rzz":
                state = self._apply_rzz_gate(state, qubits[0], qubits[1],
                                             float(resolve_param(params[0])), num_qubits)
            elif name == "rxx":
                state = self._apply_rxx_gate(state, qubits[0], qubits[1],
                                             float(resolve_param(params[0])), num_qubits)
            elif name == "cp":
                state = self._apply_cp_gate(state, qubits[0], qubits[1],
                                            float(resolve_param(params[0])), num_qubits)
            elif name == "measure":
                bit_str, state = self._measure_and_collapse(state, qubits, num_qubits, rng)
                if op["target_bit"]:
                    reg_name, reg_idx = op["target_bit"]
                    classical_memory[reg_name][reg_idx] = int(bit_str[0])
                pc += 1
                continue  # No noise after measurement
            elif name in ("delay", "barrier"):
                pc += 1
                continue
            elif name == "classical_op":
                self._execute_classical_op(op["classical_op"], classical_memory)
                pc += 1
                continue
            else:
                raise UnsupportedGateError(f"Unsupported gate operation: {name}")

            # Apply per-gate noise (stochastic Kraus trajectory)
            if name not in ["measure", "delay", "classical_op", "barrier"]:
                channel = noise_model.get_noise_for(name, qubits)
                if channel is not None:
                    state = channel.apply_to_statevector(state, qubits, num_qubits, rng)

            pc += 1

        return state, classical_memory

    @staticmethod
    def _extract_measured_qubits(circuit: QuantumCircuit) -> list:
        measured = []
        for op in circuit.operations:
            if op["name"] == "measure":
                measured.extend(op["qubits"])
        return sorted(set(measured))

    @staticmethod
    def _apply_readout_noise(bitstring: str, flip_prob: float, rng) -> str:
        bits = list(bitstring)
        for i, b in enumerate(bits):
            if rng.random() < flip_prob:
                bits[i] = "0" if b == "1" else "1"
        return "".join(bits)

    @staticmethod
    def _measure_and_collapse(statevector: np.ndarray, qubits: list, num_qubits: int, rng) -> tuple[str, np.ndarray]:
        """
        Measure the given qubits, collapse the state, and return (bitstring, collapsed_state).
        Vectorized O(2^N) marginal calculation using tensor axis summation.
        """
        if not qubits:
            return "", statevector

        # Little-endian reshape: axis for logical qubit q is (num_qubits - 1 - q).
        probs_tensor = (np.abs(statevector) ** 2).reshape([2] * num_qubits)
        measured_axes = [num_qubits - 1 - q for q in qubits]
        unmeasured_axes = tuple(ax for ax in range(num_qubits) if ax not in measured_axes)
        if unmeasured_axes:
            marg = probs_tensor.sum(axis=unmeasured_axes)
            remaining = [ax for ax in range(num_qubits) if ax not in unmeasured_axes]
            perm = [remaining.index(ax) for ax in measured_axes]
            marg = np.transpose(marg, perm)
        else:
            marg = np.transpose(probs_tensor, measured_axes)

        # Reverse measured axes so outcome index bit i corresponds to qubits[i] (LSB-first).
        prob_vals = np.transpose(marg, tuple(reversed(range(len(qubits))))).reshape(-1)
        total = float(prob_vals.sum())
        if total > 0:
            prob_vals = prob_vals / total
        sampled_outcome = int(rng.choice(len(prob_vals), p=prob_vals))

        # Collapse state onto the sampled outcome subspace via tensor slicing.
        collapsed_t = np.zeros_like(statevector).reshape([2] * num_qubits)
        live_t = statevector.reshape([2] * num_qubits)
        slicer: list = [slice(None)] * num_qubits
        for i, q in enumerate(qubits):
            slicer[num_qubits - 1 - q] = (sampled_outcome >> i) & 1
        idx = tuple(slicer)
        collapsed_t[idx] = live_t[idx]
        collapsed = collapsed_t.reshape(-1)
        norm = float(np.linalg.norm(collapsed))
        if norm > 0:
            collapsed = collapsed / norm

        bitstring = format(sampled_outcome, f"0{len(qubits)}b")[::-1]  # maintain ascending qubits order
        return bitstring, collapsed


class DensityMatrixSimulator:
    """Exact density matrix simulator for small qubit counts (n <= 8)."""

    _CX = np.array(
        [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 0, 1], [0, 0, 1, 0]],
        dtype=complex,
    )
    _CZ = np.diag([1, 1, 1, -1]).astype(complex)
    _SWAP = np.array(
        [[1, 0, 0, 0], [0, 0, 1, 0], [0, 1, 0, 0], [0, 0, 0, 1]],
        dtype=complex,
    )

    def __init__(self, max_qubits: int = 8):
        self.max_qubits = max_qubits
        self._sv_sim = Simulator()

    def _two_qubit_matrix(self, name: str, params: list) -> np.ndarray:
        if name == "cx":
            return self._CX
        if name == "cz":
            return self._CZ
        if name == "swap":
            return self._SWAP
        if name == "cp":
            lam = float(resolve_param(params[0]))
            return np.diag([1, 1, 1, np.exp(1j * lam)]).astype(complex)
        if name == "rzz":
            theta = float(resolve_param(params[0]))
            e_m = np.exp(-1j * theta / 2)
            e_p = np.exp(1j * theta / 2)
            return np.diag([e_m, e_p, e_p, e_m]).astype(complex)
        if name == "rxx":
            theta = float(resolve_param(params[0]))
            h2 = np.kron(self._sv_sim.H, self._sv_sim.H)
            return h2 @ self._two_qubit_matrix("rzz", [theta]) @ h2
        raise UnsupportedGateError(f"Unsupported 2q gate for density matrix: {name}")

    @staticmethod
    def _apply_unitary(rho: np.ndarray, u: np.ndarray, qubits: list[int], n: int) -> np.ndarray:
        k = len(qubits)
        d = 2 ** k
        ka = [n - 1 - q for q in qubits]
        ba = [n + a for a in ka]
        rho_t = np.moveaxis(rho.reshape([2] * (2 * n)), ka + ba, list(range(2 * k)))
        rho_loc = rho_t.reshape(d, d, -1)
        out_loc = np.einsum("ai,ijr,bj->abr", u, rho_loc, u.conj())
        out_t = out_loc.reshape((2,) * (2 * k) + (2,) * (2 * (n - k)))
        return np.moveaxis(out_t, list(range(2 * k)), ka + ba).reshape(2 ** n, 2 ** n)

    @staticmethod
    def _apply_channel(rho: np.ndarray, channel, qubits: list[int], n: int) -> np.ndarray:
        if channel.num_qubits == 1 and len(qubits) > 1:
            for q in qubits:
                rho = DensityMatrixSimulator._apply_channel(rho, channel, [q], n)
            return rho
        k = len(qubits)
        d = 2 ** k
        ka = [n - 1 - q for q in qubits]
        ba = [n + a for a in ka]
        rho_t = np.moveaxis(rho.reshape([2] * (2 * n)), ka + ba, list(range(2 * k)))
        rho_loc = rho_t.reshape(d, d, -1)
        superop = channel.superoperator()
        out_loc = (superop @ rho_loc.reshape(d * d, -1)).reshape(
            (2,) * (2 * k) + (2,) * (2 * (n - k))
        )
        return np.moveaxis(out_loc, list(range(2 * k)), ka + ba).reshape(2 ** n, 2 ** n)

    def simulate_density_matrix(
        self,
        circuit: QuantumCircuit,
        noise_model=None,
    ) -> np.ndarray:
        """Evolve density matrix ρ from |0…0⟩⟨0…0| through unitary gates and Kraus noise."""
        circuit = circuit.lowered()
        if noise_model is not None and noise_model.has_noise():
            from qvm.decomposer import decompose_three_qubit_gates
            circuit = decompose_three_qubit_gates(circuit)
        n = circuit.num_qubits
        if n > self.max_qubits:
            raise QVMResourceLimitError(
                f"n={n} exceeds DensityMatrixSimulator limit {self.max_qubits}"
            )
        # Reject classical branching / control flow up front
        for op in circuit.operations:
            if op.get("condition") or op["name"] in ("jump", "classical_op", "label"):
                raise UnsupportedGateError(
                    "Dynamic control flow is not supported in DensityMatrixSimulator."
                )

        last_quantum_idx = -1
        for i, op in enumerate(circuit.operations):
            if op["name"] not in ("barrier", "delay", "measure"):
                last_quantum_idx = i

        dim = 2 ** n
        rho = np.zeros((dim, dim), dtype=complex)
        rho[0, 0] = 1.0
        p0 = np.array([[1.0, 0.0], [0.0, 0.0]], dtype=complex)
        p1 = np.array([[0.0, 0.0], [0.0, 1.0]], dtype=complex)

        for idx, op in enumerate(circuit.operations):
            name, qubits, params = op["name"], op["qubits"], op["params"]
            if name in ("barrier", "delay"):
                continue
            if name == "measure":
                # Unconditioned mid-circuit measurement followed by quantum ops causes
                # exact projective dephasing: rho -> sum_b P_b rho P_b.
                if idx < last_quantum_idx:
                    for q in qubits:
                        rho = (
                            self._apply_unitary(rho, p0, [q], n)
                            + self._apply_unitary(rho, p1, [q], n)
                        )
                continue

            if name in [
                "h", "x", "y", "z", "rx", "ry", "rz", "p", "id",
                "sx", "sxdg", "s", "sdg", "t", "tdg",
            ]:
                u = self._sv_sim._get_gate_matrix(name, params)
                rho = self._apply_unitary(rho, u, qubits, n)
            elif name in ["cx", "cz", "swap", "rzz", "rxx", "cp"]:
                u = self._two_qubit_matrix(name, params)
                rho = self._apply_unitary(rho, u, qubits, n)
            elif name in ["ccx", "toffoli"]:
                c1, c2, t = qubits
                ccx = np.eye(8, dtype=complex)
                ccx[6, 6] = 0
                ccx[7, 7] = 0
                ccx[6, 7] = 1
                ccx[7, 6] = 1
                rho = self._apply_unitary(rho, ccx, [c1, c2, t], n)
            else:
                raise UnsupportedGateError(f"Unsupported gate operation: {name}")

            if noise_model is not None:
                ch = noise_model.get_noise_for(name, qubits)
                if ch is not None:
                    rho = self._apply_channel(rho, ch, qubits, n)
        return rho

    @staticmethod
    def get_probabilities(
        rho: np.ndarray,
        noise_model=None,
        num_qubits: int | None = None,
    ) -> np.ndarray:
        """Extract basis probabilities from ρ, optionally applying readout confusion matrices."""
        probs = np.real(np.diag(rho)).copy()
        probs = np.clip(probs, 0.0, None)
        p_sum = probs.sum()
        if p_sum > 0:
            probs /= p_sum

        if noise_model is not None and num_qubits is not None and noise_model._readout_errors:
            p_t = probs.reshape([2] * num_qubits)
            for q in range(num_qubits):
                cm = noise_model.get_readout_error(q)
                if cm is not None:
                    ax = num_qubits - 1 - q
                    p_t = np.moveaxis(np.tensordot(cm.T, p_t, axes=([1], [ax])), 0, ax)
            probs = p_t.reshape(-1)
            probs = np.clip(probs, 0.0, None)
            p_sum = probs.sum()
            if p_sum > 0:
                probs /= p_sum
        return probs

    def expectation_value(
        self,
        circuit: QuantumCircuit,
        observable,
        noise_model=None,
        include_readout: bool = False,
    ) -> float:
        """Compute Tr(H ρ), optionally incorporating readout confusion matrices."""
        rho = self.simulate_density_matrix(circuit, noise_model=noise_model)
        n = circuit.num_qubits
        if not include_readout or noise_model is None or not noise_model._readout_errors:
            H_mat = observable.to_matrix(n)
            return float(np.real(np.trace(H_mat @ rho)))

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

        h_mat = self._sv_sim.H
        sdg_mat = self._sv_sim.S.conj().T
        for rot_ops, terms in groups.items():
            rho_rot = rho
            for q, pauli in rot_ops:
                if pauli == "X":
                    rho_rot = self._apply_unitary(rho_rot, h_mat, [q], n)
                elif pauli == "Y":
                    rho_rot = self._apply_unitary(rho_rot, sdg_mat, [q], n)
                    rho_rot = self._apply_unitary(rho_rot, h_mat, [q], n)
            probs = self.get_probabilities(rho_rot, noise_model=noise_model, num_qubits=n)
            indices = np.arange(len(probs))
            for term in terms:
                eig = np.ones(len(probs), dtype=float)
                for i, pauli_char in enumerate(term.pauli_string):
                    if pauli_char in ("X", "Y", "Z"):
                        q = n - 1 - i
                        bits = (indices >> q) & 1
                        eig *= np.where(bits == 1, -1.0, 1.0)
                total += float(term.coeff) * float(np.dot(probs, eig))
        return float(total)

    def sample(
        self,
        circuit: QuantumCircuit,
        shots: int = 1024,
        seed: int | None = None,
        noise_model=None,
    ) -> dict:
        """Draw shot counts from the noisy density matrix probabilities."""
        if shots <= 0:
            raise ValueError("shots must be a positive integer")
        n = circuit.num_qubits
        rho = self.simulate_density_matrix(circuit, noise_model=noise_model)
        probs = self.get_probabilities(rho, noise_model=noise_model, num_qubits=n)

        measured_qubits = Simulator._extract_measured_qubits(circuit)
        if not measured_qubits:
            measured_qubits = list(range(n))

        rng = np.random.default_rng(seed)
        outcomes = rng.choice(len(probs), size=shots, p=probs)
        counts: dict[str, int] = {}
        for outcome in outcomes:
            bitstring = format(outcome, f"0{n}b")
            measured_bits = "".join(bitstring[n - 1 - q] for q in measured_qubits)
            counts[measured_bits] = counts.get(measured_bits, 0) + 1
        return counts
