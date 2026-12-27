// web/js/shot-slider.js — Shot budget explorer: ZNE help-vs-harm error curves and live QPU price vs. shots
//
// Everything here re-evaluates formulas the server already used, so the numbers at the Pre-Flight
// shot count are identical to the panel above it:
//   - zneRmseAt      mirrors qvm.preflight.evaluate_zne_help_vs_harm (RMSE model)
//   - estimateRunCost mirrors qvm.cost.estimate_circuit_cost / _compute_single_circuit_cost
// tests/test_web_js.py checks both against Python.

import { escapeHtml } from "./api.js";
import { niceStep } from "./charts-svg.js";
import { formatUsd } from "./cost-panel.js";

export const SHOT_MIN = 50;
export const SHOT_MAX = 100000;
const SLIDER_STEPS = 1000;
const LOG_SPAN = Math.log10(SHOT_MAX / SHOT_MIN);

/** Python's round(): exact halves go to the even neighbour (cost.py uses int(round(x))). */
export function pyRound(x) {
  const f = Math.floor(x);
  const diff = x - f;
  if (diff > 0.5) return f + 1;
  if (diff < 0.5) return f;
  return f % 2 === 0 ? f : f + 1;
}

/** Slider position (0–1000, log scale) → shot count rounded to two significant figures. */
export function sliderToShots(pos) {
  const raw = SHOT_MIN * 10 ** ((Number(pos) / SLIDER_STEPS) * LOG_SPAN);
  const unit = 10 ** Math.max(0, Math.floor(Math.log10(raw)) - 1);
  return Math.min(SHOT_MAX, Math.max(SHOT_MIN, Math.round(raw / unit) * unit));
}

export function shotsToSlider(shots) {
  const n = Math.min(SHOT_MAX, Math.max(SHOT_MIN, Number(shots) || SHOT_MIN));
  return Math.round((Math.log10(n / SHOT_MIN) / LOG_SPAN) * SLIDER_STEPS);
}

/** True when the Help-vs-Harm result carries the RMSE model inputs (servers before F1 do not). */
export function hasRmseModel(hvh) {
  return ["single_shot_variance", "eff_var_mult_eq", "eff_var_mult_neyman", "estimated_raw_bias", "estimated_zne_residual_bias"].every(
    (k) => Number.isFinite(Number(hvh?.[k])) && hvh?.[k] !== null
  );
}

/**
 * Expected error (RMSE) at `shots` total shots: sqrt(bias² + multiplier·σ²/n).
 * Raw sampling has multiplier 1; ZNE pays its variance amplification (even or Neyman split).
 */
export function zneRmseAt(hvh, shots) {
  const n = Math.max(1, Math.trunc(Number(shots)));
  const v = Number(hvh.single_shot_variance);
  const bRaw = Number(hvh.estimated_raw_bias);
  const bZne = Number(hvh.estimated_zne_residual_bias);
  return {
    raw: Math.sqrt(bRaw ** 2 + v / n),
    zne: Math.sqrt(bZne ** 2 + (Number(hvh.eff_var_mult_eq) * v) / n),
    zneNeyman: Math.sqrt(bZne ** 2 + (Number(hvh.eff_var_mult_neyman) * v) / n),
  };
}

function singleCircuitCost(spec, n1q, n2q, nSpam, shots, circuits) {
  const tasks = circuits; // no program-set batching in the explorer
  const totalShots = shots * circuits;
  switch (spec.billing_model) {
    case "per_task_shot": {
      const cost = tasks * Number(spec.task_fee_usd) + totalShots * Number(spec.shot_fee_usd);
      return { cost, low: cost, high: cost };
    }
    case "quantinuum_hqc": {
      const hqcPerCircuit =
        Number(spec.hqc_base) +
        (shots * (Number(spec.weight_1q) * n1q + Number(spec.weight_2q) * n2q + Number(spec.weight_spam) * nSpam)) /
          Number(spec.hqc_divisor);
      const cost = circuits * hqcPerCircuit * Number(spec.usd_per_hqc_nominal);
      return { cost, low: cost, high: cost };
    }
    case "azure_ionq_aqt": {
      const floor = Number(spec.floor_mitigation_off_usd);
      const perCircuit = Math.max(floor, shots * (Number(spec.rate_1q_usd) * n1q + Number(spec.rate_2q_usd) * n2q));
      const cost = circuits * perCircuit;
      return { cost, low: cost, high: cost };
    }
    case "runtime_seconds_est": {
      const circuitUs = n1q * Number(spec.gate_1q_us) + n2q * Number(spec.gate_2q_us) + Number(spec.meas_us);
      const inc = Number(spec.billing_increment_s || 0);
      const sec = (rep, ov) => {
        const raw = totalShots * ((circuitUs + Number(spec[rep])) * 1e-6) + tasks * Number(spec[ov]);
        return inc > 0 ? Math.ceil(raw / inc) * inc : raw;
      };
      const rate = Number(spec.usd_per_second);
      return {
        cost: sec("rep_delay_us_mid", "pub_overhead_s_mid") * rate,
        low: sec("rep_delay_us_low", "pub_overhead_s_low") * rate,
        high: sec("rep_delay_us_high", "pub_overhead_s_high") * rate,
      };
    }
    default:
      return null;
  }
}

