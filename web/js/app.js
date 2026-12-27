// web/js/app.js — QVM 3-Mode Workbench Controller

import { API_BASE, api, escapeHtml, setOnBackendAlive } from "./api.js";
import { PRESETS, detectSourcePayload, estimateQubitAndGateCounts } from "./presets.js";
import { computeCircuitMetrics, renderCircuitSvg } from "./circuit-svg.js";
import { renderTopologySvg } from "./topology-svg.js";
import { renderDistributionChart, renderZneCurveSvg } from "./charts-svg.js";
import { describeComparison, renderCompareResult } from "./compare-panel.js";
import { renderShotExplorer } from "./shot-slider.js";
import { mountInspector } from "./inspector.js";
import {
  MAX_LINK_LENGTH,
  SHARE_SETTINGS,
  buildPreflightJson,
  buildPreflightReport,
  buildShareUrl,
  decodeShare,
  encodeShare,
  shareTokenFromHash,
} from "./share.js";
import {
  classifyTopologies,
  formatUsd,
  renderCostTable,
  renderHelpVsHarmPanel,
  renderTopologyTable,
  zneVerdictLabel,
} from "./cost-panel.js";
import {
  appendLocalHistory,
  clearLocalHistory,
  hydrateDiagrams,
  renderHistoryView,
  renderSafeMarkdown,
} from "./docs-history.js";

const THEME_KEY = "qvm_theme_v1";
const SESSION_SAVED_KEY = "qvm_session_saved_usd_v1";

const state = {
  mode: "studio",
  distTab: "probs",
  regTab: "logical",
  circTab: "physical",
  docTab: "guides",
  exportTab: "qasm2",
  devices: [],
  docs: [],
  activeDocSlug: null,
  lastRun: null,
  lastIdealRun: null, // { code, logicalProbs } for dashed ideal-reference overlay on noisy runs
  lastPreflight: null,
  preflightDirty: false,
  studioDirty: false,
  inspector: null, // step-through: { data, code, pos, view } while open
  lastPreflightRequest: null, // the payload that produced lastPreflight (for the report)
  lastPreflightAt: null,
  lastPreflightShareUrl: null, // link to the checked circuit + settings, when short enough
  pricingCatalog: null, // Promise of /api/pricing (loaded once, for the shot explorer)
  shotExplorer: { report: null, shots: null }, // keeps the slider where it was when the vendor changes
  errorLine: null,
  logs: [],
  runAbort: null,
  preflightAbort: null,
  compareAbort: null,
  lastCompare: null,
  backendOnline: false,
  backendVersion: null,
  connectInFlight: false,
  sessionSavedUsd: Number(sessionStorage.getItem(SESSION_SAVED_KEY) || "0") || 0,
};

const $ = (id) => document.getElementById(id);

// Opt-in "realistic noise" profile used by the ideal → noisy step (drift-aware 5Q device).
const REALISTIC_NOISE = { device: "fake_5q_drifting", engine: "density_matrix", maxDmQubits: 8 };

const historyTabIsOpen = () => state.mode === "docs" && state.docTab === "history";

function announce(text) {
  const el = $("aria-announcer");
  if (el) el.textContent = text;
}

function markBackendOnline(version = null) {
  if (version) state.backendVersion = version;
  state.backendOnline = true;
  const coldBanner = $("cold-start-banner");
  const retryBtn = $("btn-health-retry");
  if (coldBanner) coldBanner.classList.add("is-hidden");
  if (retryBtn) retryBtn.classList.add("is-hidden");
  const healthDot = $("health-dot");
  const healthText = $("health-text");
  if (healthDot) healthDot.className = "status-dot";
  if (healthText) {
    healthText.textContent = "API Online";
  }
  const verPill = $("app-version-pill");
  if (verPill && state.backendVersion) verPill.textContent = `v${state.backendVersion}`;
}

function addLog(msg, type = "info") {
  const time = new Date().toLocaleTimeString();
  state.logs.push({ time, msg, type });
  $("console-count").textContent = String(state.logs.length);
  $("console-last-msg").textContent = `[${time}] ${msg}`;
  const list = $("console-log-list");
  const row = document.createElement("div");
  row.className = "log-row";
  row.innerHTML = `<span class="log-time">[${escapeHtml(time)}]</span><span class="log-${type}">${escapeHtml(msg)}</span>`;
  list.appendChild(row);
  list.scrollTop = list.scrollHeight;
}

function updateSessionSavings(deltaUsd) {
  if (Number.isFinite(deltaUsd) && deltaUsd > 0) {
    state.sessionSavedUsd += deltaUsd;
    sessionStorage.setItem(SESSION_SAVED_KEY, state.sessionSavedUsd.toFixed(4));
  }
  $("session-saved-amount").textContent = formatUsd(state.sessionSavedUsd);
}

function updateEditorGutter() {
  const text = $("circuit-editor").value;
  const lineCount = Math.max(1, text.split("\n").length);
  let html = "";
  for (let i = 1; i <= lineCount; i++) {
    const errCls = state.errorLine === i ? " is-error" : "";
    html += `<span class="gutter-line${errCls}">${i}</span>`;
  }
  $("editor-gutter").innerHTML = html;

  const stats = estimateQubitAndGateCounts(text);
  $("source-format-badge").textContent = stats.format;
  $("editor-stats").textContent = `${stats.qubits} qubits · ${stats.gates} statements`;
}

// On single-column layouts results render below the editor and controls; bring them into view.
function revealOnNarrow(id) {
  if (!window.matchMedia("(max-width: 920px)").matches) return;
  const el = $(id);
  if (!el) return;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  // Wait for the freshly rendered results to lay out so the scroll target is final.
  window.requestAnimationFrame(() => el.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" }));
}

function setStudioStale(stale) {
  const stack = $("panel-studio-cards");
  const banner = $("studio-stale-banner");
  if (!stack || !banner) return;
  const active = Boolean(stale && state.lastRun);
  stack.classList.toggle("is-stale", active);
  banner.classList.toggle("is-hidden", !active);
}

function markPreflightDirty(dirty) {
  state.preflightDirty = Boolean(dirty && state.lastPreflight);
  const pill = $("pf-dirty-pill");
  const row = document.querySelector(".pf-verdict-row");
  if (state.preflightDirty && row) {
    if (!pill) {
      const el = document.createElement("span");
      el.id = "pf-dirty-pill";
      el.className = "badge badge-warn";
      el.textContent = "Inputs changed — re-run Pre-Flight";
      row.appendChild(el);
    } else {
      pill.classList.remove("is-hidden");
    }
    if ($("btn-preflight-inline")) {
      $("btn-preflight-inline").className = "btn btn-primary btn-sm";
      $("btn-preflight-inline").textContent = "Re-run Pre-Flight";
    }
    if ($("btn-apply-recommended")) {
      $("btn-apply-recommended").className = "btn btn-secondary";
    }
  } else {
    if (pill) pill.classList.add("is-hidden");
    if (state.lastPreflight && $("btn-preflight-inline")) {
      $("btn-preflight-inline").className = "btn btn-secondary btn-sm";
      $("btn-preflight-inline").textContent = "Re-run Pre-Flight";
    }
    if (state.lastPreflight && $("btn-apply-recommended")) {
      $("btn-apply-recommended").className = "btn btn-primary";
    }
  }
}

function markStudioDirty(dirty) {
  state.studioDirty = Boolean(dirty && state.lastRun);
  const badge = $("noise-mode-badge");
  if (!badge || !state.lastRun) return;
  const base = badge.dataset.baseText || badge.textContent;
  badge.textContent = state.studioDirty ? `${base} · Modified` : base;
}

function clearParseError() {
  state.errorLine = null;
  $("parse-error-banner").classList.add("is-hidden");
  updateEditorGutter();
}

function showParseError(err, { markStale = false } = {}) {
  state.errorLine = err.line || null;
  $("parse-error-title").textContent = err.line
    ? `Syntax / Validation Error at Line ${err.line}${err.col ? `, Col ${err.col}` : ""}`
    : "Circuit Validation Error";
  $("parse-error-detail").textContent = err.message;
  $("parse-error-banner").classList.remove("is-hidden");
  updateEditorGutter();
  if (err.line) {
    const editor = $("circuit-editor");
    const lineHeight = 20;
    editor.scrollTop = Math.max(0, (err.line - 3) * lineHeight);
    $("editor-gutter").scrollTop = editor.scrollTop;
  }
  if (markStale) setStudioStale(true);
}

function parseOptionalDegradedEdge() {
  const raw = $("cfg-degraded-edge").value.trim();
  if (!raw) return null;
  const parts = raw.split(",").map((p) => Number(p.trim()));
  if (parts.length !== 2 || parts.some((n) => !Number.isInteger(n) || n < 0)) {
    throw new Error("Fault Link must be two qubit indices like '0,1'.");
  }
  return parts;
}

function parseOptionalPauli() {
  const raw = $("cfg-pauli").value.trim();
  if (!raw) return null;
  const parsed = JSON.parse(raw);
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error('Pauli Observable must be a JSON object like {"ZZ": 1.0}.');
  }
  return parsed;
}

function buildRunPayload() {
  const source = detectSourcePayload($("circuit-editor").value);
  const pauli = parseOptionalPauli();
  const degEdge = parseOptionalDegradedEdge();
  const deviceVal = $("cfg-device").value || null;
  return {
    source_type: source.source_type,
    qasm: source.qasm,
    circuit: source.circuit,
    nqubits: source.nqubits,
    engine: $("cfg-engine").value,
    shots: Number($("cfg-shots").value) || 0,
    seed: $("cfg-seed").value.trim() ? Number($("cfg-seed").value) : null,
    transpile: $("cfg-transpile").checked,
    routing: $("cfg-routing").value,
    restore_mapping: $("cfg-restore-mapping").checked,
    risk_kappa: Number($("cfg-kappa").value),
    staleness_hours: Number($("cfg-staleness").value),
    device_backend: deviceVal,
    noise_depol: Number($("cfg-depol").value) || 0,
    noise_readout: Number($("cfg-readout").value) || 0,
    noise_amp_damp: Number($("cfg-amp").value) || 0,
    noise_phase_damp: Number($("cfg-phase").value) || 0,
    expectation_pauli: pauli,
    enable_zne: $("cfg-zne").checked,
    zne_extrapolation: $("cfg-zne-extrap").value,
    mitigate_readout: $("cfg-rem").checked,
    neyman_shots: $("cfg-neyman").checked,
    degraded_edge: degEdge,
    degraded_error: degEdge ? Number($("cfg-degraded-err").value) / 100.0 : null,
    vqa_evals_reference: Math.max(1, Number($("cfg-vqa-evals")?.value) || 1),
    include_plots: false,
  };
}

