# src/qvm/architecture.py

"""
Defines data structures for representing target quantum hardware architectures.
"""

import math
from typing import Dict, List, Optional, Set, Tuple


class TargetArchitecture:
    """
    Represents the constraints of a target quantum hardware, including
    qubit connectivity, native gate set, and optional calibration noise telemetry.
    """

    def __init__(
        self,
        name: str,
        num_qubits: int,
        connectivity: Set[Tuple[int, int]],
        native_gates: Set[str],
        *,
        edge_errors: Optional[Dict[Tuple[int, int], float]] = None,
        edge_error_stds: Optional[Dict[Tuple[int, int], float]] = None,
        readout_errors: Optional[List[float]] = None,
        single_gate_error: float = 0.001,
    ):
        """
        Initializes a new TargetArchitecture.

        Args:
            name (str): The name of the architecture (e.g., "Linear-4", "IBM-Q-5").
            num_qubits (int): The total number of qubits in the architecture.
            connectivity (Set[Tuple[int, int]]): Bidirectional physical connections.
            native_gates (Set[str]): Gate names natively supported by the hardware.
            edge_errors: Optional calibration error rates per edge ``(u, v)``.
            edge_error_stds: Optional temporal drift std dev per edge ``(u, v)``.
            readout_errors: Optional per-qubit readout error rates.
            single_gate_error: Nominal single-qubit gate error rate.
        """
        if not isinstance(num_qubits, int) or num_qubits <= 0:
            raise ValueError("Number of qubits must be a positive integer.")

        self.name = name
        self.num_qubits = num_qubits
        self.connectivity = self._validate_and_normalize_connectivity(connectivity, num_qubits)
        self.native_gates = native_gates
        self.edge_errors: Dict[Tuple[int, int], float] = (
            {tuple(sorted(k)): float(v) for k, v in edge_errors.items()}
            if edge_errors is not None
            else {}
        )
        self.edge_error_stds: Dict[Tuple[int, int], float] = (
            {tuple(sorted(k)): float(v) for k, v in edge_error_stds.items()}
            if edge_error_stds is not None
            else {}
        )
        self.readout_errors: List[float] = (
            [float(x) for x in readout_errors]
            if readout_errors is not None
            else [0.0] * num_qubits
        )
        self.single_gate_error = float(single_gate_error)

    def effective_edge_error(
        self,
        u: int,
        v: int,
        risk_kappa: float = 0.0,
        staleness_hours: float = 1.0,
        default_error: float = 0.01,
    ) -> float:
        """Return uncertainty-adjusted edge error ``min(0.99, mu + kappa*sigma*sqrt(dt))``."""
        key = (min(u, v), max(u, v))
        mu = self.edge_errors.get(key, default_error)
        sigma = self.edge_error_stds.get(key, 0.0)
        eff = mu + float(risk_kappa) * sigma * math.sqrt(max(0.0, float(staleness_hours)))
        return float(min(0.99, max(1e-9, eff)))

    def _validate_and_normalize_connectivity(self, connectivity: Set[Tuple[int, int]], num_qubits: int) -> Set[Tuple[int, int]]:
        """Validates and ensures bidirectionality of connectivity."""
        normalized = set()
        for edge in connectivity:
            if not (isinstance(edge, tuple) and len(edge) == 2 and
                    isinstance(edge[0], int) and isinstance(edge[1], int) and
                    0 <= edge[0] < num_qubits and 0 <= edge[1] < num_qubits):
                raise ValueError(f"Invalid edge in connectivity: {edge}")
            # Add both (u, v) and (v, u) to ensure bidirectionality and easy lookup
            normalized.add(tuple(sorted(edge)))
        return normalized

    def is_connected(self, qubit1: int, qubit2: int) -> bool:
        """Checks if two physical qubits are directly connected."""
        return tuple(sorted((qubit1, qubit2))) in self.connectivity

    def __str__(self):
        return f"TargetArchitecture(name='{self.name}', num_qubits={self.num_qubits}, native_gates={self.native_gates})"

    def __repr__(self):
        return f"TargetArchitecture('{self.name}', {self.num_qubits}, {self.connectivity}, {self.native_gates})"

