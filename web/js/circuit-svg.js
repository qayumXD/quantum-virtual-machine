// web/js/circuit-svg.js — Client-side SVG Quantum Circuit Renderer (All 22 gates + Amber SWAP Diff)

import { escapeHtml } from "./api.js";

/** ASAP column packing; a multi-qubit op blocks every wire it spans (mirrored by qvm.stepper.pack_columns). */
export function packColumns(ops, numQubits) {
  const nextCol = new Array(Math.max(1, numQubits)).fill(0);
  const placed = [];
  for (const op of ops) {
    const name = op.name;
    if (name === "label" || name === "jump" || name === "classical_op") continue;
    const qs = (op.qubits || []).map(Number);
    if (!qs.length) continue;
    const spanMin = Math.min(...qs);
    const spanMax = Math.max(...qs);
    let col = 0;
    for (let q = spanMin; q <= spanMax; q++) {
      if (nextCol[q] > col) col = nextCol[q];
    }
    placed.push({ op, col, qs, spanMin, spanMax });
    for (let q = spanMin; q <= spanMax; q++) {
      nextCol[q] = col + 1;
    }
  }
  const numCols = Math.max(1, ...nextCol);
  return { placed, numCols };
}

export function computeCircuitMetrics(logicalOps = [], physicalOps = []) {
  const countCx = (ops) => ops.filter((o) => o.name === "cx").length;
  const countSwap = (ops) => ops.filter((o) => o.name === "swap").length;
  const logCx = countCx(logicalOps);
  const physCx = countCx(physicalOps);
  const swaps = countSwap(physicalOps);
  const extraCx = Math.max(0, physCx - logCx) + swaps * 3;
  return {
    logicalGates: logicalOps.length,
    physicalGates: physicalOps.length,
    logicalCx: logCx,
    physicalCx: physCx,
    swaps,
    extraCx,
  };
}

const GATE_DISPLAY = {
  sdg: "S†",
  tdg: "T†",
  sxdg: "SX†",
  id: "I",
};

const PI_FRACTIONS = [
  [Math.PI, "π"],
  [-Math.PI, "−π"],
  [Math.PI / 2, "π/2"],
  [-Math.PI / 2, "−π/2"],
  [Math.PI / 3, "π/3"],
  [-Math.PI / 3, "−π/3"],
  [(2 * Math.PI) / 3, "2π/3"],
  [(-2 * Math.PI) / 3, "−2π/3"],
  [Math.PI / 4, "π/4"],
  [-Math.PI / 4, "−π/4"],
  [(3 * Math.PI) / 4, "3π/4"],
  [(-3 * Math.PI) / 4, "−3π/4"],
  [Math.PI / 6, "π/6"],
  [-Math.PI / 6, "−π/6"],
];

function formatAngle(rad) {
  const v = Number(rad);
  if (!Number.isFinite(v)) return String(rad);
  for (const [ref, label] of PI_FRACTIONS) {
    if (Math.abs(v - ref) < 1e-5) return label;
  }
  return v.toFixed(2);
}

function gateLabel(name) {
  return GATE_DISPLAY[name] || name.toUpperCase();
}

function gateTooltip(name, qs, params, cond) {
  const pStr = params.length ? `(${params.map(formatAngle).join(", ")})` : "";
  const qStr = qs.map((q) => `q[${q}]`).join(", ");
  const cStr = cond ? ` [if ${cond.register}[${cond.index}]=${cond.value}]` : "";
  return `${name}${pStr} ${qStr}${cStr}`;
}

