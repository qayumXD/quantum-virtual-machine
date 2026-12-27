# src/qvm/visual.py

"""
Visualization module for the Quantum Virtual Machine.
Provides headless-safe Matplotlib plotting for quantum circuits and histograms.
"""

from qvm.exceptions import MissingBackendError

try:
    import matplotlib

    if matplotlib.get_backend().lower() not in ("agg", "svg", "pdf", "ps", "cairo"):
        matplotlib.use("Agg")

    import matplotlib.pyplot as plt
except ImportError as exc:
    raise MissingBackendError(
        "Matplotlib is required for qvm.visual. "
        'Install it with: pip install "quantum-virtual-machine[viz]"'
    ) from exc
import numpy as np
from qvm.ir import QuantumCircuit
from qvm.parameter import resolve_param


def plot_histogram(data, title="Quantum State Probabilities"):
    """Plot a histogram of measurement probabilities or counts."""
    if isinstance(data, np.ndarray):
        num_states = len(data)
        num_qubits = int(np.log2(num_states))
        clean_data = {}
        for i, prob in enumerate(data):
            if prob > 1e-10:
                label = f"{i:0{num_qubits}b}"
                clean_data[label] = float(prob)
        data_to_plot = clean_data
    elif isinstance(data, dict):
        data_to_plot = data
    else:
        raise ValueError("Data must be a numpy array of probabilities or a dictionary of counts.")

    sorted_keys = sorted(data_to_plot.keys())
    sorted_values = [data_to_plot[k] for k in sorted_keys]

    fig, ax = plt.subplots(figsize=(min(14.0, max(6.0, len(sorted_keys) * 0.65)), 4.5))
    bars = ax.bar(sorted_keys, sorted_values, color="#3b82f6", edgecolor="#1e293b")

    for bar in bars:
        height = bar.get_height()
        fmt = f"{int(height)}" if float(height).is_integer() and height > 1.0 else f"{height:.3f}"
        ax.text(bar.get_x() + bar.get_width() / 2.0, height, fmt, ha="center", va="bottom", fontsize=8)

    ax.set_xlabel("States")
    ax.set_ylabel("Probability / Counts")
    ax.set_title(title)
    ax.tick_params(axis="x", rotation=45)
    ax.grid(axis="y", linestyle="--", alpha=0.5)
    fig.tight_layout()
    return fig


def plot_circuit(circuit: QuantumCircuit, title="Quantum Circuit"):
    """Visualize a QuantumCircuit across all supported 1Q, 2Q, 3Q, measure, and barrier ops."""
    if not isinstance(circuit, QuantumCircuit):
        raise TypeError("Input must be a QuantumCircuit object.")

    num_qubits = circuit.num_qubits
    ops = [op for op in circuit.operations if op["name"] not in ("label", "jump", "classical_op")]
    depth = max(1, len(ops))

    fig_w = min(24.0, max(7.0, depth * 0.85))
    fig_h = min(14.0, max(3.0, num_qubits * 0.85 + 1.0))
    fig, ax = plt.subplots(figsize=(fig_w, fig_h))

    ax.set_xlim(-0.5, depth + 0.5)
    ax.set_ylim(-0.7, num_qubits - 0.3)
    ax.set_yticks(range(num_qubits))
    ax.set_yticklabels([f"q[{i}]" for i in range(num_qubits)])
    ax.set_xticks([])
    ax.invert_yaxis()

    for i in range(num_qubits):
        ax.hlines(i, -0.3, depth + 0.3, color="#64748b", linewidth=1.2, zorder=1)

    for step, op in enumerate(ops):
        name = op["name"]
        qubits = op["qubits"]
        params = [float(resolve_param(p)) for p in op.get("params", [])]
        x_pos = step + 0.5

        if name == "barrier":
            y_min = min(qubits) - 0.35 if qubits else -0.35
            y_max = max(qubits) + 0.35 if qubits else num_qubits - 0.65
            ax.vlines(x_pos, y_min, y_max, color="#94a3b8", linestyle="--", linewidth=1.4, zorder=2)
            continue

        if len(qubits) == 1:
            q = qubits[0]
            edge = "#0ea5e9" if name == "measure" else "#7c3aed"
            rect = plt.Rectangle((x_pos - 0.32, q - 0.3), 0.64, 0.6, facecolor="white", edgecolor=edge, linewidth=1.3, zorder=2)
            ax.add_patch(rect)
            label = "M" if name == "measure" else name.upper()
            if params:
                label += f"\n({params[0]:.2f})"
            if op.get("condition"):
                c = op["condition"]
                label += f"\nif {c['register']}[{c['index']}]={c['value']}"
            ax.text(x_pos, q, label, ha="center", va="center", fontsize=8, zorder=3)

        elif len(qubits) == 2:
            q0, q1 = qubits[0], qubits[1]
            ax.vlines(x_pos, min(q0, q1), max(q0, q1), color="#0f172a", linewidth=1.3, zorder=1)
            if name == "cx":
                ax.plot(x_pos, q0, "o", color="#0f172a", markersize=6, zorder=3)
                ax.plot(x_pos, q1, "o", color="#7c3aed", markerfacecolor="white", markersize=11, zorder=2)
                ax.text(x_pos, q1, "+", ha="center", va="center", color="#7c3aed", fontsize=11, zorder=3)
            elif name == "cz":
                ax.plot(x_pos, q0, "o", color="#0f172a", markersize=6, zorder=3)
                ax.plot(x_pos, q1, "o", color="#0f172a", markersize=6, zorder=3)
            elif name == "swap":
                ax.plot(x_pos, q0, "x", color="#d97706", markersize=8, markeredgewidth=2, zorder=3)
                ax.plot(x_pos, q1, "x", color="#d97706", markersize=8, markeredgewidth=2, zorder=3)
            else:
                tag = name.upper() + (f"({params[0]:.2f})" if params else "")
                for q in (q0, q1):
                    rect = plt.Rectangle((x_pos - 0.32, q - 0.25), 0.64, 0.5, facecolor="#f8fafc", edgecolor="#0284c7", linewidth=1.2, zorder=2)
                    ax.add_patch(rect)
                    ax.text(x_pos, q, tag, ha="center", va="center", fontsize=7, zorder=3)

        elif len(qubits) >= 3:
            y_min, y_max = min(qubits), max(qubits)
            ax.vlines(x_pos, y_min, y_max, color="#0f172a", linewidth=1.3, zorder=1)
            for ctrl in qubits[:-1]:
                ax.plot(x_pos, ctrl, "o", color="#0f172a", markersize=6, zorder=3)
            tgt = qubits[-1]
            if name in ("ccx", "toffoli", "mcx"):
                ax.plot(x_pos, tgt, "o", color="#7c3aed", markerfacecolor="white", markersize=11, zorder=2)
                ax.text(x_pos, tgt, "+", ha="center", va="center", color="#7c3aed", fontsize=11, zorder=3)
            else:
                rect = plt.Rectangle((x_pos - 0.32, tgt - 0.25), 0.64, 0.5, facecolor="white", edgecolor="#7c3aed", linewidth=1.2, zorder=2)
                ax.add_patch(rect)
                ax.text(x_pos, tgt, name.upper(), ha="center", va="center", fontsize=7.5, zorder=3)

    ax.set_title(title)
    fig.tight_layout()
    return fig
