// web/js/charts-svg.js — Crisp Inline SVG Probability / Shot Counts Bar Chart + ZNE Extrapolation Curve

import { escapeHtml } from "./api.js";

/** Largest "nice" step (1, 2, 2.5, 5 × 10^k) giving about `target` intervals up to `max`. */
export function niceStep(max, target = 4) {
  const raw = Math.max(Number(max) || 0, 1e-12) / target;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const norm = raw / mag;
  const unit = norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10;
  return unit * mag;
}

// States below this share are grouped into one "+N other states" note instead of near-zero bars.
const TAIL_THRESHOLD = 0.005;
const MAX_BARS = 16;

/**
 * @param {"probs"|"counts"} mode
 * @param {"logical"|"physical"} register  logical = routing undone onto the circuit's own qubits.
 */
export function renderDistributionChart(container, runData, mode = "probs", register = "logical", options = {}) {
  if (!runData) {
    container.innerHTML = `<div class="empty-state">Click <strong>Run Simulation</strong> to view state probabilities and sampled shot counts.</div>`;
    return;
  }

  let items = [];
  let isCounts = mode === "counts";
  const idealProbs = !isCounts && Array.isArray(options?.idealProbs) && options.idealProbs.length ? options.idealProbs : null;

  if (isCounts) {
    const useLogicalCounts =
      register === "logical" && runData.logical_counts && Object.keys(runData.logical_counts).length > 0;
    const counts = useLogicalCounts ? runData.logical_counts : runData.counts;
    if (!counts || !Object.keys(counts).length) {
      container.innerHTML = `<div class="empty-state">No sampled shot counts (set <strong>Shots &gt; 0</strong> and re-run).</div>`;
      return;
    }
    const total = Object.values(counts).reduce((a, b) => a + Number(b), 0) || 1;
    // Count keys list bit 0 first; show them like the probabilities (bit 0 rightmost, |q[n-1]…q[0]⟩)
    // so the same outcome keeps the same label when switching tabs.
    items = Object.entries(counts)
      .map(([bits, cnt]) => ({
        label: `|${[...bits].reverse().join("")}⟩`,
        val: Number(cnt),
        pct: (Number(cnt) / total) * 100,
      }))
      .sort((a, b) => b.val - a.val);
  } else {
    const logical = runData.logical_probabilities || [];
    const useLogical = register === "logical" && logical.length > 0;
    const probs = useLogical ? logical : runData.probabilities || [];
    if (!probs.length) {
      container.innerHTML = `<div class="empty-state">Full analytical statevector omitted for &gt;14Q MPS. Switch to <strong>Sampled Counts</strong>.</div>`;
      return;
    }
    const n = Math.round(Math.log2(probs.length)) || 1;
    items = probs
      .map((p, idx) => ({
        idx,
        label: `|${idx.toString(2).padStart(n, "0")}⟩`,
        val: Number(p),
        pct: Number(p) * 100,
        idealVal: idealProbs && register === "logical" && idx < idealProbs.length ? Number(idealProbs[idx]) : null,
      }))
      .filter((x) => x.val > 1e-12 || (x.idealVal != null && x.idealVal > 1e-6))
      .sort((a, b) => b.val - a.val);
  }

  // Tail collapse: keep the readable head, summarise the rest honestly.
  const totalVal = items.reduce((a, x) => a + x.val, 0) || 1;
  const head = items.filter((x, i) => i < MAX_BARS && x.val / totalVal >= TAIL_THRESHOLD);
  const tail = items.slice(head.length);
  const tailPct = (tail.reduce((a, x) => a + x.val, 0) / totalVal) * 100;
  items = head.length ? head : items.slice(0, 1);

  if (!items.length) {
    container.innerHTML = `<div class="empty-state">No non-zero states to render.</div>`;
    return;
  }

  // Round axis steps (1, 2, 2.5 or 5 × 10^k) so ticks read 0 / 20 / 40%, not 12% / 37%.
  const dataMax = Math.max(
    ...items.map((x) => Math.max(x.val, x.idealVal != null ? x.idealVal : 0)),
    isCounts ? 1 : 0.01
  );
  const step = niceStep(dataMax, 5);
  const maxVal = Math.ceil(dataMax / step - 1e-9) * step;
  const tickCount = Math.round(maxVal / step);
  // Draw at the container's real width (min 300, max 640) so labels stay legible on phones.
  const w = Math.max(300, Math.min(640, Math.round(container.clientWidth || 640)));
  const padL = 46;
  const padR = 16;
  const padT = 28;
  const plotW = w - padL - padR;
  const slotW = plotW / items.length;
  const maxChars = Math.max(...items.map((x) => x.label.length));
  const denseLabels = maxChars * 7.8 > slotW * 0.9;
  const h = denseLabels ? 236 : 216;
  const padB = denseLabels ? 58 : 38;
  const plotH = h - padT - padB;
  const barW = Math.min(48, Math.max(14, slotW * 0.62));

  let svg = `<svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" role="img" aria-label="${isCounts ? "Sampled shot counts" : "Analytical state probabilities"} bar chart">`;

  // Horizontal grid lines
  for (let i = 0; i <= tickCount; i++) {
    const frac = i / tickCount;
    const y = padT + plotH * (1 - frac);
    const v = step * i;
    const pct = v * 100;
    const tick = isCounts
      ? Math.round(v).toLocaleString("en-US")
      : `${Number.isInteger(Math.round(pct * 1000) / 1000) ? Math.round(pct) : pct.toFixed(1)}%`;
    svg += `<line x1="${padL}" y1="${y}" x2="${w - padR}" y2="${y}" stroke="var(--border-subtle)" stroke-dasharray="3 3" />`;
    svg += `<text x="${padL - 6}" y="${y + 4}" text-anchor="end" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="11">${tick}</text>`;
  }

  // Bars
  let hasIdealMarkers = false;
  items.forEach((item, idx) => {
    const bh = Math.max(2, (item.val / maxVal) * plotH);
    const x = padL + idx * slotW + (slotW - barW) / 2;
    const y = padT + plotH - bh;
    const fill = isCounts ? "var(--cyan)" : "var(--accent)";
    const topLabel = isCounts ? `${item.val}` : `${item.pct.toFixed(1)}%`;
    const cx = x + barW / 2;
    const ly = padT + plotH + (denseLabels ? 14 : 18);

    svg += `<rect x="${x}" y="${y}" width="${barW}" height="${bh}" rx="4" fill="${fill}" opacity="0.92">`;
    svg += `<title>${escapeHtml(item.label)}: ${isCounts ? `${item.val} shots (${item.pct.toFixed(1)}%)` : `${item.pct.toFixed(2)}%${item.idealVal != null ? ` (ideal ${(item.idealVal * 100).toFixed(2)}%)` : ""}`}</title></rect>`;
    let labelY = Math.max(12, y - 5);
    if (item.idealVal != null && item.idealVal > 1e-6) {
      hasIdealMarkers = true;
      const iy = padT + plotH - (item.idealVal / maxVal) * plotH;
      svg += `<line x1="${x - 3}" y1="${iy.toFixed(1)}" x2="${x + barW + 3}" y2="${iy.toFixed(1)}" stroke="var(--good)" stroke-width="2" stroke-dasharray="4 2" pointer-events="none" />`;
      if (iy <= y && iy >= y - 18) labelY = Math.max(12, iy - 6);
    }
    svg += `<text x="${cx}" y="${labelY.toFixed(1)}" text-anchor="middle" fill="var(--text-primary)" font-family="var(--font-mono)" font-size="${denseLabels ? 10.5 : 11.5}" font-weight="600" paint-order="stroke" stroke="var(--bg-surface)" stroke-width="3">${topLabel}</text>`;
    if (denseLabels) {
      svg += `<text x="${cx}" y="${ly}" text-anchor="end" transform="rotate(-35 ${cx} ${ly})" fill="var(--text-secondary)" font-family="var(--font-mono)" font-size="10.5">${escapeHtml(item.label)}</text>`;
    } else {
      svg += `<text x="${cx}" y="${ly}" text-anchor="middle" fill="var(--text-secondary)" font-family="var(--font-mono)" font-size="12">${escapeHtml(item.label)}</text>`;
    }
  });

  svg += `</svg>`;
  const tailNote = tail.length
    ? `<p class="dist-tail-note">+${tail.length} other state${tail.length === 1 ? "" : "s"} below ${(TAIL_THRESHOLD * 100).toFixed(1)}% each (${tailPct.toFixed(1)}% total)</p>`
    : "";
  const idealNote = hasIdealMarkers
    ? `<p class="dist-tail-note">Dashed green lines mark the noiseless ideal probability for each state.</p>`
    : "";
  container.innerHTML = svg + idealNote + tailNote;
}

