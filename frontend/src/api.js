/**
 * FlowSight REST & WebSocket API client.
 * Uses relative paths by default (proxied by Vite in dev), or VITE_API_URL if set.
 */

const API_BASE = (import.meta.env.VITE_API_URL || "").replace(/\/+$/, "");

export function getWebSocketUrl() {
  if (API_BASE) {
    const wsBase = API_BASE.replace(/^http/, "ws");
    return `${wsBase}/ws/dashboard`;
  }
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/ws/dashboard`;
}

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      detail = body.detail || JSON.stringify(body);
    } catch {
      // ignore non-JSON body
    }
    throw new Error(detail);
  }
  if (res.status === 204) return null;
  return res.json();
}

export const api = {
  getBeds: () => request("/api/beds"),
  createBed: (payload) =>
    request("/api/beds", { method: "POST", body: JSON.stringify(payload) }),
  updateBed: (idOrBedId, payload) =>
    request(`/api/beds/${encodeURIComponent(idOrBedId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteBed: (idOrBedId) =>
    request(`/api/beds/${encodeURIComponent(idOrBedId)}`, { method: "DELETE" }),
  getAlerts: (params = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request(`/api/alerts${suffix}`);
  },
  acknowledgeAlert: (alertId, acknowledgedBy = "Charge Nurse") =>
    request(`/api/alerts/${alertId}/acknowledge`, {
      method: "POST",
      body: JSON.stringify({ acknowledged_by: acknowledgedBy }),
    }),
  acknowledgeAllAlerts: (bedId = null, acknowledgedBy = "Charge Nurse") => {
    const suffix = bedId ? `?bed_id=${encodeURIComponent(bedId)}` : "";
    return request(`/api/alerts/acknowledge-all${suffix}`, {
      method: "POST",
      body: JSON.stringify({ acknowledged_by: acknowledgedBy }),
    });
  },
  getSettings: () => request("/api/settings"),
  updateSettings: (payload) =>
    request("/api/settings", { method: "PATCH", body: JSON.stringify(payload) }),
  calculateDrip: (payload) =>
    request("/api/calculator", { method: "POST", body: JSON.stringify(payload) }),
};
