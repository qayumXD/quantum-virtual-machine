// web/js/inspector.js — Step-through state inspector: amplitudes and Bloch vectors after each circuit column
//
// Data comes from POST /inspect (qvm.stepper.step_through). Position 0 is the state before the first
// column; position k is the state after column k - 1, matching the cursor on the circuit diagram.

import { escapeHtml } from "./api.js";

/** Basis-state label for index i: highest qubit first, q[0] rightmost (as everywhere in QVM). */
export function basisLabel(i, numQubits) {
  return Number(i).toString(2).padStart(numQubits, "0");
}

/** Snapshot shown at `position` (0 = initial state). */
export function snapshotAt(data, position) {
  return position <= 0 ? data.initial : data.columns[Math.min(position, data.columns.length) - 1];
}

function fmtNum(x) {
  const v = Math.abs(x) < 0.0005 ? 0 : x;
  return (v >= 0 ? " " : "") + v.toFixed(2);
}

function opText(op) {
  const params = (op.params || []).map((p) => (typeof p === "number" ? Number(p.toFixed(3)) : String(p)));
  const args = (op.qubits || []).map((q) => `q[${q}]`).join(", ");
  return `${op.name}${params.length ? `(${params.join(", ")})` : ""} ${args}`.trim();
}

/** "h q[0], x q[2]" for the operations in the column just applied (empty at position 0). */
export function columnOpsText(data, position) {
  if (position <= 0) return "";
  const col = data.columns[position - 1];
  return (col?.op_indices || []).map((i) => opText(data.operations[i] || {})).join(", ");
}

/** Phase in degrees, 0–360. */
function phaseDeg(phase) {
  const d = (Number(phase) * 180) / Math.PI;
  return ((d % 360) + 360) % 360;
}

// Phase 0 is blue (hue 215), so a real, positive amplitude never looks like a warning.
const PHASE_HUE0 = 215;

function phaseColor(phase) {
  return `hsl(${Math.round((PHASE_HUE0 + phaseDeg(phase)) % 360)}, 68%, 50%)`;
}

/** Bar chart of probabilities |a|², coloured by phase, plus a text list of the non-zero amplitudes. */
export function amplitudeHtml(snap, numQubits, width = 560) {
  const mags = snap.magnitudes;
  const dim = mags.length;
  const w = Math.round(Math.max(280, Math.min(720, Number(width) || 560)));
  const h = 160;
  const padL = 30;
  const padB = dim <= 16 ? 30 : 12;
  const padT = 22;
  const plotW = w - padL - 8;
  const plotH = h - padT - padB;
  const slot = plotW / dim;
  const barW = Math.max(2, Math.min(28, slot * 0.72));
  let svg = `<svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" aria-hidden="true">`;
  // Phase legend: a hue strip from 0° to 360°.
  const stops = [0, 60, 120, 180, 240, 300, 360].map((d) => `<stop offset="${(d / 360).toFixed(3)}" stop-color="hsl(${(PHASE_HUE0 + d) % 360}, 68%, 50%)" />`).join("");
  svg += `<defs><linearGradient id="insp-phase">${stops}</linearGradient></defs>`;
  svg += `<text x="${w - 128}" y="12" text-anchor="end" fill="var(--text-muted)" font-size="10">phase</text>`;
  svg += `<text x="${w - 122}" y="12" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="9">0°</text>`;
  svg += `<rect x="${w - 106}" y="4" width="76" height="9" rx="2" fill="url(#insp-phase)" />`;
  svg += `<text x="${w - 26}" y="12" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="9">360°</text>`;
  for (const y of [0, 0.5, 1]) {
    const py = padT + (1 - y) * plotH;
    svg += `<line x1="${padL}" y1="${py}" x2="${w - 8}" y2="${py}" stroke="var(--border-subtle)" stroke-dasharray="3 3" />`;
    svg += `<text x="${padL - 6}" y="${py + 3.5}" text-anchor="end" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="10">${y.toFixed(1)}</text>`;
  }
  mags.forEach((m, i) => {
    const p = m * m;
    const x = padL + i * slot + (slot - barW) / 2;
    const bh = Math.max(p > 1e-9 ? 1.5 : 0, p * plotH);
    const label = `|${basisLabel(i, numQubits)}⟩`;
    svg += `<rect x="${x.toFixed(1)}" y="${(padT + plotH - bh).toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" rx="2" fill="${p > 1e-9 ? phaseColor(snap.phases[i]) : "transparent"}"><title>${label}: probability ${p.toFixed(3)}, phase ${Math.round(phaseDeg(snap.phases[i]))}°</title></rect>`;
    if (dim <= 16) {
      svg += `<text x="${(x + barW / 2).toFixed(1)}" y="${h - 12}" text-anchor="middle" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="${dim <= 8 ? 10 : 8.5}">${basisLabel(i, numQubits)}</text>`;
    }
  });
  svg += `</svg>`;
  const basisNote = dim > 16 ? `<p class="dist-tail-note">${dim} basis states |${"0".repeat(numQubits)}⟩ → |${"1".repeat(numQubits)}⟩</p>` : "";

  const nonzero = mags
    .map((m, i) => ({ i, p: m * m, m, ph: snap.phases[i] }))
    .filter((a) => a.p > 1e-6)
    .sort((a, b) => b.p - a.p);
  const shown = nonzero.slice(0, 8);
  const list = shown
    .map((a) => `<li><span class="mono">|${basisLabel(a.i, numQubits)}⟩</span> amplitude ${a.m.toFixed(3)} at phase ${Math.round(phaseDeg(a.ph))}° (probability ${a.p.toFixed(3)})</li>`)
    .join("");
  const more = nonzero.length > shown.length ? `<li>…and ${nonzero.length - shown.length} smaller ones</li>` : "";
  return `${svg}${basisNote}<ul class="inspector-amps">${list}${more}</ul>`;
}

