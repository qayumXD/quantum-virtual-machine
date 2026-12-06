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
export function renderDistributionChart(container, runData, mode = "probs", register = "logical") {
  if (!runData) {
    container.innerHTML = `<div class="empty-state">Click <strong>Run Simulation</strong> to view state probabilities and sampled shot counts.</div>`;
    return;
  }

  let items = [];
  let isCounts = mode === "counts";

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
        label: `|${idx.toString(2).padStart(n, "0")}⟩`,
        val: Number(p),
        pct: Number(p) * 100,
      }))
      .filter((x) => x.val > 1e-12)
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
  const dataMax = Math.max(...items.map((x) => x.val), isCounts ? 1 : 0.01);
  const step = niceStep(dataMax, 5);
  const maxVal = Math.ceil(dataMax / step - 1e-9) * step;
  const tickCount = Math.round(maxVal / step);
  const denseLabels = items.length > 8 || items.some((x) => x.label.length >= 6);
  // Draw at the container's real width (min 300, max 640) so labels stay legible on phones
  // instead of a 640-wide drawing shrunk into a small box.
  const w = Math.max(300, Math.min(640, Math.round(container.clientWidth || 640)));
  const h = denseLabels ? 228 : 210;
  const padL = 44;
  const padR = 16;
  const padT = 22;
  const padB = denseLabels ? 56 : 38;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const slotW = plotW / items.length;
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
    svg += `<text x="${padL - 6}" y="${y + 4}" text-anchor="end" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="10">${tick}</text>`;
  }

  // Bars
  items.forEach((item, idx) => {
    const bh = Math.max(2, (item.val / maxVal) * plotH);
    const x = padL + idx * slotW + (slotW - barW) / 2;
    const y = padT + plotH - bh;
    const fill = isCounts ? "var(--cyan)" : "var(--accent)";
    const topLabel = isCounts ? `${item.val}` : `${item.pct.toFixed(1)}%`;
    const cx = x + barW / 2;
    const ly = padT + plotH + (denseLabels ? 14 : 16);

    svg += `<rect x="${x}" y="${y}" width="${barW}" height="${bh}" rx="4" fill="${fill}" opacity="0.92">`;
    svg += `<title>${escapeHtml(item.label)}: ${isCounts ? `${item.val} shots (${item.pct.toFixed(1)}%)` : `${item.pct.toFixed(2)}%`}</title></rect>`;
    svg += `<text x="${cx}" y="${y - 5}" text-anchor="middle" fill="var(--text-primary)" font-family="var(--font-mono)" font-size="${denseLabels ? 9 : 10}" font-weight="600">${topLabel}</text>`;
    if (denseLabels) {
      svg += `<text x="${cx}" y="${ly}" text-anchor="end" transform="rotate(-35 ${cx} ${ly})" fill="var(--text-secondary)" font-family="var(--font-mono)" font-size="9.5">${escapeHtml(item.label)}</text>`;
    } else {
      svg += `<text x="${cx}" y="${ly}" text-anchor="middle" fill="var(--text-secondary)" font-family="var(--font-mono)" font-size="10">${escapeHtml(item.label)}</text>`;
    }
  });

  svg += `</svg>`;
  const tailNote = tail.length
    ? `<p class="dist-tail-note">+${tail.length} other state${tail.length === 1 ? "" : "s"} below ${(TAIL_THRESHOLD * 100).toFixed(1)}% each (${tailPct.toFixed(1)}% total)</p>`
    : "";
  container.innerHTML = svg + tailNote;
}

export function renderZneCurveSvg(container, zneDetails) {
  if (!zneDetails || !zneDetails.effective_scales?.length) {
    container.innerHTML = "";
    return;
  }

  const scales = zneDetails.effective_scales.map(Number);
  const vals = zneDetails.expectation_values.map(Number);
  const y0 = Number(zneDetails.mitigated_value);

  const allX = [0, ...scales];
  const allY = [y0, ...vals];
  const xMax = Math.max(...allX, 3.0) * 1.08;
  const yMinRaw = Math.min(...allY);
  const yMaxRaw = Math.max(...allY);
  const span = Math.max(0.08, yMaxRaw - yMinRaw);
  const yMin = yMinRaw - span * 0.2;
  const yMax = yMaxRaw + span * 0.2;

  const w = 620;
  const h = 190;
  const padL = 56;
  const padR = 24;
  const padT = 20;
  const padB = 34;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;

  const sx = (x) => padL + (x / xMax) * plotW;
  const sy = (y) => padT + ((yMax - y) / (yMax - yMin)) * plotH;

  let svg = `<svg viewBox="0 0 ${w} ${h}" width="100%" height="190" role="img" aria-label="ZNE extrapolation plot from noise scales back to zero noise">`;

  // Zero-noise vertical axis
  svg += `<line x1="${sx(0)}" y1="${padT}" x2="${sx(0)}" y2="${padT + plotH}" stroke="var(--good)" stroke-dasharray="4 3" stroke-width="1.5" />`;
  svg += `<line x1="${padL}" y1="${padT + plotH}" x2="${w - padR}" y2="${padT + plotH}" stroke="var(--border-control)" />`;

  // Extrapolation connecting line
  const pts = [[0, y0], ...scales.map((s, i) => [s, vals[i]])].sort((a, b) => a[0] - b[0]);
  const poly = pts.map(([x, y]) => `${sx(x).toFixed(1)},${sy(y).toFixed(1)}`).join(" ");
  svg += `<polyline points="${poly}" fill="none" stroke="var(--accent-text)" stroke-width="2" stroke-dasharray="5 3" />`;

  // Measured scale points
  scales.forEach((s, i) => {
    const cx = sx(s);
    const cy = sy(vals[i]);
    svg += `<circle cx="${cx}" cy="${cy}" r="5.5" fill="var(--accent)" stroke="var(--bg-surface)" stroke-width="1.5" />`;
    svg += `<text x="${cx}" y="${cy - 9}" text-anchor="middle" fill="var(--text-secondary)" font-family="var(--font-mono)" font-size="10">${vals[i].toFixed(3)}</text>`;
    svg += `<text x="${cx}" y="${padT + plotH + 16}" text-anchor="middle" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="10">λ=${s.toFixed(2)}</text>`;
  });

  // Zero-noise extrapolated point
  const zx = sx(0);
  const zy = sy(y0);
  svg += `<circle cx="${zx}" cy="${zy}" r="6.5" fill="var(--good)" stroke="var(--bg-surface)" stroke-width="2" />`;
  svg += `<text x="${zx + 10}" y="${zy + 4}" text-anchor="start" fill="var(--good)" font-family="var(--font-mono)" font-size="11" font-weight="700">λ=0: ${y0.toFixed(4)}</text>`;
  svg += `<text x="${zx}" y="${padT + plotH + 16}" text-anchor="middle" fill="var(--good)" font-family="var(--font-mono)" font-size="10" font-weight="700">0.0</text>`;

  svg += `</svg>`;

  const shotsInfo = zneDetails.shots_per_scale?.length
    ? ` · Shots/scale: [${zneDetails.shots_per_scale.join(", ")}]`
    : "";
  container.innerHTML = `${svg}<div class="mono-muted" style="margin-top:6px;">Model: <strong>${escapeHtml(zneDetails.extrapolation)}</strong> · OLS Γ = ${Number(zneDetails.variance_amplification).toFixed(2)}×${escapeHtml(shotsInfo)}</div>`;
}
