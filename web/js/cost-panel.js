// web/js/cost-panel.js — Renders Help-vs-Harm Shot Meter, Multi-Topology Table & QPU Cost Gatekeeper

import { escapeHtml } from "./api.js";

const safeNum = (v) => (v != null && v !== "" && Number.isFinite(Number(v)) ? String(Number(v)) : "—");

export function formatUsd(val) {
  const n = Number(val ?? 0);
  if (!Number.isFinite(n) || n === 0) return "$0.00";
  // One precision everywhere (cents); sub-cent amounts say so instead of showing 4-decimal noise.
  if (Math.abs(n) < 0.005) return n > 0 ? "<$0.01" : "-<$0.01";
  const cents = Math.abs(n).toLocaleString("en-US", { maximumFractionDigits: 2, minimumFractionDigits: 2 });
  return `${n < 0 ? "-" : ""}$${cents}`;
}

/** Plain-language label for the ZNE help-vs-harm verdict enum. */
export function zneVerdictLabel(verdict, helps) {
  const labels = {
    APPLY_REM_FIRST: "Fix readout errors first (REM)",
    APPLY_REM_AND_ZNE: "Use readout correction + ZNE",
    APPLY_ZNE: "Use ZNE",
    RAW_EQUAL_BUDGET_BETTER: "Skip ZNE: plain shots win",
  };
  return labels[verdict] || (helps ? "Use ZNE" : "Skip ZNE");
}

const TOPOLOGY_VERDICT_WORDS = { RECOMMENDED: "GO", VIABLE: "CAUTION" };

/**
 * Per-chip verdict words plus Best / Tie markers. A chip ties with the best one when their
 * 95% confidence ranges on p5 fidelity overlap: the gap is within Monte Carlo noise.
 */
export function classifyTopologies(report) {
  const rows = report?.topologies || [];
  const best = rows.find((r) => r.topology === report?.recommended_topology) || rows[0];
  const ci = (r) => (Array.isArray(r?.drift_risk_p5_ci) && r.drift_risk_p5_ci.length === 2 ? r.drift_risk_p5_ci : null);
  const bestCi = ci(best);
  const out = new Map();
  for (const r of rows) {
    const word = TOPOLOGY_VERDICT_WORDS[r.verdict] || "BLOCK";
    const rCi = ci(r);
    const isBest = r === best;
    const tie = !isBest && bestCi && rCi && rCi[1] >= bestCi[0] && rCi[0] <= bestCi[1];
    out.set(r.topology, { word, isBest, tie: Boolean(tie), borderline: Boolean(r.verdict_borderline) });
  }
  return out;
}

export function renderHelpVsHarmPanel(bodyEl, badgeEl, hvh) {
  if (!hvh) {
    badgeEl.className = "badge badge-neutral";
    badgeEl.textContent = "Pending";
    bodyEl.innerHTML = `<div class="empty-state">Run <strong>Pre-Flight &amp; Cost Check</strong> to evaluate ZNE Help-vs-Harm break-even shots and Neyman shot splits.</div>`;
    return;
  }

  const helps = Boolean(hvh.zne_helps);
  badgeEl.className = helps ? "badge badge-success" : "badge badge-warn";
  badgeEl.textContent = zneVerdictLabel(hvh.verdict, helps);

  const minU = hvh.min_recommended_shots != null ? Number(hvh.min_recommended_shots).toLocaleString() : "N/A";
  const minN = hvh.min_recommended_shots_neyman != null ? Number(hvh.min_recommended_shots_neyman).toLocaleString() : "N/A";
  // Upper bound is null when a slightly larger residual bias would mean ZNE never pays off.
  const nRange = hvh.min_recommended_shots_neyman_range;
  const minNRange =
    Array.isArray(nRange) && nRange.length === 2 && nRange[0] != null
      ? ` (${Number(nRange[0]).toLocaleString()}–${nRange[1] == null ? "no limit" : Number(nRange[1]).toLocaleString()})`
      : "";
  const neymanVal = hvh.neyman_shot_savings_pct != null ? Number(hvh.neyman_shot_savings_pct) : null;
  const neymanPct = neymanVal != null && Number.isFinite(neymanVal) ? `${neymanVal.toFixed(1)}%` : "—";
  const neymanDelta = neymanVal == null || !Number.isFinite(neymanVal) ? "—" : neymanVal > 0 ? `−${neymanVal.toFixed(1)}%` : "0.0%";
  const neymanAlloc = Array.isArray(hvh.neyman_shots) ? hvh.neyman_shots : [];
  const scales = Array.isArray(hvh.scales) ? hvh.scales : [];

  const chips = neymanAlloc
    .map((shots, idx) => `<span class="badge badge-info">λ=${safeNum(scales[idx] ?? idx + 1)}: ${Number(shots).toLocaleString()} shots</span>`)
    .join("");

  const guidance = helps
    ? `At <strong>${Number(hvh.total_shots).toLocaleString()} shots</strong>, ZNE beats equal-budget raw sampling (RMSE ${Number(hvh.predicted_zne_rmse).toFixed(4)} vs ${Number(hvh.predicted_raw_eq_rmse).toFixed(4)}). Using Neyman allocation saves <strong>${neymanPct}</strong> variance-equivalent shots.`
    : `At <strong>${Number(hvh.total_shots).toLocaleString()} shots</strong>, ZNE variance inflation (${Number(hvh.std_inflation_equal_budget).toFixed(2)}× std) harms accuracy. <strong>Block ZNE</strong> or increase shots above <strong>${minN}</strong> (Neyman) / <strong>${minU}</strong> (uniform).`;

  bodyEl.innerHTML = `
    <div class="hvh-grid">
      <div class="hvh-metric">
        <div class="hvh-metric-label">Expected error without ZNE (RMSE)</div>
        <div class="hvh-metric-val">${Number(hvh.predicted_raw_eq_rmse).toFixed(4)}</div>
      </div>
      <div class="hvh-metric">
        <div class="hvh-metric-label">Expected error with ZNE (RMSE)</div>
        <div class="hvh-metric-val" style="color:${helps ? "var(--good)" : "var(--warn)"}">
          ${Number(hvh.predicted_zne_neyman_rmse ?? hvh.predicted_zne_rmse).toFixed(4)}
        </div>
      </div>
      <div class="hvh-metric">
        <div class="hvh-metric-label">Shots where ZNE starts to pay off (even / Neyman split)</div>
        <div class="hvh-metric-val">${minU} / ${minN}<span class="mono-muted" style="font-size:12px;font-weight:400;">${minNRange}</span></div>
      </div>
      <div class="hvh-metric">
        <div class="hvh-metric-label">Noise amplification Γ · shots saved by Neyman</div>
        <div class="hvh-metric-val">${Number(hvh.variance_amplification).toFixed(2)}× · ${neymanDelta}</div>
      </div>
    </div>
    <p class="helper-hint" style="margin-bottom:6px;">${guidance}</p>
    ${chips ? `<div class="neyman-bar">${chips}</div>` : ""}
  `;
}