export function renderCircuitSvg(container, ops, numQubits, options = {}) {
  // cursorColumn: step-through position; -1 = before the first column, k = after column k.
  const { highlightRouting = false, layout = null, cursorColumn = null } = options;
  if (!ops || !ops.length || !numQubits) {
    container.innerHTML = `<div class="empty-state">No circuit operations to display.</div>`;
    return;
  }

  const { placed, numCols } = packColumns(ops, numQubits);
  const rowH = 44;
  const colW = 64;
  const padL = 62;
  const padR = 24;
  const padT = 18;
  const padB = 18;

  const width = Math.max(460, padL + numCols * colW + padR);
  const height = padT + numQubits * rowH + padB;

  // Invert final layout physical -> logical for informative wire labels
  const physToLog = {};
  if (layout && highlightRouting) {
    for (const [l, p] of Object.entries(layout)) {
      physToLog[Number(p)] = Number(l);
    }
  } else if (highlightRouting) {
    for (let q = 0; q < numQubits; q++) physToLog[q] = q; // unrouted run: physical == logical
  }
  // Wires that carry at least one operation (idle device qubits are dimmed in the physical view)
  const busy = new Set(placed.flatMap((it) => it.qs));

  let svg = `<svg viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="img" aria-label="Quantum circuit diagram with ${numQubits} ${highlightRouting ? "physical" : "logical"} qubits and ${placed.length} operations">`;

  // Qubit wires and labels: physical view names every wire P<n> and tags the logical qubit it carries;
  // logical view uses q[i]. Never mix the two schemes on one diagram.
  for (let q = 0; q < numQubits; q++) {
    const y = padT + q * rowH + rowH / 2;
    if (highlightRouting) {
      const mappedLog = physToLog[q];
      const idle = mappedLog === undefined && !busy.has(q);
      const opacity = idle ? 0.45 : 1;
      const labelY = mappedLog !== undefined ? y - 1 : y + 4;
      svg += `<text x="${padL - 10}" y="${labelY}" text-anchor="end" fill="var(--text-secondary)" font-family="var(--font-mono)" font-size="11" font-weight="600" opacity="${opacity}">P${q}</text>`;
      if (mappedLog !== undefined) {
        svg += `<text x="${padL - 10}" y="${y + 11}" text-anchor="end" fill="var(--accent-text)" font-family="var(--font-mono)" font-size="9.5">· q${mappedLog}</text>`;
      }
      svg += `<line x1="${padL}" y1="${y}" x2="${width - padR}" y2="${y}" stroke="var(--border-control)" stroke-width="1.4" opacity="${opacity}"${idle ? ' stroke-dasharray="2 4"' : ""} />`;
    } else {
      svg += `<text x="${padL - 10}" y="${y + 4}" text-anchor="end" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="11">q[${q}]</text>`;
      svg += `<line x1="${padL}" y1="${y}" x2="${width - padR}" y2="${y}" stroke="var(--border-control)" stroke-width="1.4" />`;
    }
  }

  // Step-through cursor: shade the columns already applied and mark where the state is shown.
  if (cursorColumn !== null && cursorColumn !== undefined) {
    const xEnd = padL + (Number(cursorColumn) + 1) * colW;
    if (xEnd > padL) {
      svg += `<rect x="${padL}" y="${padT - 8}" width="${xEnd - padL}" height="${numQubits * rowH + 16}" fill="var(--accent)" opacity="0.08" />`;
    }
    svg += `<line class="circuit-cursor" x1="${xEnd}" y1="${padT - 10}" x2="${xEnd}" y2="${padT + numQubits * rowH + 8}" stroke="var(--accent-text)" stroke-width="2" />`;
  }

  // Operations
  for (const item of placed) {
    const { op, col, qs, spanMin, spanMax } = item;
    const cx = padL + col * colW + colW / 2;
    const name = op.name;
    const params = op.params || [];
    const cond = op.condition;

    if (name === "barrier") {
      const y1 = padT + spanMin * rowH + 6;
      const y2 = padT + (spanMax + 1) * rowH - 6;
      svg += `<line x1="${cx}" y1="${y1}" x2="${cx}" y2="${y2}" stroke="var(--text-muted)" stroke-dasharray="4 3" stroke-width="1.6" />`;
      continue;
    }

    // Vertical connector for multi-qubit ops
    if (qs.length >= 2) {
      const y1 = padT + spanMin * rowH + rowH / 2;
      const y2 = padT + spanMax * rowH + rowH / 2;
      const lineColor = name === "swap" ? "var(--warn)" : "var(--accent-text)";
      svg += `<line x1="${cx}" y1="${y1}" x2="${cx}" y2="${y2}" stroke="${lineColor}" stroke-width="2" />`;
    }

    const titleTag = `<title>${escapeHtml(gateTooltip(name, qs, params, cond))}</title>`;

    if (name === "swap" && qs.length === 2) {
      // Highlight inserted SWAPs clearly in amber
      svg += `<g>${titleTag}`;
      for (const q of qs) {
        const y = padT + q * rowH + rowH / 2;
        svg += `<rect x="${cx - 12}" y="${y - 12}" width="24" height="24" rx="5" fill="var(--warn-bg)" stroke="var(--warn)" stroke-width="1.6" />`;
        svg += `<line x1="${cx - 6}" y1="${y - 6}" x2="${cx + 6}" y2="${y + 6}" stroke="var(--warn)" stroke-width="2" />`;
        svg += `<line x1="${cx + 6}" y1="${y - 6}" x2="${cx - 6}" y2="${y + 6}" stroke="var(--warn)" stroke-width="2" />`;
      }
      svg += `</g>`;
      continue;
    }

    if (name === "cx" && qs.length === 2) {
      const yc = padT + qs[0] * rowH + rowH / 2;
      const yt = padT + qs[1] * rowH + rowH / 2;
      svg += `<g>${titleTag}`;
      svg += `<circle cx="${cx}" cy="${yc}" r="5" fill="var(--accent-text)" />`;
      svg += `<circle cx="${cx}" cy="${yt}" r="11" fill="var(--bg-surface)" stroke="var(--accent-text)" stroke-width="1.8" />`;
      svg += `<line x1="${cx - 6}" y1="${yt}" x2="${cx + 6}" y2="${yt}" stroke="var(--accent-text)" stroke-width="1.8" />`;
      svg += `<line x1="${cx}" y1="${yt - 6}" x2="${cx}" y2="${yt + 6}" stroke="var(--accent-text)" stroke-width="1.8" />`;
      svg += `</g>`;
      continue;
    }

    if ((name === "cz" || name === "mcz") && qs.length >= 2) {
      svg += `<g>${titleTag}`;
      for (const q of qs) {
        const y = padT + q * rowH + rowH / 2;
        svg += `<circle cx="${cx}" cy="${y}" r="5.5" fill="var(--cyan)" />`;
      }
      svg += `</g>`;
      continue;
    }

    if ((name === "ccx" || name === "toffoli" || name === "mcx") && qs.length >= 3) {
      svg += `<g>${titleTag}`;
      for (let i = 0; i < qs.length - 1; i++) {
        const yc = padT + qs[i] * rowH + rowH / 2;
        svg += `<circle cx="${cx}" cy="${yc}" r="5" fill="var(--accent-text)" />`;
      }
      const yt = padT + qs[qs.length - 1] * rowH + rowH / 2;
      svg += `<circle cx="${cx}" cy="${yt}" r="11" fill="var(--bg-surface)" stroke="var(--accent-text)" stroke-width="1.8" />`;
      svg += `<line x1="${cx - 6}" y1="${yt}" x2="${cx + 6}" y2="${yt}" stroke="var(--accent-text)" stroke-width="1.8" />`;
      svg += `<line x1="${cx}" y1="${yt - 6}" x2="${cx}" y2="${yt + 6}" stroke="var(--accent-text)" stroke-width="1.8" />`;
      svg += `</g>`;
      continue;
    }

    if (["cp", "mcp", "mcrx", "mcry", "mcrz"].includes(name) && qs.length >= 2) {
      const targetName = name === "cp" || name === "mcp" ? "P" : name.slice(2).toUpperCase();
      const pText = params.length ? formatAngle(params[0]) : "";
      const stroke = cond ? "var(--warn)" : "var(--cyan)";
      const fill = cond ? "var(--warn-bg)" : "var(--bg-elevated)";
      svg += `<g>${titleTag}`;
      for (let i = 0; i < qs.length - 1; i++) {
        const yc = padT + qs[i] * rowH + rowH / 2;
        svg += `<circle cx="${cx}" cy="${yc}" r="5" fill="var(--accent-text)" />`;
      }
      const yt = padT + qs[qs.length - 1] * rowH + rowH / 2;
      svg += `<rect x="${cx - 23}" y="${yt - 16}" width="46" height="32" rx="5" fill="${fill}" stroke="${stroke}" stroke-width="1.5" />`;
      if (pText) {
        svg += `<text x="${cx}" y="${yt - 2}" text-anchor="middle" fill="var(--text-primary)" font-family="var(--font-mono)" font-size="11" font-weight="700">${escapeHtml(targetName)}</text>`;
        svg += `<text x="${cx}" y="${yt + 11}" text-anchor="middle" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="10">${escapeHtml(pText)}</text>`;
      } else {
        svg += `<text x="${cx}" y="${yt + 4}" text-anchor="middle" fill="var(--text-primary)" font-family="var(--font-mono)" font-size="12" font-weight="700">${escapeHtml(targetName)}</text>`;
      }
      svg += `</g>`;
      continue;
    }

    if (name === "measure") {
      const y = padT + qs[0] * rowH + rowH / 2;
      svg += `<g>${titleTag}`;
      svg += `<rect x="${cx - 17}" y="${y - 14}" width="34" height="28" rx="5" fill="var(--bg-elevated)" stroke="var(--cyan)" stroke-width="1.5" />`;
      svg += `<path d="M ${cx - 8} ${y + 5} A 8 8 0 0 1 ${cx + 8} ${y + 5}" fill="none" stroke="var(--cyan)" stroke-width="1.4" />`;
      svg += `<line x1="${cx}" y1="${y + 5}" x2="${cx + 6}" y2="${y - 6}" stroke="var(--cyan)" stroke-width="1.4" />`;
      svg += `</g>`;
      continue;
    }

    // Generic 1Q or parameterized 2Q/3Q gate boxes
    const pText = params.length ? formatAngle(params[0]) : "";
    const isRot = params.length > 0;
    const stroke = cond ? "var(--warn)" : isRot ? "var(--cyan)" : "var(--accent-text)";
    const fill = cond ? "var(--warn-bg)" : "var(--bg-elevated)";
    svg += `<g>${titleTag}`;
    for (const q of qs) {
      const y = padT + q * rowH + rowH / 2;
      svg += `<rect x="${cx - 23}" y="${y - 16}" width="46" height="32" rx="5" fill="${fill}" stroke="${stroke}" stroke-width="1.5" />`;
      if (pText) {
        svg += `<text x="${cx}" y="${y - 2}" text-anchor="middle" fill="var(--text-primary)" font-family="var(--font-mono)" font-size="11" font-weight="700">${escapeHtml(gateLabel(name))}</text>`;
        svg += `<text x="${cx}" y="${y + 11}" text-anchor="middle" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="10">${escapeHtml(pText)}</text>`;
      } else {
        svg += `<text x="${cx}" y="${y + 4}" text-anchor="middle" fill="var(--text-primary)" font-family="var(--font-mono)" font-size="12" font-weight="700">${escapeHtml(gateLabel(name))}</text>`;
      }
      if (cond) {
        const badge = `${cond.register}[${cond.index}]=${cond.value}`;
        svg += `<text x="${cx}" y="${y - 19}" text-anchor="middle" fill="var(--warn)" font-family="var(--font-mono)" font-size="9.5">if ${escapeHtml(badge)}</text>`;
      }
    }
    svg += `</g>`;
  }

  svg += `</svg>`;
  container.innerHTML = svg;
}
