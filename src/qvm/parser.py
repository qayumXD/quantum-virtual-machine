# src/qvm/parser.py

"""
Parser for converting a simple circuit description into the Intermediate Representation (IR).
"""

import ast
import math
import re
from typing import List, Dict, Any
from qvm.exceptions import QVMParseError, QVMResourceLimitError
from qvm.ir import QuantumCircuit

MAX_QUBITS = 64
MAX_OPS = 200_000

class QASMParser:
    """
    A minimal parser that converts a list of gate descriptions into a QuantumCircuit IR.
    The input format is expected to be a list of dictionaries.
    Example:
    [
        {"name": "h", "qubits": [0]},
        {"name": "cx", "qubits": [0, 1]},
        {"name": "rz", "qubits": [2], "params": [0.5]}
    ]
    """
    @staticmethod
    def parse(circuit_description: List[Dict[str, Any]], num_qubits: int) -> QuantumCircuit:
        """
        Parses a circuit description and returns a QuantumCircuit object.

        Args:
            circuit_description (List[Dict[str, Any]]): A list of dictionaries,
                                                        each describing a gate operation.
            num_qubits (int): The total number of qubits in the circuit.

        Returns:
            QuantumCircuit: The IR representation of the circuit.
        """
        qc = QuantumCircuit(num_qubits)
        for op_data in circuit_description:
            gate_name = op_data.get("name")
            qubits = op_data.get("qubits")
            params = op_data.get("params")

            if not all([gate_name, qubits]):
                raise ValueError(f"Each operation must have 'name' and 'qubits'. Missing in: {op_data}")

            qc.add_operation(gate_name, qubits, params)
        return qc