function renderActiveTopologyGraph() {
  // Always draw the chip a clicked fault will be injected on (Studio's device, or the drifting
  // preview chip when Studio is ideal), so the map and Pre-Flight's fault target never disagree.
  const studioDevice = $("cfg-device").value;
  const targetId = studioDevice || "fake_5q_drifting";

  const devSpec = state.devices.find((d) => d.id === targetId || d.name === targetId) || state.devices[0];
  const shownName = devSpec ? devSpec.name : targetId;
  const best = state.lastPreflight?.recommended_topology;
  $("topo-device-tag").textContent = studioDevice ? shownName : `${shownName} · preview`;
  $("topo-device-tag").title = studioDevice
    ? "Studio's selected device; clicked faults apply to this chip"
    : "Studio is set to Ideal, so this drifting chip is shown as a preview; clicked faults apply to it";
  const bestNote = $("topo-best-note");
  if (bestNote) {
    const showBest = state.mode === "preflight" && best && best !== shownName;
    bestNote.textContent = showBest ? `Pre-Flight's best chip is ${best}.` : "";
    bestNote.classList.toggle("is-hidden", !showBest);
  }

  let degEdge = null;
  try {
    degEdge = parseOptionalDegradedEdge();
  } catch {
    degEdge = null;
  }
  const degErr = Number($("cfg-degraded-err").value || 14) / 100.0;

  let layout = state.lastRun?.routing_layout || null;
  if (state.lastPreflight) {
    const matchRow = state.lastPreflight.topologies.find((r) => r.topology === (devSpec?.name || targetId));
    if (matchRow?.risk_layout) layout = matchRow.risk_layout;
  }

  // The drawn chip is always the fault target, so a set fault is shown immediately (pending until re-run).
  renderTopologySvg($("topology-svg-container"), devSpec, {
    layout,
    degradedEdge: degEdge,
    degradedError: degErr,
    kappa: Number($("cfg-kappa").value),
    stalenessHours: Number($("cfg-staleness").value),
    onEdgeClick: (edgeStr) => {
      const cur = $("cfg-degraded-edge").value.trim().replace(/\s+/g, "");
      if (cur === edgeStr) {
        $("cfg-degraded-edge").value = "";
        addLog(`Cleared live TLS fault on edge (${edgeStr}).`, "info");
      } else {
        $("cfg-degraded-edge").value = edgeStr;
        addLog(`Injected ${$("cfg-degraded-err").value}% TLS fault on edge (${edgeStr}). Re-run Pre-Flight to compare routing.`, "info");
      }
      syncAdvSummary();
      renderActiveTopologyGraph();
      markPreflightDirty(true);
    },
  });
}

function renderWarnings(warnings = []) {
  const stack = $("warnings-stack");
  if (!warnings.length) {
    stack.innerHTML = "";
    return;
  }
  stack.innerHTML = warnings
    .map((w) => `<div class="alert alert-warn" role="status">${escapeHtml(w)}</div>`)
    .join("");
}

function isIdentityRouting(data) {
  if (!data) return true;
  if (data.nqubits !== (data.logical_nqubits || data.nqubits)) return false;
  return Object.entries(data.routing_layout || {}).every(([l, p]) => Number(l) === Number(p));
}

function setSegmented(attr, value) {
  document.querySelectorAll(`[${attr}]`).forEach((b) => {
    const a = b.getAttribute(attr) === value;
    b.classList.toggle("is-active", a);
    b.setAttribute("aria-pressed", String(a));
  });
}

function isDynamicCircuit(data) {
  const ops = data?.logical_operations || [];
  let lastExec = -1;
  ops.forEach((op, idx) => {
    if (op.name !== "measure" && op.name !== "barrier") lastExec = idx;
  });
  return ops.some(
    (op, idx) =>
      Boolean(op.condition) ||
      op.name === "jump" ||
      op.name === "classical_op" ||
      (op.name === "measure" && idx < lastExec)
  );
}

function pickRealisticNoiseDevice(nQubits) {
  const n = Math.max(1, Number(nQubits) || 1);
  if (n <= 5) return REALISTIC_NOISE.device;
  const candidates = (state.devices || [])
    .filter((d) => Number(d.num_qubits) >= n)
    .sort((a, b) => Number(a.num_qubits) - Number(b.num_qubits));
  if (candidates.length) return candidates[0].id;
  if (n <= 7) return "heavy_hex_7q_drift";
  return null;
}

function countsDifferFromLogical(data) {
  if (!data?.counts || !data?.logical_counts) return false;
  const physKeys = Object.keys(data.counts);
  const logKeys = Object.keys(data.logical_counts);
  if (!physKeys.length || !logKeys.length) return false;
  if (physKeys.length !== logKeys.length) return true;
  return physKeys[0].length !== logKeys[0].length || physKeys.some((k) => data.counts[k] !== data.logical_counts[k]);
}

function syncRegisterToggle(data) {
  const physicalDiffers =
    state.distTab === "counts" ? countsDifferFromLogical(data) : !isIdentityRouting(data);
  const physBtn = document.querySelector("[data-reg-tab='physical']");
  physBtn.disabled = !physicalDiffers;
  physBtn.title = physicalDiffers
    ? state.distTab === "counts"
      ? "Sampled shot counts over every physical qubit of the hardware device"
      : "Probabilities over every qubit of the hardware device"
    : state.distTab === "counts"
      ? "Same as Logical: counts are already over your measured or logical qubits"
      : "Same as Logical: this run was not mapped onto extra device qubits";
  if (physBtn.disabled && state.regTab === "physical") {
    state.regTab = "logical";
    setSegmented("data-reg-tab", "logical");
  }
}

function renderNoiseMode(data) {
  const badge = $("noise-mode-badge");
  const noisy = Boolean(data.noise_summary);
  const snap = data._params || {};
  const device = snap.device ?? "";
  const staleness = Number.isFinite(snap.stalenessHours) ? snap.stalenessHours : Number($("cfg-staleness").value);
  // Dynamic circuits (mid-circuit measurement / feed-forward) report a Monte Carlo run average, not an exact state.
  const runs = Number(data.probability_trajectories) || 0;
  const shown =
    state.distTab === "counts" ? `${data.counts ? "sampled" : "no"} shots` : runs ? `${runs}-run average` : "exact";
  const runsNote = runs
    ? ` Probabilities average ${runs} ${noisy ? "noisy " : ""}runs because the circuit measures mid-way.`
    : "";
  const n = Number(data.logical_nqubits || data.nqubits || 0);
  const targetDevice = pickRealisticNoiseDevice(n);
  const stepBtn = $("btn-noise-step");

  if (noisy) {
    badge.className = "badge badge-warn";
    badge.dataset.baseText = `Noisy · ${device || "custom channels"}`;
    badge.textContent = badge.dataset.baseText;
    const idealProbs =
      state.lastIdealRun && state.lastIdealRun.code === $("circuit-editor").value
        ? state.lastIdealRun.logicalProbs
        : null;
    let dropNote = "";
    if (idealProbs && Array.isArray(data.logical_probabilities) && data.logical_probabilities.length === idealProbs.length) {
      let peakIdx = 0;
      for (let i = 1; i < idealProbs.length; i++) if (idealProbs[i] > idealProbs[peakIdx]) peakIdx = i;
      const drop = (idealProbs[peakIdx] - data.logical_probabilities[peakIdx]) * 100;
      if (Number.isFinite(drop) && Math.abs(drop) >= 0.1) {
        dropNote = ` Peak state dropped ${drop.toFixed(1)} points vs. ideal (dashed green markers).`;
      }
    }
    $("noise-step-text").textContent =
      (device
        ? `Noisy simulation on ${device} (calibration ${staleness.toFixed(1)} h old).`
        : "Noisy simulation with your custom noise channels.") + dropNote + runsNote;
    stepBtn.textContent = "Back to ideal";
    stepBtn.disabled = false;
    stepBtn.title = "Clear noise channels and re-run the noiseless (ideal) simulation";
  } else {
    badge.className = "badge badge-success";
    badge.dataset.baseText = `Ideal · ${shown}`;
    badge.textContent = badge.dataset.baseText;
    if (targetDevice) {
      $("noise-step-text").textContent =
        `Ideal simulation: no hardware noise. See what ${targetDevice} does to this circuit.${runsNote}`;
      stepBtn.textContent = "Add realistic noise";
      stepBtn.disabled = false;
      stepBtn.title = `Run on ${targetDevice} with hardware noise and routing`;
    } else {
      $("noise-step-text").textContent =
        `Ideal simulation (${n} qubits): built-in noisy device profiles support up to 7 qubits; adjust manual noise channels below to add noise.`;
      stepBtn.textContent = "Add realistic noise";
      stepBtn.disabled = true;
      stepBtn.title = "Built-in hardware calibration profiles cover up to 7 qubits";
    }
  }
  stepBtn.dataset.target = noisy ? "ideal" : "noisy";
  $("noise-step-row").classList.remove("is-hidden");
}

function applyNoiseStep(target) {
  if (target === "noisy") {
    const n = Number(state.lastRun?.logical_nqubits || estimateQubitAndGateCounts($("circuit-editor").value).qubits) || 0;
    const targetDevice = pickRealisticNoiseDevice(n);
    if (!targetDevice) {
      addLog(`No built-in noisy device profile supports ${n} qubits (max 7Q).`, "error");
      return;
    }
    const dynamic = isDynamicCircuit(state.lastRun);
    $("cfg-device").value = targetDevice;
    if (dynamic) {
      $("cfg-engine").value = "statevector";
    } else if (n > 0 && n <= REALISTIC_NOISE.maxDmQubits) {
      $("cfg-engine").value = REALISTIC_NOISE.engine;
    } else {
      $("cfg-engine").value = "statevector";
    }
    $("cfg-transpile").checked = true;
    state.circTab = "physical";
    setSegmented("data-circ-tab", "physical");
    addLog(`Added realistic noise: ${targetDevice} on ${$("cfg-engine").value}.`, "info");
  } else {
    $("cfg-device").value = "";
    $("cfg-engine").value = "statevector";
    $("cfg-transpile").checked = false;
    $("cfg-zne").checked = false;
    ["cfg-depol", "cfg-readout", "cfg-amp", "cfg-phase"].forEach((id) => ($(id).value = "0"));
    state.circTab = "logical";
    setSegmented("data-circ-tab", "logical");
    addLog("Switched back to the ideal (noiseless) simulation.", "info");
  }
  syncControlStates();
  renderActiveTopologyGraph();
  handleRun();
}