/** One Bloch sphere: x toward the viewer (drawn down-left), y to the right, z up. */
export function blochSvg(vec, q) {
  const [x, y, z] = vec.map(Number);
  const len = Math.sqrt(x * x + y * y + z * z);
  const R = 38;
  const cx = 56;
  const cy = 52;
  const px = (vx, vy, vz) => [cx + R * (vy - 0.45 * vx), cy + R * (-vz + 0.35 * vx)];
  const [ex, ey] = px(x, y, z);
  const pure = len > 0.995;
  const state = pure ? "pure" : len < 0.005 ? "maximally mixed (entangled with other qubits)" : "mixed (partly entangled)";
  let s = `<svg viewBox="0 0 112 126" width="112" height="126" role="img" aria-label="q[${q}] Bloch vector x ${x.toFixed(2)}, y ${y.toFixed(2)}, z ${z.toFixed(2)}, length ${len.toFixed(2)}, ${state}">`;
  s += `<circle cx="${cx}" cy="${cy}" r="${R}" fill="none" stroke="var(--border-control)" />`;
  s += `<ellipse cx="${cx}" cy="${cy}" rx="${R}" ry="${R * 0.3}" fill="none" stroke="var(--border-subtle)" stroke-dasharray="3 3" />`;
  const axis = (vx, vy, vz, lbl, dx, dy) => {
    const [ax, ay] = px(vx, vy, vz);
    return `<line x1="${cx}" y1="${cy}" x2="${ax.toFixed(1)}" y2="${ay.toFixed(1)}" stroke="var(--border-subtle)" /><text x="${(ax + dx).toFixed(1)}" y="${(ay + dy).toFixed(1)}" text-anchor="middle" fill="var(--text-muted)" font-family="var(--font-mono)" font-size="10.5">${lbl}</text>`;
  };
  s += axis(1, 0, 0, "x", -6, 9) + axis(0, 1, 0, "y", 8, 4) + axis(0, 0, 1, "|0⟩", 0, -4) + axis(0, 0, -1, "|1⟩", 0, 12);
  if (len > 0.005) {
    s += `<line x1="${cx}" y1="${cy}" x2="${ex.toFixed(1)}" y2="${ey.toFixed(1)}" stroke="var(--accent-text)" stroke-width="2.5" stroke-linecap="round" />`;
    s += `<circle cx="${ex.toFixed(1)}" cy="${ey.toFixed(1)}" r="3.5" fill="var(--accent-text)" />`;
  } else {
    s += `<circle cx="${cx}" cy="${cy}" r="3" fill="var(--warn)" />`;
  }
  s += `<text x="${cx}" y="120" text-anchor="middle" fill="var(--text-secondary)" font-family="var(--font-mono)" font-size="11.5" font-weight="700">q[${q}]</text>`;
  s += `</svg>`;
  const note = pure ? "pure" : len < 0.005 ? "entangled" : "mixed";
  return `<figure class="bloch-card">${s}<figcaption class="mono">x${fmtNum(x)} y${fmtNum(y)} z${fmtNum(z)}<br>|r| ${len.toFixed(2)} · ${note}</figcaption></figure>`;
}