/**
 * Price of one run, as qvm.cost.estimate_circuit_cost computes it (one evaluation, no batching,
 * no vendor-side mitigation). `counts` holds the billed n_1q / n_2q / n_spam and pauli_groups,
 * which every Pre-Flight vendor row already carries. With `zneScales`, every measurement basis
 * runs once per noise level and folded circuits carry mean(λ)× the gates.
 */
export function estimateRunCost(spec, counts, { shots, zneScales = null } = {}) {
  if (!spec || !counts) return null;
  const scales = Array.isArray(zneScales) && zneScales.length ? zneScales.map(Number) : [1.0];
  const k = scales.length;
  const meanScale = scales.reduce((a, b) => a + b, 0) / k;
  const n1q = pyRound(Number(counts.n_1q) * meanScale);
  const n2q = pyRound(Number(counts.n_2q) * meanScale);
  const circuits = Math.max(1, Number(counts.pauli_groups) || 1) * k;
  const out = singleCircuitCost(spec, n1q, n2q, Number(counts.n_spam), Math.max(1, Math.trunc(Number(shots))), circuits);
  return out && { ...out, circuits, isRange: spec.billing_model === "runtime_seconds_est" };
}

/** ZNE splits the same total budget over its noise levels (rounded up per level, as the cost table does). */
export function zneShotsPerScale(totalShots, k) {
  return Math.max(1, Math.ceil(Number(totalShots) / Math.max(1, k)));
}

function fmtShots(n) {
  return Number(n).toLocaleString("en-US");
}

function fmtTick(n) {
  return n >= 1000 ? `${n / 1000}k` : String(n);
}

function priceText(p) {
  if (!p) return "—";
  if (p.isRange && Math.abs(p.high - p.low) > 0.005) return `≈${formatUsd(p.cost)} (${formatUsd(p.low)}–${formatUsd(p.high)})`;
  return formatUsd(p.cost);
}

