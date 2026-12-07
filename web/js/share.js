// web/js/share.js — Shareable Studio links (#s=…) and the Pre-Flight report (Markdown / JSON)
//
// A link carries the circuit and the Studio settings inside the URL fragment, compressed with
// deflate and written as base64url. Fragments never reach a server, so nothing is stored anywhere.
// Everything read back from a link is untrusted: decodeShare() keeps only allowlisted settings with
// valid values and caps the decompressed size.

import { classifyTopologies, formatUsd, zneVerdictLabel } from "./cost-panel.js";

export const SHARE_HASH_PREFIX = "#s=";
export const MAX_LINK_LENGTH = 8000;
const MAX_CODE_CHARS = 20000;
const MAX_DECODED_BYTES = 64 * 1024; // decompression-bomb guard
const SHARE_VERSION = 1;

const SELECT_VALUE = /^[a-z0-9_]{0,40}$/;

/** Allowlisted Studio settings: key → [control id, kind, ...limits]. */
export const SHARE_SETTINGS = {
  engine: ["cfg-engine", "select"],
  device: ["cfg-device", "select"],
  routing: ["cfg-routing", "select"],
  zneExtrap: ["cfg-zne-extrap", "select"],
  provider: ["cfg-provider", "select"],
  shots: ["cfg-shots", "int", 0, 50000],
  seed: ["cfg-seed", "seed"],
  kappa: ["cfg-kappa", "number", 0, 4],
  staleness: ["cfg-staleness", "number", 0, 12],
  depol: ["cfg-depol", "number", 0, 1],
  readout: ["cfg-readout", "number", 0, 1],
  amp: ["cfg-amp", "number", 0, 1],
  phase: ["cfg-phase", "number", 0, 1],
  degradedErr: ["cfg-degraded-err", "number", 0, 50],
  vqaEvals: ["cfg-vqa-evals", "int", 1, 10000],
  degradedEdge: ["cfg-degraded-edge", "edge"],
  pauli: ["cfg-pauli", "pauli"],
  transpile: ["cfg-transpile", "bool"],
  restore: ["cfg-restore-mapping", "bool"],
  zne: ["cfg-zne", "bool"],
  rem: ["cfg-rem", "bool"],
  neyman: ["cfg-neyman", "bool"],
  deepDrift: ["cfg-deep-drift", "bool"],
};

function validPauli(text) {
  if (text === "") return true;
  if (text.length > 2000) return false;
  try {
    const obj = JSON.parse(text);
    if (!obj || typeof obj !== "object" || Array.isArray(obj)) return false;
    return Object.entries(obj).every(([k, v]) => /^[IXYZ]{1,24}$/.test(k) && Number.isFinite(v));
  } catch {
    return false;
  }
}

function cleanValue(kind, value, lo, hi) {
  switch (kind) {
    case "select":
      return typeof value === "string" && SELECT_VALUE.test(value) ? value : undefined;
    case "bool":
      return typeof value === "boolean" ? value : undefined;
    case "int":
      return Number.isInteger(value) && value >= lo && value <= hi ? value : undefined;
    case "number":
      return typeof value === "number" && Number.isFinite(value) && value >= lo && value <= hi ? value : undefined;
    case "seed":
      return value === "" || (Number.isInteger(value) && Math.abs(value) <= 2 ** 31) ? value : undefined;
    case "edge":
      return typeof value === "string" && /^(\d{1,3}\s*,\s*\d{1,3})?$/.test(value) ? value : undefined;
    case "pauli":
      return typeof value === "string" && validPauli(value) ? value : undefined;
    default:
      return undefined;
  }
}

/** Keep only allowlisted settings with valid values; report how many were dropped. */
export function sanitizeSettings(raw) {
  const settings = {};
  let dropped = 0;
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return { settings, dropped };
  for (const [key, value] of Object.entries(raw)) {
    const spec = SHARE_SETTINGS[key];
    const clean = spec ? cleanValue(spec[1], value, spec[2], spec[3]) : undefined;
    if (clean === undefined) dropped += 1;
    else settings[key] = clean;
  }
  return { settings, dropped };
}