export function renderTopologyTable(tbodyEl, report) {
  if (!report || !Array.isArray(report.topologies) || !report.topologies.length) {
    tbodyEl.innerHTML = `<tr><td colspan="6" class="empty-cell">No Pre-Flight run yet.</td></tr>`;
    return;
  }

  const classes = classifyTopologies(report);
  tbodyEl.innerHTML = report.topologies
    .map((row) => {
      const isRec = row.topology === report.recommended_topology;
      const cls = classes.get(row.topology);
      const verdictClass = cls.word === "GO" ? "badge-success" : cls.word === "CAUTION" ? "badge-warn" : "badge-error";
      const marker =
        (cls.isBest
          ? ` <span class="badge badge-info">Best</span>`
          : cls.tie
            ? ` <span class="badge badge-neutral" title="Confidence range overlaps the best chip: the difference is within measurement noise">Tie</span>`
            : "") +
        (cls.borderline
          ? ` <span class="badge badge-warn" title="The 95% range on worst-case fidelity crosses a verdict threshold">borderline</span>`
          : "");
      const deltaP5 = (row.drift_risk_p5 - row.drift_hop_p5) * 100;
      const deltaStr = `${deltaP5 >= 0 ? "+" : ""}${deltaP5.toFixed(1)}%`;
      const driftNote =
        row.drift_method === "dm"
          ? "Exact DM baseline + exact DM drift draws"
          : row.drift_method === "esp_calibrated"
            ? "Exact DM baseline + DM-calibrated ESP drift draws"
            : "Analytical ESP estimate (n > 7 or dynamic circuit)";
      const verifyBadge =
        row.dm_verified && row.dm_fidelity_risk_fsabre != null
          ? `<span class="badge badge-success" title="${escapeHtml(driftNote)}">DM ${(row.dm_fidelity_risk_fsabre * 100).toFixed(1)}%${row.drift_method === "esp_calibrated" ? " · cal-ESP" : ""}</span>`
          : `<span class="badge badge-info" title="${escapeHtml(driftNote)}">ESP ${(row.esp_risk_fsabre * 100).toFixed(1)}%</span>`;

      const faultBadge = row.fault_injected
        ? ` <span class="badge badge-error" title="Injected TLS fault applied only to this chip">FAULT</span>`
        : "";
      const ci = Array.isArray(row.drift_risk_p5_ci) && row.drift_risk_p5_ci.length === 2
        ? `<div class="mono-muted" title="95% bootstrap confidence interval on p5 drift tail">95% CI ${(row.drift_risk_p5_ci[0] * 100).toFixed(1)}–${(row.drift_risk_p5_ci[1] * 100).toFixed(1)}%</div>`
        : "";

      return `
        <tr class="${isRec ? "is-recommended" : ""} is-clickable-row" data-topo="${escapeHtml(row.topology)}" tabindex="0">
          <td class="mono"><div class="badge-cluster"><strong>${escapeHtml(row.topology)}</strong>${faultBadge}</div></td>
          <td class="mono">${safeNum(row.cx_hop_sabre)} → ${safeNum(row.cx_risk_fsabre)}</td>
          <td class="mono">${(Number(row.drift_hop_p5) * 100).toFixed(1)}%</td>
          <td class="mono"><strong>${(Number(row.drift_risk_p5) * 100).toFixed(1)}%</strong> <span class="mono-muted">(${deltaStr})</span>${ci}</td>
          <td>${verifyBadge}</td>
          <td><div class="badge-cluster"><span class="badge ${verdictClass}">${cls.word}</span>${marker}</div></td>
        </tr>
      `;
    })
    .join("");
}

