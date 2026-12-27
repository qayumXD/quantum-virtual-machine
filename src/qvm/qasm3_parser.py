# src/qvm/qasm3_parser.py
from lark import Lark, Tree, Token
import os
import numpy as np
from qvm.exceptions import QVMError, QVMParseError, QVMResourceLimitError
from qvm.ir import QuantumCircuit

MAX_QUBITS = 64
MAX_UNROLLED_OPS = 200_000

# Module-level cached parser — compiled once on import, reused for every parse call.
# Eliminates the ~30ms per-call overhead of re-reading the grammar file and
# recompiling the LALR(1) table on every instantiation.
_GRAMMAR_PATH = os.path.join(os.path.dirname(__file__), "qasm3.lark")
with open(_GRAMMAR_PATH, "r") as _f:
    _GRAMMAR = _f.read()
_CACHED_PARSER = Lark(_GRAMMAR, start="start", parser="lalr", propagate_positions=True)

class OpenQASM3Parser:
    def __init__(self):
        self.parser = _CACHED_PARSER  # use the shared cached parser
        self._label_counter = 0
        self.qc = None
        self.qubit_map = {}
        self.next_qubit_idx = 0

    @staticmethod
    def _preprocess(text: str) -> str:
        """Strip constructs the grammar does not model.

        ``include "stdgates.inc";`` is dropped: the standard-gate library
        corresponds exactly to QVM's built-in GATE_SPEC registry, so the
        declarations it would import are already known.  Single-line
        comments are left for Lark to handle.
        """
        kept = []
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("include ") and stripped.endswith(";"):
                # Replace with a blank line instead of dropping so 1-based editor line numbers stay exact.
                kept.append("")
                continue
            kept.append(line)
        return "\n".join(kept)

    def parse(self, text: str, max_qubits: int | None = None, max_ops: int | None = None) -> QuantumCircuit:
        eff_max_qubits = MAX_QUBITS if max_qubits is None else max_qubits
        eff_max_ops = MAX_UNROLLED_OPS if max_ops is None else max_ops
        self._max_ops = eff_max_ops
        self._ops_emitted = 0

        text = self._preprocess(text)
        tree = self.parser.parse(text)
        self.qc = None
        self.qubit_map = {}
        self.next_qubit_idx = 0
        self._label_counter = 0

        # 1. First pass: collect ALL qubit and bit declarations before building the circuit.
        #    This fixes the ordering bug where bit[n] c; appearing before qubit[n] q; would
        #    be silently dropped because self.qc was still None.
        qubit_decls = []  # list of (name, size)
        bit_decls = []    # list of (name, size)
        self._collect_declarations(tree, qubit_decls, bit_decls)

        # Build the QuantumCircuit from all qubit declarations
        total_qubits = sum(size for _, size in qubit_decls)
        if total_qubits > eff_max_qubits:
            raise QVMResourceLimitError(
                f"Circuit declares {total_qubits} qubits, exceeding parser limit ({eff_max_qubits})."
            )
        self.qc = QuantumCircuit(max(total_qubits, 1))
        offset = 0
        for name, size in qubit_decls:
            self.qubit_map[name] = (offset, size)
            offset += size

        # Register all classical registers
        for name, size in bit_decls:
            self.qc.add_classical_register(name, size)

        # 2. Second pass: Operations
        self._process_node(tree, None)
        return self.qc

    def _collect_declarations(self, node, qubit_decls, bit_decls):
        """Recursively collect all register declarations without building the circuit."""
        if not isinstance(node, Tree):
            return
        if node.data == "qubit_decl":
            size, name = int(node.children[0]), str(node.children[1])
            qubit_decls.append((name, size))
        elif node.data == "bit_decl":
            size, name = int(node.children[0]), str(node.children[1])
            bit_decls.append((name, size))
        elif node.data == "bit_single_decl":
            name = str(node.children[0])
            bit_decls.append((name, 1))
        for child in node.children:
            self._collect_declarations(child, qubit_decls, bit_decls)

    def _find_declarations(self, node):
        if not isinstance(node, Tree): return
        if node.data == "qubit_decl":
            size, name = int(node.children[0]), str(node.children[1])
            self.qubit_map[name] = (self.next_qubit_idx, size)
            self.next_qubit_idx += size
            if self.qc is None: self.qc = QuantumCircuit(self.next_qubit_idx)
            else: self.qc.num_qubits = self.next_qubit_idx
        elif node.data == "bit_decl":
            if self.qc: self.qc.add_classical_register(str(node.children[1]), int(node.children[0]))
        elif node.data == "bit_single_decl":
            if self.qc: self.qc.add_classical_register(str(node.children[0]), 1)
        
        for child in node.children:
            self._find_declarations(child)

    _CONSTANTS = {
        "pi": float(np.pi),
        "tau": float(2.0 * np.pi),
        "e": float(np.e),
    }

    def _eval_numeric(self, node) -> float:
        """Evaluate a numeric / arithmetic angle expression cleanly."""
        if isinstance(node, Token):
            if node.type in ("INT", "NUMBER"):
                return float(node)
            if node.type == "CNAME":
                key = str(node).lower()
                if key in self._CONSTANTS:
                    return self._CONSTANTS[key]
                raise ValueError(f"Unknown symbolic constant '{node}' in gate angle expression")
        if isinstance(node, Tree):
            if node.data == "add_expr":
                return self._eval_numeric(node.children[0]) + self._eval_numeric(node.children[1])
            if node.data == "sub_expr":
                return self._eval_numeric(node.children[0]) - self._eval_numeric(node.children[1])
            if node.data == "mul_expr":
                return self._eval_numeric(node.children[0]) * self._eval_numeric(node.children[1])
            if node.data == "div_expr":
                denom = self._eval_numeric(node.children[1])
                if denom == 0.0:
                    raise ValueError("Division by zero in gate angle expression")
                return self._eval_numeric(node.children[0]) / denom
            if node.data == "neg_expr":
                return -self._eval_numeric(node.children[0])
            if node.data == "pos_expr":
                return +self._eval_numeric(node.children[0])
            if len(node.children) == 1:
                return self._eval_numeric(node.children[0])
        return float(node)

    def _evaluate(self, node):
        """Recursively evaluates atomic expressions (qubits, bit_idxs, boolean logic)."""
        if isinstance(node, Token):
            if node.type == "INT": return int(node)
            if node.type == "NUMBER": return float(node)
            if node.type == "CNAME": return str(node)
            return node
        
        if not isinstance(node, Tree): return node
        
        if node.data == "qubit":
            name, idx = str(node.children[0]), int(node.children[1])
            if name not in self.qubit_map:
                line, col = self._node_pos(node)
                raise QVMParseError(f"Undeclared qubit register '{name}'", line=line, col=col)
            base, size = self.qubit_map[name]
            if idx < 0 or idx >= size:
                line, col = self._node_pos(node)
                raise QVMParseError(
                    f"Qubit index {name}[{idx}] out of range (register size {size})",
                    line=line,
                    col=col,
                )
            return base + idx
        elif node.data == "qubit_list":
            return [self._evaluate(c) for c in node.children]
        elif node.data == "qubit_register":
            name = str(node.children[0])
            if name not in self.qubit_map:
                line, col = self._node_pos(node)
                raise QVMParseError(f"Undeclared qubit register '{name}'", line=line, col=col)
            base, size = self.qubit_map[name]
            return list(range(base, base + size))
        elif node.data == "bit_idx":
            return (str(node.children[0]), int(node.children[1]))
        elif node.data == "bit_name":
            return (str(node.children[0]), 0)
        elif node.data == "and_expr":
            return {"op": "&", "args": [self._evaluate(c) for c in node.children]}
        elif node.data == "or_expr":
            return {"op": "|", "args": [self._evaluate(c) for c in node.children]}
        elif node.data == "xor_expr":
            return {"op": "^", "args": [self._evaluate(c) for c in node.children]}
        elif node.data == "not_expr":
            return {"op": "~", "args": [self._evaluate(c) for c in node.children]}
        elif node.data == "cond_indexed":
            return {"register": str(node.children[0]), "index": int(node.children[1]), "value": int(node.children[2])}
        elif node.data == "cond_simple":
            return {"register": str(node.children[0]), "index": 0, "value": int(node.children[1])}
        elif node.data == "arguments":
            return [self._eval_numeric(c) for c in node.children]
        elif node.data == "duration":
            return f"{node.children[0]}{node.children[1]}"
        
        # Default recursive evaluation
        res = [self._evaluate(c) for c in node.children]
        return res[0] if len(res) == 1 else res

    @staticmethod
    def _flatten_operands(operands) -> list[int]:
        """Every qubit named by a list of operands (a qubit, or a register's qubits), each once, in order."""
        qubits: list[int] = []
        for value in operands:
            for q in value if isinstance(value, list) else [value]:
                if q not in qubits:
                    qubits.append(q)
        return qubits

    @staticmethod
    def _broadcast(operands) -> list[list[int]]:
        """OpenQASM 3 gate broadcasting: one call per register index, single-qubit operands repeated.

        ``h q;`` is ``h q[0]; h q[1]; ...``, ``cx q, r;`` pairs ``q[i]`` with ``r[i]``, and
        ``cx q[0], r;`` uses ``q[0]`` as the control for every qubit of ``r``.
        """
        sizes = sorted({len(o) for o in operands if isinstance(o, list)})
        if not sizes:
            return [list(operands)]
        if len(sizes) > 1:
            raise QVMParseError(
                "Registers in one gate call must have the same size "
                f"(got sizes {', '.join(str(s) for s in sizes)})."
            )
        return [[o[i] if isinstance(o, list) else o for o in operands] for i in range(sizes[0])]

    @classmethod
    def _attach_position(cls, exc: QVMError, node) -> None:
        """Give any QVM error the source line/column it came from, keeping its own type
        (e.g. UnsupportedGateError stays UnsupportedGateError) so callers can still catch it."""
        if getattr(exc, "line", None) is None:
            line, col = cls._node_pos(node)
            exc.line = line  # type: ignore[attr-defined]
            exc.col = col  # type: ignore[attr-defined]

    @staticmethod
    def _node_pos(node) -> tuple[int | None, int | None]:
        """Extract 1-based (line, column) from a Lark Tree or Token."""
        if isinstance(node, Token):
            return getattr(node, "line", None), getattr(node, "column", None)
        if isinstance(node, Tree):
            meta = getattr(node, "meta", None)
            if meta is not None and not getattr(meta, "empty", True):
                return getattr(meta, "line", None), getattr(meta, "column", None)
            for child in node.children:
                line, col = OpenQASM3Parser._node_pos(child)
                if line is not None:
                    return line, col
        return None, None

    def _process_node(self, node, current_condition):
        if not isinstance(node, Tree): return

        if node.data == "gate_call":
            try:
                name = str(node.children[0])
                params = self._evaluate(node.children[1]) if node.children[1] else []
                for qubits in self._broadcast(self._evaluate(node.children[2])):
                    self.qc.add_operation(name, qubits=qubits, params=params, condition=current_condition)
            except QVMError as exc:
                self._attach_position(exc, node)
                raise
            except Exception as exc:
                line, col = self._node_pos(node)
                raise QVMParseError(str(exc), line=line, col=col) from exc
            return

        elif node.data == "barrier_call":
            try:
                if node.children and node.children[0] is not None:
                    qubits = self._flatten_operands(self._evaluate(node.children[0]))
                else:
                    qubits = list(range(self.qc.num_qubits))
                self.qc.add_operation("barrier", qubits=qubits, condition=current_condition)
            except QVMError as exc:
                self._attach_position(exc, node)
                raise
            except Exception as exc:
                line, col = self._node_pos(node)
                raise QVMParseError(str(exc), line=line, col=col) from exc
            return
        
        elif node.data == "measurement":
            try:
                target_node = node.children[0]
                target = self._evaluate(target_node)
                operand = self._evaluate(node.children[1])
                reg = target[0]
                reg_size = self.qc.classical_registers.get(reg)
                if isinstance(operand, list):
                    # c = measure q;  ->  c[i] = measure q[i] for every i
                    if target_node.data != "bit_name":
                        raise QVMParseError(
                            f"Measuring a whole qubit register needs a whole bit register on the left, e.g. {reg} = measure q;"
                        )
                    if reg_size is None:
                        raise QVMParseError(f"Undeclared bit register '{reg}'")
                    if reg_size != len(operand):
                        raise QVMParseError(
                            f"Cannot measure {len(operand)} qubits into '{reg}' ({reg_size} bits): "
                            "the registers must be the same size."
                        )
                    for i, q_phys in enumerate(operand):
                        self.qc.add_operation("measure", qubits=[q_phys], target_bit=(reg, i), condition=current_condition)
                else:
                    if target_node.data == "bit_name" and reg_size is not None and reg_size > 1:
                        raise QVMParseError(
                            f"'{reg}' has {reg_size} bits but one qubit is measured; name the bit, e.g. {reg}[0] = measure q[0];"
                        )
                    self.qc.add_operation("measure", qubits=[operand], target_bit=target, condition=current_condition)
            except QVMError as exc:
                self._attach_position(exc, node)
                raise
            except Exception as exc:
                line, col = self._node_pos(node)
                raise QVMParseError(str(exc), line=line, col=col) from exc
            return
            
        elif node.data == "assignment":
            target = self._evaluate(node.children[0])
            expr = self._evaluate(node.children[1])
            if isinstance(expr, (tuple, int)):
                cop = {"op": "=", "target": target, "args": [expr]}
            else:
                cop = {"op": expr["op"], "target": target, "args": expr["args"]}
            self.qc.add_operation("classical_op", qubits=[], classical_op=cop, condition=current_condition)
            return

        elif node.data in ("if_statement", "if_block"):
            condition = self._evaluate(node.children[0])
            program_block = node.children[1]
            for stmt in program_block.children:
                self._process_node(stmt, condition)
            return

        elif node.data == "if_single":
            condition = self._evaluate(node.children[0])
            self._process_node(node.children[1], condition)
            return
        
        elif node.data == "for_loop":
            start_val = int(node.children[1].children[0])
            end_val = int(node.children[1].children[1])
            program_block = node.children[2]
            # OpenQASM 3 ranges [a:b] include both ends (a, a+1, ..., b), as in the specification.
            iterations = max(0, end_val - start_val + 1)
            body_len = max(1, len(program_block.children))
            max_ops = getattr(self, "_max_ops", MAX_UNROLLED_OPS)
            current_ops = len(self.qc.operations) if self.qc is not None else 0
            if current_ops + iterations * body_len > max_ops:
                line, col = self._node_pos(node)
                exc = QVMResourceLimitError(
                    f"for-loop would expand {iterations * body_len} statements "
                    f"(limit {max_ops}). Reduce the loop range."
                )
                exc.line = line  # type: ignore[attr-defined]
                exc.col = col  # type: ignore[attr-defined]
                raise exc
            for _ in range(start_val, end_val + 1):
                for stmt in program_block.children:
                    self._process_node(stmt, current_condition)
            return
        
        elif node.data == "while_loop":
            condition = self._evaluate(node.children[0])
            if condition.get("value") not in (0, 1):
                line, col = self._node_pos(node)
                raise QVMParseError(
                    f"Single-bit while-loop condition value must be 0 or 1 (got {condition.get('value')}).",
                    line=line,
                    col=col,
                )
            program_block = node.children[1]
            label_id = self._label_counter
            self._label_counter += 1
            start_label = f"while_start_{label_id}"
            end_label = f"while_end_{label_id}"

            # Correct while-loop: CHECK condition first, then execute body
            # Structure: LABEL(start) -> JUMP_IF_NOT(cond, end) -> BODY -> JUMP(start) -> LABEL(end)
            # We model "jump if condition FALSE" by inverting the condition value
            inverted_condition = dict(condition)
            inverted_condition["value"] = 1 - condition["value"]  # flip 0<->1 for the exit jump

            self.qc.add_operation("label", [], label=start_label)
            # Jump to end if condition is NOT met (pre-check)
            self.qc.add_operation("jump", [], condition=inverted_condition, jump_to=end_label)
            for stmt in program_block.children:
                self._process_node(stmt, current_condition)
            # Unconditional jump back to start
            self.qc.add_operation("jump", [], jump_to=start_label)
            self.qc.add_operation("label", [], label=end_label)
            return
        
        elif node.data == "delay_call":
            dur = self._evaluate(node.children[0])
            qubits = self._flatten_operands(self._evaluate(node.children[1]))
            self.qc.add_operation("delay", qubits=qubits, duration=dur, condition=current_condition)
            return

        else:
            for child in node.children:
                self._process_node(child, current_condition)

if __name__ == "__main__":
    qasm_text = """
    OPENQASM 3.0;
    qubit[2] q;
    bit[2] c;
    h q[0];
    c[0] = measure q[0];
    if (c[0] == 1) {
        x q[1];
    }
    """
    parser = OpenQASM3Parser()
    qc = parser.parse(qasm_text)
    print(qc)
