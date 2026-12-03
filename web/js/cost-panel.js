// web/js/cost-panel.js — Renders Help-vs-Harm Shot Meter, Multi-Topology Table & QPU Cost Gatekeeper

import { escapeHtml } from "./api.js";

export function formatUsd(val) {
  const n = Number(val ?? 0);
  if (!Number.isFinite(n) || n === 0) return "$0.00";
  if (n >= 100) return `$${n.toLocaleString(undefined, { maximumFractionDigits: 2, minimumFractionDigits: 2 })}`;
  if (n >= 1) return `$${n.toFixed(2)}`;
  return `$${n.toFixed(4)}`;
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
  badgeEl.textContent = hvh.verdict || (helps ? "APPLY_ZNE" : "RAW_BETTER");

  const minU = hvh.min_recommended_shots != null ? Number(hvh.min_recommended_shots).toLocaleString() : "N/A";
  const minN = hvh.min_recommended_shots_neyman != null ? Number(hvh.min_recommended_shots_neyman).toLocaleString() : "N/A";
  const minNRange =
    Array.isArray(hvh.min_recommended_shots_neyman_range) && hvh.min_recommended_shots_neyman_range.length === 2
      ? ` (${Number(hvh.min_recommended_shots_neyman_range[0]).toLocaleString()}–${Number(hvh.min_recommended_shots_neyman_range[1]).toLocaleString()})`
      : "";
  const neymanPct = hvh.neyman_shot_savings_pct != null ? `${Number(hvh.neyman_shot_savings_pct).toFixed(1)}%` : "—";
  const neymanAlloc = Array.isArray(hvh.neyman_shots) ? hvh.neyman_shots : [];
  const scales = Array.isArray(hvh.scales) ? hvh.scales : [];

  const chips = neymanAlloc
    .map((shots, idx) => `<span class="badge badge-info">λ=${scales[idx] ?? idx + 1}: ${Number(shots).toLocaleString()} shots</span>`)
    .join("");

  const guidance = helps
    ? `At <strong>${Number(hvh.total_shots).toLocaleString()} shots</strong>, ZNE beats equal-budget raw sampling (RMSE ${Number(hvh.predicted_zne_rmse).toFixed(4)} vs ${Number(hvh.predicted_raw_eq_rmse).toFixed(4)}). Using Neyman allocation saves <strong>${neymanPct}</strong> variance-equivalent shots.`
    : `At <strong>${Number(hvh.total_shots).toLocaleString()} shots</strong>, ZNE variance inflation (${Number(hvh.std_inflation_equal_budget).toFixed(2)}× std) harms accuracy. <strong>Block ZNE</strong> or increase shots above <strong>${minN}</strong> (Neyman) / <strong>${minU}</strong> (uniform).`;

  bodyEl.innerHTML = `
    <div class="hvh-grid">
      <div class="hvh-metric">
        <div class="hvh-metric-label">Raw Eq-Budget RMSE</div>
        <div class="hvh-metric-val">${Number(hvh.predicted_raw_eq_rmse).toFixed(4)}</div>
      </div>
      <div class="hvh-metric">
        <div class="hvh-metric-label">ZNE Pred RMSE (Neyman)</div>
        <div class="hvh-metric-val" style="color:${helps ? "var(--good)" : "var(--warn)"}">
          ${Number(hvh.predicted_zne_neyman_rmse ?? hvh.predicted_zne_rmse).toFixed(4)}
        </div>
      </div>
      <div class="hvh-metric">
        <div class="hvh-metric-label">Break-Even Shots (Uniform / Neyman)</div>
        <div class="hvh-metric-val">${minU} / ${minN}<span class="mono-muted" style="font-size:11px;font-weight:400;">${minNRange}</span></div>
      </div>
      <div class="hvh-metric">
        <div class="hvh-metric-label">OLS Γ / Neyman Savings</div>
        <div class="hvh-metric-val">${Number(hvh.variance_amplification).toFixed(2)}× · -${neymanPct}</div>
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

  tbodyEl.innerHTML = report.topologies
    .map((row) => {
      const isRec = row.topology === report.recommended_topology;
      const verdictClass =
        row.verdict === "RECOMMENDED"
          ? "badge-success"
          : row.verdict === "VIABLE"
          ? "badge-warn"
          : "badge-error";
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
        <tr class="${isRec ? "is-recommended" : ""}">
          <td class="mono"><strong>${escapeHtml(row.topology)}</strong>${isRec ? ` <span class="badge badge-info">BEST</span>` : ""}${faultBadge}</td>
          <td class="mono">${row.cx_hop_sabre} → ${row.cx_risk_fsabre}</td>
          <td class="mono">${(row.drift_hop_p5 * 100).toFixed(1)}%</td>
          <td class="mono"><strong>${(row.drift_risk_p5 * 100).toFixed(1)}%</strong> <span class="mono-muted">(${deltaStr})</span>${ci}</td>
          <td>${verifyBadge}</td>
          <td><span class="badge ${verdictClass}">${escapeHtml(row.verdict)}</span></td>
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
        ? `<strong>${formatUsd(v.cost_usd)}</strong>${v.native_units?.hqc != null ? ` <span class="mono-muted">(${v.native_units.hqc} HQC)</span>` : ""}`
        : `<strong>${formatUsd(v.cost_usd_low)}–${formatUsd(v.cost_usd_high)}</strong> <span class="mono-muted">(est.)</span>`;

      const zneSaved =
        !costAnalysis.zne_helps && v.zne_block_saved_usd > 0
          ? `<span style="color:var(--good);font-weight:700;">+${formatUsd(v.zne_block_saved_usd)}</span><div class="mono-muted">ZNE harm blocked</div>`
          : v.neyman_saved_usd > 0
            ? `<span style="color:var(--good);font-weight:700;">+${formatUsd(v.neyman_saved_usd)}</span><div class="mono-muted">Neyman split</div>`
            : `<span class="mono-muted">—</span><div class="mono-muted">No ZNE active</div>`;

      const evalCount = Number(v.vqa_evals_reference || 1);
      const offloadCell =
        evalCount > 1
          ? `<strong style="color:var(--good);">+${formatUsd(v.local_offload_saved_usd)}</strong><div class="mono-muted">${evalCount - 1} of ${evalCount} evals local</div>`
          : `<span class="mono-muted">$0.00</span><div class="mono-muted">1 run (set Evals &gt; 1 for loop)</div>`;

      return `
        <tr class="${isSelected ? "is-recommended" : ""}">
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
