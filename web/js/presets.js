// web/js/presets.js — Curated pedagogical & benchmark presets + QASM/JSON format auto-detection

export const PRESETS = [
  {
    id: "bell",
    label: "Bell State (2Q Entanglement)",
    // Landing default is ideal + logical (exact 50/50); realistic noise is an explicit opt-in.
    engine: "statevector",
    device: "",
    routing: "risk_fsabre",
    shots: 1000,
    vqaEvals: 1,
    pauli: '{"ZZ": 1.0}',
    zne: false,
    code: `OPENQASM 3.0;
include "stdgates.inc";
qubit[2] q;
bit[2] c;

// Bell State |Φ+⟩ = (|00⟩ + |11⟩) / √2
h q[0];
cx q[0], q[1];

c[0] = measure q[0];
c[1] = measure q[1];`,
  },
  {
    id: "qaoa_q30",
    label: "QAOA MaxCut 4Q (q30 Benchmark)",
    engine: "density_matrix",
    device: "fake_5q_drifting",
    routing: "risk_fsabre",
    shots: 1500,
    vqaEvals: 100,
    pauli: '{"ZZII": -0.5, "IZZI": -0.5, "IIZZ": -0.5, "ZIIZ": -0.5}',
    zne: true,
    code: `OPENQASM 3.0;
include "stdgates.inc";
qubit[4] q;
bit[4] c;

// 4-Qubit Ring MaxCut QAOA (p=1, γ=pi/4, β=pi/4)
h q[0]; h q[1]; h q[2]; h q[3];

cx q[0], q[1]; rz(pi/4) q[1]; cx q[0], q[1];
cx q[1], q[2]; rz(pi/4) q[2]; cx q[1], q[2];
cx q[2], q[3]; rz(pi/4) q[3]; cx q[2], q[3];
cx q[3], q[0]; rz(pi/4) q[0]; cx q[3], q[0];

rx(pi/4) q[0]; rx(pi/4) q[1]; rx(pi/4) q[2]; rx(pi/4) q[3];`,
  },
  {
    id: "vqe_h2",
    label: "VQE H₂ Ground State (q31 Benchmark)",
    engine: "density_matrix",
    device: "fake_5q_bowtie",
    routing: "risk_fsabre",
    shots: 2000,
    vqaEvals: 100,
    pauli: '{"II": -1.052373, "IZ": 0.397937, "ZI": -0.397937, "ZZ": -0.011280, "XX": 0.180931}',
    zne: true,
    code: `OPENQASM 3.0;
include "stdgates.inc";
qubit[2] q;
bit[2] c;

// H₂ Minimal STO-3G UCCSD Ansatz (near optimal θ ≈ -0.223)
x q[0];
ry(-0.223) q[1];
cx q[1], q[0];`,
  },
  {
    id: "ghz5",
    label: "5-Qubit GHZ Drift Test (q02)",
    engine: "density_matrix",
    device: "fake_5q_drifting",
    routing: "risk_fsabre",
    shots: 1000,
    vqaEvals: 1,
    pauli: '{"ZZZZZ": 1.0}',
    zne: false,
    code: `OPENQASM 3.0;
qubit[5] q;
bit[5] c;

// 5-Qubit GHZ State
h q[0];
cx q[0], q[1];
cx q[1], q[2];
cx q[2], q[3];
cx q[3], q[4];`,
  },
  {
    id: "teleport",
    label: "Quantum Teleportation (QASM 3 Dynamic)",
    engine: "statevector",
    device: "",
    routing: "sabre",
    shots: 500,
    vqaEvals: 1,
    pauli: "",
    zne: false,
    code: `OPENQASM 3.0;
qubit[3] q;
bit[2] c;

// Prepare |+⟩ on q[0] and teleport to q[2]
h q[0];
h q[1];
cx q[1], q[2];
cx q[0], q[1];
h q[0];

c[0] = measure q[0];
c[1] = measure q[1];
if (c[1] == 1) { x q[2]; }
if (c[0] == 1) { z q[2]; }`,
  },
  {
    id: "grover3",
    label: "Grover 3Q Search (Marked |101⟩)",
    engine: "statevector",
    device: "",
    routing: "sabre",
    shots: 1000,
    vqaEvals: 1,
    pauli: '{"ZZZ": 1.0}',
    zne: false,
    code: `OPENQASM 3.0;
qubit[3] q;
bit[3] c;

// Superposition
h q[0]; h q[1]; h q[2];

// Oracle for |101⟩
x q[1];
h q[2];
ccx q[0], q[1], q[2];
h q[2];
x q[1];

// Diffusion
h q[0]; h q[1]; h q[2];
x q[0]; x q[1]; x q[2];
h q[2];
ccx q[0], q[1], q[2];
h q[2];
x q[0]; x q[1]; x q[2];
h q[0]; h q[1]; h q[2];`,
  },
];

export function detectSourcePayload(text) {
  const trimmed = (text || "").trim();
  if (trimmed.startsWith("[") || trimmed.startsWith("{")) {
    const parsed = JSON.parse(trimmed);
    let ops = parsed;
    let nqubits = null;
    if (!Array.isArray(parsed) && parsed && Array.isArray(parsed.circuit)) {
      ops = parsed.circuit;
      nqubits = parsed.nqubits ?? parsed.num_qubits ?? null;
    }
    if (!Array.isArray(ops)) {
      throw new Error("JSON input must be a list of gate dicts or {circuit: [...], nqubits: N}.");
    }
    if (nqubits === null) {
      let maxQ = 0;
      for (const op of ops) {
        for (const q of op.qubits || []) {
          if (Number(q) > maxQ) maxQ = Number(q);
        }
      }
      nqubits = maxQ + 1;
    }
    return {
      formatLabel: "JSON Circuit",
      source_type: "json",
      circuit: ops,
      nqubits: Number(nqubits),
      qasm: null,
    };
  }
  const isQasm3 = /OPENQASM\s+3/i.test(trimmed);
  return {
    formatLabel: isQasm3 ? "OpenQASM 3" : "OpenQASM 2",
    source_type: "qasm",
    qasm: text,
    circuit: null,
    nqubits: null,
  };
}

export function estimateQubitAndGateCounts(text) {
  const trimmed = (text || "").trim();
  if (trimmed.startsWith("[") || trimmed.startsWith("{")) {
    try {
      const p = detectSourcePayload(text);
      return { qubits: p.nqubits, gates: p.circuit.length, format: p.formatLabel };
    } catch {
      return { qubits: "?", gates: "?", format: "JSON (invalid)" };
    }
  }
  const arrayMatches = [...trimmed.matchAll(/\b(?:qubit|qreg)\s*(?:\[(\d+)\]\s*[A-Za-z_]\w*|[A-Za-z_]\w*\s*\[(\d+)\])/gi)];
  const scalarMatches = [...trimmed.matchAll(/\bqubit\s+[A-Za-z_]\w*\s*;/gi)];
  const qubits =
    arrayMatches.reduce((acc, m) => acc + Number(m[1] || m[2] || 0), 0) + scalarMatches.length;
  const bodyNoComments = trimmed
    .split("\n")
    .map((l) => l.split("//")[0])
    .join(" ");
  const stmts = bodyNoComments
    .split(";")
    .map((s) => s.trim())
    .filter((s) => s && !/^(OPENQASM|include|qubit|bit|qreg|creg)\b/i.test(s));
  const isQasm3 = /OPENQASM\s+3/i.test(trimmed);
  return {
    qubits: qubits || "?",
    gates: stmts.length,
    format: isQasm3 ? "OpenQASM 3" : "OpenQASM 2",
  };
}