function renderStudioResults() {
  const data = state.lastRun;
  if (!data) return;

  const warningsOut = [...(data.warnings || [])];
  if ($("cfg-zne").checked && !data.zne_details && data.expectation_value != null && !data.noise_summary) {
    warningsOut.push("ZNE was skipped because this simulation is noiseless (Ideal). Select a Device Profile or add manual noise to run ZNE.");
  }
  renderWarnings(warningsOut);
  const snap = data._params || {};
  const snapEngine = snap.engine || $("cfg-engine").value;
  const snapDevice = snap.device || "";
  const snapStaleness = Number.isFinite(snap.stalenessHours) ? snap.stalenessHours : Number($("cfg-staleness").value);

  // KPI 1: ESP
  if (data.esp_estimate != null) {
    $("kpi-esp").textContent = `${(data.esp_estimate * 100).toFixed(1)}%`;
    $("kpi-esp-sub").textContent = snapDevice
      ? `${snapDevice} · ${snapStaleness.toFixed(1)}h cal · ${data.execution_time_ms.toFixed(0)} ms`
      : `Custom noise · ${data.execution_time_ms.toFixed(1)} ms · ${snapEngine}`;
  } else {
    $("kpi-esp").textContent = "N/A";
    $("kpi-esp-sub").textContent = `Ideal · noiseless (${data.execution_time_ms.toFixed(0)} ms)`;
  }

  // KPI 2: Expectation
  if (data.mitigated_expectation != null) {
    $("kpi-exp").textContent = Number(data.mitigated_expectation).toFixed(4);
    const idealPart =
      data.zne_details?.ideal_value != null
        ? ` · Ideal ${Number(data.zne_details.ideal_value).toFixed(3)}`
        : " (ZNE active)";
    $("kpi-exp-sub").textContent = `Raw ${Number(data.expectation_value).toFixed(3)}${idealPart}`;
    $("kpi-exp-sub").title = `Raw ${Number(data.expectation_value).toFixed(4)}${data.zne_details?.ideal_value != null ? ` · Ideal ${Number(data.zne_details.ideal_value).toFixed(4)}` : ""}`;
  } else if (data.expectation_value != null) {
    $("kpi-exp").textContent = Number(data.expectation_value).toFixed(4);
    $("kpi-exp-sub").textContent = data.noise_summary ? "Raw noisy expectation" : "Exact ideal expectation";
    $("kpi-exp-sub").title = "";
  } else {
    $("kpi-exp").textContent = "—";
    $("kpi-exp-sub").textContent = "Set Pauli observable";
    $("kpi-exp-sub").title = "";
  }

  // KPI 3: Routing overhead
  const metrics = computeCircuitMetrics(data.logical_operations, data.transpiled_operations);
  $("kpi-swaps").textContent = `${metrics.logicalCx} → ${metrics.physicalCx} CX`;
  $("kpi-swaps-sub").textContent = metrics.swaps > 0 ? `+${metrics.swaps} SWAPs inserted` : `${metrics.physicalGates} physical ops`;
  $("circuit-delta-pill").textContent =
    metrics.swaps > 0
      ? `Logical CX: ${metrics.logicalCx} → Physical CX: ${metrics.physicalCx} · +${metrics.swaps} SWAP`
      : `${metrics.logicalGates} logical → ${metrics.physicalGates} physical ops`;

  // KPI 4: Cloud QPU Equiv
  const selectedPid = $("cfg-provider").value;
  const vendorRow = data.cost_analysis?.vendors?.find((v) => v.provider_id === selectedPid) || data.cost_analysis?.vendors?.[0];
  if (vendorRow) {
    $("kpi-cost").textContent = formatUsd(vendorRow.cost_usd);
    $("kpi-cost-sub").textContent = `If run on ${vendorRow.device}`;
  }

  // Distribution chart (logical register by default; routing undone)
  syncRegisterToggle(data);
  const idealOverlay =
    data.noise_summary && state.lastIdealRun && state.lastIdealRun.code === $("circuit-editor").value
      ? state.lastIdealRun.logicalProbs
      : null;
  renderDistributionChart($("dist-chart-container"), data, state.distTab, state.regTab, {
    idealProbs: idealOverlay,
  });
  renderNoiseMode(data);

  // Classical memory bar
  const memEntries = Object.entries(data.classical_memory || {});
  const memBox = $("classical-memory-box");
  if (memEntries.length) {
    memBox.classList.remove("is-hidden");
    memBox.textContent = `Classical Memory: ${memEntries.map(([k, v]) => `${k}=[${v.join(",")}]`).join("  ")}`;
  } else {
    memBox.classList.add("is-hidden");
  }

  // Circuit SVG (the step-through cursor owns the logical view while it is open)
  const showLogical = state.circTab === "logical";
  if (state.inspector && showLogical && state.inspector.code === $("circuit-editor").value) {
    drawInspectorCircuit();
  } else {
    if (state.inspector) closeInspector({ redraw: false });
    renderCircuitSvg(
      $("circuit-svg-container"),
      showLogical ? data.logical_operations : data.transpiled_operations,
      showLogical ? data.logical_nqubits || data.nqubits : data.nqubits,
      { highlightRouting: !showLogical, layout: data.routing_layout }
    );
  }

  // ZNE Extrapolation curve
  const zneCard = $("card-zne-curve");
  if (data.zne_details) {
    zneCard.classList.remove("is-hidden");
    const modeLabel = data.zne_details.readout_mitigated ? "REM + ZNE" : "ZNE Only";
    const harms = data.help_vs_harm?.zne_helps === false;
    $("zne-badge").className = harms ? "badge badge-warn" : "badge badge-success";
    $("zne-badge").textContent = harms ? `${modeLabel} · High shot variance` : modeLabel;
    renderZneCurveSvg($("zne-chart-container"), data.zne_details);
  } else {
    zneCard.classList.add("is-hidden");
  }

  // Also refresh cost table & topology map with latest data
  if (data.cost_analysis) {
    renderCostTable($("cost-vendor-tbody"), $("cost-catalog-date"), data.cost_analysis, selectedPid);
    bindCostRowClicks();
  }
  renderActiveTopologyGraph();
}

// ---- Router A/B compare -------------------------------------------------------------

function populateCompareDevices(preferred = null) {
  const sel = $("ab-device");
  if (!sel || !state.devices.length) return;
  const current = sel.value;
  sel.innerHTML = state.devices
    .filter((d) => d.id !== "ideal")
    .map((d) => `<option value="${escapeHtml(d.id)}">${escapeHtml(d.name)} (${Number(d.num_qubits)}Q)</option>`)
    .join("");
  const ids = new Set([...sel.options].map((o) => o.value));
  const pick = [preferred, current, $("cfg-device").value, "fake_5q_drifting"].find((x) => x && ids.has(x));
  if (pick) sel.value = pick;
}

async function handleCompare() {
  if (state.compareAbort) state.compareAbort.abort();
  const controller = new AbortController();
  state.compareAbort = controller;

  let payload;
  try {
    const source = detectSourcePayload($("circuit-editor").value);
    const device = $("ab-device").value;
    // A clicked fault belongs to the chip on the coupling map; apply it only when comparing on that chip.
    const faultChip = $("cfg-device").value || "fake_5q_drifting";
    const degEdge = device === faultChip ? parseOptionalDegradedEdge() : null;
    payload = {
      source_type: source.source_type,
      qasm: source.qasm,
      circuit: source.circuit,
      nqubits: source.nqubits,
      device,
      router_a: $("ab-router-a").value,
      router_b: $("ab-router-b").value,
      risk_kappa: Number($("cfg-kappa").value),
      staleness_hours: Number($("cfg-staleness").value),
      drift_draws: Number($("ab-draws").value),
      expectation_pauli: parseOptionalPauli(),
      degraded_edge: degEdge,
      degraded_error: degEdge ? Number($("cfg-degraded-err").value) / 100.0 : null,
      shots: Math.max(1, Number($("cfg-shots").value) || 1000),
      provider_id: $("cfg-provider").value,
      seed: $("cfg-seed").value.trim() ? Number($("cfg-seed").value) : 42,
    };
  } catch (err) {
    state.compareAbort = null;
    showParseError(err);
    addLog(`Router compare input error: ${err.message}`, "error");
    return;
  }

  const tStart = performance.now();
  $("btn-ab-run").disabled = true;
  $("btn-ab-cancel").classList.remove("is-hidden");
  $("ab-progress").classList.remove("is-hidden");
  $("ab-progress-text").textContent = `Routing with ${payload.router_a} and ${payload.router_b}, then scoring ${payload.drift_draws} drift draws…`;
  $("ab-progress-timer").textContent = " 0.0s";
  const timerId = window.setInterval(() => {
    $("ab-progress-timer").textContent = ` ${((performance.now() - tStart) / 1000).toFixed(1)}s`;
  }, 200);

  addLog(`Comparing ${payload.router_a} vs ${payload.router_b} on ${payload.device} (${payload.drift_draws} paired drift draws)...`);
  try {
    const report = await api.compareRouting(payload, { signal: controller.signal });
    state.lastCompare = report;
    renderCompareResult($("ab-result"), report);
    $("ab-elapsed-tag").textContent = `${report.execution_time_ms} ms · ${report.drift_draws} draws`;
    const { worst, typical } = describeComparison(report);
    addLog(`Router compare finished in ${report.execution_time_ms} ms. ${worst} ${typical}`, "success");
    announce(`Router comparison complete. ${worst}`);
  } catch (err) {
    if (err.aborted) {
      addLog("Router compare cancelled (the server stops its work too).", "info");
      announce("Router comparison cancelled.");
    } else {
      const msg = err.status === 429 || err.status === 503 ? `Not completed: ${err.message}` : err.message;
      $("ab-result").innerHTML = `<div class="alert alert-error" role="alert">${escapeHtml(msg)}</div>`;
      addLog(`Router compare failed: ${err.message}`, "error");
      announce(`Router comparison failed: ${err.message}`);
      if (err.line) showParseError(err);
    }
  } finally {
    window.clearInterval(timerId);
    if (state.compareAbort === controller) state.compareAbort = null;
    $("btn-ab-run").disabled = false;
    $("btn-ab-cancel").classList.add("is-hidden");
    $("ab-progress").classList.add("is-hidden");
  }
}