/** Value of the fitted ZNE model at noise scale x ("polynomial": coefficients highest first). */
export function zneModelValue(model, params, x) {
  if (!Array.isArray(params) || !params.length) return NaN;
  if (model === "exponential" && params.length === 3) {
    const [c, a, b] = params.map(Number);
    return c + a * Math.exp(-b * x);
  }
  return params.map(Number).reduce((acc, coef) => acc * x + coef, 0); // Horner's rule
}

export function renderZneCurveSvg(container, zneDetails) {
  if (!zneDetails || !zneDetails.effective_scales?.length) {
    container.innerHTML = "";
    return;
  }

  const scales = zneDetails.effective_scales.map(Number);
  const vals = zneDetails.expectation_values.map(Number);
  const y0 = Number(zneDetails.mitigated_value);
  const ideal = zneDetails.ideal_value != null ? Number(zneDetails.ideal_value) : null;
  const hasModel = Array.isArray(zneDetails.fit_params) && zneDetails.fit_params.length > 0;

  const xMax = Math.max(...scales, 3.0) * 1.08;
  // Sample the fitted curve so the plot shows the model that produced the λ=0 estimate (audit M8).
  const curve = hasModel
    ? Array.from({ length: 61 }, (_, i) => {
        const x = (xMax * i) / 60;
        return [x, zneModelValue(zneDetails.fit_model, zneDetails.fit_params, x)];
      }).filter(([, y]) => Number.isFinite(y))
    : [];
  const allY = [y0, ...vals, ...(ideal != null ? [ideal] : []), ...curve.map(([, y]) => y)];
  const yMinRaw = Math.min(...allY);
  const yMaxRaw = Math.max(...allY);
  const span = Math.max(0.02, yMaxRaw - yMinRaw);
  const step = niceStep(span * 1.2, 4);
  const yMin = Math.floor((yMinRaw - span * 0.1) / step) * step;
  const yMax = Math.ceil((yMaxRaw + span * 0.1) / step) * step;

  const w = Math.max(320, Math.min(640, Math.round(container.clientWidth || 620)));
  const h = 216;
  const padL = 62;
  const padR = 24;
  const padT = 20;
  const padB = 40;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;

  const sx = (x) => padL + (x / xMax) * plotW;
  const sy = (y) => padT + ((yMax - y) / (yMax - yMin)) * plotH;
  const decimals = step >= 0.1 ? 1 : step >= 0.01 ? 2 : 3;

  let svg = `<svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" role="img" aria-label="Zero-noise extrapolation: measured values at noise scales ${scales.map((x) => x.toFixed(1)).join(", ")}, fitted ${escapeHtml(zneDetails.fit_model || zneDetails.extrapolation)} curve, and the extrapolated value at zero noise">`;

  // y-axis grid and tick labels
  for (let y = yMin; y <= yMax + step / 2; y += step) {
    const py = sy(y);
    svg += `<line x1="${padL}" y1="${py.toFixed(1)}" x2="${w - padR}" y2="${py.toFixed(1)}" stroke="var(--border-subtle)" stroke-dasharray="3 3" />`;
    svg += `<text x="${padL - 6}" y="${(py + 3.5).toFixed(1)}" text-anchor="end" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="10">${y.toFixed(decimals)}</text>`;
  }
  // Zero-noise vertical axis and baseline
  svg += `<line x1="${sx(0)}" y1="${padT}" x2="${sx(0)}" y2="${padT + plotH}" stroke="var(--good)" stroke-dasharray="4 3" stroke-width="1.5" />`;
  svg += `<line x1="${padL}" y1="${padT + plotH}" x2="${w - padR}" y2="${padT + plotH}" stroke="var(--border-control)" />`;

  // Noise-free reference: the value ZNE is trying to recover
  if (ideal != null) {
    svg += `<line x1="${padL}" y1="${sy(ideal).toFixed(1)}" x2="${w - padR}" y2="${sy(ideal).toFixed(1)}" stroke="var(--cyan)" stroke-width="1.5" stroke-dasharray="7 4" />`;
    svg += `<text x="${w - padR}" y="${(sy(ideal) - 5).toFixed(1)}" text-anchor="end" fill="var(--cyan)" font-family="var(--font-mono)" font-size="10">ideal ${ideal.toFixed(4)}</text>`;
  }

  // Fitted model curve (falls back to joining the points if no model was returned)
  const line = hasModel && curve.length > 1 ? curve : [[0, y0], ...scales.map((s, i) => [s, vals[i]])].sort((a, b) => a[0] - b[0]);
  svg += `<polyline points="${line.map(([x, y]) => `${sx(x).toFixed(1)},${sy(y).toFixed(1)}`).join(" ")}" fill="none" stroke="var(--accent-text)" stroke-width="2" />`;

  // Measured scale points. Labels of points closer than ~44 px go below the point / on a
  // second axis row, so nearby scales (e.g. λ=1.00 and 1.17) stay readable.
  let lastLabelX = -Infinity;
  let crowded = false;
  scales.forEach((s, i) => {
    const cx = sx(s);
    const cy = sy(vals[i]);
    crowded = cx - lastLabelX < 44 ? !crowded : false;
    lastLabelX = cx;
    svg += `<circle cx="${cx}" cy="${cy}" r="5.5" fill="var(--accent)" stroke="var(--bg-surface)" stroke-width="1.5" />`;
    svg += `<text x="${cx}" y="${crowded ? cy + 17 : cy - 9}" text-anchor="middle" fill="var(--text-secondary)" font-family="var(--font-mono)" font-size="10">${vals[i].toFixed(3)}</text>`;
    svg += `<text x="${cx}" y="${padT + plotH + (crowded ? 29 : 16)}" text-anchor="middle" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="10">λ=${s.toFixed(2)}</text>`;
  });

  // Zero-noise extrapolated point; its label sits on the side away from the ideal line.
  const zx = sx(0);
  const zy = sy(y0);
  const rawLabelY = ideal == null ? zy + 4 : sy(ideal) < zy ? zy + 18 : zy - 10;
  const labelY = Math.min(padT + plotH - 8, Math.max(padT + 14, rawLabelY));
  svg += `<circle cx="${zx}" cy="${zy}" r="6.5" fill="var(--good)" stroke="var(--bg-surface)" stroke-width="2" />`;
  svg += `<text x="${zx + 10}" y="${labelY.toFixed(1)}" text-anchor="start" fill="var(--good)" font-family="var(--font-mono)" font-size="11.5" font-weight="700">λ=0: ${y0.toFixed(4)}</text>`;
  svg += `<text x="${zx}" y="${padT + plotH + 16}" text-anchor="middle" fill="var(--good)" font-family="var(--font-mono)" font-size="11" font-weight="700">0.0</text>`;

  svg += `</svg>`;

  const shotsInfo = zneDetails.shots_per_scale?.length
    ? ` · shots per scale: ${zneDetails.shots_per_scale.join(" / ")}`
    : "";
  const gap =
    ideal != null
      ? ` · distance from noise-free: λ=${scales[0].toFixed(2)} point ${Math.abs(vals[0] - ideal).toFixed(4)} → λ=0 estimate ${Math.abs(y0 - ideal).toFixed(4)}`
      : "";
  container.innerHTML = `${svg}<p class="dist-tail-note">Fitted ${escapeHtml(zneDetails.fit_model === "exponential" ? "exponential" : zneDetails.extrapolation)} model (solid), exact noisy values without shot noise (dots), noise-free value (dashed)${escapeHtml(gap)}${escapeHtml(shotsInfo)} · Γ = ${Number(zneDetails.variance_amplification).toFixed(2)}</p>`;
}
