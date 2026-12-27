# src/qvm/transpiler.py

"""
Transpiler for mapping logical quantum circuits to physical hardware architectures.

Strategies:
- greedy (default): legacy BFS routing with swap-back restoration to preserve logical mapping.
- sabre: lightweight SABRE-inspired heuristic with lookahead; optional mapping restoration.
- fsabre: static noise-adaptive SABRE + Dijkstra on -ln(1 - err) edge weights.
- risk_fsabre: calibration-drift-robust SABRE routing on mu + kappa*sigma*sqrt(dt).
- zne_aware: layout & routing co-design minimizing predicted Post-ZNE MSE (gate saturation + readout variance).
"""

from collections import deque
import heapq
import itertools
import math
from typing import Dict, List, Optional, Tuple

from qvm.ir import QuantumCircuit
from qvm.architecture import TargetArchitecture, get_linear_architecture
from qvm.decomposer import decompose_three_qubit_gates
from qvm.parser import QASMParser


class Transpiler:
    def __init__(
        self,
        target_architecture: TargetArchitecture,
        strategy: str = "greedy",
        restore_mapping: bool = True,
        *,
        noise_model=None,
        risk_kappa: float = 2.0,
        staleness_hours: float = 1.0,
        swap_cx_equiv: float = 3.0,
        optimize_layout: bool = False,
        expand_swaps: bool = False,
        observable=None,
        zne_scales: Tuple[float, ...] = (1.0, 2.0, 3.0),
        shots: int = 4000,
    ):
        self.architecture = target_architecture
        self.strategy = strategy
        self.restore_mapping = restore_mapping
        self.noise_model = noise_model
        self.risk_kappa = float(risk_kappa)
        self.staleness_hours = float(staleness_hours)
        self.swap_cx_equiv = float(swap_cx_equiv)
        self.optimize_layout = bool(optimize_layout)
        self.expand_swaps = bool(expand_swaps)
        self.observable = observable
        self.zne_scales = tuple(float(s) for s in zne_scales)
        self.shots = int(shots)
        self._distance_cache = {}
        self.last_initial_layout: Optional[Dict[int, int]] = None
        self.last_final_layout: Optional[Dict[int, int]] = None
        self.last_zne_mse_score: Optional[float] = None

    # Public API --------------------------------------------------
    def transpile(self, logical_circuit: QuantumCircuit) -> QuantumCircuit:
        if logical_circuit.num_qubits > self.architecture.num_qubits:
            raise ValueError("Logical circuit has more qubits than the target architecture.")
        # Couplers only connect pairs: break Toffolis / multi-controlled macros into 1- and
        # 2-qubit gates first, so routing places every gate on a real link (BL-015).
        logical_circuit = decompose_three_qubit_gates(logical_circuit)
        if self.strategy == "sabre":
            phys_qc = self._transpile_sabre(logical_circuit)
        elif self.strategy in ("fsabre", "risk_fsabre"):
            phys_qc = self._transpile_fidelity(
                logical_circuit,
                risk_kappa=0.0 if self.strategy == "fsabre" else self.risk_kappa,
                staleness_hours=0.0 if self.strategy == "fsabre" else self.staleness_hours,
                optimize_layout=self.optimize_layout,
            )
        elif self.strategy == "zne_aware":
            phys_qc = self._transpile_zne_aware(logical_circuit)
        elif self.strategy == "greedy":
            phys_qc = self._transpile_greedy(logical_circuit)
        else:
            raise ValueError(
                f"Unknown routing strategy '{self.strategy}'. Choose from "
                "'greedy', 'sabre', 'fsabre', 'risk_fsabre', 'zne_aware'."
            )

        if self.expand_swaps:
            phys_qc = self._expand_swaps_to_cx(phys_qc)
        return phys_qc

    # Greedy (legacy) --------------------------------------------
    def _transpile_greedy(self, logical_circuit: QuantumCircuit) -> QuantumCircuit:
        n_phys = self.architecture.num_qubits
        physical_circuit = QuantumCircuit(n_phys)
        physical_circuit.classical_registers = dict(logical_circuit.classical_registers)
        qubit_map = {i: i for i in range(n_phys)}
        inverse_map = {i: i for i in range(n_phys)}
        self.last_initial_layout = {i: i for i in range(logical_circuit.num_qubits)}

        for op in logical_circuit.operations:
            name, logical_qubits, params = op["name"], op["qubits"], op["params"]
            phys_qubits = [qubit_map[q] for q in logical_qubits]

            if len(logical_qubits) <= 1:
                physical_circuit.add_operation(
                    name,
                    phys_qubits,
                    params,
                    condition=op.get("condition"),
                    target_bit=op.get("target_bit"),
                    duration=op.get("duration"),
                    label=op.get("label"),
                    jump_to=op.get("jump_to"),
                    classical_op=op.get("classical_op"),
                )
                continue

            if len(logical_qubits) == 2:
                p1, p2 = phys_qubits
                if self.architecture.is_connected(p1, p2):
                    physical_circuit.add_operation(name, phys_qubits, params, condition=op.get("condition"))
                    continue

                path = self._bfs_shortest_path(p1, p2)
                if not path or len(path) < 2:
                    raise RuntimeError(f"No path between qubits {p1} and {p2}")

                swap_pairs = []
                for i in range(len(path) - 2):
                    s1, s2 = path[i], path[i + 1]
                    swap_pairs.append((s1, s2))
                    physical_circuit.add_operation("swap", [s1, s2], [])
                    self._swap_update_maps(s1, s2, qubit_map, inverse_map)

                physical_circuit.add_operation(name, [path[-2], path[-1]], params, condition=op.get("condition"))

                for s1, s2 in reversed(swap_pairs):
                    physical_circuit.add_operation("swap", [s1, s2], [])
                    self._swap_update_maps(s1, s2, qubit_map, inverse_map)
                continue

            physical_circuit.add_operation(name, phys_qubits, params, condition=op.get("condition"))

        self.last_final_layout = {i: qubit_map[i] for i in range(logical_circuit.num_qubits)}
        return physical_circuit

    @staticmethod
    def _split_trailing_measures(ops: List[dict]) -> Tuple[List[dict], List[dict]]:
        """Separate contiguous terminal measurement ops so restore_mapping precedes them."""
        cut = len(ops)
        while cut > 0 and ops[cut - 1]["name"] == "measure":
            cut -= 1
        return ops[:cut], ops[cut:]

    # SABRE-inspired ---------------------------------------------
    def _transpile_sabre(self, logical_circuit: QuantumCircuit) -> QuantumCircuit:
        n_phys = self.architecture.num_qubits
        physical_circuit = QuantumCircuit(n_phys)
        physical_circuit.classical_registers = dict(logical_circuit.classical_registers)
        qubit_map = {i: i for i in range(n_phys)}
        inverse_map = {i: i for i in range(n_phys)}
        self.last_initial_layout = {i: i for i in range(logical_circuit.num_qubits)}

        ops, trailing_measures = self._split_trailing_measures(list(logical_circuit.operations))
        op_index = 0
        ready: List[Tuple[int, dict]] = []

        def enqueue_ready(start_idx: int) -> int:
            """Push next two-qubit gate into ready list; emit intervening <=1q ops immediately."""
            for j in range(start_idx, len(ops)):
                op = ops[j]
                if len(op["qubits"]) == 2:
                    ready.append((j, op))
                    return j + 1
                else:
                    phys = [qubit_map[q] for q in op["qubits"]]
                    physical_circuit.add_operation(
                        op["name"],
                        phys,
                        op["params"],
                        condition=op.get("condition"),
                        target_bit=op.get("target_bit"),
                        duration=op.get("duration"),
                        label=op.get("label"),
                        jump_to=op.get("jump_to"),
                        classical_op=op.get("classical_op"),
                    )
            return len(ops)

        def lookahead_window(current_ready: List[Tuple[int, dict]], next_idx: int) -> List[Tuple[int, dict]]:
            window = list(current_ready)
            for j in range(next_idx, len(ops)):
                if len(ops[j]["qubits"]) == 2:
                    window.append((j, ops[j]))
                    if len(window) >= 3:
                        break
            return window[:3]

        op_index = enqueue_ready(0)
        decay = 0.6
        decay_q = [1.0] * n_phys
        swaps_since_gate = 0
        max_stagnation_swaps = 4 * n_phys

        while ready:
            _, op = ready[0]
            q1_log, q2_log = op["qubits"]
            p1, p2 = qubit_map[q1_log], qubit_map[q2_log]

            if self.architecture.is_connected(p1, p2):
                physical_circuit.add_operation(op["name"], [p1, p2], op["params"], condition=op.get("condition"))
                ready.pop(0)
                decay_q = [1.0] * n_phys
                swaps_since_gate = 0
                op_index = enqueue_ready(op_index)
                continue

            if swaps_since_gate >= max_stagnation_swaps:
                path = self._bfs_shortest_path(p1, p2)
                if not path or len(path) < 2:
                    raise RuntimeError(f"No path between qubits {p1} and {p2}")
                for i in range(len(path) - 2):
                    s1, s2 = path[i], path[i + 1]
                    physical_circuit.add_operation("swap", [s1, s2], [])
                    self._swap_update_maps(s1, s2, qubit_map, inverse_map)
                physical_circuit.add_operation(
                    op["name"], [path[-2], path[-1]], op["params"], condition=op.get("condition")
                )
                ready.pop(0)
                decay_q = [1.0] * n_phys
                swaps_since_gate = 0
                op_index = enqueue_ready(op_index)
                continue

            window = lookahead_window(ready, op_index)
            best_swap = None
            best_cost = math.inf
            for s1, s2 in sorted(self.architecture.connectivity):
                if s1 not in (p1, p2) and s2 not in (p1, p2):
                    continue
                self._swap_update_maps(s1, s2, qubit_map, inverse_map)
                cost = max(decay_q[s1], decay_q[s2]) * self._heuristic_cost(window, qubit_map, decay)
                if cost < best_cost:
                    best_cost = cost
                    best_swap = (s1, s2)
                self._swap_update_maps(s1, s2, qubit_map, inverse_map)  # revert

            if best_swap is None:
                raise RuntimeError("No swap candidate found; architecture may be disconnected.")

            s1, s2 = best_swap
            physical_circuit.add_operation("swap", [s1, s2], [])
            self._swap_update_maps(s1, s2, qubit_map, inverse_map)
            decay_q[s1] += 0.001
            decay_q[s2] += 0.001
            swaps_since_gate += 1

        if self.restore_mapping:
            self._restore_identity_mapping(physical_circuit, qubit_map, inverse_map)

        for op in trailing_measures:
            phys = [qubit_map[q] for q in op["qubits"]]
            physical_circuit.add_operation(
                op["name"],
                phys,
                op["params"],
                condition=op.get("condition"),
                target_bit=op.get("target_bit"),
            )

        self.last_final_layout = {i: qubit_map[i] for i in range(logical_circuit.num_qubits)}
        return physical_circuit

    # Fidelity-weighted / Risk-FSABRE ----------------------------
    def _resolve_edge_errors(
        self,
        risk_kappa: float = 0.0,
        staleness_hours: float = 1.0,
    ) -> Dict[Tuple[int, int], float]:
        edges = sorted(self.architecture.connectivity)
        resolved: Dict[Tuple[int, int], float] = {}
        has_arch_edges = bool(self.architecture.edge_errors)
        for edge in edges:
            if has_arch_edges or self.noise_model is None:
                resolved[edge] = self.architecture.effective_edge_error(
                    edge[0],
                    edge[1],
                    risk_kappa=risk_kappa,
                    staleness_hours=staleness_hours,
                )
            else:
                mu = self.noise_model.get_error_rate("cx", list(edge))
                if mu <= 0.0:
                    mu = 0.01
                sigma = self.architecture.edge_error_stds.get(edge, 0.0)
                eff = mu + risk_kappa * sigma * math.sqrt(max(0.0, staleness_hours))
                resolved[edge] = float(min(0.99, max(1e-9, eff)))
        return resolved

    @staticmethod
    def _edge_weight(err: float) -> float:
        err_clamped = min(max(err, 1e-9), 0.999999)
        return -math.log(1.0 - err_clamped)

    def _dijkstra_fidelity_path(
        self,
        edge_errors: Dict[Tuple[int, int], float],
        start: int,
        goal: int,
        exclude_edge: Optional[Tuple[int, int]] = None,
    ) -> Tuple[List[int], float]:
        if start == goal:
            return [start], 0.0
        n_phys = self.architecture.num_qubits
        adj: Dict[int, List[Tuple[int, float]]] = {i: [] for i in range(n_phys)}
        for edge, err in edge_errors.items():
            norm_e = (min(edge[0], edge[1]), max(edge[0], edge[1]))
            if exclude_edge is not None and norm_e == exclude_edge:
                continue
            w = self._edge_weight(err)
            adj[edge[0]].append((edge[1], w))
            adj[edge[1]].append((edge[0], w))

        dist = {i: math.inf for i in range(n_phys)}
        parent: Dict[int, Optional[int]] = {i: None for i in range(n_phys)}
        dist[start] = 0.0
        pq: List[Tuple[float, int]] = [(0.0, start)]
        while pq:
            d, u = heapq.heappop(pq)
            if d > dist[u]:
                continue
            if u == goal:
                break
            for v, w in adj[u]:
                nd = d + w
                if nd < dist[v]:
                    dist[v] = nd
                    parent[v] = u
                    heapq.heappush(pq, (nd, v))

        if dist[goal] == math.inf:
            return [], math.inf
        path = []
        cur: Optional[int] = goal
        while cur is not None:
            path.append(cur)
            cur = parent[cur]
        path.reverse()
        return path, dist[goal]

    def _all_pairs_fidelity_distance(
        self,
        edge_errors: Dict[Tuple[int, int], float],
    ) -> Dict[Tuple[int, int], float]:
        n_phys = self.architecture.num_qubits
        dists: Dict[Tuple[int, int], float] = {}
        for u in range(n_phys):
            for v in range(u, n_phys):
                if u == v:
                    dists[(u, v)] = 0.0
                else:
                    _, d = self._dijkstra_fidelity_path(edge_errors, u, v)
                    dists[(u, v)] = d
                    dists[(v, u)] = d
        return dists

    def _candidate_layouts(
        self,
        logical_circuit: QuantumCircuit,
        edge_errors: Dict[Tuple[int, int], float],
        max_candidates: int = 60,
    ) -> List[Dict[int, int]]:
        n_log = logical_circuit.num_qubits
        n_phys = self.architecture.num_qubits
        identity = {i: i for i in range(n_log)}
        if n_phys <= 5:
            perms = list(itertools.permutations(range(n_phys), n_log))
            if len(perms) <= max_candidates:
                return [{l: p[l] for l in range(n_log)} for p in perms]

        # Connected-subgraph / low-error BFS ordering for larger architectures
        layouts: List[Dict[int, int]] = [identity]
        seen = {tuple(range(n_log))}
        adj: Dict[int, List[int]] = {i: [] for i in range(n_phys)}
        for u, v in sorted(self.architecture.connectivity):
            adj[u].append(v)
            adj[v].append(u)
        for u in adj:
            adj[u].sort(key=lambda nb: edge_errors.get((min(u, nb), max(u, nb)), 0.01))

        for start in range(n_phys):
            order: List[int] = []
            queue = deque([start])
            visited = {start}
            while queue and len(order) < n_log:
                cur = queue.popleft()
                order.append(cur)
                for nb in adj[cur]:
                    if nb not in visited:
                        visited.add(nb)
                        queue.append(nb)
            if len(order) == n_log:
                key = tuple(order)
                if key not in seen:
                    seen.add(key)
                    layouts.append({l: order[l] for l in range(n_log)})
                rev_key = tuple(reversed(order))
                if rev_key not in seen and len(layouts) < max_candidates:
                    seen.add(rev_key)
                    layouts.append({l: rev_key[l] for l in range(n_log)})
            if len(layouts) >= max_candidates:
                break
        return layouts

    def _ranked_fidelity_layouts(
        self,
        logical_circuit: QuantumCircuit,
        edge_errors: Dict[Tuple[int, int], float],
        fid_dists: Dict[Tuple[int, int], float],
        top_k: int = 6,
    ) -> List[Dict[int, int]]:
        n_log = logical_circuit.num_qubits
        identity = {i: i for i in range(n_log)}
        two_q_pairs = [
            tuple(op["qubits"]) for op in logical_circuit.operations if len(op["qubits"]) == 2
        ]
        if not two_q_pairs:
            return [identity]

        scored: List[Tuple[float, Dict[int, int]]] = []
        for layout in self._candidate_layouts(logical_circuit, edge_errors):
            score = 0.0
            for q0, q1 in two_q_pairs:
                p0, p1 = layout[q0], layout[q1]
                if self.architecture.is_connected(p0, p1):
                    direct_w = self._edge_weight(edge_errors[(min(p0, p1), max(p0, p1))])
                    alt_path, _ = self._dijkstra_fidelity_path(
                        edge_errors, p0, p1, exclude_edge=(min(p0, p1), max(p0, p1))
                    )
                    if alt_path and len(alt_path) >= 3:
                        swaps_w = sum(
                            self._edge_weight(edge_errors[(min(alt_path[i], alt_path[i + 1]), max(alt_path[i], alt_path[i + 1]))])
                            for i in range(len(alt_path) - 2)
                        )
                        final_w = self._edge_weight(edge_errors[(min(alt_path[-2], alt_path[-1]), max(alt_path[-2], alt_path[-1]))])
                        score += min(direct_w, self.swap_cx_equiv * swaps_w + final_w)
                    else:
                        score += direct_w
                else:
                    score += self.swap_cx_equiv * fid_dists[(p0, p1)]
            scored.append((score, layout))

        scored.sort(key=lambda item: item[0])
        top = [lay for _, lay in scored[:top_k]]
        if identity not in top:
            top.append(identity)
        return top

    def _routed_log_infidelity(
        self,
        phys_qc: QuantumCircuit,
        edge_errors: Dict[Tuple[int, int], float],
    ) -> float:
        total = 0.0
        for op in phys_qc.operations:
            name, qubits = op["name"], op["qubits"]
            if name in ("barrier", "delay", "measure", "label", "jump", "classical_op"):
                continue
            if name == "swap":
                e = edge_errors.get((min(qubits[0], qubits[1]), max(qubits[0], qubits[1])), 0.01)
                total += self.swap_cx_equiv * self._edge_weight(e)
            elif len(qubits) == 2:
                e = edge_errors.get((min(qubits[0], qubits[1]), max(qubits[0], qubits[1])), 0.01)
                total += self._edge_weight(e)
        return total

    def _transpile_fidelity(
        self,
        logical_circuit: QuantumCircuit,
        *,
        risk_kappa: float,
        staleness_hours: float,
        optimize_layout: bool,
        initial_layout: Optional[Dict[int, int]] = None,
        allow_direct_bypass: bool = True,
    ) -> QuantumCircuit:
        n_phys = self.architecture.num_qubits
        n_log = logical_circuit.num_qubits
        edge_errors = self._resolve_edge_errors(
            risk_kappa=risk_kappa,
            staleness_hours=staleness_hours,
        )
        fid_dists = self._all_pairs_fidelity_distance(edge_errors)

        if initial_layout is None and optimize_layout:
            candidates = self._ranked_fidelity_layouts(logical_circuit, edge_errors, fid_dists, top_k=6)
            best_cost = math.inf
            best_qc: Optional[QuantumCircuit] = None
            best_init: Optional[Dict[int, int]] = None
            best_final: Optional[Dict[int, int]] = None
            for cand_lay in candidates:
                cand_qc = self._transpile_fidelity(
                    logical_circuit,
                    risk_kappa=risk_kappa,
                    staleness_hours=staleness_hours,
                    optimize_layout=False,
                    initial_layout=cand_lay,
                    allow_direct_bypass=allow_direct_bypass,
                )
                cost = self._routed_log_infidelity(cand_qc, edge_errors)
                if cost < best_cost - 1e-12:
                    best_cost = cost
                    best_qc = cand_qc
                    best_init = dict(self.last_initial_layout or cand_lay)
                    best_final = dict(self.last_final_layout or cand_lay)
            assert best_qc is not None
            self.last_initial_layout = best_init
            self.last_final_layout = best_final
            return best_qc

        chosen_init = dict(initial_layout) if initial_layout is not None else {i: i for i in range(n_log)}

        qubit_map = dict(chosen_init)
        used = set(qubit_map.values())
        free = [p for p in range(n_phys) if p not in used]
        for l in range(n_phys):
            if l not in qubit_map:
                qubit_map[l] = free.pop(0)
        inverse_map = {v: k for k, v in qubit_map.items()}
        self.last_initial_layout = {i: qubit_map[i] for i in range(n_log)}

        physical_circuit = QuantumCircuit(n_phys)
        physical_circuit.classical_registers = dict(logical_circuit.classical_registers)

        def edge_w(u: int, v: int) -> float:
            return self._edge_weight(edge_errors[(min(u, v), max(u, v))])

        def should_bypass_direct(p1: int, p2: int) -> Optional[List[int]]:
            if not allow_direct_bypass or not self.architecture.is_connected(p1, p2):
                return None
            direct_w = edge_w(p1, p2)
            alt_path, _ = self._dijkstra_fidelity_path(
                edge_errors, p1, p2, exclude_edge=(min(p1, p2), max(p1, p2))
            )
            if alt_path and len(alt_path) >= 3:
                swaps_w = sum(edge_w(alt_path[i], alt_path[i + 1]) for i in range(len(alt_path) - 2))
                final_w = edge_w(alt_path[-2], alt_path[-1])
                detour_w = self.swap_cx_equiv * swaps_w + final_w
                if self.restore_mapping:
                    detour_w += self.swap_cx_equiv * swaps_w
                if detour_w + 1e-12 < direct_w:
                    return alt_path
            return None

        ops, trailing_measures = self._split_trailing_measures(list(logical_circuit.operations))
        ready: List[Tuple[int, dict]] = []

        def enqueue_ready(start_idx: int) -> int:
            for j in range(start_idx, len(ops)):
                op = ops[j]
                if len(op["qubits"]) == 2:
                    ready.append((j, op))
                    return j + 1
                else:
                    phys = [qubit_map[q] for q in op["qubits"]]
                    physical_circuit.add_operation(
                        op["name"],
                        phys,
                        op["params"],
                        condition=op.get("condition"),
                        target_bit=op.get("target_bit"),
                        duration=op.get("duration"),
                        label=op.get("label"),
                        jump_to=op.get("jump_to"),
                        classical_op=op.get("classical_op"),
                    )
            return len(ops)

        def lookahead_window(current_ready: List[Tuple[int, dict]], next_idx: int) -> List[Tuple[int, dict]]:
            window = list(current_ready)
            for j in range(next_idx, len(ops)):
                if len(ops[j]["qubits"]) == 2:
                    window.append((j, ops[j]))
                    if len(window) >= 3:
                        break
            return window[:3]

        op_index = enqueue_ready(0)
        decay = 0.6
        decay_q = [1.0] * n_phys
        swaps_since_gate = 0
        max_stagnation_swaps = 4 * n_phys

        while ready:
            _, op = ready[0]
            q1_log, q2_log = op["qubits"]
            p1, p2 = qubit_map[q1_log], qubit_map[q2_log]

            if self.architecture.is_connected(p1, p2):
                bypass = should_bypass_direct(p1, p2)
                if bypass is None:
                    physical_circuit.add_operation(op["name"], [p1, p2], op["params"], condition=op.get("condition"))
                else:
                    swap_pairs = []
                    for i in range(len(bypass) - 2):
                        s1, s2 = bypass[i], bypass[i + 1]
                        swap_pairs.append((s1, s2))
                        physical_circuit.add_operation("swap", [s1, s2], [])
                        self._swap_update_maps(s1, s2, qubit_map, inverse_map)
                    physical_circuit.add_operation(
                        op["name"], [bypass[-2], bypass[-1]], op["params"], condition=op.get("condition")
                    )
                    if self.restore_mapping:
                        for s1, s2 in reversed(swap_pairs):
                            physical_circuit.add_operation("swap", [s1, s2], [])
                            self._swap_update_maps(s1, s2, qubit_map, inverse_map)
                ready.pop(0)
                decay_q = [1.0] * n_phys
                swaps_since_gate = 0
                op_index = enqueue_ready(op_index)
                continue

            if swaps_since_gate >= max_stagnation_swaps:
                path, _ = self._dijkstra_fidelity_path(edge_errors, p1, p2)
                if not path or len(path) < 2:
                    raise RuntimeError(f"No path between qubits {p1} and {p2}")
                for i in range(len(path) - 2):
                    s1, s2 = path[i], path[i + 1]
                    physical_circuit.add_operation("swap", [s1, s2], [])
                    self._swap_update_maps(s1, s2, qubit_map, inverse_map)
                physical_circuit.add_operation(
                    op["name"], [path[-2], path[-1]], op["params"], condition=op.get("condition")
                )
                ready.pop(0)
                decay_q = [1.0] * n_phys
                swaps_since_gate = 0
                op_index = enqueue_ready(op_index)
                continue

            window = lookahead_window(ready, op_index)
            best_swap = None
            best_cost = math.inf
            for s1, s2 in sorted(self.architecture.connectivity):
                if s1 not in (p1, p2) and s2 not in (p1, p2):
                    continue
                self._swap_update_maps(s1, s2, qubit_map, inverse_map)
                heur = self.swap_cx_equiv * edge_w(s1, s2)
                for idx_w, (_, r_op) in enumerate(window):
                    rq1, rq2 = r_op["qubits"]
                    rp1, rp2 = qubit_map[rq1], qubit_map[rq2]
                    heur += (decay ** idx_w) * (self.swap_cx_equiv * fid_dists[(rp1, rp2)])
                heur *= max(decay_q[s1], decay_q[s2])
                if heur < best_cost:
                    best_cost = heur
                    best_swap = (s1, s2)
                self._swap_update_maps(s1, s2, qubit_map, inverse_map)

            if best_swap is None:
                raise RuntimeError("No swap candidate found; architecture may be disconnected.")
            s1, s2 = best_swap
            physical_circuit.add_operation("swap", [s1, s2], [])
            self._swap_update_maps(s1, s2, qubit_map, inverse_map)
            decay_q[s1] += 0.001
            decay_q[s2] += 0.001
            swaps_since_gate += 1

        if self.restore_mapping:
            self._restore_identity_mapping(physical_circuit, qubit_map, inverse_map)

        for op in trailing_measures:
            phys = [qubit_map[q] for q in op["qubits"]]
            physical_circuit.add_operation(
                op["name"],
                phys,
                op["params"],
                condition=op.get("condition"),
                target_bit=op.get("target_bit"),
            )

        self.last_final_layout = {i: qubit_map[i] for i in range(n_log)}
        return physical_circuit

    # Post-ZNE MSE Co-Design Routing & Layout --------------------
    def _active_observable_logical_qubits(self, n_log: int) -> List[int]:
        if self.observable is None or not getattr(self.observable, "terms", None):
            return list(range(n_log))
        active = set()
        for term in self.observable.terms:
            for i, ch in enumerate(term.pauli_string):
                if ch in ("X", "Y", "Z"):
                    q = n_log - 1 - i
                    if 0 <= q < n_log:
                        active.add(q)
        return sorted(active) if active else list(range(n_log))

    def _score_post_zne_mse(
        self,
        phys_qc: QuantumCircuit,
        final_layout: Dict[int, int],
        edge_errors: Dict[Tuple[int, int], float],
        obs_logical_qubits: List[int],
        readout_errors: List[float],
    ) -> float:
        from qvm.mitigation import ols_extrapolation_weights

        # 1. Circuit log-infidelity & gate saturation residual after linear ZNE
        lam = 0.0
        p1 = self.architecture.single_gate_error
        for op in phys_qc.operations:
            name, qubits = op["name"], op["qubits"]
            if name in ("barrier", "delay", "measure", "label", "jump", "classical_op"):
                continue
            if name == "swap":
                e = edge_errors.get((min(qubits[0], qubits[1]), max(qubits[0], qubits[1])), 0.01)
                lam += self.swap_cx_equiv * self._edge_weight(e)
            elif len(qubits) == 2:
                e = edge_errors.get((min(qubits[0], qubits[1]), max(qubits[0], qubits[1])), 0.01)
                lam += self._edge_weight(e)
            elif len(qubits) == 1 and p1 > 0:
                lam += self._edge_weight(p1)

        scales = list(self.zne_scales)
        if len(scales) >= 2:
            w = ols_extrapolation_weights(scales, degree=1)
            gamma = float(sum(float(wj) ** 2 for wj in w))
            bias_gate = float(sum(float(wj) * math.exp(-lam * s) for wj, s in zip(w, scales)) - 1.0)
        else:
            gamma = 1.0
            bias_gate = 1.0 - math.exp(-lam)

        # 2. Non-folding readout variance amplification + residual bias on measured qubits
        ro_prod = 1.0
        for q_log in obs_logical_qubits:
            p_q = final_layout[q_log]
            eps = readout_errors[p_q] if p_q < len(readout_errors) else 0.0
            ro_prod *= max(1e-3, 1.0 - 2.0 * min(0.49, max(0.0, eps)))

        var_post_zne = gamma / (max(1, self.shots) * (ro_prod ** 2))
        bias_ro = (1.0 - ro_prod) * 0.25
        return float((bias_gate ** 2) + (bias_ro ** 2) + var_post_zne)

    def _transpile_zne_aware(self, logical_circuit: QuantumCircuit) -> QuantumCircuit:
        n_log = logical_circuit.num_qubits
        edge_errors = self._resolve_edge_errors(
            risk_kappa=self.risk_kappa * 0.5,
            staleness_hours=self.staleness_hours,
        )
        readout_errors = list(self.architecture.readout_errors)
        if (not any(readout_errors)) and self.noise_model is not None:
            readout_errors = [
                self.noise_model.get_readout_error_rate(q)
                for q in range(self.architecture.num_qubits)
            ]

        obs_qubits = self._active_observable_logical_qubits(n_log)
        candidates = self._candidate_layouts(logical_circuit, edge_errors)

        best_mse = math.inf
        best_circuit: Optional[QuantumCircuit] = None
        best_init: Optional[Dict[int, int]] = None
        best_final: Optional[Dict[int, int]] = None

        for layout in candidates:
            for allow_bypass in (True, False):
                cand_qc = self._transpile_fidelity(
                    logical_circuit,
                    risk_kappa=self.risk_kappa * 0.5,
                    staleness_hours=self.staleness_hours,
                    optimize_layout=False,
                    initial_layout=layout,
                    allow_direct_bypass=allow_bypass,
                )
                assert self.last_final_layout is not None
                score = self._score_post_zne_mse(
                    cand_qc,
                    self.last_final_layout,
                    edge_errors,
                    obs_qubits,
                    readout_errors,
                )
                if score < best_mse - 1e-12:
                    best_mse = score
                    best_circuit = cand_qc
                    best_init = dict(self.last_initial_layout or layout)
                    best_final = dict(self.last_final_layout)

        assert best_circuit is not None
        self.last_initial_layout = best_init
        self.last_final_layout = best_final
        self.last_zne_mse_score = best_mse
        return best_circuit

    @staticmethod
    def _expand_swaps_to_cx(circuit: QuantumCircuit) -> QuantumCircuit:
        out = QuantumCircuit(circuit.num_qubits)
        out.classical_registers = dict(circuit.classical_registers)
        for op in circuit.operations:
            if op["name"] == "swap":
                a, b = op["qubits"]
                out.add_operation("cx", [a, b])
                out.add_operation("cx", [b, a])
                out.add_operation("cx", [a, b])
            else:
                out.operations.append(dict(op))
        return out

    # Helpers ----------------------------------------------------
    def _swap_update_maps(self, p1, p2, qubit_map, inverse_map):
        l1 = inverse_map[p1]
        l2 = inverse_map[p2]
        qubit_map[l1], qubit_map[l2] = qubit_map[l2], qubit_map[l1]
        inverse_map[p1], inverse_map[p2] = inverse_map[p2], inverse_map[p1]

    def _heuristic_cost(self, ready, qubit_map, decay):
        """SABRE-like cost: sum of distances for front layer plus decayed lookahead."""
        if not ready:
            return 0.0
        total = 0.0
        front = ready[:3]  # small window
        for idx, (_, op) in enumerate(front):
            q1, q2 = op["qubits"]
            p1, p2 = qubit_map[q1], qubit_map[q2]
            total += (decay ** idx) * self._distance(p1, p2)
        return total

    def _distance(self, u, v):
        key = (min(u, v), max(u, v))
        if key in self._distance_cache:
            return self._distance_cache[key]
        dist = self._bfs_shortest_path_length(u, v)
        self._distance_cache[key] = dist
        return dist

    def _restore_identity_mapping(self, physical_circuit: QuantumCircuit, qubit_map, inverse_map):
        """Swap back to logical==physical labeling along valid hardware edges."""
        for logical in range(len(qubit_map)):
            target_phys = logical
            current_phys = qubit_map[logical]
            if current_phys == target_phys:
                continue
            path = self._bfs_shortest_path(current_phys, target_phys)
            if not path or len(path) < 2:
                raise RuntimeError(
                    f"No path to restore logical qubit {logical} from {current_phys} to {target_phys}"
                )
            for i in range(len(path) - 1):
                s1, s2 = path[i], path[i + 1]
                physical_circuit.add_operation("swap", [s1, s2], [])
                self._swap_update_maps(s1, s2, qubit_map, inverse_map)

    def _bfs_shortest_path(self, start_node: int, end_node: int) -> List[int]:
        if start_node == end_node:
            return [start_node]
        adj = {i: [] for i in range(self.architecture.num_qubits)}
        for q1, q2 in self.architecture.connectivity:
            adj[q1].append(q2)
            adj[q2].append(q1)
        queue = deque([(start_node, [start_node])])
        visited = {start_node}
        while queue:
            node, path = queue.popleft()
            for n in adj[node]:
                if n == end_node:
                    return path + [n]
                if n not in visited:
                    visited.add(n)
                    queue.append((n, path + [n]))
        return []

    def _bfs_shortest_path_length(self, start_node: int, end_node: int) -> int:
        if start_node == end_node:
            return 0
        adj = {i: [] for i in range(self.architecture.num_qubits)}
        for q1, q2 in self.architecture.connectivity:
            adj[q1].append(q2)
            adj[q2].append(q1)
        queue = deque([(start_node, 0)])
        visited = {start_node}
        while queue:
            node, dist = queue.popleft()
            for n in adj[node]:
                if n == end_node:
                    return dist + 1
                if n not in visited:
                    visited.add(n)
                    queue.append((n, dist + 1))
        return math.inf


# Example usage (manual test)
if __name__ == "__main__":
    logical_circuit_desc = [
        {"name": "h", "qubits": [0]},
        {"name": "cx", "qubits": [0, 2]},
        {"name": "cx", "qubits": [0, 2]},
    ]
    logical_qc = QASMParser.parse(logical_circuit_desc, 3)
    linear_3_arch = get_linear_architecture(3)
    transpiler = Transpiler(linear_3_arch, strategy="sabre", restore_mapping=False)
    physical_qc = transpiler.transpile(logical_qc)
    print(physical_qc)
