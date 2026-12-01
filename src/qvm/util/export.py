# src/qvm/util/export.py

"""
Export functions for converting QuantumCircuit objects to OpenQASM 2.0.
Strict interop contract: all 22 primitive gates, lowered macros, barriers,
classical registers, and classical conditions are exported faithfully or
raise UnsupportedGateError (never silently dropped).
"""

from qvm.exceptions import UnsupportedGateError
from qvm.ir import QuantumCircuit
from qvm.parameter import resolve_param

_SIMPLE_1Q = {"h", "x", "y", "z", "s", "sdg", "t", "tdg", "sx", "sxdg", "id"}
_PARAM_1Q = {"rx", "ry", "rz", "p"}


def to_openqasm2(circuit: QuantumCircuit) -> str:
    """Convert a QuantumCircuit to a valid, semantically faithful OpenQASM 2.0 string."""
    lowered = circuit.lowered()
    num_qubits = lowered.num_qubits

    # Identify multi-bit classical registers referenced by single-bit classical conditions.
    # OpenQASM 2.0 `if(creg==val)` tests an entire register, so splitting such registers
    # into 1-bit `creg <reg>_<i>[1]` preserves exact single-bit conditional semantics.
    split_regs: set[str] = set()
    cregs = dict(lowered.classical_registers)
    for op in lowered.operations:
        cond = op.get("condition")
        if cond:
            reg = cond["register"]
            if cregs.get(reg, 1) > 1:
                split_regs.add(reg)

    lines = [
        "OPENQASM 2.0;",
        'include "qelib1.inc";',
        f"qreg q[{num_qubits}];",
    ]
    if cregs:
        for reg, size in cregs.items():
            if reg in split_regs:
                for i in range(size):
                    lines.append(f"creg {reg}_{i}[1];")
            else:
                lines.append(f"creg {reg}[{size}];")
    else:
        lines.append(f"creg c[{num_qubits}];")
    lines.append("")

    for op in lowered.operations:
        gate_name = op["name"]
        qubits = op["qubits"]
        params = [float(resolve_param(p)) for p in op.get("params", [])]
        cond = op.get("condition")

        prefix = ""
        if cond:
            reg = cond["register"]
            idx = cond["index"]
            val = cond["value"]
            if reg in split_regs:
                prefix = f"if({reg}_{idx}=={val}) "
            else:
                prefix = f"if({reg}=={val}) "

        if gate_name in _SIMPLE_1Q:
            lines.append(f"{prefix}{gate_name} q[{qubits[0]}];")
        elif gate_name in _PARAM_1Q:
            lines.append(f"{prefix}{gate_name}({params[0]}) q[{qubits[0]}];")
        elif gate_name == "cx":
            lines.append(f"{prefix}cx q[{qubits[0]}],q[{qubits[1]}];")
        elif gate_name == "cz":
            lines.append(f"{prefix}cz q[{qubits[0]}],q[{qubits[1]}];")
        elif gate_name == "cp":
            lines.append(f"{prefix}cp({params[0]}) q[{qubits[0]}],q[{qubits[1]}];")
        elif gate_name == "swap":
            a, b = qubits[0], qubits[1]
            lines.append(f"{prefix}cx q[{a}],q[{b}];")
            lines.append(f"{prefix}cx q[{b}],q[{a}];")
            lines.append(f"{prefix}cx q[{a}],q[{b}];")
        elif gate_name == "rzz":
            a, b = qubits[0], qubits[1]
            lines.append(f"{prefix}cx q[{a}],q[{b}];")
            lines.append(f"{prefix}rz({params[0]}) q[{b}];")
            lines.append(f"{prefix}cx q[{a}],q[{b}];")
        elif gate_name == "rxx":
            a, b = qubits[0], qubits[1]
            lines.append(f"{prefix}h q[{a}];")
            lines.append(f"{prefix}h q[{b}];")
            lines.append(f"{prefix}cx q[{a}],q[{b}];")
            lines.append(f"{prefix}rz({params[0]}) q[{b}];")
            lines.append(f"{prefix}cx q[{a}],q[{b}];")
            lines.append(f"{prefix}h q[{a}];")
            lines.append(f"{prefix}h q[{b}];")
        elif gate_name in ("toffoli", "ccx"):
            lines.append(f"{prefix}ccx q[{qubits[0]}],q[{qubits[1]}],q[{qubits[2]}];")
        elif gate_name == "barrier":
            if qubits:
                qlist = ",".join(f"q[{q}]" for q in qubits)
                lines.append(f"barrier {qlist};")
            else:
                lines.append("barrier q;")
        elif gate_name == "measure":
            target_bit = op.get("target_bit")
            for q_idx in qubits:
                if target_bit:
                    reg, idx = target_bit
                    if reg in split_regs:
                        lines.append(f"{prefix}measure q[{q_idx}] -> {reg}_{idx}[0];")
                    else:
                        lines.append(f"{prefix}measure q[{q_idx}] -> {reg}[{idx}];")
                else:
                    lines.append(f"{prefix}measure q[{q_idx}] -> c[{q_idx}];")
        else:
            raise UnsupportedGateError(
                f"Operation '{gate_name}' cannot be faithfully exported to OpenQASM 2.0."
            )

    return "\n".join(lines) + "\n"
