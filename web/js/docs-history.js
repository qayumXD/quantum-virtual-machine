// web/js/docs-history.js — Safe XSS-Escaped Markdown Reader ("Open in Studio") & Local-First History

import { api, escapeHtml } from "./api.js";
import { formatUsd } from "./cost-panel.js";

const LOCAL_HISTORY_KEY = "qvm_local_run_history_v1";

export function loadLocalHistory() {
  try {
    const raw = localStorage.getItem(LOCAL_HISTORY_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function appendLocalHistory(entry) {
  const list = loadLocalHistory();
  list.unshift({
    id: `local_${Date.now()}`,
    created_at: new Date().toISOString(),
    source: "local",
    ...entry,
  });
  localStorage.setItem(LOCAL_HISTORY_KEY, JSON.stringify(list.slice(0, 60)));
  return list;
}

export function clearLocalHistory() {
  localStorage.removeItem(LOCAL_HISTORY_KEY);
}

const QASM_LANGS = new Set(["qasm", "qasm2", "qasm3", "openqasm", "openqasm2", "openqasm3"]);

const LATEX_SYMBOLS = {
  alpha: "α", beta: "β", gamma: "γ", delta: "δ", epsilon: "ε", varepsilon: "ε",
  theta: "θ", lambda: "λ", mu: "μ", pi: "π", rho: "ρ", sigma: "σ", tau: "τ",
  phi: "φ", varphi: "φ", psi: "ψ", omega: "ω", kappa: "κ", eta: "η",
  Gamma: "Γ", Delta: "Δ", Theta: "Θ", Lambda: "Λ", Pi: "Π", Sigma: "Σ",
  Phi: "Φ", Psi: "Ψ", Omega: "Ω",
  otimes: "⊗", oplus: "⊕", dagger: "†", times: "×", cdot: "·", pm: "±",
  approx: "≈", equiv: "≡", neq: "≠", le: "≤", leq: "≤", ge: "≥", geq: "≥",
  to: "→", rightarrow: "→", Rightarrow: "⇒", leftarrow: "←", leftrightarrow: "↔", mapsto: "↦",
  in: "∈", notin: "∉", subset: "⊂", subseteq: "⊆", forall: "∀", exists: "∃",
  infty: "∞", partial: "∂", nabla: "∇", sum: "∑", prod: "∏", int: "∫",
  langle: "⟨", rangle: "⟩", mid: "∣", ldots: "…", cdots: "⋯",
  quad: " ", qquad: "  ",
  mathbb: "", mathrm: "", text: "", textbf: "", boldsymbol: "", mathbf: "", hat: "",
};

/**
 * Pure-JS zero-CDN LaTeX-to-HTML formatter (strictly XSS-escaped).
 * Handles kets, bras, Greek letters, fractions, roots, and sub/superscripts cleanly offline.
 */
function formatMathHtml(rawLatex) {
  let s = escapeHtml(String(rawLatex || "").trim());
  // Render \begin{pmatrix|bmatrix} ... \end{pmatrix|bmatrix} as crisp inline HTML matrices
  s = s.replace(
    /\\begin\{(p|b)matrix\}([\s\S]*?)\\end\{\1matrix\}/g,
    (_, kind, body) => {
      const rows = body
        .trim()
        .split(/\\\\/)
        .map((r) => r.trim())
        .filter(Boolean)
        .map((r) => {
          const cells = r
            .split("&amp;")
            .map((c) => `<span>${c.trim()}</span>`)
            .join("");
          return `<span class="math-mrow">${cells}</span>`;
        })
        .join("");
      return `<span class="math-matrix math-${kind}matrix">${rows}</span>`;
    }
  );
  // Handle \ket{x}, \bra{x}, \frac{a}{b}, \sqrt{x}, \text{...}
  s = s.replace(/\\ket\{([^{}]+)\}/g, "|$1⟩");
  s = s.replace(/\\bra\{([^{}]+)\}/g, "⟨$1|");
  s = s.replace(/\\(?:text|mathrm|mathbf|textbf|mathbb|operatorname)\{([^{}]+)\}/g, "$1");
  s = s.replace(/\\sqrt\{([^{}]+)\}/g, "√($1)");
  for (let pass = 0; pass < 2; pass++) {
    s = s.replace(/\\[td]?frac\{([^{}]+)\}\{([^{}]+)\}/g, '<span class="math-frac"><span>$1</span><span>$2</span></span>');
  }
  s = s.replace(/\\left([|(\[{]|\\langle|\\rangle)/g, "$1");
  s = s.replace(/\\right([|)\]}]|\\langle|\\rangle)/g, "$1");
  s = s.replace(/\\([A-Za-z]+)/g, (_, cmd) => (cmd in LATEX_SYMBOLS ? LATEX_SYMBOLS[cmd] : cmd));
  s = s.replace(/\\[,;! ]/g, " ");
  // Escaped literals \$ \% \# \& (the & is already HTML-escaped at this point).
  s = s.replace(/\\([$%#])/g, "$1").replace(/\\&amp;/g, "&amp;");
  // Superscripts and subscripts
  s = s.replace(/\^\{([^{}]+)\}/g, "<sup>$1</sup>");
  s = s.replace(/_\{([^{}]+)\}/g, "<sub>$1</sub>");
  s = s.replace(/\^([A-Za-z0-9+\-*†])/g, "<sup>$1</sup>");
  s = s.replace(/_([A-Za-z0-9+\-])/g, "<sub>$1</sub>");
  return s;
}

function renderInlineMarkdown(raw) {
  // Extract inline code spans first so math/links/emphasis never mutate literal code
  const tokens = [];
  const stash = (html) => {
    const idx = tokens.length;
    tokens.push(html);
    return `\u0000TOK${idx}\u0000`;
  };

  let s = String(raw || "");
  s = s.replace(/`([^`]+)`/g, (_, code) => stash(`<code>${escapeHtml(code)}</code>`));

  // Inline math $...$ — allow single bit values like $0$ or $1$, while never matching two dollar prices like "$1.75 ... $2.50"
  s = s.replace(/\$([^\s$][^$]*?[^\s$]|\S)\$/g, (full, expr) => {
    const trimmed = expr.trim();
    if (/^\d+\.\d{2}(?:\s|$)/.test(trimmed)) return full;
    return stash(`<span class="math-inline">${formatMathHtml(trimmed)}</span>`);
  });

  // Markdown links [label](href) — strictly allow internal /docs/<slug> or http(s):// URLs
  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, label, href) => {
    const safeLabel = escapeHtml(label)
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/\*([^*]+)\*/g, "<em>$1</em>");
    const docMatch = href.match(/^\/docs\/([0-9A-Za-z_-]+)(?:\.md)?$/);
    if (docMatch) {
      const slug = docMatch[1];
      return stash(`<a href="#doc-${escapeHtml(slug)}" class="md-link" data-doc-slug="${escapeHtml(slug)}">${safeLabel}</a>`);
    }
    if (/^https?:\/\//i.test(href)) {
      return stash(`<a href="${escapeHtml(href)}" class="md-link" target="_blank" rel="noopener noreferrer">${safeLabel}</a>`);
    }
    return safeLabel;
  });

  s = escapeHtml(s);
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/\*([^*]+)\*/g, "<em>$1</em>");
  return s.replace(/\u0000TOK(\d+)\u0000/g, (_, idx) => tokens[Number(idx)] || "");
}

const RUN_ENGINES = new Set(["statevector", "density_matrix", "mps"]);
const RUN_ROUTERS = new Set(["risk_fsabre", "fsabre", "zne_aware", "sabre", "greedy"]);
const DIAGRAM_BASE = new URL("../docs-content/diagrams/", import.meta.url).href;
const diagramCache = new Map();

/**
 * Inline pre-rendered diagrams (built by scripts/build_doc_diagrams.py) so their
 * var(--token) colours follow the Workbench theme. Files are same-origin static assets;
 * scripts, event handlers and external references are stripped defensively anyway.
 */
export async function hydrateDiagrams(rootEl) {
  const figures = [...rootEl.querySelectorAll("figure.md-diagram[data-diagram]")];
  await Promise.all(
    figures.map(async (fig) => {
      const name = fig.dataset.diagram;
      const canvas = fig.querySelector(".md-diagram-canvas");
      if (!/^[a-z0-9][a-z0-9-]*$/.test(name) || !canvas) return;
      try {
        if (!diagramCache.has(name)) {
          diagramCache.set(
            name,
            fetch(`${DIAGRAM_BASE}${name}.svg`).then((r) => {
              if (!r.ok) throw new Error(`HTTP ${r.status}`);
              return r.text();
            })
          );
        }
        const doc = new DOMParser().parseFromString(await diagramCache.get(name), "image/svg+xml");
        const svg = doc.documentElement;
        if (svg.nodeName.toLowerCase() !== "svg") throw new Error("not an SVG");
        svg.querySelectorAll("script, foreignObject").forEach((n) => n.remove());
        svg.querySelectorAll("*").forEach((n) => {
          [...n.attributes].forEach((a) => {
            if (/^on/i.test(a.name) || (/href$/i.test(a.name) && !a.value.startsWith("#"))) n.removeAttribute(a.name);
          });
        });
        svg.setAttribute("aria-hidden", "true");
        canvas.replaceChildren(document.importNode(svg, true));
      } catch (err) {
        diagramCache.delete(name);
        canvas.innerHTML = `<p class="helper-hint">Diagram unavailable (${escapeHtml(err.message)}).</p>`;
      }
    })
  );
}

/**
 * Parse allowlisted Studio settings from a code-fence info string, e.g.
 * ```qasm device=fake_5q_drifting engine=density_matrix shots=1000
 * Without settings, "Open in Studio & run" uses the ideal statevector simulator.
 */
export function parseRunSettings(info) {
  // observable: "" means "no observable", so a stale one from another circuit never sticks.
  const settings = { device: "", engine: "statevector", observable: "" };
  for (const token of String(info || "").split(/\s+/).slice(1)) {
    const [key, value = ""] = token.split("=");
    if (key === "device" && /^[a-z0-9_]{0,40}$/.test(value)) settings.device = value;
    else if (key === "engine" && RUN_ENGINES.has(value)) settings.engine = value;
    else if (key === "shots" && /^\d{1,5}$/.test(value) && Number(value) <= 50000) settings.shots = Number(value);
    else if (key === "routing" && RUN_ROUTERS.has(value)) settings.routing = value;
    else if (key === "zne" && (value === "on" || value === "off")) settings.zne = value === "on";
    else if (key === "observable") {
      // Compact form: ZZ  or  ZZII:-0.5,IZZI:-0.5  (Pauli string[:coefficient], comma separated)
      const terms = value.split(",").map((t) => t.match(/^([IXYZ]{1,24})(?::(-?\d+(?:\.\d+)?))?$/));
      if (value && terms.every(Boolean)) {
        settings.observable = JSON.stringify(Object.fromEntries(terms.map((m) => [m[1], m[2] ? Number(m[2]) : 1.0])));
      }
    }
  }
  return settings;
}

function isTableSeparator(line) {
  return /^\|?(\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?$/.test(line.trim());
}

function splitTableRow(line) {
  // GFM: "\|" is a literal pipe inside a cell, not a column break.
  const trimmed = line.trim().replace(/^\|/, "").replace(/(?<!\\)\|$/, "");
  return trimmed
    .replace(/\\\|/g, "\u0001")
    .split("|")
    .map((cell) => cell.replace(/\u0001/g, "|").trim());
}

/**
 * Strictly XSS-escaped, zero-CDN Markdown -> HTML renderer.
 * Supports headings, tables, ordered/unordered lists, blockquotes, links, math, Mermaid cards,
 * and attaches "Open in Studio" strictly to OpenQASM code blocks (never Python/Bash/JSON).
 */
export function renderSafeMarkdown(mdText) {
  const lines = String(mdText || "").replace(/\r\n/g, "\n").split("\n");
  const out = [];
  let inCode = false;
  let codeLang = "";
  let codeBuf = [];
  let codeSettings = {};
  const usedIds = new Map();
  const headingId = (raw) => {
    const slug = String(raw)
      .toLowerCase()
      .replace(/[`*$\\]/g, "")
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "");
    const base = slug ? `doc-h-${slug}` : "doc-h";
    const n = (usedIds.get(base) || 0) + 1;
    usedIds.set(base, n);
    return n === 1 ? base : `${base}-${n}`;
  };
  let inMath = false;
  let mathBuf = [];
  let listTag = null;
  let inSubList = false;
  let inQuote = false;

  const flushSubList = () => {
    if (inSubList) {
      out.push("</ul>");
      inSubList = false;
    }
  };
  const flushList = () => {
    flushSubList();
    if (listTag) {
      out.push(`</${listTag}>`);
      listTag = null;
    }
  };
  const flushQuote = () => {
    if (inQuote) {
      out.push("</blockquote>");
      inQuote = false;
    }
  };

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const trimmed = line.trim();

    // Fenced code blocks
    if (trimmed.startsWith("```")) {
      flushList();
      flushQuote();
      if (!inCode) {
        inCode = true;
        const info = trimmed.slice(3).trim();
        codeLang = info.toLowerCase().split(/\s+/)[0] || "";
        codeSettings = parseRunSettings(info);
        codeBuf = [];
      } else {
        const rawCode = codeBuf.join("\n");
        if (codeLang === "mermaid") {
          out.push(
            `<div class="md-diagram-card"><div class="md-diagram-head">Diagram (Mermaid)</div><pre class="md-diagram-pre"><code>${escapeHtml(rawCode)}</code></pre></div>`
          );
        } else {
          const isExplicitQasm = QASM_LANGS.has(codeLang);
          const isUntaggedQasm =
            !codeLang && /^\s*(?:\/\/[^\n]*\n\s*)*OPENQASM\s+[23]/i.test(rawCode);
          const isQasm = isExplicitQasm || isUntaggedQasm;
          const langTag = codeLang ? `<span class="md-code-lang">${escapeHtml(codeLang)}</span>` : "";
          const openBtn = isQasm
            ? `<button type="button" class="btn btn-accent-outline btn-sm code-open-btn" data-open-qasm="${escapeHtml(rawCode)}" data-open-settings="${escapeHtml(JSON.stringify(codeSettings))}">Open in Studio &amp; run</button>`
            : "";
          out.push(`<div class="md-code-wrap">${langTag}<pre><code>${escapeHtml(rawCode)}</code></pre>${openBtn}</div>`);
        }
        inCode = false;
        codeLang = "";
        codeBuf = [];
      }
      continue;
    }

    if (inCode) {
      codeBuf.push(line);
      continue;
    }

    // Display math blocks $$ ... $$
    if (inMath) {
      if (trimmed.endsWith("$$")) {
        const tail = trimmed.slice(0, -2).trim();
        if (tail) mathBuf.push(tail);
        out.push(`<div class="math-block">${formatMathHtml(mathBuf.join(" "))}</div>`);
        inMath = false;
        mathBuf = [];
      } else {
        mathBuf.push(line);
      }
      continue;
    }

    if (trimmed.startsWith("$$")) {
      flushList();
      flushQuote();
      if (trimmed.length > 4 && trimmed.endsWith("$$")) {
        out.push(`<div class="math-block">${formatMathHtml(trimmed.slice(2, -2))}</div>`);
      } else {
        inMath = true;
        const first = trimmed.slice(2).trim();
        mathBuf = first ? [first] : [];
      }
      continue;
    }

    if (!trimmed) {
      flushList();
      flushQuote();
      continue;
    }

    // GFM Pipe Tables
    if (trimmed.includes("|") && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
      flushList();
      flushQuote();
      const headers = splitTableRow(trimmed);
      i += 1; // skip separator
      const bodyRows = [];
      while (i + 1 < lines.length && lines[i + 1].trim().includes("|")) {
        const nextRow = lines[i + 1].trim();
        if (!nextRow || nextRow.startsWith("```")) break;
        i += 1;
        bodyRows.push(splitTableRow(nextRow));
      }
      const ths = headers.map((h) => `<th>${renderInlineMarkdown(h)}</th>`).join("");
      const trs = bodyRows
        .map((cells) => `<tr>${cells.map((c) => `<td>${renderInlineMarkdown(c)}</td>`).join("")}</tr>`)
        .join("");
      out.push(`<div class="table-wrap md-table-wrap"><table class="data-table"><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table></div>`);
      continue;
    }

    // Blockquotes (including GitHub alerts > [!NOTE])
    if (trimmed.startsWith(">")) {
      flushList();
      if (!inQuote) {
        out.push('<blockquote class="md-quote">');
        inQuote = true;
      }
      const content = trimmed.replace(/^>\s?/, "");
      const alertMatch = content.match(/^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]$/i);
      if (alertMatch) {
        out.push(`<div class="md-quote-tag">${escapeHtml(alertMatch[1].toUpperCase())}</div>`);
      } else if (content) {
        out.push(`<p>${renderInlineMarkdown(content)}</p>`);
      }
      continue;
    }
    flushQuote();

    // Pre-rendered diagram on its own line: ![Alt text](diagram:name)
    // Greedy alt text so captions may contain brackets such as q[0].
    const diagram = trimmed.match(/^!\[(.*)\]\(diagram:([a-z0-9][a-z0-9-]*)\)$/);
    if (diagram) {
      flushList();
      const alt = diagram[1].trim() || "Diagram";
      out.push(
        `<figure class="md-diagram" data-diagram="${diagram[2]}"><div class="md-diagram-canvas" role="img" aria-label="${escapeHtml(alt)}"></div><figcaption>${renderInlineMarkdown(alt)}</figcaption></figure>`
      );
      continue;
    }

    // Headings (h2/h3 get stable ids for the "On this page" list)
    if (trimmed.startsWith("#### ")) {
      flushList();
      out.push(`<h4>${renderInlineMarkdown(trimmed.slice(5))}</h4>`);
    } else if (trimmed.startsWith("### ")) {
      flushList();
      out.push(`<h3 id="${headingId(trimmed.slice(4))}">${renderInlineMarkdown(trimmed.slice(4))}</h3>`);
    } else if (trimmed.startsWith("## ")) {
      flushList();
      out.push(`<h2 id="${headingId(trimmed.slice(3))}">${renderInlineMarkdown(trimmed.slice(3))}</h2>`);
    } else if (trimmed.startsWith("# ")) {
      flushList();
      out.push(`<h1>${renderInlineMarkdown(trimmed.slice(2))}</h1>`);
    } else if (/^\s{2,}[-*]\s+/.test(line) && listTag) {
      if (!inSubList) {
        out.push('<ul class="md-sublist">');
        inSubList = true;
      }
      out.push(`<li>${renderInlineMarkdown(trimmed.replace(/^[-*]\s+/, ""))}</li>`);
    } else if (/^[-*]\s+/.test(trimmed)) {
      if (listTag !== "ul") {
        flushList();
        out.push("<ul>");
        listTag = "ul";
      } else {
        flushSubList();
      }
      out.push(`<li>${renderInlineMarkdown(trimmed.replace(/^[-*]\s+/, ""))}</li>`);
    } else if (/^\d+\.\s+/.test(trimmed)) {
      if (listTag !== "ol") {
        flushList();
        out.push("<ol>");
        listTag = "ol";
      } else {
        flushSubList();
      }
      out.push(`<li>${renderInlineMarkdown(trimmed.replace(/^\d+\.\s+/, ""))}</li>`);
    } else if (/^---+$/.test(trimmed)) {
      flushList();
      out.push("<hr />");
    } else {
      flushList();
      out.push(`<p>${renderInlineMarkdown(trimmed)}</p>`);
    }
  }
  flushList();
  flushQuote();
  return out.join("\n");
}

let historyRenderToken = 0;

/**
 * Render the History tab. `isStillWanted` is checked after the network round-trip so a slow
 * `/history` response cannot overwrite a docs page the user opened meanwhile (audit M10);
 * a newer call also supersedes an older one still waiting.
 */
export async function renderHistoryView(readerTitleEl, readerBodyEl, { isStillWanted = () => true, onLoadLocal = null } = {}) {
  const token = ++historyRenderToken;
  readerTitleEl.textContent = "Run History (Local Browser Storage)";
  const localRuns = loadLocalHistory();
  let remoteRuns = [];
  let remoteStatus = "Local browser storage active (runs stay private to this browser).";

  try {
    const res = await api.history(30);
    if (Array.isArray(res.history) && res.history.length) {
      remoteRuns = res.history.map((r) => ({ ...r, source: "remote" }));
      remoteStatus = `Connected to remote store (${remoteRuns.length} synced runs) + ${localRuns.length} local runs.`;
    } else if (res.warning) {
      remoteStatus = "Local browser storage active — remote sync is disabled on this server.";
    }
  } catch (err) {
    remoteStatus =
      err.status === 401
        ? "Local browser storage active (remote sync requires an API token)."
        : "Local browser storage active (remote history store unavailable).";
  }
  if (token !== historyRenderToken || !isStillWanted()) return;

  const combined = [...localRuns, ...remoteRuns];
  if (!combined.length) {
    readerBodyEl.innerHTML = `
      <p class="helper-hint">${escapeHtml(remoteStatus)}</p>
      <div class="empty-state">No manual runs recorded yet. Execute a circuit in <strong>Studio</strong> to start building your local run ledger.</div>
    `;
    return;
  }

  const safeCount = (v) => (v != null && v !== "" && Number.isFinite(Number(v)) ? String(Number(v)) : "—");
  const rows = combined
    .map((r) => {
      const canLoad = r.source === "local" && r.code && onLoadLocal;
      const devStr = r.device ? `${r.device}${r.routing && r.routing !== "none" ? ` · ${r.routing}` : ""}` : "ideal";
      const loadBtn = canLoad
        ? `<button type="button" class="btn btn-secondary btn-sm" data-load-history="${escapeHtml(r.id)}">Load</button>`
        : `<span class="mono-muted">—</span>`;
      return `
      <tr>
        <td class="mono">${escapeHtml(new Date(r.created_at).toLocaleString())}</td>
        <td><span class="badge badge-info">${escapeHtml(r.engine || "statevector")}</span></td>
        <td class="mono">${safeCount(r.num_qubits)}Q · ${safeCount(r.num_gates)} ops</td>
        <td class="mono">${escapeHtml(devStr)}</td>
        <td class="mono">${Number(r.shots || 0).toLocaleString()}</td>
        <td class="mono">${Number(r.execution_time_ms || 0).toFixed(1)} ms</td>
        <td class="mono" style="color:var(--good);">${r.saved_usd != null ? `+${formatUsd(r.saved_usd)}` : "—"}</td>
        <td>${loadBtn}</td>
      </tr>
    `;
    })
    .join("");

  readerBodyEl.innerHTML = `
    <p class="helper-hint">${escapeHtml(remoteStatus)}</p>
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th>Timestamp</th>
            <th>Engine</th>
            <th>Circuit</th>
            <th>Device / Routing</th>
            <th>Shots</th>
            <th>Runtime</th>
            <th>Est. QPU Equiv.</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
  `;

  if (onLoadLocal) {
    readerBodyEl.querySelectorAll("[data-load-history]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const entry = localRuns.find((x) => String(x.id) === btn.dataset.loadHistory);
        if (entry) onLoadLocal(entry);
      });
    });
  }
}