function whereText(data, pos) {
  const ops = columnOpsText(data, pos);
  return pos === 0 ? "Before the first gate" : `After column ${pos} of ${data.num_columns}${ops ? `: ${ops}` : ""}`;
}

function contentHtml(data, pos, width) {
  const snap = snapshotAt(data, pos);
  return `
    <section aria-label="Amplitudes">
      <h4 class="inspector-sub">Amplitudes <span class="mono-muted">bar height = probability, colour = phase</span></h4>
      ${amplitudeHtml(snap, data.num_qubits, width)}
    </section>
    <section aria-label="Bloch vectors">
      <h4 class="inspector-sub">Each qubit on its own <span class="mono-muted">Bloch vector; shorter than 1 = entangled</span></h4>
      <div class="bloch-row">${snap.bloch.map((v, q) => blochSvg(v, q)).join("")}</div>
    </section>`;
}

/**
 * Build the inspector once and return `{ update(position) }`. Moving only updates the label, the
 * buttons and the charts, so the slider keeps focus and a mouse drag is never interrupted.
 * `onPosition(p)` is called when the user asks to move; `onClose()` when they close it.
 */
export function mountInspector(container, data, { onPosition, onClose } = {}) {
  const total = data.num_columns;
  container.innerHTML = `
    <div class="inspector-head">
      <h3 class="inspector-title">Step through (ideal, no noise)</h3>
      <div class="inspector-buttons">
        <button type="button" class="btn btn-secondary btn-sm" data-insp="prev" aria-label="Previous column">‹ Prev</button>
        <button type="button" class="btn btn-secondary btn-sm" data-insp="next" aria-label="Next column">Next ›</button>
        <button type="button" class="btn btn-ghost btn-sm" data-insp="close" aria-label="Close step-through">✕</button>
      </div>
    </div>
    <label class="inspector-label" for="insp-slider"></label>
    <input id="insp-slider" type="range" class="input-range" min="0" max="${total}" step="1" value="0" />
    <p class="helper-hint">Measurements at the end are drawn but not applied, so the last step is the state just before you measure.</p>
    <div class="inspector-grid"></div>`;

  const slider = container.querySelector("#insp-slider");
  const label = container.querySelector(".inspector-label");
  const grid = container.querySelector(".inspector-grid");
  const prev = container.querySelector('[data-insp="prev"]');
  const next = container.querySelector('[data-insp="next"]');
  let current = 0;

  function update(position) {
    current = Math.max(0, Math.min(total, Math.trunc(Number(position) || 0)));
    const where = whereText(data, current);
    label.textContent = where;
    if (Number(slider.value) !== current) slider.value = String(current);
    slider.setAttribute("aria-valuetext", where);
    // A button that just became disabled would drop keyboard focus; hand it to the slider.
    const focused = globalThis.document?.activeElement;
    prev.disabled = current === 0;
    next.disabled = current === total;
    if ((focused === prev && prev.disabled) || (focused === next && next.disabled)) slider.focus();
    grid.innerHTML = contentHtml(data, current, grid.clientWidth);
    return current;
  }

  slider.addEventListener("input", () => onPosition?.(Number(slider.value)));
  prev.addEventListener("click", () => onPosition?.(current - 1));
  next.addEventListener("click", () => onPosition?.(current + 1));
  container.querySelector('[data-insp="close"]').addEventListener("click", () => onClose?.());
  container.onkeydown = (e) => {
    if (e.key === "Escape") {
      e.preventDefault();
      onClose?.();
    } else if (e.key === "ArrowLeft" && e.target !== slider) {
      e.preventDefault();
      onPosition?.(current - 1);
    } else if (e.key === "ArrowRight" && e.target !== slider) {
      e.preventDefault();
      onPosition?.(current + 1);
    }
  };
  return { update };
}
