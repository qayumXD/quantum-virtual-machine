// web/js/api.js — Zero-dependency FastAPI client with structured line/col parse diagnostics

const LOOPBACK_HOSTS = new Set(["localhost", "127.0.0.1"]); // CSP connect-src cannot express IPv6 literals

/**
 * Accept a `?api=` override only for a local server (loopback) or this page's own origin.
 * A crafted link can otherwise point the Workbench at someone else's server, which would
 * receive every circuit you run and could show forged results (audit M11).
 */
export function isAllowedApiOverride(value, pageOrigin) {
  let url;
  try {
    url = new URL(value);
  } catch {
    return false;
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") return false;
  if (url.username || url.password) return false;
  return LOOPBACK_HOSTS.has(url.hostname) || url.origin === pageOrigin;
}

export function resolveApiBase() {
  const params = new URLSearchParams(window.location.search);
  const override = params.get("api");
  if (override) {
    if (isAllowedApiOverride(override, window.location.origin)) return override.replace(/\/$/, "");
    console.warn(`Ignoring ?api=${override}: only local (localhost / 127.0.0.1) or same-origin API servers are allowed.`);
  }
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
    const offlineErr = new Error(`Cannot reach QVM API (${API_BASE}). Verify the server is running.`);
    offlineErr.isNetwork = true;
    throw offlineErr;
  }
  let data = null;
  try {
    data = await res.json();
  } catch {
    data = { detail: `HTTP ${res.status} ${res.statusText}` };
  }
  if (!res.ok) {
    const detailText =
      typeof data?.detail === "string"
        ? data.detail
        : Array.isArray(data?.detail)
          ? data.detail
              .map((d) => `${(d.loc || []).filter((x) => x !== "body").join(".") || "input"}: ${d.msg}`)
              .join("; ")
          : JSON.stringify(data?.detail || `Request failed (${res.status})`);
    const err = new Error(detailText);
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
  inspect: (payload, { signal } = {}) =>
    requestJson("/inspect", {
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