class OpenQASM2Parser:
    """
    OpenQASM 2.0 parser supporting QVM's 22-gate vocabulary, angle arithmetic
    (``pi/4``, ``-0.5``), barriers, classical registers, and ``if(reg==val)`` guards.
    """

    SUPPORTED_GATES = {
        "h", "x", "y", "z", "s", "sdg", "t", "tdg", "sx", "sxdg", "id",
        "rx", "ry", "rz", "p", "u1", "cx", "cz", "swap", "ccx", "toffoli",
        "cp", "rxx", "rzz",
    }
    _CONSTANTS = {"pi": math.pi, "tau": math.tau, "e": math.e}
    _IF_RE = re.compile(r"^if\s*\(\s*([A-Za-z_]\w*)\s*==\s*(\d+)\s*\)\s+(.+)$", re.IGNORECASE)
    _GATE_RE = re.compile(r"^([A-Za-z_]\w*)(?:\s*\(([^)]*)\))?\s+(.+)$")

    @staticmethod
    def _eval_angle(expr: str) -> float:
        """Safely evaluate an angle expression like ``pi/4`` or ``-0.5 * pi``."""
        tree = ast.parse(expr.strip(), mode="eval")

        def _eval(node) -> float:
            if isinstance(node, ast.Expression):
                return _eval(node.body)
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                return float(node.value)
            if isinstance(node, ast.Name):
                key = node.id.lower()
                if key in OpenQASM2Parser._CONSTANTS:
                    return OpenQASM2Parser._CONSTANTS[key]
                raise ValueError(f"Unknown constant '{node.id}' in angle expression '{expr}'")
            if isinstance(node, ast.UnaryOp):
                val = _eval(node.operand)
                if isinstance(node.op, ast.UAdd):
                    return +val
                if isinstance(node.op, ast.USub):
                    return -val
                raise ValueError(f"Unsupported unary op in angle expression '{expr}'")
            if isinstance(node, ast.BinOp):
                left, right = _eval(node.left), _eval(node.right)
                if isinstance(node.op, ast.Add):
                    return left + right
                if isinstance(node.op, ast.Sub):
                    return left - right
                if isinstance(node.op, ast.Mult):
                    return left * right
                if isinstance(node.op, ast.Div):
                    if right == 0.0:
                        raise ValueError("Division by zero in angle expression")
                    return left / right
                raise ValueError(f"Unsupported operator in angle expression '{expr}'")
            raise ValueError(f"Invalid angle expression: '{expr}'")

        return _eval(tree)

    @staticmethod
    def parse_file(path: str) -> QuantumCircuit:
        with open(path, "r") as f:
            text = f.read()
        return OpenQASM2Parser.parse(text)

    @staticmethod
    def parse(text: str, max_qubits: int | None = None, max_ops: int | None = None) -> QuantumCircuit:
        eff_max_qubits = MAX_QUBITS if max_qubits is None else max_qubits
        eff_max_ops = MAX_OPS if max_ops is None else max_ops
        numbered_lines: List[tuple[int, str]] = []
        for lineno, raw in enumerate(text.splitlines(), start=1):
            stripped = raw.split("//")[0].strip()
            if stripped:
                numbered_lines.append((lineno, stripped.rstrip(";")))

        if not numbered_lines or not numbered_lines[0][1].lower().startswith("openqasm"):
            first_line = numbered_lines[0][0] if numbered_lines else 1
            raise QVMParseError("Missing OPENQASM header", line=first_line)

        num_qubits = None
        qc = None
        cregs: Dict[str, int] = {}          # name -> size (QASM2 allows several)
        default_creg = "c"                  # fallback when no creg is declared

        for lineno, line in numbered_lines:
            try:
                if line.lower().startswith("openqasm") or line.lower().startswith("include"):
                    continue
                if line.lower().startswith("qreg"):
                    num_qubits = OpenQASM2Parser._parse_register_size(line)
                    if num_qubits > eff_max_qubits:
                        raise QVMResourceLimitError(
                            f"Circuit declares {num_qubits} qubits, exceeding parser limit ({eff_max_qubits})."
                        )
                    qc = QuantumCircuit(num_qubits)
                    continue
                if qc is not None and len(qc.operations) >= eff_max_ops:
                    raise QVMResourceLimitError(
                        f"Circuit exceeds maximum parsed operations ({eff_max_ops})."
                    )
                if qc is None:
                    raise QVMParseError("qreg must be declared before gates", line=lineno)

                if line.lower().startswith("creg"):
                    # creg name[size];
                    body = line.split(None, 1)[1]
                    name = body.split("[", 1)[0].strip()
                    size = int(body.split("[", 1)[1].split("]", 1)[0])
                    qc.add_classical_register(name, size)
                    cregs[name] = size
                    default_creg = name
                    continue

                condition = None
                m_if = OpenQASM2Parser._IF_RE.match(line)
                if m_if:
                    reg_name, val_str, inner = m_if.group(1), m_if.group(2), m_if.group(3).strip()
                    condition = {"register": reg_name, "index": 0, "value": int(val_str)}
                    line = inner

                if line.lower().startswith("barrier"):
                    rest = line[len("barrier"):].strip()
                    if not rest or "[" not in rest:
                        b_qubits = list(range(num_qubits))
                    else:
                        b_qubits = [OpenQASM2Parser._parse_qubit(tok) for tok in rest.replace(" ", "").split(",")]
                    qc.add_operation("barrier", b_qubits, condition=condition)
                    continue

                if line.lower().startswith("measure"):
                    triples = OpenQASM2Parser._parse_measure(line, num_qubits, cregs, default_creg)
                    for qubit_idx, reg_name, bit_idx in triples:
                        qc.add_operation("measure", [qubit_idx],
                                         target_bit=(reg_name, bit_idx), condition=condition)
                    continue
                gate_name, qubits, params = OpenQASM2Parser._parse_gate(line)
                if gate_name == "u1":
                    gate_name = "p"
                if gate_name not in OpenQASM2Parser.SUPPORTED_GATES:
                    raise QVMParseError(f"Unsupported gate: {gate_name}", line=lineno)
                qc.add_operation(gate_name, qubits, params, condition=condition)
            except (QVMParseError, QVMResourceLimitError):
                raise
            except Exception as exc:
                raise QVMParseError(str(exc), line=lineno) from exc

        if qc is None:
            raise QVMParseError("No qreg found in QASM", line=numbered_lines[-1][0])
        return qc

    @staticmethod
    def _parse_register_size(line: str) -> int:
        # qreg q[3];
        start = line.find("[")
        end = line.find("]")
        if start == -1 or end == -1:
            raise ValueError("Invalid qreg line")
        size = int(line[start + 1 : end])
        if size <= 0:
            raise ValueError("qreg size must be positive")
        return size

    @staticmethod
    def _parse_measure(line: str, num_qubits: int, cregs: Dict[str, int], default_creg: str):
        """Parse a measure statement into concrete (qubit, creg, bit) triples.

        Supported forms::

            measure q[0] -> c[1];    single qubit → single classical bit
            measure q -> c;          full register → full register
        """
        parts = line.replace("measure", "", 1).split("->")
        if len(parts) != 2:
            raise ValueError(f"Invalid measure syntax: {line!r}")
        lhs = parts[0].strip()
        rhs = parts[1].strip()

        # Source side
        if "[" in lhs:
            src = [int(lhs.split("[", 1)[1].split("]", 1)[0])]
        else:
            src = list(range(num_qubits))

        # Destination side
        if "[" in rhs:
            cname = rhs.split("[", 1)[0].strip()
            base = int(rhs.split("[", 1)[1].split("]", 1)[0])
            if len(src) != 1:
                raise ValueError(f"Invalid measure mapping: {line!r}")
            dests = [(cname, base)]
        else:
            cname = rhs
            size = cregs.get(cname)
            if size is None:
                raise ValueError(f"measure targets undeclared classical register '{cname}'")
            if size < len(src):
                raise ValueError(
                    f"register measure mismatch: {len(src)} qubits -> {cname}[{size}]"
                )
            dests = [(cname, i) for i in range(len(src))]

        return [(q, d[0], d[1]) for q, d in zip(src, dests)]

    @staticmethod
    def _parse_gate(line: str) -> tuple[str, List[int], List[float]]:
        # gate with optional params: rz(pi/4) q[0] or rz(-0.5) q[0]
        m = OpenQASM2Parser._GATE_RE.match(line.strip())
        if not m:
            raise ValueError(f"Invalid gate statement: {line!r}")
        gate_name = m.group(1).lower()
        param_group = m.group(2)
        rest = m.group(3)
        params: List[float] = []
        if param_group is not None and param_group.strip():
            params = [OpenQASM2Parser._eval_angle(tok) for tok in param_group.split(",")]

        qubit_tokens = rest.replace(" ", "").split(",")
        qubits = [OpenQASM2Parser._parse_qubit(tok) for tok in qubit_tokens]
        return gate_name, qubits, params

    @staticmethod
    def _parse_qubit(token: str) -> int:
        # q[0]
        start = token.find("[")
        end = token.find("]")
        if start == -1 or end == -1:
            raise ValueError(f"Invalid qubit token: {token}")
        return int(token[start + 1 : end])

# Example Usage (for testing during development)
if __name__ == "__main__":
    test_circuit_description = [
        {"name": "h", "qubits": [0]},
        {"name": "cx", "qubits": [0, 1]},
        {"name": "rz", "qubits": [2], "params": [0.5]}
    ]
    num_qubits = 3

    try:
        parsed_qc = QASMParser.parse(test_circuit_description, num_qubits)
        print("Parsed QuantumCircuit:")
        print(parsed_qc)
    except ValueError as e:
        print(f"Error parsing circuit: {e}")

    # Test with invalid input
    invalid_description = [
        {"name": "h", "qubits": [0]},
        {"qubits": [0, 1]} # Missing name
    ]
    try:
        QASMParser.parse(invalid_description, 2)
    except ValueError as e:
        print(f"Error parsing invalid circuit: {e}")