export function renderCostTable(tbodyEl, dateBadgeEl, costAnalysis, selectedProviderId = "") {
  if (!costAnalysis || !Array.isArray(costAnalysis.vendors) || !costAnalysis.vendors.length) {
    tbodyEl.innerHTML = `<tr><td colspan="4" class="empty-cell">Run Simulation or Pre-Flight to calculate multi-vendor QPU costs.</td></tr>`;
    return;
  }

  if (costAnalysis.verified_date && dateBadgeEl) {
    dateBadgeEl.textContent = `Catalog verified ${costAnalysis.verified_date}`;
  }

  const zneAnalysed = costAnalysis.vendors.some((x) => x.neyman_saved_usd > 0 || x.zne_block_saved_usd > 0);
  tbodyEl.innerHTML = costAnalysis.vendors
    .map((v) => {
      const isSelected = v.provider_id === selectedProviderId;
      const topoBadge =
        v.connectivity_class === "trapped_ion_all_to_all"
          ? `<span class="badge badge-info" title="All-to-all trapped ion: no SWAP routing required">All-to-All Ion</span>`
          : `<span class="badge badge-neutral" title="Planar superconducting: benefits from Risk-FSABRE SWAP/drift routing">Planar Supercond.</span>`;

      const basisBadge = v.is_deterministic
        ? `<span class="badge badge-success" title="${escapeHtml(v.formula_summary)}">Exact Formula</span>`
        : `<span class="badge badge-warn" title="${escapeHtml(v.formula_summary)}">Est. Runtime</span>`;

      const singleCost = v.is_deterministic
        ? `<strong>${formatUsd(v.cost_usd)}</strong>${v.native_units?.hqc != null ? ` <span class="mono-muted">(${safeNum(v.native_units.hqc)} HQC)</span>` : ""}`
        : `<strong>${formatUsd(v.cost_usd_low)}–${formatUsd(v.cost_usd_high)}</strong> <span class="mono-muted">(est.)</span>`;

      const zneSaved =
        !costAnalysis.zne_helps && v.zne_block_saved_usd > 0
          ? `<span style="color:var(--good);font-weight:700;">+${formatUsd(v.zne_block_saved_usd)}</span><div class="mono-muted">ZNE harm blocked</div>`
          : v.neyman_saved_usd > 0
            ? `<span style="color:var(--good);font-weight:700;">+${formatUsd(v.neyman_saved_usd)}</span><div class="mono-muted">Neyman split</div>`
            : zneAnalysed
              ? `<span class="mono-muted">$0.00</span><div class="mono-muted">Price unchanged (minimum charge)</div>`
              : `<span class="mono-muted">—</span><div class="mono-muted">No ZNE analysis</div>`;

      const evalCount = Number(v.vqa_evals_reference || 1);
      const offloadCell =
        evalCount > 1
          ? `<strong style="color:var(--good);">+${formatUsd(v.local_offload_saved_usd)}</strong><div class="mono-muted">${evalCount - 1} of ${evalCount} evals local</div>`
          : `<span class="mono-muted">$0.00</span><div class="mono-muted">1 run (set Evals &gt; 1 for loop)</div>`;

      return `
        <tr class="${isSelected ? "is-recommended" : ""} is-clickable-row" data-provider-id="${escapeHtml(v.provider_id)}" tabindex="0">
          <td>
            <strong>${escapeHtml(v.provider)}</strong> · <span class="mono-muted">${escapeHtml(v.device)}</span>
            <div style="margin-top:4px;">${topoBadge}</div>
          </td>
          <td class="mono" title="${escapeHtml(v.formula_summary)}">
            ${singleCost}
            <div style="margin-top:4px;">${basisBadge}</div>
          </td>
          <td class="mono">${zneSaved}</td>
          <td class="mono">${offloadCell}</td>
        </tr>
      `;
    })
    .join("");
}