function bytesToBase64Url(bytes) {
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function base64UrlToBytes(text) {
  if (!/^[A-Za-z0-9_-]*$/.test(text)) throw new Error("The link is not valid base64url.");
  const b64 = text.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((text.length + 3) % 4);
  const bin = atob(b64);
  return Uint8Array.from(bin, (c) => c.charCodeAt(0));
}

async function pipeBytes(bytes, transform, limit = Infinity) {
  const reader = new Blob([bytes]).stream().pipeThrough(transform).getReader();
  const chunks = [];
  let total = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.length;
    if (total > limit) {
      await reader.cancel();
      throw new Error("The shared circuit is too large.");
    }
    chunks.push(value);
  }
  const out = new Uint8Array(total);
  let offset = 0;
  for (const c of chunks) {
    out.set(c, offset);
    offset += c.length;
  }
  return out;
}

const canCompress = () => typeof CompressionStream === "function" && typeof DecompressionStream === "function";

/**
 * Encode `{ code, settings }` as a link token: "z" + base64url(deflate-raw(JSON)), or "j" + base64url(JSON)
 * where the browser has no CompressionStream.
 */
export async function encodeShare({ code, settings }) {
  const json = JSON.stringify({ v: SHARE_VERSION, code: String(code ?? ""), s: settings || {} });
  const bytes = new TextEncoder().encode(json);
  if (canCompress()) return `z${bytesToBase64Url(await pipeBytes(bytes, new CompressionStream("deflate-raw")))}`;
  return `j${bytesToBase64Url(bytes)}`;
}

/** Decode and validate a link token. Throws a readable Error on anything malformed. */
export async function decodeShare(token) {
  const mode = String(token || "").charAt(0);
  const body = String(token || "").slice(1);
  let bytes = base64UrlToBytes(body);
  if (mode === "z") {
    if (!canCompress()) throw new Error("This browser cannot open compressed QVM links.");
    try {
      bytes = await pipeBytes(bytes, new DecompressionStream("deflate-raw"), MAX_DECODED_BYTES);
    } catch (err) {
      throw new Error(err.message === "The shared circuit is too large." ? err.message : "The link is damaged or incomplete.");
    }
  } else if (mode !== "j") {
    throw new Error("Unknown link format.");
  }
  if (bytes.length > MAX_DECODED_BYTES) throw new Error("The shared circuit is too large.");
  let data;
  try {
    data = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
  } catch {
    throw new Error("The link is damaged or incomplete.");
  }
  if (!data || data.v !== SHARE_VERSION || typeof data.code !== "string") throw new Error("Unsupported link version.");
  if (data.code.length > MAX_CODE_CHARS) throw new Error("The shared circuit is too large.");
  return { code: data.code, ...sanitizeSettings(data.s) };
}

