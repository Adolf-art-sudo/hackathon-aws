const BASE = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");

async function request(path, options = {}) {
  const res = await fetch(BASE + path, {
    ...options,
    headers: { "content-type": "application/json", ...(options.headers || {}) },
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(body.error || `HTTP ${res.status}`);
    err.status = res.status;
    throw err;
  }
  return body;
}

export const api = {
  payments: () => request("/payments"),
  health: () => request("/feed/health"),
  paste: (text) => request("/sms/paste", { method: "POST", body: JSON.stringify({ text }) }),
  importHistory: (image_base64, media_type) =>
    request("/payments/import-history", {
      method: "POST",
      body: JSON.stringify({ image_base64, media_type }),
    }),
};