# Pre-defined architectures for convenience
def get_linear_architecture(num_qubits: int) -> TargetArchitecture:
    """Creates a linear chain architecture."""
    if num_qubits < 2:
        connectivity = set()
    else:
        connectivity = {(i, i + 1) for i in range(num_qubits - 1)}
    
    # A common, minimal native gate set
    native_gates = {"id", "rz", "sx", "x", "cx"}

    return TargetArchitecture(f"Linear-{num_qubits}", num_qubits, connectivity, native_gates)

def get_fully_connected_architecture(num_qubits: int) -> TargetArchitecture:
    """Creates a fully connected (all-to-all) architecture."""
    connectivity = set()
    if num_qubits >= 2:
        for i in range(num_qubits):
            for j in range(i + 1, num_qubits):
                connectivity.add((i, j))

    native_gates = {"id", "rz", "sx", "x", "cx"}

    return TargetArchitecture(f"FullyConnected-{num_qubits}", num_qubits, connectivity, native_gates)


def get_bowtie_5q_architecture(
    edge_errors: Optional[Dict[Tuple[int, int], float]] = None,
    edge_error_stds: Optional[Dict[Tuple[int, int], float]] = None,
    readout_errors: Optional[List[float]] = None,
) -> TargetArchitecture:
    """Create a 5-qubit bowtie architecture (0-1, 0-2, 1-2, 2-3, 2-4, 3-4)."""
    connectivity = {(0, 1), (0, 2), (1, 2), (2, 3), (2, 4), (3, 4)}
    native_gates = {"id", "rz", "sx", "x", "cx", "h", "rx", "ry", "cz", "swap"}
    return TargetArchitecture(
        "Bowtie-5",
        5,
        connectivity,
        native_gates,
        edge_errors=edge_errors,
        edge_error_stds=edge_error_stds,
        readout_errors=readout_errors,
    )


def get_ring_architecture(
    num_qubits: int,
    edge_errors: Optional[Dict[Tuple[int, int], float]] = None,
    edge_error_stds: Optional[Dict[Tuple[int, int], float]] = None,
    readout_errors: Optional[List[float]] = None,
) -> TargetArchitecture:
    """Create an N-qubit ring architecture."""
    if num_qubits < 3:
        raise ValueError("Ring architecture requires at least 3 qubits.")
    connectivity = {(i, (i + 1) % num_qubits) for i in range(num_qubits)}
    native_gates = {"id", "rz", "sx", "x", "cx", "h", "rx", "ry", "cz", "swap"}
    return TargetArchitecture(
        f"Ring-{num_qubits}",
        num_qubits,
        connectivity,
        native_gates,
        edge_errors=edge_errors,
        edge_error_stds=edge_error_stds,
        readout_errors=readout_errors,
    )


def get_t_7q_architecture(
    edge_errors: Optional[Dict[Tuple[int, int], float]] = None,
    edge_error_stds: Optional[Dict[Tuple[int, int], float]] = None,
    readout_errors: Optional[List[float]] = None,
) -> TargetArchitecture:
    """Create a 7-qubit T-shape architecture resembling IBM Lagos."""
    connectivity = {(0, 1), (1, 2), (2, 3), (1, 4), (4, 5), (5, 6)}
    native_gates = {"id", "rz", "sx", "x", "cx", "h", "rx", "ry", "cz", "swap"}
    return TargetArchitecture(
        "TShape-7",
        7,
        connectivity,
        native_gates,
        edge_errors=edge_errors,
        edge_error_stds=edge_error_stds,
        readout_errors=readout_errors,
    )


# Example Usage
if __name__ == "__main__":
    linear_4 = get_linear_architecture(4)
    print(linear_4)
    print("Connectivity:", linear_4.connectivity)
    print("Is 0 and 1 connected?", linear_4.is_connected(0, 1))
    print("Is 0 and 2 connected?", linear_4.is_connected(0, 2))
    
    fully_connected_3 = get_fully_connected_architecture(3)
    print("\n" + str(fully_connected_3))
    print("Connectivity:", fully_connected_3.connectivity)
    print("Is 0 and 2 connected?", fully_connected_3.is_connected(0, 2))