function renderPreflightResults() {
  const report = state.lastPreflight;
  if (!report) return;

  const bestRow =
    report.topologies?.find((r) => r.topology === report.recommended_topology) ||
    report.topologies?.[0];
  const banner = $("preflight-banner");
  const pill = $("pf-verdict-pill");
  banner.classList.remove("verdict-go", "verdict-caution", "verdict-block");

  const p5Pct = bestRow ? (bestRow.drift_risk_p5 * 100).toFixed(1) : "—";
  const hvh = report.help_vs_harm;
  const zneAction = hvh?.zne_helps
    ? `${zneVerdictLabel(hvh.verdict, true)} with a Neyman shot split (${Number(hvh.neyman_shot_savings_pct || 0).toFixed(0)}% fewer shots)`
    : hvh?.min_recommended_shots_neyman
      ? `Skip ZNE at ${Number(hvh.total_shots || 0).toLocaleString()} shots (it only pays off from about ${Number(hvh.min_recommended_shots_neyman).toLocaleString()} shots)`
      : "Skip ZNE (plain shots give the smaller error)";
  // Chips whose confidence range overlaps the winner's are statistically level with it.
  const ties = [...classifyTopologies(report).entries()].filter(([, c]) => c.tie).map(([name]) => name);
  const tieNote = ties.length ? ` Statistically tied with ${ties.join(", ")}.` : "";
  // BL-008: the verdict uses the p5 point value; say so when its 95% range crosses a threshold.
  const borderlineNote = bestRow?.verdict_borderline
    ? " Borderline: the 95% range crosses a verdict threshold; use more drift draws or Deep 7Q DM Drift."
    : "";

  const selectedPid = $("cfg-provider").value;
  const vendorRow =
    report.cost_analysis?.vendors?.find((v) => v.provider_id === selectedPid) ||
    report.cost_analysis?.vendors?.[0];
  const costNote = vendorRow
    ? ` · Est. ${formatUsd(vendorRow.cost_usd)}/run on ${vendorRow.device}`
    : "";

  if (bestRow?.verdict === "RECOMMENDED") {
    banner.classList.add("verdict-go");
    pill.className = "badge badge-success";
    pill.textContent = "GO · QPU Ready";
    $("pf-summary-title").textContent = `GO on ${bestRow.topology} — ${p5Pct}% worst-case drift fidelity (p5)`;
  } else if (bestRow?.verdict === "VIABLE") {
    banner.classList.add("verdict-caution");
    pill.className = "badge badge-warn";
    pill.textContent = "CAUTION · Marginal";
    $("pf-summary-title").textContent = `CAUTION on ${bestRow.topology} — ${p5Pct}% worst-case drift fidelity (p5)`;
  } else {
    banner.classList.add("verdict-block");
    pill.className = "badge badge-error";
    pill.textContent = "BLOCK · Debug Locally";
    $("pf-summary-title").textContent = `BLOCK hardware run — best worst-case fidelity is ${p5Pct}% on ${bestRow?.topology || "all topologies"}`;
  }

  $("pf-summary-sub").textContent = `${zneAction}${costNote}.${tieNote}${borderlineNote}`;
  $("btn-apply-recommended").classList.remove("is-hidden");
  if ($("btn-preflight-inline")) {
    $("btn-preflight-inline").textContent = "Re-run Pre-Flight";
    $("btn-preflight-inline").className = "btn btn-secondary btn-sm";
  }
  $("pf-elapsed-tag").textContent = report.execution_time_ms ? `${report.execution_time_ms} ms · ${report.drift_mode || "auto"}` : "";

  renderTopologyTable($("pf-topo-tbody"), report);
  bindTopologyRowClicks();
  renderHelpVsHarmPanel($("hvh-panel-body"), $("hvh-verdict-badge"), report.help_vs_harm);
  renderShotExplorerFor(report, selectedPid);
  renderCostTable(
    $("cost-vendor-tbody"),
    $("cost-catalog-date"),
    report.cost_analysis,
    selectedPid
  );
  bindCostRowClicks();
  renderActiveTopologyGraph();
  markPreflightDirty(false);
  // Natural next question after a verdict: how much did routing matter on the winning chip?
  populateCompareDevices(state.devices.find((d) => d.name === report.recommended_topology)?.id);
}

async function handleRun({ isAutoInit = false, sharedLink = false } = {}) {
  clearParseError();
  if (state.runAbort) state.runAbort.abort();
  const controller = new AbortController();
  state.runAbort = controller;

  const tStart = performance.now();
  $("btn-run").disabled = true;
  $("btn-run-cancel").classList.remove("is-hidden");
  $("btn-run-label").textContent = "Simulating…";
  const timerId = window.setInterval(() => {
    const secs = ((performance.now() - tStart) / 1000).toFixed(1);
    $("btn-run-label").textContent = `Simulating… ${secs}s`;
  }, 200);

  let payload;
  try {
    payload = buildRunPayload();
  } catch (err) {
    window.clearInterval(timerId);
    state.runAbort = null;
    showParseError(err, { markStale: true });
    addLog(`Input error: ${err.message}`, "error");
    $("btn-run").disabled = false;
    $("btn-run-cancel").classList.add("is-hidden");
    $("btn-run-label").textContent = "Run Simulation";
    return;
  }

  addLog(`Running ${payload.engine} (${payload.shots} shots, device=${payload.device_backend || "ideal"})...`);
  try {
    const data = await api.run(payload, { signal: controller.signal });
    data._params = {
      device: payload.device_backend || "",
      stalenessHours: Number(payload.staleness_hours),
      engine: payload.engine,
    };
    state.lastRun = data;
    if (!data.noise_summary && Array.isArray(data.logical_probabilities) && data.logical_probabilities.length) {
      state.lastIdealRun = { code: $("circuit-editor").value, logicalProbs: data.logical_probabilities };
    }

    const selectedPid = $("cfg-provider").value;
    const vendorRow = data.cost_analysis?.vendors?.find((v) => v.provider_id === selectedPid) || data.cost_analysis?.vendors?.[0];
    const savedUsd = vendorRow ? Number(vendorRow.cost_usd) : 0;
    if (!isAutoInit) {
      updateSessionSavings(savedUsd);
      appendLocalHistory({
        engine: payload.engine,
        num_qubits: data.nqubits,
        num_gates: data.transpiled_operations.length,
        device: payload.device_backend || "",
        routing: payload.transpile ? payload.routing : "none",
        code: $("circuit-editor").value.slice(0, 8000),
        settings: captureStudioSettings(),
        shots: payload.shots,
        execution_time_ms: data.execution_time_ms,
        saved_usd: savedUsd,
      });
    }

    renderStudioResults();
    markStudioDirty(false);
    setStudioStale(false);
    if (!isAutoInit) revealOnNarrow("panel-studio-cards");
    addLog(
      isAutoInit
        ? sharedLink
          ? `Shared circuit ran in ${data.execution_time_ms}ms.`
          : `Initial demo loaded in ${data.execution_time_ms}ms (ideal Bell state).`
        : `Simulation finished in ${data.execution_time_ms}ms (est. QPU equiv. ${formatUsd(savedUsd)}).`,
      "success"
    );
    announce(`Simulation complete in ${data.execution_time_ms} milliseconds.`);
  } catch (err) {
    if (err.aborted) {
      addLog("Simulation cancelled by user.", "info");
      announce("Simulation cancelled.");
    } else if (err.status === 400 || err.status === 422 || (!err.status && !err.isNetwork)) {
      showParseError(err, { markStale: true });
      addLog(`Simulation failed: ${err.message}`, "error");
      announce(`Simulation failed: ${err.message}`);
    } else {
      renderWarnings([err.message]);
      if (err.isNetwork) {
        $("cold-start-banner")?.classList.remove("is-hidden");
        $("cold-start-text").textContent = err.message;
        $("btn-health-retry")?.classList.remove("is-hidden");
      }
      addLog(`Simulation failed: ${err.message}`, "error");
      announce(`Simulation failed: ${err.message}`);
    }
  } finally {
    window.clearInterval(timerId);
    if (state.runAbort === controller) state.runAbort = null;
    $("btn-run").disabled = false;
    $("btn-run-cancel").classList.add("is-hidden");
    $("btn-run-label").textContent = "Run Simulation";
  }
}

// ---- Step-through state inspector (F4) ----

function drawInspectorCircuit() {
  const insp = state.inspector;
  const stage = $("circuit-svg-container");
  renderCircuitSvg(stage, insp.data.operations, insp.data.num_qubits, { cursorColumn: insp.pos - 1 });
  // Keep the cursor in view on wide circuits.
  const x = Number(stage.querySelector(".circuit-cursor")?.getAttribute("x1"));
  if (Number.isFinite(x) && (x < stage.scrollLeft + 40 || x > stage.scrollLeft + stage.clientWidth - 40)) {
    stage.scrollLeft = Math.max(0, x - stage.clientWidth / 2);
  }
}

function setInspectorPosition(position) {
  if (!state.inspector) return;
  state.inspector.pos = state.inspector.view.update(position);
  drawInspectorCircuit();
}

function closeInspector({ redraw = true, reason = "" } = {}) {
  if (!state.inspector) return;
  state.inspector = null;
  $("inspector-container").innerHTML = "";
  $("inspector-container").classList.add("is-hidden");
  if (reason) addLog(reason, "info");
  if (redraw && state.lastRun) renderStudioResults();
}

async function openInspector() {
  const code = $("circuit-editor").value;
  let source;
  try {
    source = detectSourcePayload(code);
  } catch (err) {
    showParseError(err);
    return;
  }
  const box = $("inspector-container");
  box.classList.remove("is-hidden");
  box.innerHTML = `<p class="helper-hint">Computing the state after every column…</p>`;
  $("btn-step-through").disabled = true;
  try {
    const data = await api.inspect({
      source_type: source.source_type,
      qasm: source.qasm,
      circuit: source.circuit,
      nqubits: source.nqubits,
    });
    state.circTab = "logical";
    setSegmented("data-circ-tab", "logical");
    const view = mountInspector(box, data, {
      onPosition: setInspectorPosition,
      onClose: () => {
        closeInspector();
        $("btn-step-through").focus();
      },
    });
    state.inspector = { data, code, pos: 0, view };
    setInspectorPosition(0);
    box.querySelector("#insp-slider")?.focus();
    addLog(`Step-through ready: ${data.num_columns} columns on ${data.num_qubits} qubit${data.num_qubits === 1 ? "" : "s"}.`, "info");
  } catch (err) {
    state.inspector = null;
    if (err.line) showParseError(err);
    box.innerHTML = `<div class="alert alert-warn" role="status">Step-through unavailable: ${escapeHtml(err.message)}</div>`;
    addLog(`Step-through unavailable: ${err.message}`, "error");
  } finally {
    $("btn-step-through").disabled = false;
  }
}

function loadPricingCatalog() {
  if (!state.pricingCatalog) {
    state.pricingCatalog = api.pricing().catch(() => {
      state.pricingCatalog = null; // retry on the next Pre-Flight
      return null;
    });
  }
  return state.pricingCatalog;
}

async function renderShotExplorerFor(report, selectedPid) {
  const el = $("hvh-shot-explorer");
  const hvh = report?.help_vs_harm;
  if (!el || !hvh) {
    if (el) el.innerHTML = "";
    return;
  }
  if (state.shotExplorer.report !== report) state.shotExplorer = { report, shots: hvh.total_shots };
  const vendors = report.cost_analysis?.vendors || [];
  const vendorRow = vendors.find((v) => v.provider_id === selectedPid) || vendors[0] || null;
  const catalog = await loadPricingCatalog();
  if (state.lastPreflight !== report) return; // a newer Pre-Flight replaced this one meanwhile
  const spec = catalog?.providers?.find((p) => p.id === vendorRow?.provider_id) || null;
  renderShotExplorer(el, {
    hvh,
    initialShots: state.shotExplorer.shots,
    vendorRow,
    spec,
    onUseShots: (n) => {
      $("cfg-shots").value = String(n);
      addLog(`Studio shots set to ${n.toLocaleString()}. Re-run Pre-Flight to update the verdict and cost table.`, "info");
      announce(`Studio shots set to ${n.toLocaleString()}`);
    },
    onShotsChange: (n) => {
      state.shotExplorer.shots = n;
    },
  });
}