function buildChartSvg(hvh, shots, width) {
  const w = width;
  const h = 190;
  const padL = 50;
  const padR = 14;
  const padT = 12;
  const padB = 30;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const lx = (n) => padL + (Math.log10(n / SHOT_MIN) / LOG_SPAN) * plotW;

  const at50 = zneRmseAt(hvh, SHOT_MIN);
  const step = niceStep(Math.max(at50.raw, at50.zneNeyman), 4);
  const yMax = Math.ceil(Math.max(at50.raw, at50.zneNeyman) / step) * step;
  const sy = (y) => padT + (1 - Math.min(y, yMax) / yMax) * plotH;
  const decimals = step >= 0.1 ? 1 : step >= 0.01 ? 2 : 3;

  const be = hvh.min_recommended_shots_neyman;
  const range = Array.isArray(hvh.min_recommended_shots_neyman_range) ? hvh.min_recommended_shots_neyman_range : null;
  const now = zneRmseAt(hvh, shots);

  let svg = `<svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" role="img" aria-label="Expected error against total shots, with and without zero-noise extrapolation${be != null ? `; the curves cross at about ${fmtShots(be)} shots` : ""}">`;

  for (let y = 0; y <= yMax + step / 2; y += step) {
    const py = sy(y).toFixed(1);
    svg += `<line x1="${padL}" y1="${py}" x2="${w - padR}" y2="${py}" stroke="var(--border-subtle)" stroke-dasharray="3 3" />`;
    svg += `<text x="${padL - 6}" y="${(Number(py) + 3.5).toFixed(1)}" text-anchor="end" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="10">${y.toFixed(decimals)}</text>`;
  }
  for (const t of [100, 1000, 10000, 100000]) {
    const px = lx(t).toFixed(1);
    svg += `<line x1="${px}" y1="${padT}" x2="${px}" y2="${padT + plotH}" stroke="var(--border-subtle)" />`;
    svg += `<text x="${px}" y="${padT + plotH + 14}" text-anchor="middle" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="10">${fmtTick(t)}</text>`;
  }
  svg += `<text x="${padL + plotW / 2}" y="${h - 2}" text-anchor="middle" fill="var(--text-muted)" font-size="10">total shots (log scale)</text>`;

  // Break-even band (±25% residual-bias sensitivity) and marker
  if (be != null) {
    if (range && range[0] != null) {
      const x0 = lx(Math.min(SHOT_MAX, Math.max(SHOT_MIN, range[0])));
      const x1 = lx(Math.min(SHOT_MAX, Math.max(SHOT_MIN, range[1] == null ? SHOT_MAX : range[1])));
      svg += `<rect x="${x0.toFixed(1)}" y="${padT}" width="${Math.max(1, x1 - x0).toFixed(1)}" height="${plotH}" fill="var(--accent)" opacity="0.1" />`;
    }
    if (be >= SHOT_MIN && be <= SHOT_MAX) {
      const bx = lx(be).toFixed(1);
      const flipBe = Number(bx) > padL + plotW * 0.58;
      svg += `<line x1="${bx}" y1="${padT}" x2="${bx}" y2="${padT + plotH}" stroke="var(--accent-text)" stroke-dasharray="4 3" />`;
      svg += `<text x="${flipBe ? Number(bx) - 5 : Number(bx) + 5}" y="${padT + 12}" text-anchor="${flipBe ? "end" : "start"}" fill="var(--accent-text)" font-family="var(--font-mono)" font-size="11" paint-order="stroke" stroke="var(--bg-surface)" stroke-width="3">break-even ≈ ${fmtShots(be)}</text>`;
    }
  }

  // Bias floors: where each curve levels off with unlimited shots
  const floors = [
    [Number(hvh.estimated_raw_bias), "var(--text-muted)"],
    [Number(hvh.estimated_zne_residual_bias), "var(--good)"],
  ];
  for (const [b, color] of floors) {
    if (b > 0 && b < yMax) {
      svg += `<line x1="${padL}" y1="${sy(b).toFixed(1)}" x2="${w - padR}" y2="${sy(b).toFixed(1)}" stroke="${color}" stroke-dasharray="1 4" stroke-width="1.5" />`;
    }
  }

  // The two error curves, sampled on the log axis
  const samples = Array.from({ length: 97 }, (_, i) => SHOT_MIN * 10 ** ((i / 96) * LOG_SPAN));
  const curve = (key) => samples.map((n) => `${lx(n).toFixed(1)},${sy(zneRmseAt(hvh, n)[key]).toFixed(1)}`).join(" ");
  svg += `<polyline points="${curve("raw")}" fill="none" stroke="var(--text-secondary)" stroke-width="2" />`;
  svg += `<polyline points="${curve("zneNeyman")}" fill="none" stroke="var(--good)" stroke-width="2.25" />`;

  // Cursor at the slider value
  const cx = lx(shots).toFixed(1);
  svg += `<line x1="${cx}" y1="${padT}" x2="${cx}" y2="${padT + plotH}" stroke="var(--text-primary)" stroke-width="1" />`;
  svg += `<circle cx="${cx}" cy="${sy(now.raw).toFixed(1)}" r="4.5" fill="var(--text-secondary)" stroke="var(--bg-surface)" stroke-width="1.5" />`;
  svg += `<circle cx="${cx}" cy="${sy(now.zneNeyman).toFixed(1)}" r="4.5" fill="var(--good)" stroke="var(--bg-surface)" stroke-width="1.5" />`;
  svg += `</svg>`;
  return svg;
}

