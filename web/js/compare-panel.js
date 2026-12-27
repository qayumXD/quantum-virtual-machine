// web/js/compare-panel.js — Router A/B Compare: paired verdict, side-by-side routed circuits, per-draw gaps

import { escapeHtml } from "./api.js";
import { renderCircuitSvg } from "./circuit-svg.js";
import { formatUsd } from "./cost-panel.js";

export const ROUTER_LABELS = {
  sabre: "SABRE",
  risk_fsabre: "Risk-FSABRE",
  fsabre: "F-SABRE",
  zne_aware: "ZNE-Aware",
  greedy: "Greedy",
};

const safeNum = (v) => (v != null && v !== "" && Number.isFinite(Number(v)) ? String(Number(v)) : "—");
const routerName = (s) => ROUTER_LABELS[s] || s;
const pct = (v) => `${(Number(v) * 100).toFixed(1)}%`;
const pts = (v) => {
  const x = Number(v) * 100;
  return `${x >= 0 ? "+" : "−"}${Math.abs(x).toFixed(1)}`;
};
const range = (ci) => `${pts(ci[0])} to ${pts(ci[1])} points`;

function priceText(cost) {
  if (!cost) return "—";
  return cost.is_deterministic
    ? formatUsd(cost.cost_usd)
    : `${formatUsd(cost.cost_usd_low)}–${formatUsd(cost.cost_usd_high)} (est.)`;
}

/** Headline sentences for a compare report (also used for the screen-reader announcement). */
export function describeComparison(report) {
  const a = routerName(report.a.strategy);
  const b = routerName(report.b.strategy);
  const p = report.paired;
  const n = report.drift_draws;
  let worst;
  if (report.verdict === "B_BETTER") {
    worst = `Worst case: ${b} is better by ${pts(p.p5_diff).slice(1)} points (95% CI ${range(p.p5_diff_ci)}).`;
  } else if (report.verdict === "A_BETTER") {
    worst = `Worst case: ${a} is better by ${pts(-p.p5_diff).slice(1)} points (95% CI ${range(p.p5_diff_ci)}).`;
  } else {
    const degenerate = p.p5_diff_ci[0] === p.p5_diff_ci[1];
    worst = degenerate
      ? `Worst case: no difference (${pts(p.p5_diff)} points).`
      : `Worst case: no clear difference (${pts(p.p5_diff)} points, 95% CI ${range(p.p5_diff_ci)}).${n < 400 ? " More drift draws may settle it." : ""}`;
  }
  const significant = p.verdict_typical !== "NO_CLEAR_DIFFERENCE";
  const typical =
    p.b_wins === 0 && p.a_wins === 0
      ? `Typical draw: identical results in all ${n} draws.`
      : `Typical draw: ${b} wins ${p.b_wins} of ${n}, ${a} wins ${p.a_wins}; average gap ${pts(p.mean_diff)} points (${significant ? "a clear difference" : "not a clear difference"}).`;
  return { worst, typical };
}

function armCard(arm, letter, report) {
  const fid = arm.dm_fidelity != null ? pct(arm.dm_fidelity) : "—";
  const fidNote = arm.dm_fidelity != null ? "exact density matrix" : "fast estimate only";
  return `
    <section class="ab-arm" aria-labelledby="ab-arm-${letter}-title">
      <h3 class="ab-arm-title" id="ab-arm-${letter}-title"><span class="badge badge-info">${letter.toUpperCase()}</span> ${escapeHtml(routerName(arm.strategy))}</h3>
      <dl class="ab-stats">
        <div><dt>SWAPs inserted</dt><dd>${safeNum(arm.swaps)}</dd></div>
        <div><dt>CX gates</dt><dd>${safeNum(arm.cx)}</dd></div>
        <div><dt>Depth</dt><dd>${safeNum(arm.depth)}</dd></div>
        <div><dt>ESP (today's calibration)</dt><dd>${pct(arm.esp)}</dd></div>
        <div><dt>Fidelity (${fidNote})</dt><dd>${fid}</dd></div>
        <div><dt>Worst case p5 (95% CI)</dt><dd>${pct(arm.drift_p5)} <span class="mono-muted">(${pct(arm.drift_p5_ci[0])}–${pct(arm.drift_p5_ci[1])})</span></dd></div>
        <div><dt>Typical (mean)</dt><dd>${pct(arm.drift_mean)}</dd></div>
        <div><dt>Price per run</dt><dd>${escapeHtml(priceText(arm.cost))}</dd></div>
      </dl>
      <div class="ab-circuit svg-stage" id="ab-circuit-${letter}" aria-label="${escapeHtml(routerName(arm.strategy))} routed circuit on ${escapeHtml(report.device)}"></div>
    </section>`;
}