async function handlePreflight() {
  clearParseError();
  setMode("preflight");
  if (state.preflightAbort) state.preflightAbort.abort();
  const controller = new AbortController();
  state.preflightAbort = controller;

  const deepDrift = Boolean($("cfg-deep-drift")?.checked);
  const tStart = performance.now();
  $("btn-preflight").disabled = true;
  if ($("btn-preflight-inline")) $("btn-preflight-inline").disabled = true;
  $("btn-preflight-label").textContent = "Running Pre-Flight…";
  $("preflight-progress-row").classList.remove("is-hidden");
  // The status text is announced once; the ticking seconds live in an aria-hidden span (WCAG 4.1.3).
  $("pf-progress-text").textContent = deepDrift
    ? "Running deep 7Q DM drift benchmark…"
    : "Benchmarking topologies & drift tails…";
  $("pf-progress-timer").textContent = " 0.0s";

  const timerId = window.setInterval(() => {
    const secs = ((performance.now() - tStart) / 1000).toFixed(1);
    $("btn-preflight-label").textContent = `Pre-Flight… ${secs}s`;
    $("pf-progress-timer").textContent = ` ${secs}s`;
  }, 200);

  let payload;
  try {
    const source = detectSourcePayload($("circuit-editor").value);
    const pauli = parseOptionalPauli();
    const degEdge = parseOptionalDegradedEdge();
    const targetDevId = $("cfg-device").value || "fake_5q_drifting";
    const targetDevObj = state.devices.find((d) => d.id === targetDevId || d.name === targetDevId);
    const targetDevName = targetDevObj ? targetDevObj.name : targetDevId;
    payload = {
      source_type: source.source_type,
      qasm: source.qasm,
      circuit: source.circuit,
      nqubits: source.nqubits,
      total_shots: Math.max(10, Number($("cfg-shots").value) || 1500),
      risk_kappa: Number($("cfg-kappa").value),
      staleness_hours: Number($("cfg-staleness").value),
      drift_draws: deepDrift ? 30 : 25,
      drift_mode: deepDrift ? "dm" : "auto",
      expectation_pauli: pauli,
      degraded_edge: degEdge,
      degraded_error: degEdge ? Number($("cfg-degraded-err").value) / 100.0 : null,
      degraded_device: degEdge ? targetDevName : null,
      vqa_evals_reference: Math.max(1, Number($("cfg-vqa-evals").value) || 1),
      seed: $("cfg-seed").value.trim() ? Number($("cfg-seed").value) : 42,
    };
  } catch (err) {
    window.clearInterval(timerId);
    state.preflightAbort = null;
    showParseError(err);
    addLog(`Pre-Flight input error: ${err.message}`, "error");
    $("btn-preflight").disabled = false;
    if ($("btn-preflight-inline")) $("btn-preflight-inline").disabled = false;
    $("preflight-progress-row").classList.add("is-hidden");
    $("btn-preflight-label").textContent = "Pre-Flight & Cost Check";
    return;
  }

  // Snapshot what is being checked, so the report links back to exactly this circuit and these settings.
  const shareSnapshot = { code: $("circuit-editor").value, settings: captureStudioSettings() };
  addLog(`Running Multi-Topology Pre-Flight & QPU Cost Check (${payload.total_shots} shots, mode=${payload.drift_mode})...`);
  try {
    const report = await api.preflight(payload, { signal: controller.signal });
    state.lastPreflight = report;
    state.lastPreflightRequest = payload;
    state.lastPreflightAt = new Date();
    state.lastPreflightShareUrl = null;
    encodeShare(shareSnapshot)
      .then((t) => {
        const url = buildShareUrl(sharePageUrl(), t);
        if (state.lastPreflight === report && url.length <= MAX_LINK_LENGTH) state.lastPreflightShareUrl = url;
      })
      .catch(() => {});
    renderPreflightResults();
    revealOnNarrow("preflight-banner");
    // Use the verdict card's plain words rather than the server's enum-laden summary string.
    const verdictText = `${$("pf-summary-title").textContent}. ${$("pf-summary-sub").textContent}`;
    addLog(`Pre-Flight complete in ${report.execution_time_ms} ms: ${verdictText}`, "success");
    announce(`Pre-flight complete. ${verdictText}`);
  } catch (err) {
    if (err.aborted) {
      addLog("Pre-Flight check cancelled by user (the server stops its sweep too).", "info");
      announce("Pre-flight check cancelled.");
    } else if (err.status === 400 || err.status === 422) {
      showParseError(err);
      addLog(`Pre-Flight failed: ${err.message}`, "error");
      announce(`Pre-flight failed: ${err.message}`);
    } else {
      // Network, 429, 500, and 503 errors are not circuit syntax errors.
      $("pf-summary-sub").textContent = `Pre-Flight not completed: ${err.message}`;
      if (err.isNetwork) {
        $("cold-start-banner")?.classList.remove("is-hidden");
        $("cold-start-text").textContent = err.message;
        $("btn-health-retry")?.classList.remove("is-hidden");
      }
      addLog(`Pre-Flight not completed${err.status ? ` (HTTP ${err.status})` : ""}: ${err.message}`, "error");
      announce(`Pre-flight not completed: ${err.message}`);
    }
  } finally {
    window.clearInterval(timerId);
    if (state.preflightAbort === controller) state.preflightAbort = null;
    $("btn-preflight").disabled = false;
    if ($("btn-preflight-inline")) $("btn-preflight-inline").disabled = false;
    $("preflight-progress-row").classList.add("is-hidden");
    $("btn-preflight-label").textContent = "Pre-Flight & Cost Check";
  }
}

function setMode(mode) {
  state.mode = mode;
  document.querySelectorAll(".mode-tab").forEach((btn) => {
    const active = btn.dataset.mode === mode;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-pressed", String(active));
  });

  const isDocs = mode === "docs";
  $("view-workbench").classList.toggle("is-hidden", isDocs);
  $("view-docs").classList.toggle("is-hidden", !isDocs);

  if (!isDocs) {
    $("panel-studio-cards").classList.toggle("is-hidden", mode !== "studio");
    $("panel-preflight-cards").classList.toggle("is-hidden", mode !== "preflight");
    // Pre-Flight mode has its own Run/Re-run button in the verdict card; avoid two buttons for one action.
    $("btn-preflight").classList.toggle("is-hidden", mode === "preflight");
    renderActiveTopologyGraph();
  } else if (state.docTab === "history") {
    renderHistoryView($("docs-reader-title"), $("docs-reader-body"), {
      isStillWanted: historyTabIsOpen,
      onLoadLocal: loadHistoryEntry,
    });
  } else if (!state.activeDocSlug && state.docs.length) {
    openDoc(state.docs[0].slug);
  }
}

function renderDocsNav(docs, groups) {
  const order = groups.length ? groups : [...new Set(docs.map((d) => d.group))];
  return order
    .map((group) => {
      const items = docs.filter((d) => d.group === group);
      if (!items.length) return "";
      const buttons = items
        .map((d) => {
          const older =
            d.status === "legacy"
              ? ` <span class="doc-nav-older" title="Older page, being rewritten">older</span>`
              : "";
          return `<li><button type="button" class="doc-nav-item" data-slug="${escapeHtml(d.slug)}">${escapeHtml(d.title)}${older}</button></li>`;
        })
        .join("");
      return `<section class="doc-nav-group"><h3 class="doc-nav-group-title">${escapeHtml(group)}</h3><ul>${buttons}</ul></section>`;
    })
    .join("");
}

