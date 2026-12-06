// web/js/api.js — Zero-dependency FastAPI client with structured line/col parse diagnostics

export function resolveApiBase() {
  const params = new URLSearchParams(window.location.search);
  const override = params.get("api");
  if (override) return override.replace(/\/$/, "");
  if (window.QVM_API_URL) return String(window.QVM_API_URL).replace(/\/$/, "");
  if (window.location.hostname.endsWith("vercel.app")) {
    return "https://quantum-virtual-machine.onrender.com";
  }
  if (window.location.protocol === "http:" || window.location.protocol === "https:") {
    return window.location.origin;
  }
  return "http://127.0.0.1:8000";
}

export const API_BASE = resolveApiBase();

let _onBackendAlive = null;

export function setOnBackendAlive(cb) {
  _onBackendAlive = typeof cb === "function" ? cb : null;
}

async function requestJson(path, options = {}) {
  const url = `${API_BASE}${path}`;
  let res;
  try {
    res = await fetch(url, options);
  } catch (netErr) {
    if (netErr && netErr.name === "AbortError") {
      const abortErr = new Error("Request cancelled.");
      abortErr.aborted = true;
      throw abortErr;
    }
    throw netErr;
  }
  let data = null;
  try {
    data = await res.json();
  } catch {
    data = { detail: `HTTP ${res.status} ${res.statusText}` };
  }
  if (!res.ok) {
    const err = new Error(
      typeof data?.detail === "string"
        ? data.detail
        : JSON.stringify(data?.detail || `Request failed (${res.status})`)
    );
    err.status = res.status;
    const hdrLine = res.headers.get("X-QVM-Error-Line");
    const hdrCol = res.headers.get("X-QVM-Error-Col");
    if (hdrLine) err.line = Number(hdrLine);
    if (hdrCol) err.col = Number(hdrCol);
    if (!err.line) {
      const m = err.message.match(/line\s+(\d+)(?:,\s*col\s+(\d+))?/i);
      if (m) {
        err.line = Number(m[1]);
        if (m[2]) err.col = Number(m[2]);
      }
    }
    throw err;
  }
  if (_onBackendAlive) _onBackendAlive(path, data);
  return data;
}

export const api = {
  health: ({ signal } = {}) =>
    requestJson("/health", { cache: "no-store", ...(signal ? { signal } : {}) }),
  devices: () => requestJson("/api/devices"),
  pricing: ({ signal, cache } = {}) =>
    requestJson("/api/pricing", {
      ...(cache ? { cache } : {}),
      ...(signal ? { signal } : {}),
    }),
  listDocs: () => requestJson("/api/docs"),
  getDoc: (slug) => requestJson(`/api/docs/${encodeURIComponent(slug)}`),
  history: (limit = 30) => requestJson(`/history?limit=${limit}`),
  run: (payload, { signal } = {}) =>
    requestJson("/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      ...(signal ? { signal } : {}),
    }),
  preflight: (payload, { signal } = {}) =>
    requestJson("/preflight", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      ...(signal ? { signal } : {}),
    }),
  compareRouting: (payload, { signal } = {}) =>
    requestJson("/compare-routing", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      ...(signal ? { signal } : {}),
    }),
};

export function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}