function readoutHtml(hvh, shots, vendorRow, spec) {
  const now = zneRmseAt(hvh, shots);
  const gap = now.raw - now.zneNeyman;
  const verdict =
    gap > 0
      ? `<strong style="color:var(--good)">ZNE wins</strong>`
      : `<strong style="color:var(--warn)">plain shots win</strong>`;
  let html = `At <strong>${fmtShots(shots)} shots</strong>: expected error without ZNE <strong class="mono">${now.raw.toFixed(4)}</strong>, with ZNE (Neyman split) <strong class="mono">${now.zneNeyman.toFixed(4)}</strong>, so ${verdict}.`;
  if (hvh.min_recommended_shots_neyman == null) {
    html += ` ZNE never catches up here: the bias it leaves behind is not smaller than the bias of plain shots.`;
  }

  const scales = Array.isArray(hvh.scales) && hvh.scales.length ? hvh.scales : [1, 2, 3];
  if (vendorRow && spec) {
    const plain = estimateRunCost(spec, vendorRow, { shots });
    const zne = estimateRunCost(spec, vendorRow, { shots: zneShotsPerScale(shots, scales.length), zneScales: scales });
    if (plain && zne) {
      html += `<br>One run on <strong>${escapeHtml(vendorRow.device)}</strong>: plain <strong class="mono">${priceText(plain)}</strong> (${plain.circuits} circuit${plain.circuits === 1 ? "" : "s"}), with ZNE <strong class="mono">${priceText(zne)}</strong> (${zne.circuits} circuits: the same shots split over ${scales.length} noise levels, with folded gates).`;
    }
  } else if (vendorRow) {
    html += `<br><span class="mono-muted">Prices unavailable: the pricing catalog could not be loaded.</span>`;
  }
  return html;
}

/**
 * Render the explorer into `container`. `onUseShots(n)` is called by the "Use in Studio" button and
 * `onShotsChange(n)` whenever the slider moves.
 * Starts at `initialShots` (the Pre-Flight shot count), so its first readout matches the panel.
 */
export function renderShotExplorer(
  container,
  { hvh, initialShots, vendorRow = null, spec = null, onUseShots = null, onShotsChange = null } = {}
) {
  if (!container) return;
  if (!hvh || !hasRmseModel(hvh)) {
    container.innerHTML = "";
    return;
  }
  const width = Math.round(Math.min(680, Math.max(300, Number(container.clientWidth) || 560)));
  let shots = Math.min(SHOT_MAX, Math.max(SHOT_MIN, Math.trunc(Number(initialShots) || Number(hvh.total_shots) || 1000)));

  container.innerHTML = `
    <div class="shot-explorer">
      <div class="shot-explorer-head">
        <label for="shot-slider">Shot budget: <output id="shot-slider-out" for="shot-slider">${fmtShots(shots)}</output> shots per run</label>
        ${onUseShots ? `<button type="button" id="shot-slider-use" class="btn btn-secondary btn-sm">Use in Studio</button>` : ""}
      </div>
      <input id="shot-slider" type="range" class="input-range" min="0" max="${SLIDER_STEPS}" step="1" value="${shotsToSlider(shots)}" aria-valuetext="${fmtShots(shots)} shots" />
      <div class="shot-explorer-legend" aria-hidden="true">
        <span><span class="swatch" style="border-color:var(--text-secondary)"></span>without ZNE</span>
        <span><span class="swatch" style="border-color:var(--good)"></span>with ZNE (Neyman split)</span>
        <span><span class="swatch swatch-dotted"></span>bias left with unlimited shots</span>
        <span><span class="swatch swatch-band"></span>break-even if the leftover bias is ±25%</span>
      </div>
      <div class="shot-explorer-chart">${buildChartSvg(hvh, shots, width)}</div>
      <p class="shot-explorer-readout" aria-live="polite">${readoutHtml(hvh, shots, vendorRow, spec)}</p>
    </div>`;

  const slider = container.querySelector("#shot-slider");
  const out = container.querySelector("#shot-slider-out");
  const chart = container.querySelector(".shot-explorer-chart");
  const readout = container.querySelector(".shot-explorer-readout");
  slider?.addEventListener("input", () => {
    shots = sliderToShots(slider.value);
    out.textContent = fmtShots(shots);
    slider.setAttribute("aria-valuetext", `${fmtShots(shots)} shots`);
    chart.innerHTML = buildChartSvg(hvh, shots, width);
    readout.innerHTML = readoutHtml(hvh, shots, vendorRow, spec);
    onShotsChange?.(shots);
  });
  const useBtn = container.querySelector("#shot-slider-use");
  useBtn?.addEventListener("click", () => {
    onUseShots?.(shots);
    const orig = useBtn.textContent;
    useBtn.textContent = "Applied ✓";
    useBtn.disabled = true;
    globalThis.setTimeout?.(() => {
      useBtn.textContent = orig;
      useBtn.disabled = false;
    }, 1500);
  });
}
