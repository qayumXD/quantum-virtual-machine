// web/js/topology-svg.js — Interactive SVG Hardware Coupling Map with Click-to-Degrade TLS Faults

import { escapeHtml } from "./api.js";

const PRESET_COORDS = {
  fake_5q: [[50, 95], [135, 95], [220, 95], [305, 95], [390, 95]],
  qiskit_generic_5q_v2: [[50, 95], [135, 95], [220, 95], [305, 95], [390, 95]],
  fake_5q_bowtie: [[85, 45], [85, 145], [220, 95], [355, 45], [355, 145]],
  fake_5q_drifting: [[85, 45], [85, 145], [220, 95], [355, 45], [355, 145]],
  fake_4q_ring: [[125, 45], [315, 45], [315, 145], [125, 145]],
  fake_7q: [[40, 95], [100, 95], [160, 95], [220, 95], [280, 95], [340, 95], [400, 95]],
  fake_7q_hetero: [[90, 50], [220, 50], [350, 50], [220, 120], [115, 165], [220, 165], [325, 165]],
  heavy_hex_7q_drift: [[90, 45], [220, 45], [350, 45], [220, 105], [90, 160], [220, 160], [350, 160]],
};

function getNodeCoords(deviceId, numQubits) {
  if (PRESET_COORDS[deviceId] && PRESET_COORDS[deviceId].length === numQubits) {
    return PRESET_COORDS[deviceId];
  }
  const coords = [];
  const cols = Math.min(numQubits, 6);
  const rows = Math.ceil(numQubits / cols);
  for (let i = 0; i < numQubits; i++) {
    const r = Math.floor(i / cols);
    const c = i % cols;
    const x = 55 + (cols > 1 ? (c / (cols - 1)) * 330 : 165);
    const y = rows > 1 ? 45 + (r / (rows - 1)) * 110 : 95;
    coords.push([x, y]);
  }
  return coords;
}

function edgeColor(err, isDegraded) {
  if (isDegraded || err >= 0.05) return "var(--bad)";
  if (err >= 0.015) return "var(--warn)";
  return "var(--good)";
}

export function renderTopologySvg(container, deviceSpec, options = {}) {
  const { layout = null, degradedEdge = null, degradedError = 0.14, onEdgeClick = null } = options;
  if (!deviceSpec) {
    container.innerHTML = `<div class="empty-state">Select a hardware device profile to inspect its coupling graph.</div>`;
    return;
  }

  const n = deviceSpec.num_qubits;
  const coords = getNodeCoords(deviceSpec.id || deviceSpec.name, n);
  const edges = deviceSpec.edges || [];
  const edgeErrors = deviceSpec.edge_errors || {};
  const tlsSet = new Set(deviceSpec.tls_edges || []);
  const physToLog = {};
  if (layout) {
    for (const [l, p] of Object.entries(layout)) {
      physToLog[Number(p)] = Number(l);
    }
  }

  const degKey = degradedEdge ? `${Math.min(degradedEdge[0], degradedEdge[1])}-${Math.max(degradedEdge[0], degradedEdge[1])}` : null;

  let svg = `<svg viewBox="0 0 440 195" width="100%" height="195" role="group" aria-label="Coupling map of ${escapeHtml(deviceSpec.name)}: qubits and the links between them">`;

  // Draw edges first
  for (const [u, v] of edges) {
    const [x1, y1] = coords[u];
    const [x2, y2] = coords[v];
    const key = `${Math.min(u, v)}-${Math.max(u, v)}`;
    const isDeg = key === degKey;
    const baseErr = edgeErrors[key] ?? 0.01;
    const shownErr = isDeg ? degradedError : baseErr;
    const color = edgeColor(shownErr, isDeg);
    const mx = (x1 + x2) / 2;
    const my = (y1 + y2) / 2;
    const isTls = tlsSet.has(key) || isDeg;

    const edgeLabel = `Link P${u} to P${v}, ${(shownErr * 100).toFixed(1)}% two-qubit error${isDeg ? ", injected fault" : ""}. Press Enter to ${isDeg ? "clear the fault" : "inject a fault"}.`;
    // Keyboard reachable (WCAG 2.1.1): each link is a focusable button inside the graph group.
    svg += `<g class="topo-edge-group" data-edge="${u},${v}"${onEdgeClick ? ` role="button" tabindex="0" aria-label="${escapeHtml(edgeLabel)}"` : ""}>`;
    svg += `<line class="topo-edge-focus" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke-width="9" stroke-linecap="round" />`;
    svg += `<line class="topo-edge" data-edge="${u},${v}" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${color}" stroke-width="${isDeg ? 4.5 : 3}" stroke-dasharray="${isTls ? "6 3" : ""}" />`;
    // Wide invisible hit target for easy clicking
    svg += `<line class="topo-edge" data-edge="${u},${v}" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="transparent" stroke-width="16" />`;
    svg += `<rect x="${mx - 22}" y="${my - 10}" width="44" height="19" rx="4" fill="var(--bg-surface)" stroke="${color}" stroke-width="1" pointer-events="none" />`;
    svg += `<text x="${mx}" y="${my + 3}" text-anchor="middle" fill="${color}" font-family="var(--font-mono)" font-size="9.5" font-weight="700" pointer-events="none">${(shownErr * 100).toFixed(1)}%</text>`;
    svg += `</g>`;
  }

  // Draw qubit nodes
  for (let q = 0; q < n; q++) {
    const [x, y] = coords[q];
    const mappedLog = physToLog[q];
    const active = mappedLog !== undefined;
    const fill = active ? "var(--accent)" : "var(--bg-elevated)";
    const stroke = active ? "var(--border-focus)" : "var(--border-control)";
    const textFill = active ? "#ffffff" : "var(--text-primary)";

    svg += `<circle cx="${x}" cy="${y}" r="18" fill="${fill}" stroke="${stroke}" stroke-width="2" />`;
    svg += `<text x="${x}" y="${y + (active ? -1 : 4)}" text-anchor="middle" fill="${textFill}" font-family="var(--font-mono)" font-size="11" font-weight="700">P${q}</text>`;
    if (active) {
      svg += `<text x="${x}" y="${y + 11}" text-anchor="middle" fill="#e2e8f0" font-family="var(--font-mono)" font-size="9">q[${mappedLog}]</text>`;
    }
  }

  svg += `</svg>`;
  container.innerHTML = svg;

  if (onEdgeClick) {
    container.querySelectorAll(".topo-edge-group[data-edge]").forEach((el) => {
      const edgeStr = el.getAttribute("data-edge");
      const activate = () => {
        if (!edgeStr) return;
        onEdgeClick(edgeStr);
        // The graph re-renders; keep keyboard focus on the same link.
        container.querySelector(`.topo-edge-group[data-edge="${edgeStr}"]`)?.focus();
      };
      el.addEventListener("click", activate);
      el.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          activate();
        }
      });
    });
  }
}
