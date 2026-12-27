// web/js/topology-svg.js — Interactive SVG Hardware Coupling Map with Click-to-Degrade TLS Faults

import { escapeHtml } from "./api.js";

const PRESET_COORDS = {
  fake_5q: [[50, 95], [135, 95], [220, 95], [305, 95], [390, 95]],
  qiskit_generic_5q_v2: [[50, 95], [135, 95], [220, 95], [305, 95], [390, 95]],
  fake_5q_bowtie: [[85, 45], [85, 145], [220, 95], [355, 45], [355, 145]],
  fake_5q_drifting: [[85, 45], [85, 145], [220, 95], [355, 45], [355, 145]],
  fake_4q_ring: [[125, 45], [315, 45], [315, 145], [125, 145]],
  fake_7q: [[60, 48], [166, 48], [274, 48], [380, 48], [166, 148], [274, 148], [380, 148]],
  fake_7q_hetero: [[60, 48], [166, 48], [274, 48], [380, 48], [166, 148], [274, 148], [380, 148]],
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

/**
 * Risk-adjusted link error after `stalenessHours` without recalibration, as the drift-aware router
 * sees it: min(0.99, μ + κ·σ·√Δt). Port of TargetArchitecture.effective_edge_error.
 */
export function effectiveEdgeError(mu, sigma, kappa, stalenessHours) {
  const eff = Number(mu) + Number(kappa) * Number(sigma) * Math.sqrt(Math.max(0, Number(stalenessHours)));
  return Math.min(0.99, Math.max(1e-9, eff));
}

/** Chance that a TLS link has spiked by `stalenessHours`: p·min(1, Δt) (DeviceBackend.sample_drifted_noise_model). */
export function tlsSpikeChance(pSpike, stalenessHours) {
  return Number(pSpike) * Math.min(1, Math.max(0, Number(stalenessHours)));
}

// Two decimals, so labels match the calibrated rates quoted in the docs (1.85%, not a rounded 1.8%).
const pctText = (x) => `${(x * 100).toFixed(2)}%`;

function edgeColor(err, isDegraded) {
  if (isDegraded || err >= 0.05) return "var(--bad)";
  if (err >= 0.015) return "var(--warn)";
  return "var(--good)";
}

export function renderTopologySvg(container, deviceSpec, options = {}) {
  const {
    layout = null,
    degradedEdge = null,
    degradedError = 0.14,
    onEdgeClick = null,
    kappa = 0, // with kappa 0 the labels are the calibrated errors
    stalenessHours = 0,
  } = options;
  if (!deviceSpec) {
    container.innerHTML = `<div class="empty-state">Select a hardware device profile to inspect its coupling graph.</div>`;
    return;
  }

  const n = deviceSpec.num_qubits;
  const coords = getNodeCoords(deviceSpec.id || deviceSpec.name, n);
  const edges = deviceSpec.edges || [];
  const edgeErrors = deviceSpec.edge_errors || {};
  const edgeStds = deviceSpec.edge_error_stds || {};
  const tlsProfiles = deviceSpec.tls_profiles || {};
  const tlsSet = new Set([...(deviceSpec.tls_edges || []), ...Object.keys(tlsProfiles)]);
  const dt = Math.max(0, Number(stalenessHours) || 0);
  const k = Math.max(0, Number(kappa) || 0);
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
    const sigma = edgeStds[key] ?? 0;
    const shownErr = isDeg ? degradedError : effectiveEdgeError(baseErr, sigma, k, dt);
    const tls = tlsProfiles[key];
    const spike = tls && !isDeg ? tlsSpikeChance(tls.p_spike, dt) : null;
    const color = edgeColor(shownErr, isDeg);
    const mx = (x1 + x2) / 2;
    const my = (y1 + y2) / 2;
    const isTls = tlsSet.has(key) || isDeg;

    const driftNote = isDeg
      ? ", injected fault"
      : sigma > 0 && k > 0 && dt > 0
        ? ` after ${dt.toFixed(1)} h (calibrated ${pctText(baseErr)})`
        : "";
    const spikeNote = spike != null ? `, ${Math.round(spike * 100)}% chance of a defect spike to ${pctText(tls.err_spike)}` : "";
    const edgeLabel = `Link P${u} to P${v}, ${pctText(shownErr)} two-qubit error${driftNote}${spikeNote}. Press Enter to ${isDeg ? "clear the fault" : "inject a fault"}.`;
    // Keyboard reachable (WCAG 2.1.1): each link is a focusable button inside the graph group.
    svg += `<g class="topo-edge-group" data-edge="${u},${v}"${onEdgeClick ? ` role="button" tabindex="0" aria-label="${escapeHtml(edgeLabel)}"` : ""}>`;
    svg += `<title>${escapeHtml(edgeLabel.replace(/ Press Enter.*$/, ""))}</title>`;
    svg += `<line class="topo-edge-focus" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke-width="9" stroke-linecap="round" />`;
    svg += `<line class="topo-edge" data-edge="${u},${v}" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${color}" stroke-width="${isDeg ? 4.5 : 3}" stroke-dasharray="${isTls ? "6 3" : ""}" />`;
    // Wide invisible hit target for easy clicking
    svg += `<line class="topo-edge" data-edge="${u},${v}" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="transparent" stroke-width="16" />`;
    svg += `<rect x="${mx - 25}" y="${my - 10}" width="50" height="20" rx="4" fill="var(--bg-surface)" stroke="${color}" stroke-width="1" pointer-events="none" />`;
    svg += `<text x="${mx}" y="${my + 3}" text-anchor="middle" fill="${color}" font-family="var(--font-mono)" font-size="9.5" font-weight="700" pointer-events="none">${pctText(shownErr)}</text>`;
    if (spike != null) {
      svg += `<text x="${mx}" y="${my + 20}" text-anchor="middle" fill="var(--bad)" font-family="var(--font-mono)" font-size="8.5" font-weight="700" paint-order="stroke" stroke="var(--bg-surface)" stroke-width="3" pointer-events="none">spike ${Math.round(spike * 100)}%</text>`;
    }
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

    svg += `<circle cx="${x}" cy="${y}" r="19" fill="${fill}" stroke="${stroke}" stroke-width="2" />`;
    svg += `<text x="${x}" y="${y + (active ? -1 : 4)}" text-anchor="middle" fill="${textFill}" font-family="var(--font-mono)" font-size="11.5" font-weight="700">P${q}</text>`;
    if (active) {
      svg += `<text x="${x}" y="${y + 11.5}" text-anchor="middle" fill="#ffffff" font-family="var(--font-mono)" font-size="10.5">q[${mappedLog}]</text>`;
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