/** The token in `#s=<token>`, or null. */
export function shareTokenFromHash(hash) {
  const m = String(hash || "").match(/^#s=([zj][A-Za-z0-9_-]{1,})$/);
  return m ? m[1] : null;
}

export function buildShareUrl(pageUrl, token) {
  return `${pageUrl}${SHARE_HASH_PREFIX}${token}`;
}

// ---------------------------------------------------------------------------------------------
// Pre-Flight report
// ---------------------------------------------------------------------------------------------

const pct = (x) => `${(Number(x) * 100).toFixed(1)}%`;
const cell = (s) => String(s ?? "").replace(/\|/g, "\\|").replace(/\s*\n\s*/g, " ");
const VERDICT_TITLES = { RECOMMENDED: "GO · QPU Ready", VIABLE: "CAUTION · Marginal" };

function ciText(ci) {
  return Array.isArray(ci) && ci.length === 2 ? `${(ci[0] * 100).toFixed(1)}–${(ci[1] * 100).toFixed(1)}%` : "—";
}

function checkText(row) {
  if (row.dm_verified && row.dm_fidelity_risk_fsabre != null) {
    return `DM ${pct(row.dm_fidelity_risk_fsabre)}${row.drift_method === "esp_calibrated" ? " · cal-ESP" : ""}`;
  }
  return `ESP ${pct(row.esp_risk_fsabre)}`;
}

function fence(code, lang) {
  const longest = Math.max(2, ...(String(code).match(/`+/g) || []).map((m) => m.length));
  const ticks = "`".repeat(longest + 1);
  return `${ticks}${lang}\n${String(code).replace(/\s+$/, "")}\n${ticks}`;
}

/**
 * Markdown report of one Pre-Flight check.
 * `request` is the payload that was sent (so the report describes what was checked, not what the
 * editor holds now); `ctx` = { generatedAt: Date, version, selectedProviderId, shareUrl }.
 */
export function buildPreflightReport(report, request = {}, ctx = {}) {
  const rows = report?.topologies || [];
  const classes = classifyTopologies(report);
  const best = rows.find((r) => r.topology === report.recommended_topology) || rows[0];
  const hvh = report.help_vs_harm;
  const cost = report.cost_analysis;
  const vendors = cost?.vendors || [];
  const vendor = vendors.find((v) => v.provider_id === ctx.selectedProviderId) || vendors[0];
  const when = (ctx.generatedAt instanceof Date ? ctx.generatedAt : new Date()).toISOString().replace("T", " ").slice(0, 16);
  const out = [];

  out.push("# QVM Pre-Flight report", "");
  out.push(`Generated ${when} UTC with QVM ${ctx.version || "(unknown version)"}. Every number below comes from simulated chips, not live hardware.`);
  if (ctx.shareUrl) out.push("", `[Open this circuit in QVM](${ctx.shareUrl})`);

  // Verdict
  out.push("", "## Verdict", "");
  if (best) {
    const title = VERDICT_TITLES[best.verdict] || "BLOCK · Debug Locally";
    out.push(`**${title}** on \`${best.topology}\`: worst-case fidelity (p5) **${pct(best.drift_risk_p5)}**, 95% range ${ciText(best.drift_risk_p5_ci)}.`, "");
    if (best.verdict_borderline) {
      out.push("- **Borderline:** the 95% range crosses a verdict threshold, so the neighbouring verdict cannot be ruled out. Use more drift draws or Deep 7Q DM Drift.");
    }
    const ties = [...classes.entries()].filter(([, c]) => c.tie).map(([name]) => `\`${name}\``);
    if (ties.length) out.push(`- Statistically tied with ${ties.join(", ")} (overlapping 95% ranges).`);
    if (hvh) out.push(`- Error mitigation: ${zneVerdictLabel(hvh.verdict, hvh.zne_helps)}.`);
    if (vendor) out.push(`- One run on ${vendor.provider} ${vendor.device}: ${formatUsd(vendor.cost_usd)}${vendor.is_deterministic ? "" : " (estimate)"}.`);
  } else {
    out.push("No chip could run this circuit.");
  }

  // Inputs
  const edge = Array.isArray(request.degraded_edge) ? request.degraded_edge : null;
  out.push("", "## Inputs", "", "| Setting | Value |", "| --- | --- |");
  out.push(`| Shots | ${Number(request.total_shots ?? hvh?.total_shots ?? 0).toLocaleString("en-US")} |`);
  out.push(`| Observable | ${request.expectation_pauli ? `\`${cell(JSON.stringify(request.expectation_pauli))}\`` : "none"} |`);
  out.push(`| Calibration age Δt | ${Number(request.staleness_hours ?? 1).toFixed(1)} h |`);
  out.push(`| Drift risk κ | ${Number(request.risk_kappa ?? 2).toFixed(1)} |`);
  out.push(`| Drift draws | ${request.drift_draws ?? "—"} (${report.drift_mode === "dm" ? "exact density matrix" : "auto"}) |`);
  const faultChip = request.degraded_device ? ` on \`${cell(request.degraded_device)}\`` : "";
  out.push(`| Injected fault | ${edge ? `link P${edge[0]}–P${edge[1]}${faultChip} at ${pct(request.degraded_error ?? 0)} two-qubit error` : "none"} |`);

  // Circuit
  const code = request.qasm ?? (request.circuit ? JSON.stringify({ nqubits: request.nqubits, circuit: request.circuit }, null, 2) : "");
  if (code) out.push("", "## Circuit", "", fence(code, request.qasm != null ? "qasm" : "json"));

  // Chips
  out.push("", "## Chips", "");
  out.push("| Chip | CX (SABRE → Risk-FSABRE) | p5, SABRE | p5, Risk-FSABRE | 95% range | Check | Verdict |");
  out.push("| --- | --- | --- | --- | --- | --- | --- |");
  for (const r of rows) {
    const c = classes.get(r.topology);
    const marks = [c.isBest ? "best" : c.tie ? "tie" : "", c.borderline ? "borderline" : "", r.fault_injected ? "fault" : ""].filter(Boolean);
    out.push(
      `| ${cell(r.topology)} | ${r.cx_hop_sabre} → ${r.cx_risk_fsabre} | ${pct(r.drift_hop_p5)} | ${pct(r.drift_risk_p5)} | ${ciText(r.drift_risk_p5_ci)} | ${checkText(r)} | ${c.word}${marks.length ? ` (${marks.join(", ")})` : ""} |`
    );
  }

  // ZNE
  if (hvh) {
    const n = Number(hvh.total_shots).toLocaleString("en-US");
    out.push("", "## Error mitigation (ZNE)", "");
    out.push(`**${zneVerdictLabel(hvh.verdict, hvh.zne_helps)}** at ${n} shots.`, "");
    out.push("| | Expected error (RMSE) |", "| --- | --- |");
    out.push(`| Without ZNE | ${Number(hvh.predicted_raw_eq_rmse).toFixed(4)} |`);
    out.push(`| With ZNE, even split | ${Number(hvh.predicted_zne_rmse).toFixed(4)} |`);
    out.push(`| With ZNE, Neyman split | ${Number(hvh.predicted_zne_neyman_rmse).toFixed(4)} |`, "");
    if (hvh.min_recommended_shots_neyman != null) {
      const range = hvh.min_recommended_shots_neyman_range;
      const rangeText =
        Array.isArray(range) && range[0] != null
          ? ` (${Number(range[0]).toLocaleString("en-US")} to ${range[1] == null ? "no limit" : Number(range[1]).toLocaleString("en-US")} if ZNE's leftover bias is 25% smaller or larger)`
          : "";
      const even = hvh.min_recommended_shots != null ? `, or ${Number(hvh.min_recommended_shots).toLocaleString("en-US")} with an even split` : "";
      out.push(`ZNE pays off from about **${Number(hvh.min_recommended_shots_neyman).toLocaleString("en-US")} shots** with a Neyman split${rangeText}${even}.`);
    } else {
      out.push("ZNE never pays off here: the bias it leaves behind is not smaller than the bias of plain shots.");
    }
    if (Array.isArray(hvh.neyman_shots) && hvh.neyman_shots.length) {
      const split = hvh.neyman_shots.map((s, i) => `λ=${hvh.scales?.[i] ?? i + 1}: ${Number(s).toLocaleString("en-US")}`).join(" · ");
      out.push("", `Neyman split of the shots: ${split}.`);
    }
  }

  // Cost
  if (vendors.length) {
    out.push("", "## Cost of one run", "");
    out.push(`List prices from QVM's offline catalog, verified ${cost.verified_date}. ${Number(cost.shots).toLocaleString("en-US")} shots.`, "");
    out.push("| Vendor | Device | One run | Basis | Saved by a Neyman split with ZNE |", "| --- | --- | --- | --- | --- |");
    for (const v of vendors) {
      const price =
        v.is_deterministic || Math.abs(v.cost_usd_high - v.cost_usd_low) < 0.005
          ? formatUsd(v.cost_usd)
          : `≈${formatUsd(v.cost_usd)} (${formatUsd(v.cost_usd_low)}–${formatUsd(v.cost_usd_high)})`;
      out.push(`| ${cell(v.provider)} | ${cell(v.device)} | ${price} | ${v.is_deterministic ? "exact formula" : "estimated runtime"} | ${formatUsd(v.neyman_saved_usd)} |`);
    }
  }

  out.push("", "## How to read this", "");
  out.push("- Fidelities come from QVM's simulated chips (built-in calibration snapshots), not from live hardware.");
  out.push("- **p5** is the 5th percentile over the drift draws: in 95% of the simulated calibrations, fidelity was at least this high. The 95% range is a bootstrap confidence interval on that number.");
  out.push("- **GO** needs p5 of at least 75%, **CAUTION** 70% to 75%, **BLOCK** is below 70%.");
  out.push("- **DM** means fidelity was checked with an exact density-matrix simulation; **ESP** is a fast estimate.");
  out.push("- ZNE errors are model predictions for this circuit at this shot count, not measurements.");
  out.push("");
  return out.join("\n");
}

/** Machine-readable twin of the report: what was sent and the full response. */
export function buildPreflightJson(report, request = {}, ctx = {}) {
  const when = ctx.generatedAt instanceof Date ? ctx.generatedAt : new Date();
  return JSON.stringify({ generated_at: when.toISOString(), qvm_version: ctx.version || null, request, preflight: report }, null, 2);
}
