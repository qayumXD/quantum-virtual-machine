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

/**
 * Lightweight, strictly XSS-escaped Markdown -> HTML renderer.
 * Detects OpenQASM fenced code blocks and attaches "Open in Studio" actions.
 */
export function renderSafeMarkdown(mdText) {
  const lines = String(mdText || "").replace(/\r\n/g, "\n").split("\n");
  const out = [];
  let inCode = false;
  let codeLang = "";
  let codeBuf = [];
  let inList = false;

  const flushList = () => {
    if (inList) {
      out.push("</ul>");
      inList = false;
    }
  };

  const inlineFmt = (raw) => {
    let s = escapeHtml(raw);
    s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/\*([^*]+)\*/g, "<em>$1</em>");
    return s;
  };

  for (const line of lines) {
    if (line.trim().startsWith("```")) {
      flushList();
      if (!inCode) {
        inCode = true;
        codeLang = line.trim().slice(3).trim().toLowerCase();
        codeBuf = [];
      } else {
        const rawCode = codeBuf.join("\n");
        const isQasm = /OPENQASM\s+[23]/i.test(rawCode) || codeLang.includes("qasm");
        const openBtn = isQasm
          ? `<button type="button" class="btn btn-accent-outline btn-sm code-open-btn" data-open-qasm="${escapeHtml(rawCode)}">Open in Studio</button>`
          : "";
        out.push(`<pre><code>${escapeHtml(rawCode)}</code></pre>${openBtn}`);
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

    const trimmed = line.trim();
    if (!trimmed) {
      flushList();
      continue;
    }
    if (trimmed.startsWith("### ")) {
      flushList();
      out.push(`<h3>${inlineFmt(trimmed.slice(4))}</h3>`);
    } else if (trimmed.startsWith("## ")) {
      flushList();
      out.push(`<h2>${inlineFmt(trimmed.slice(3))}</h2>`);
    } else if (trimmed.startsWith("# ")) {
      flushList();
      out.push(`<h1>${inlineFmt(trimmed.slice(2))}</h1>`);
    } else if (trimmed.startsWith("- ") || trimmed.startsWith("* ")) {
      if (!inList) {
        out.push("<ul>");
        inList = true;
      }
      out.push(`<li>${inlineFmt(trimmed.slice(2))}</li>`);
    } else if (/^---+$/.test(trimmed)) {
      flushList();
      out.push("<hr />");
    } else {
      flushList();
      out.push(`<p>${inlineFmt(trimmed)}</p>`);
    }
  }
  flushList();
  return out.join("\n");
}

export async function renderHistoryView(readerTitleEl, readerBodyEl) {
  readerTitleEl.textContent = "Run History (Local-First + Optional Backend Sync)";
  const localRuns = loadLocalHistory();
  let remoteRuns = [];
  let remoteStatus = "Offline / Local Browser Storage Active";

  try {
    const res = await api.history(30);
    if (Array.isArray(res.history) && res.history.length) {
      remoteRuns = res.history.map((r) => ({ ...r, source: "supabase" }));
      remoteStatus = `Connected to Supabase (${remoteRuns.length} remote runs)`;
    } else if (res.warning) {
      remoteStatus = `${res.warning} — showing local browser history`;
    }
  } catch (err) {
    remoteStatus = `Backend history unavailable (${err.message}) — showing local browser history`;
  }

  const combined = [...localRuns, ...remoteRuns];
  if (!combined.length) {
    readerBodyEl.innerHTML = `
      <div class="alert alert-warn" style="margin-bottom:14px;">${escapeHtml(remoteStatus)}</div>
      <div class="empty-state">No runs recorded yet. Execute a circuit in <strong>Studio</strong> to start building your local cost-savings ledger.</div>
    `;
    return;
  }

  const rows = combined
    .map(
      (r) => `
      <tr>
        <td class="mono">${escapeHtml(new Date(r.created_at).toLocaleString())}</td>
        <td><span class="badge badge-info">${escapeHtml(r.engine || "statevector")}</span></td>
        <td class="mono">${r.num_qubits ?? "—"}Q · ${r.num_gates ?? "—"} ops</td>
        <td class="mono">${Number(r.shots || 0).toLocaleString()}</td>
        <td class="mono">${Number(r.execution_time_ms || 0).toFixed(1)} ms</td>
        <td class="mono" style="color:var(--good);">${r.saved_usd != null ? `+${formatUsd(r.saved_usd)}` : "—"}</td>
        <td><span class="badge badge-neutral">${escapeHtml(r.source || "local")}</span></td>
      </tr>
    `
    )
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
            <th>Shots</th>
            <th>Runtime</th>
            <th>QPU Equiv. Saved</th>
            <th>Store</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
  `;
}
