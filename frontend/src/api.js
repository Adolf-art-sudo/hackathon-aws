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

async function uploadToS3({ url, fields }, blob) {
  const form = new FormData();
  Object.entries(fields).forEach(([k, v]) => form.append(k, v));
  form.append("file", blob);
  const res = await fetch(url, { method: "POST", body: form });
  if (!res.ok) throw new Error(`upload ${res.status}`);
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
  /** Helper: upload a JPEG blob via presigned POST, then run the Pakka Check. */
  checkScreenshot: async (blob, onStage) => {
    onStage?.("uploading");
    const target = await request("/checks/upload-url", { method: "POST", body: "{}" });
    await uploadToS3(target, blob);
    onStage?.("checking");
    return request("/checks", { method: "POST", body: JSON.stringify({ s3_key: target.s3_key }) });
  },
  getCheck: (id) => request(`/checks/${encodeURIComponent(id)}`),
  todayChecks: () => request("/checks"),
};