function docSlugFromHash() {
  const m = window.location.hash.match(/^#doc-([0-9A-Za-z_-]+)$/);
  return m ? m[1] : null;
}

function renderDocExtras(doc) {
  const body = $("docs-reader-body");
  // Older pages are kept during the phased rewrite but say so up front.
  if (doc.status === "legacy") {
    body.insertAdjacentHTML(
      "afterbegin",
      `<p class="doc-legacy-note" role="note"><strong>Older page.</strong> Written before the current Workbench; device names, routing options and screenshots may differ. A rewrite is in progress.</p>`
    );
  }
  // "On this page" for longer pages.
  const heads = [...body.querySelectorAll("h2[id]")];
  if (heads.length >= 3) {
    const links = heads
      .map((h) => `<li><a href="#${escapeHtml(h.id)}" data-doc-anchor="${escapeHtml(h.id)}">${escapeHtml(h.textContent)}</a></li>`)
      .join("");
    const firstHeading = body.querySelector("h1");
    const toc = `<nav class="doc-toc" aria-label="On this page"><p class="doc-toc-title">On this page</p><ul>${links}</ul></nav>`;
    if (firstHeading) firstHeading.insertAdjacentHTML("afterend", toc);
    else body.insertAdjacentHTML("afterbegin", toc);
  }
  // Previous / next in sidebar order.
  const idx = state.docs.findIndex((d) => d.slug === doc.slug);
  const prev = idx > 0 ? state.docs[idx - 1] : null;
  const next = idx >= 0 && idx < state.docs.length - 1 ? state.docs[idx + 1] : null;
  if (prev || next) {
    const link = (d, dir) =>
      d
        ? `<a class="doc-pager-link doc-pager-${dir}" href="#doc-${escapeHtml(d.slug)}" data-doc-slug="${escapeHtml(d.slug)}"><span>${dir === "prev" ? "← Previous" : "Next →"}</span><strong>${escapeHtml(d.title)}</strong></a>`
        : "<span></span>";
    body.insertAdjacentHTML("beforeend", `<nav class="doc-pager" aria-label="Previous and next page">${link(prev, "prev")}${link(next, "next")}</nav>`);
  }
}

function openQasmInStudio(code, settings, title) {
  $("circuit-editor").value = code;
  // Tutorials pin their own settings; anything unspecified falls back to the ideal simulator.
  $("cfg-device").value = settings.device || "";
  $("cfg-engine").value = settings.engine || "statevector";
  // Run every example exactly as written, so the numbers quoted in the docs reproduce:
  // anything the code block does not set goes back to the Workbench defaults.
  $("cfg-shots").value = String(settings.shots || 1000);
  $("cfg-seed").value = "42";
  $("cfg-routing").value = settings.routing || "risk_fsabre";
  $("cfg-restore-mapping").checked = false;
  for (const [id, value] of [["cfg-kappa", "2.0"], ["cfg-staleness", "1.0"]]) {
    $(id).value = value;
    $(id).dispatchEvent(new Event("input", { bubbles: true })); // refresh the κ / Δt labels
  }
  $("cfg-transpile").checked = Boolean(settings.device);
  $("cfg-degraded-edge").value = "";
  ["cfg-depol", "cfg-readout", "cfg-amp", "cfg-phase"].forEach((id) => ($(id).value = "0"));
  $("cfg-pauli").value = settings.observable || ""; // never keep an observable sized for another circuit
  $("cfg-zne").checked = Boolean(settings.zne);
  syncControlStates();
  state.circTab = settings.device ? "physical" : "logical";
  setSegmented("data-circ-tab", state.circTab);
  clearParseError();
  setMode("studio");
  renderActiveTopologyGraph();
  addLog(`Loaded '${title}' example into Studio (${settings.device || "ideal"}, ${$("cfg-engine").value}).`, "success");
  handleRun();
}

async function openDoc(slug, { updateHash = true } = {}) {
  state.activeDocSlug = slug;
  document.querySelectorAll(".doc-nav-item").forEach((b) => {
    const active = b.dataset.slug === slug;
    b.classList.toggle("is-active", active);
    if (active) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  $("docs-reader-title").textContent = "Loading...";
  try {
    const doc = await api.getDoc(slug);
    if (state.activeDocSlug !== slug) return; // a newer click won the race
    $("docs-reader-title").textContent = doc.group ? `${doc.group} · ${doc.title}` : doc.title;
    const body = $("docs-reader-body");
    body.innerHTML = renderSafeMarkdown(doc.content);
    renderDocExtras(doc);
    body.scrollTop = 0;
    if (updateHash && window.location.hash !== `#doc-${slug}`) {
      history.replaceState(null, "", `#doc-${slug}`);
    }
    hydrateDiagrams(body);
    body.querySelectorAll("[data-open-qasm]").forEach((btn) => {
      btn.addEventListener("click", () => {
        let settings = {};
        try {
          settings = JSON.parse(btn.getAttribute("data-open-settings") || "{}");
        } catch {
          settings = {};
        }
        openQasmInStudio(btn.getAttribute("data-open-qasm") || "", settings, doc.title);
      });
    });
    body.querySelectorAll("[data-doc-anchor]").forEach((link) => {
      link.addEventListener("click", (e) => {
        e.preventDefault();
        const target = document.getElementById(link.getAttribute("data-doc-anchor"));
        if (target) target.scrollIntoView({ block: "start" });
      });
    });
    body.querySelectorAll("[data-doc-slug]").forEach((link) => {
      link.addEventListener("click", (e) => {
        e.preventDefault();
        const targetSlug = link.getAttribute("data-doc-slug");
        if (targetSlug) openDoc(targetSlug);
      });
    });
  } catch (err) {
    $("docs-reader-title").textContent = "Error";
    $("docs-reader-body").innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
  }
}

function syncAdvSummary() {
  const k = Number($("cfg-kappa").value).toFixed(1);
  const dt = Number($("cfg-staleness").value).toFixed(1);
  $("val-kappa").textContent = k;
  $("val-staleness").textContent = dt;
  const extras = [];
  if ($("cfg-zne").checked) extras.push("ZNE");
  const fault = $("cfg-degraded-edge").value.trim().replace(/\s+/g, "");
  if (fault) extras.push(`FAULT(${fault})`);
  $("adv-summary-tag").textContent = [`κ=${k}`, `Δt=${dt}h`, ...extras].join(" · ");
  // The coupling map's drift scrubber is the same setting as Studio's Calibration Age.
  $("topo-staleness").value = $("cfg-staleness").value;
  $("topo-staleness-out").textContent = `${dt} h`;
  $("topo-staleness").setAttribute("aria-valuetext", `${dt} hours since calibration`);
  $("topo-kappa-tag").textContent = `κ = ${k}`;
}

function loadHistoryEntry(entry) {
  if (!entry || !entry.code) return;
  $("circuit-editor").value = entry.code;
  $("cfg-degraded-edge").value = "";
  ["cfg-depol", "cfg-readout", "cfg-amp", "cfg-phase"].forEach((id) => ($(id).value = "0"));
  if (entry.settings && typeof entry.settings === "object") {
    for (const [key, value] of Object.entries(entry.settings)) {
      const def = SHARE_SETTINGS[key];
      if (!def) continue;
      const el = $(def[0]);
      if (!el) continue;
      if (def[1] === "bool") el.checked = Boolean(value);
      else if (def[1] !== "select" || [...el.options].some((o) => o.value === String(value))) {
        el.value = String(value);
      }
    }
  } else {
    $("cfg-engine").value = entry.engine || "statevector";
    $("cfg-device").value = entry.device || "";
    $("cfg-shots").value = String(entry.shots ?? 1000);
    $("cfg-transpile").checked = Boolean(entry.device);
  }
  syncControlStates();
  syncAdvSummary();
  state.circTab = $("cfg-device").value ? "physical" : "logical";
  setSegmented("data-circ-tab", state.circTab);
  clearParseError();
  setMode("studio");
  renderActiveTopologyGraph();
  addLog(`Loaded saved run from history (${$("cfg-device").value || "ideal"}, ${$("cfg-engine").value}).`, "info");
  handleRun();
}

function syncControlStates() {
  const hasDevice = Boolean($("cfg-device").value);
  ["cfg-depol", "cfg-readout", "cfg-amp", "cfg-phase"].forEach((id) => {
    const el = $(id);
    if (!el) return;
    el.disabled = hasDevice;
    el.title = hasDevice
      ? "Disabled while a hardware device profile is selected; switch Device Profile to Ideal to use manual noise channels"
      : "";
  });
  const doTranspile = Boolean($("cfg-transpile").checked);
  ["cfg-routing", "cfg-restore-mapping"].forEach((id) => {
    const el = $(id);
    if (el) el.disabled = !doTranspile;
  });
}

function bindTopologyRowClicks() {
  document.querySelectorAll("#pf-topo-tbody tr[data-topo]").forEach((row) => {
    const activate = () => {
      const name = row.dataset.topo;
      const dev = state.devices.find((d) => d.id === name || d.name === name);
      if (!dev) return;
      if ([...$("cfg-device").options].some((o) => o.value === dev.id)) {
        $("cfg-device").value = dev.id;
        syncControlStates();
      }
      populateCompareDevices(dev.id);
      renderActiveTopologyGraph();
      addLog(`Inspecting ${dev.name} on the coupling map.`, "info");
    };
    row.addEventListener("click", activate);
    row.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        activate();
      }
    });
  });
}

function bindCostRowClicks() {
  document.querySelectorAll("#cost-vendor-tbody tr[data-provider-id]").forEach((row) => {
    const activate = () => {
      const pid = row.dataset.providerId;
      if (!pid || ![...$("cfg-provider").options].some((o) => o.value === pid)) return;
      $("cfg-provider").value = pid;
      $("cfg-provider").dispatchEvent(new Event("change", { bubbles: true }));
    };
    row.addEventListener("click", activate);
    row.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        activate();
      }
    });
  });
}

function applyPreset(presetId, { autoRun = false } = {}) {
  const p = PRESETS.find((x) => x.id === presetId);
  if (!p) return;
  $("circuit-editor").value = p.code;
  $("cfg-engine").value = p.engine;
  $("cfg-device").value = p.device;
  $("cfg-routing").value = p.routing;
  $("cfg-transpile").checked = Boolean(p.device);
  $("cfg-degraded-edge").value = "";
  ["cfg-depol", "cfg-readout", "cfg-amp", "cfg-phase"].forEach((id) => ($(id).value = "0"));
  $("cfg-shots").value = String(p.shots);
  if ($("cfg-vqa-evals")) $("cfg-vqa-evals").value = String(p.vqaEvals ?? 1);
  $("cfg-pauli").value = p.pauli;
  $("cfg-zne").checked = Boolean(p.zne);
  $("preset-select").value = presetId;
  if (state.inspector) closeInspector({ redraw: false });
  state.circTab = p.device ? "physical" : "logical";
  setSegmented("data-circ-tab", state.circTab);
  clearParseError();
  setStudioStale(false);
  syncControlStates();
  if (typeof syncAdvSummary === "function") syncAdvSummary();
  renderActiveTopologyGraph();
  addLog(`Loaded preset: ${p.label}`, "info");
  if (autoRun) {
    if (state.mode === "preflight") handlePreflight();
    else handleRun();
  }
}

let exportRenderToken = 0;

/** Current Studio settings, keyed as in share.js SHARE_SETTINGS (validated again when a link is opened). */
function captureStudioSettings() {
  const out = {};
  for (const [key, [id, kind]] of Object.entries(SHARE_SETTINGS)) {
    const el = $(id);
    if (!el) continue;
    if (kind === "bool") out[key] = el.checked;
    else if (kind === "int" || kind === "number") {
      if (el.value.trim() !== "") out[key] = Number(el.value);
    } else if (kind === "seed") out[key] = el.value.trim() === "" ? "" : Number(el.value);
    else out[key] = el.value;
  }
  return out;
}

function sharePageUrl() {
  // Drop ?api= and any hash: a shared link should open the recipient's default API.
  return `${window.location.origin}${window.location.pathname}`;
}