/** One dot per drift draw at x = B − A (percentage points); dots right of zero favour B. */
function pairedStrip(report, width = 640) {
  const diffs = report.paired.diffs.map((d) => d * 100);
  const maxAbs = Math.max(0.5, ...diffs.map((d) => Math.abs(d)));
  // Drawn at the container's width (300–640 px) so labels stay legible on phones.
  const w = Math.max(300, Math.min(640, Math.round(width) || 640));
  const h = 96;
  const padX = 18;
  const mid = w / 2;
  const scale = (mid - padX) / maxAbs;
  const a = routerName(report.a.strategy);
  const b = routerName(report.b.strategy);
  let svg = `<svg viewBox="0 0 ${w} ${h}" width="100%" role="img" aria-label="Per-draw fidelity gap, ${escapeHtml(b)} minus ${escapeHtml(a)}, for ${diffs.length} drift draws">`;
  svg += `<line x1="${padX}" y1="52" x2="${w - padX}" y2="52" stroke="var(--border-subtle)" />`;
  svg += `<line x1="${mid}" y1="18" x2="${mid}" y2="72" stroke="var(--text-muted)" stroke-dasharray="3 3" />`;
  diffs.forEach((d, i) => {
    const jitter = ((i * 37) % 23) - 11; // deterministic spread so overlapping dots stay visible
    const x = mid + d * scale;
    const fill = d > 1e-7 ? "var(--good)" : d < -1e-7 ? "var(--warn)" : "var(--text-muted)";
    svg += `<circle cx="${x.toFixed(1)}" cy="${52 + jitter}" r="3" fill="${fill}" opacity="0.8" />`;
  });
  svg += `<text x="${padX}" y="90" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="11.5">← ${escapeHtml(a)} better</text>`;
  svg += `<text x="${w - padX}" y="90" text-anchor="end" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="11.5">${escapeHtml(b)} better →</text>`;
  svg += `<text x="${mid}" y="12" text-anchor="middle" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="11.5">0</text>`;
  svg += `</svg>`;
  return svg;
}

export function renderCompareResult(container, report) {
  if (!report) {
    container.innerHTML = `<div class="empty-state">Pick a chip and two routers, then press <strong>Compare</strong>.</div>`;
    return;
  }
  const { worst, typical } = describeComparison(report);
  const tone =
    report.verdict === "NO_CLEAR_DIFFERENCE" ? "ab-verdict-neutral" : "ab-verdict-clear";
  const method =
    report.drift_method === "dm"
      ? "exact density-matrix simulation on every draw"
      : report.drift_method === "esp_calibrated"
        ? "a fast estimate calibrated against an exact density-matrix check"
        : "the fast analytical estimate (circuit too large or dynamic for an exact check)";
  const sameCost =
    report.a.cost && report.b.cost && priceText(report.a.cost) === priceText(report.b.cost);
  const costLine = report.a.cost
    ? sameCost
      ? `Same price per run on ${escapeHtml(report.a.cost.device)} (${escapeHtml(priceText(report.a.cost))}): this vendor bills per task and shot, so routing changes quality, not the bill.`
      : `Price per run on ${escapeHtml(report.a.cost.device)}: ${escapeHtml(routerName(report.a.strategy))} ${escapeHtml(priceText(report.a.cost))} · ${escapeHtml(routerName(report.b.strategy))} ${escapeHtml(priceText(report.b.cost))}.`
    : "";

  container.innerHTML = `
    <div class="ab-verdict ${tone}">
      <p class="ab-verdict-main">${escapeHtml(worst)}</p>
      <p class="ab-verdict-sub">${escapeHtml(typical)}</p>
      ${costLine ? `<p class="ab-verdict-sub">${costLine}</p>` : ""}
      <p class="helper-hint">${escapeHtml(report.device)}${report.fault_injected ? " with your injected fault" : ""} · ${safeNum(report.drift_draws)} drift draws scored with ${method}. Worst case is the 5th percentile, so it rests on about ${Math.max(1, Math.round(Number(report.drift_draws) / 20))} of the worst draws.</p>
    </div>
    <figure class="ab-strip">
      ${pairedStrip(report, container.clientWidth)}
      <figcaption class="helper-hint">Each dot is one drift draw: how much higher ${escapeHtml(routerName(report.b.strategy))}'s fidelity was than ${escapeHtml(routerName(report.a.strategy))}'s on the same drifted chip. The edges of the axis are ±${Math.max(0.5, ...report.paired.diffs.map((d) => Math.abs(d * 100))).toFixed(1)} points.</figcaption>
    </figure>
    <div class="ab-columns">
      ${armCard(report.a, "a", report)}
      ${armCard(report.b, "b", report)}
    </div>`;

  for (const [letter, arm] of [["a", report.a], ["b", report.b]]) {
    renderCircuitSvg(container.querySelector(`#ab-circuit-${letter}`), arm.operations, arm.num_qubits, {
      highlightRouting: true,
      layout: arm.final_layout,
    });
  }
}
