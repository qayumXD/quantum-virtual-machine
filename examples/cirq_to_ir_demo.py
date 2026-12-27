"""
Cirq -> QVM IR demo.

Builds a simple Bell circuit in Cirq, imports it into QVM's canonical
QuantumCircuit IR (qvm.ir.QuantumCircuit), and prints a JSON-compatible gate list.
"""

import json

try:
    import cirq
except ImportError:
    print("Cirq is not installed. Install with: pip install 'quantum-virtual-machine[cirq]'")
    raise SystemExit(1)

from qvm.ir import QuantumCircuit


def main():
    q0, q1 = cirq.LineQubit.range(2)
    circuit = cirq.Circuit(cirq.H(q0), cirq.CNOT(q0, q1))
    print("Cirq circuit:")
    print(circuit)

    qc = QuantumCircuit.from_cirq(circuit)
    print("\nImported QVM IR:")
    print(qc)

    gate_list = [
        {"name": op["name"], "qubits": op["qubits"], "params": op["params"]}
        for op in qc.operations
    ]
    print("\nGate list for QVM CLI (JSON):")
    print(json.dumps(gate_list, indent=2))
    print("\nRun with:")
    print("  qvm <json-file> --nqubits 2 --transpile")


if __name__ == "__main__":
    main()