function downloadText(filename, text, mime) {
  const url = URL.createObjectURL(new Blob([text], { type: mime }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function setExportDownloads(buttons) {
  $("export-downloads").innerHTML = buttons
    .map(([kind, label]) => `<button type="button" class="btn btn-secondary btn-sm" data-export-download="${kind}">${label}</button>`)
    .join("");
}

function preflightReportContext() {
  return {
    generatedAt: state.lastPreflightAt || new Date(),
    version: state.backendVersion,
    selectedProviderId: $("cfg-provider").value,
    shareUrl: state.lastPreflightShareUrl || null,
  };
}

async function renderExportContent() {
  const token = ++exportRenderToken;
  const box = $("export-code-box");
  $("export-note").textContent = "";
  $("btn-export-copy").disabled = false;
  box.classList.toggle("is-wrapped", state.exportTab === "link");
  setExportDownloads([]);
  if (state.exportTab === "qasm2") {
    if (state.lastRun?.openqasm2) {
      box.textContent = state.lastRun.openqasm2;
      setExportDownloads([["qasm2", "Download routed .qasm"]]);
    } else if (state.lastRun) {
      const warn = (state.lastRun.warnings || []).find((w) => w.includes("OpenQASM 2.0"));
      box.textContent = `// ${warn || "OpenQASM 2.0 export is unavailable for this circuit."}`;
      $("btn-export-copy").disabled = true;
      setExportDownloads([["qasm", "Download QASM 3 .qasm"]]);
    } else {
      box.textContent = "// Run Simulation first to generate routed OpenQASM 2.0 export.";
      $("btn-export-copy").disabled = true;
    }
  } else if (state.exportTab === "curl") {
    let payloadStr = "{}";
    try {
      payloadStr = JSON.stringify(buildRunPayload(), null, 2);
    } catch (e) {
      payloadStr = `// Invalid input: ${e.message}`;
    }
    const safePayload = payloadStr.replace(/'/g, "'\\''");
    box.textContent = `curl -X POST ${API_BASE}/run \\\n  -H "Content-Type: application/json" \\\n  -d '${safePayload}'`;
  } else if (state.exportTab === "link") {
    box.textContent = "Building link…";
    let url;
    try {
      url = buildShareUrl(sharePageUrl(), await encodeShare({ code: $("circuit-editor").value, settings: captureStudioSettings() }));
    } catch (e) {
      if (token === exportRenderToken) box.textContent = `// Could not build a link: ${e.message}`;
      return;
    }
    if (token !== exportRenderToken) return;
    if (url.length > MAX_LINK_LENGTH) {
      box.textContent = `// This circuit is too long for a link (${url.length.toLocaleString()} characters; links stay under ${MAX_LINK_LENGTH.toLocaleString()}).\n// Download the .qasm file instead and share that.`;
      $("btn-export-copy").disabled = true;
      setExportDownloads([["qasm", "Download .qasm"]]);
      return;
    }
    box.textContent = url;
    $("export-note").textContent = `${url.length.toLocaleString()} characters. Anyone who opens it gets this circuit and these Studio settings, and it runs straight away. The link itself holds everything: nothing is stored on a server.`;
  } else if (state.exportTab === "report") {
    if (!state.lastPreflight) {
      box.textContent = "// Run a Pre-Flight check first: the report describes its result.";
      $("btn-export-copy").disabled = true;
      return;
    }
    box.textContent = buildPreflightReport(state.lastPreflight, state.lastPreflightRequest || {}, preflightReportContext());
    $("export-note").textContent = "Markdown: paste it into an issue, a lab notebook or a chat. The .json file has the full Pre-Flight response.";
    setExportDownloads([
      ["md", "Download .md"],
      ["json", "Download .json"],
    ]);
  } else {
    try {
      box.textContent = JSON.stringify(buildRunPayload(), null, 2);
    } catch (e) {
      box.textContent = `// Invalid input: ${e.message}`;
    }
  }
}

function handleExportDownload(kind) {
  const stamp = new Date().toISOString().slice(0, 10);
  if (kind === "qasm") {
    downloadText(`qvm-circuit-${stamp}.qasm`, $("circuit-editor").value, "text/plain");
  } else if (kind === "qasm2" && state.lastRun?.openqasm2) {
    downloadText(`qvm-routed-${stamp}.qasm`, state.lastRun.openqasm2, "text/plain");
  } else if (kind === "md" && state.lastPreflight) {
    downloadText(`qvm-preflight-${stamp}.md`, $("export-code-box").textContent, "text/markdown");
  } else if (kind === "json" && state.lastPreflight) {
    const json = buildPreflightJson(state.lastPreflight, state.lastPreflightRequest || {}, preflightReportContext());
    downloadText(`qvm-preflight-${stamp}.json`, json, "application/json");
  }
}

/** Open a `#s=` link: restore the circuit and the allowlisted Studio settings. Returns true on success. */
async function loadSharedLink(token) {
  // The hash has done its job; clear it so a reload does not undo edits made after opening the link.
  history.replaceState(null, "", `${window.location.pathname}${window.location.search}`);
  let shared;
  try {
    shared = await decodeShare(token);
  } catch (err) {
    addLog(`Could not open the shared link: ${err.message}`, "error");
    return false;
  }
  $("circuit-editor").value = shared.code;
  $("cfg-degraded-edge").value = "";
  ["cfg-depol", "cfg-readout", "cfg-amp", "cfg-phase"].forEach((id) => ($(id).value = "0"));
  let skipped = shared.dropped;
  for (const [key, value] of Object.entries(shared.settings)) {
    const [id, kind] = SHARE_SETTINGS[key];
    const el = $(id);
    if (!el) continue;
    if (kind === "bool") el.checked = value;
    else if (kind === "select" && ![...el.options].some((o) => o.value === value)) skipped += 1;
    else el.value = String(value);
    if (el.type === "range") el.dispatchEvent(new Event("input", { bubbles: true })); // refresh the κ / Δt labels
  }
  state.circTab = $("cfg-device").value ? "physical" : "logical";
  setSegmented("data-circ-tab", state.circTab);
  syncControlStates();
  clearParseError();
  setMode("studio");
  renderActiveTopologyGraph();
  const note = skipped ? ` ${skipped} setting${skipped === 1 ? " was" : "s were"} not recognised and left unchanged.` : "";
  addLog(`Shared circuit loaded from a link (${$("cfg-device").value || "ideal"}, ${$("cfg-engine").value}).${note}`, "success");
  announce("Shared circuit loaded");
  return true;
}

function applyTheme(theme, { remember = true } = {}) {
  document.documentElement.setAttribute("data-theme", theme);
  const metaTheme = $("meta-theme-color");
  if (metaTheme) metaTheme.setAttribute("content", theme === "dark" ? "#090b0f" : "#f5f6f8");
  if (remember) {
    try {
      localStorage.setItem(THEME_KEY, theme);
    } catch {
      /* storage unavailable: theme still applies for this visit */
    }
  }
  // The button names the theme it switches to.
  const next = theme === "dark" ? "Light" : "Dark";
  $("theme-label").textContent = `${next} theme`;
  $("btn-theme-toggle").setAttribute("aria-label", `Switch to ${next.toLowerCase()} theme`);
}

function initialTheme() {
  try {
    const saved = localStorage.getItem(THEME_KEY);
    if (saved === "dark" || saved === "light") return { theme: saved, saved: true };
  } catch {
    /* fall through to the OS preference */
  }
  const prefersLight = window.matchMedia?.("(prefers-color-scheme: light)").matches;
  return { theme: prefersLight ? "light" : "dark", saved: false };
}

async function init() {
  // Restore theme & session savings
  // Follow the OS light/dark preference until the user picks a theme explicitly.
  const start = initialTheme();
  applyTheme(start.theme, { remember: start.saved });
  if (!start.saved) {
    window.matchMedia?.("(prefers-color-scheme: light)").addEventListener?.("change", (e) => {
      let saved = null;
      try {
        saved = localStorage.getItem(THEME_KEY);
      } catch {
        saved = null;
      }
      if (!saved) applyTheme(e.matches ? "light" : "dark", { remember: false });
    });
  }
  updateSessionSavings(0);
  $("footer-api-host").textContent = `API: ${API_BASE}`;

  // Populate presets dropdown & load default Bell preset
  const sel = $("preset-select");
  for (const p of PRESETS) {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = p.label;
    sel.appendChild(opt);
  }
  applyPreset("bell");

  // Wire navigation tabs
  document.querySelectorAll(".mode-tab").forEach((btn) => {
    btn.addEventListener("click", () => setMode(btn.dataset.mode));
  });

  // Wire Studio sub-tabs
  document.querySelectorAll("[data-dist-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.distTab = btn.dataset.distTab;
      document.querySelectorAll("[data-dist-tab]").forEach((b) => {
        const a = b.dataset.distTab === state.distTab;
        b.classList.toggle("is-active", a);
        b.setAttribute("aria-pressed", String(a));
      });
      if (state.lastRun) {
        syncRegisterToggle(state.lastRun);
        renderNoiseMode(state.lastRun);
      }
      renderDistributionChart($("dist-chart-container"), state.lastRun, state.distTab, state.regTab);
    });
  });

  document.querySelectorAll("[data-reg-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.disabled) return;
      state.regTab = btn.dataset.regTab;
      setSegmented("data-reg-tab", state.regTab);
      renderDistributionChart($("dist-chart-container"), state.lastRun, state.distTab, state.regTab);
    });
  });

  // The chart is drawn at its container's width; redraw when that width changes (rotation, resize).
  if ("ResizeObserver" in window) {
    let lastWidth = 0;
    let pending = null;
    new ResizeObserver((entries) => {
      const width = Math.round(entries[0].contentRect.width);
      if (!state.lastRun || Math.abs(width - lastWidth) < 8) return;
      lastWidth = width;
      window.clearTimeout(pending);
      pending = window.setTimeout(
        () => renderDistributionChart($("dist-chart-container"), state.lastRun, state.distTab, state.regTab),
        120
      );
    }).observe($("dist-chart-container"));
  }

  $("btn-noise-step").addEventListener("click", () => applyNoiseStep($("btn-noise-step").dataset.target));

  document.querySelectorAll("[data-circ-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.circTab = btn.dataset.circTab;
      document.querySelectorAll("[data-circ-tab]").forEach((b) => {
        const a = b.dataset.circTab === state.circTab;
        b.classList.toggle("is-active", a);
        b.setAttribute("aria-pressed", String(a));
      });
      if (state.lastRun) renderStudioResults();
    });
  });

  // Wire Docs / History tabs
  document.querySelectorAll("[data-doc-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.docTab = btn.dataset.docTab;
      document.querySelectorAll("[data-doc-tab]").forEach((b) => {
        const a = b.dataset.docTab === state.docTab;
        b.classList.toggle("is-active", a);
        b.setAttribute("aria-pressed", String(a));
      });
      const isHist = state.docTab === "history";
      $("docs-nav-list").classList.toggle("is-hidden", isHist);
      $("docs-search-wrap")?.classList.toggle("is-hidden", isHist);
      $("btn-clear-local-history").classList.toggle("is-hidden", !isHist);
      if (isHist) {
        renderHistoryView($("docs-reader-title"), $("docs-reader-body"), {
          isStillWanted: historyTabIsOpen,
          onLoadLocal: loadHistoryEntry,
        });
      } else if (state.activeDocSlug) {
        openDoc(state.activeDocSlug);
      } else if (state.docs.length) {
        openDoc(state.docs[0].slug);
      }
    });
  });

  $("docs-filter")?.addEventListener("input", () => {
    const q = $("docs-filter").value.trim().toLowerCase();
    document.querySelectorAll("#docs-nav-list .doc-nav-group").forEach((group) => {
      let anyVisible = false;
      group.querySelectorAll("li").forEach((li) => {
        const match = !q || li.textContent.toLowerCase().includes(q);
        li.classList.toggle("is-hidden", !match);
        if (match) anyVisible = true;
      });
      group.classList.toggle("is-hidden", !anyVisible);
    });
  });

  let clearConfirmTimer = null;
  $("btn-clear-local-history").addEventListener("click", () => {
    const btn = $("btn-clear-local-history");
    if (btn.dataset.armed !== "true") {
      btn.dataset.armed = "true";
      btn.textContent = "Confirm clear?";
      btn.classList.add("btn-primary");
      btn.classList.remove("btn-secondary");
      window.clearTimeout(clearConfirmTimer);
      clearConfirmTimer = window.setTimeout(() => {
        btn.dataset.armed = "";
        btn.textContent = "Clear Local Logs";
        btn.classList.remove("btn-primary");
        btn.classList.add("btn-secondary");
      }, 3000);
      return;
    }
    window.clearTimeout(clearConfirmTimer);
    btn.dataset.armed = "";
    btn.textContent = "Clear Local Logs";
    btn.classList.remove("btn-primary");
    btn.classList.add("btn-secondary");
    clearLocalHistory();
    renderHistoryView($("docs-reader-title"), $("docs-reader-body"), {
      isStillWanted: historyTabIsOpen,
      onLoadLocal: loadHistoryEntry,
    });
    addLog("Cleared local browser run history.", "info");
  });

  // Theme toggle
  $("btn-theme-toggle").addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    applyTheme(next);
  });

  // Editor listeners
  $("circuit-editor").addEventListener("input", () => {
    clearParseError();
    $("preset-select").value = "";
    markPreflightDirty(true);
    markStudioDirty(true);
    if (state.inspector) closeInspector({ reason: "Step-through closed because the circuit changed. Press Step through again to inspect the new one." });
  });
  $("btn-step-through").addEventListener("click", () => openInspector());
  $("circuit-editor").addEventListener("scroll", () => {
    $("editor-gutter").scrollTop = $("circuit-editor").scrollTop;
  });
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && !$("export-dialog")?.open) {
      e.preventDefault();
      if (state.mode === "preflight") handlePreflight();
      else if (state.mode === "studio") handleRun();
    }
  });

  // Presets & File import
  sel.addEventListener("change", () => {
    if (sel.value) {
      applyPreset(sel.value, { autoRun: true });
    }
  });

  $("btn-import").addEventListener("click", () => $("file-upload").click());
  $("file-upload").addEventListener("change", (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (evt) => {
      $("circuit-editor").value = String(evt.target?.result || "");
      clearParseError();
      addLog(`Imported ${file.name} (${$("source-format-badge").textContent}).`, "info");
    };
    reader.readAsText(file);
    e.target.value = "";
  });

  // Sliders & controls
  const syncCompareGuard = () => {
    const btn = $("btn-ab-run");
    if (!btn) return;
    const same = $("ab-router-a").value === $("ab-router-b").value;
    btn.disabled = same;
    btn.title = same ? "Pick two different routers to compare" : "";
  };
  $("ab-router-a")?.addEventListener("change", syncCompareGuard);
  $("ab-router-b")?.addEventListener("change", syncCompareGuard);
  syncCompareGuard();
  $("cfg-kappa").addEventListener("input", () => {
    syncAdvSummary();
    renderActiveTopologyGraph();
    markPreflightDirty(true);
  });
  $("cfg-staleness").addEventListener("input", () => {
    syncAdvSummary();
    renderActiveTopologyGraph();
    markPreflightDirty(true);
  });
  $("topo-staleness").addEventListener("input", () => {
    $("cfg-staleness").value = $("topo-staleness").value;
    $("cfg-staleness").dispatchEvent(new Event("input", { bubbles: true }));
  });
  $("cfg-device").addEventListener("change", () => {
    syncControlStates();
    renderActiveTopologyGraph();
    markStudioDirty(true);
  });
  $("cfg-transpile").addEventListener("change", () => {
    syncControlStates();
    markStudioDirty(true);
  });
  $("cfg-degraded-edge").addEventListener("input", () => {
    syncAdvSummary();
    renderActiveTopologyGraph();
    markPreflightDirty(true);
  });
  $("cfg-degraded-err").addEventListener("input", () => {
    renderActiveTopologyGraph();
    markPreflightDirty(true);
  });
  $("cfg-zne").addEventListener("change", () => {
    syncAdvSummary();
    markStudioDirty(true);
  });
  ["cfg-shots", "cfg-pauli", "cfg-deep-drift"].forEach((id) => {
    $(id)?.addEventListener("input", () => {
      markPreflightDirty(true);
      markStudioDirty(true);
    });
    $(id)?.addEventListener("change", () => {
      markPreflightDirty(true);
      markStudioDirty(true);
    });
  });
  syncAdvSummary();
  syncControlStates();
  $("cfg-provider").addEventListener("change", () => {
    if (state.lastRun) renderStudioResults();
    if (state.lastPreflight) renderPreflightResults();
  });

  $("btn-pauli-default").addEventListener("click", () => {
    const stats = estimateQubitAndGateCounts($("circuit-editor").value);
    const n = Number(stats.qubits) > 0 ? Math.min(Number(stats.qubits), 12) : 2;
    $("cfg-pauli").value = JSON.stringify({ ["Z".repeat(n)]: 1.0 });
  });

  // Action buttons
  $("btn-run").addEventListener("click", () => handleRun());
  $("btn-preflight").addEventListener("click", () => handlePreflight());
  $("btn-preflight-inline")?.addEventListener("click", () => handlePreflight());
  $("btn-run-cancel")?.addEventListener("click", () => {
    if (state.runAbort) state.runAbort.abort();
  });
  $("btn-preflight-cancel")?.addEventListener("click", () => {
    if (state.preflightAbort) state.preflightAbort.abort();
  });
  $("btn-ab-run")?.addEventListener("click", () => handleCompare());
  $("btn-ab-cancel")?.addEventListener("click", () => {
    if (state.compareAbort) state.compareAbort.abort();
  });
  $("btn-apply-recommended").addEventListener("click", () => {
    if (!state.lastPreflight) return;
    const rec = state.lastPreflight.recommended_topology;
    const devMatch = state.devices.find((d) => d.id === rec || d.name === rec);
    const devId = devMatch ? devMatch.id : rec;
    const opt = [...$("cfg-device").options].find((o) => o.value === devId);
    const recRow = state.lastPreflight.topologies?.find((r) => r.topology === rec);
    const nQ = Number(recRow?.num_qubits || estimateQubitAndGateCounts($("circuit-editor").value).qubits || 2);
    const dynamic = isDynamicCircuit(state.lastRun);

    if (opt) {
      $("cfg-device").value = devId;
      $("cfg-engine").value = !dynamic && nQ <= REALISTIC_NOISE.maxDmQubits ? "density_matrix" : "statevector";
      $("cfg-transpile").checked = true;
      state.circTab = "physical";
      setSegmented("data-circ-tab", "physical");
    } else {
      addLog(`Recommended analytical topology '${rec}' is larger than built-in noisy profiles; keeping current device.`, "info");
    }
    $("cfg-routing").value = "risk_fsabre";
    const zneHelps = Boolean(state.lastPreflight.help_vs_harm?.zne_helps);
    $("cfg-zne").checked = zneHelps;
    $("cfg-neyman").checked = true;
    addLog(
      `Applied recommended config: device=${opt ? devId : "unchanged"}, engine=${$("cfg-engine").value}, routing=risk_fsabre, ZNE=${zneHelps ? "ON (helps MSE)" : "OFF (blocked to prevent variance harm)"}.`,
      "success"
    );
    setMode("studio");
    handleRun();
  });

  // Console drawer toggle
  $("btn-console-toggle").addEventListener("click", () => {
    const drawer = $("console-drawer");
    const collapsed = drawer.classList.toggle("is-collapsed");
    $("btn-console-toggle").setAttribute("aria-expanded", String(!collapsed));
    $("console-chevron").textContent = collapsed ? "▲" : "▼";
  });

  // Export modal
  $("btn-export-drawer").addEventListener("click", () => {
    renderExportContent();
    $("export-copy-status").textContent = "";
    $("export-dialog").showModal();
  });
  $("btn-export-close").addEventListener("click", () => $("export-dialog").close());
  $("export-dialog").addEventListener("click", (e) => {
    if (e.target === $("export-dialog")) $("export-dialog").close();
  });
  document.querySelectorAll("[data-export-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.exportTab = btn.dataset.exportTab;
      document.querySelectorAll("[data-export-tab]").forEach((b) => {
        const active = b.dataset.exportTab === state.exportTab;
        b.classList.toggle("is-active", active);
        b.setAttribute("aria-selected", String(active));
      });
      $("export-copy-status").textContent = "";
      renderExportContent();
    });
  });
  $("export-downloads").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-export-download]");
    if (btn) handleExportDownload(btn.dataset.exportDownload);
  });
  $("btn-export-copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText($("export-code-box").textContent);
      $("export-copy-status").textContent = "Copied!";
    } catch {
      $("export-copy-status").textContent = "Select & copy manually.";
    }
  });

  // Self-heal connection badge/banner if any API endpoint succeeds after a /health failure
  setOnBackendAlive((path, data) => {
    if (state.connectInFlight && path !== "/health" && path !== "/api/pricing") return;
    const ver = path === "/health" && data?.version ? data.version : null;
    const wasOffline = $("health-dot")?.classList.contains("is-error");
    if (state.backendOnline && !wasOffline && (!ver || state.backendVersion === ver)) return;
    markBackendOnline(ver);
    if (wasOffline) {
      addLog(`Backend connection verified (${path} succeeded).`, "success");
    }
  });

  // Bootstrap live backend health (with calm cold-start notice if >2s), devices, and docs
  const connectBackend = async () => {
    const t0 = performance.now();
    const coldBanner = $("cold-start-banner");
    const coldText = $("cold-start-text");
    const coldDot = $("cold-start-dot");
    const retryBtn = $("btn-health-retry");
    state.connectInFlight = true;
    retryBtn.classList.add("is-hidden");
    coldDot.className = "status-dot is-pending";
    $("health-dot").className = "status-dot is-pending";
    $("health-text").textContent = "Connecting…";

    const slowTimer = window.setInterval(() => {
      const secs = Math.floor((performance.now() - t0) / 1000);
      if (secs >= 2) {
        const waking = "Waking the hosted QVM server. Free-tier cold starts usually take 15–40 s; you can keep editing.";
        if (coldBanner.classList.contains("is-hidden") || coldText.textContent !== waking) {
          coldBanner.classList.remove("is-hidden");
          coldText.textContent = waking; // announced once
        }
        $("cold-start-timer").textContent = ` (${secs}s)`;
        $("health-text").textContent = `Waking API… ${secs}s`;
      }
    }, 500);

    try {
      const h = await api.health();
      markBackendOnline(h.version || "");
      return true;
    } catch (err) {
      // Fallback probe avoids false API Offline when /health is cached without CORS or blocked client-side
      try {
        await api.pricing({ cache: "no-store" });
        markBackendOnline();
        addLog(
          `Health probe (/health) failed (${err.message}); verified live API via /api/pricing.`,
          "info"
        );
        return true;
      } catch {
        state.backendOnline = false;
        $("health-dot").className = "status-dot is-error";
        $("health-text").textContent = "API Offline";
        coldDot.className = "status-dot is-error";
        coldText.textContent = `Could not reach QVM API (${API_BASE}). Verify the server is running or retry.`;
        $("cold-start-timer").textContent = "";
        retryBtn.classList.remove("is-hidden");
        coldBanner.classList.remove("is-hidden");
        addLog(`Backend health check failed (${API_BASE}/health): ${err.message}`, "error");
        return false;
      }
    } finally {
      state.connectInFlight = false;
      window.clearInterval(slowTimer);
    }
  };

  const loadDevices = async () => {
    try {
      const devRes = await api.devices();
      state.devices = devRes.devices || [];
      renderActiveTopologyGraph();
      populateCompareDevices();
    } catch (err) {
      addLog(`Could not load device catalog: ${err.message}`, "error");
    }
  };

  const loadDocs = async () => {
    try {
      const docRes = await api.listDocs();
      state.docs = docRes.docs || [];
      if ($("docs-count-badge")) $("docs-count-badge").textContent = String(state.docs.length);
      $("docs-nav-list").innerHTML = renderDocsNav(state.docs, docRes.groups || []);
      $("docs-nav-list").querySelectorAll(".doc-nav-item").forEach((btn) => {
        btn.addEventListener("click", () => openDoc(btn.dataset.slug));
      });
      const hashSlug = docSlugFromHash();
      if (hashSlug && state.docs.some((d) => d.slug === hashSlug)) {
        state.activeDocSlug = null;
        setMode("docs");
        openDoc(hashSlug, { updateHash: false });
      }
    } catch (err) {
      addLog(`Could not load docs index: ${err.message}`, "error");
    }
  };

  $("btn-health-retry")?.addEventListener("click", async () => {
    if (await connectBackend()) {
      if (!state.devices.length) await loadDevices();
      if (!state.docs.length) await loadDocs();
      handleRun();
    }
  });

  await connectBackend();
  await loadDevices();
  await loadDocs();

  // A #s= link replaces the landing circuit with the shared one before the first run.
  const shareToken = shareTokenFromHash(window.location.hash);
  const sharedLink = shareToken ? await loadSharedLink(shareToken) : false;
  window.addEventListener("hashchange", async () => {
    const t = shareTokenFromHash(window.location.hash);
    if (t && (await loadSharedLink(t))) handleRun({ isAutoInit: true, sharedLink: true });
  });

  // Run the landing (or shared) circuit immediately (do not auto-credit Est. QPU Equiv. or history on page load)
  handleRun({ isAutoInit: true, sharedLink });
}

init();
