import { getSession, toLogin } from "./session.js";

const BASE = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");

async function request(path, options = {}) {
  const session = getSession();
  const res = await fetch(BASE + path, {
    ...options,
    headers: {
      "content-type": "application/json",
      ...(session ? { authorization: `Bearer ${session.token}` } : {}),
      ...(options.headers || {}),
    },
  });
  const body = await res.json().catch(() => ({}));
  if (res.status === 401 && !path.startsWith("/auth/")) {
    toLogin(window.location.pathname); // token expired or revoked
  }
  if (!res.ok) {
    const err = new Error(body.error || `HTTP ${res.status}`);
    err.status = res.status;
    err.body = body;
    throw err;
  }
  return body;
}

const post = (path, body) => request(path, { method: "POST", body: JSON.stringify(body ?? {}) });

async function uploadToS3({ url, fields }, blob) {
  const form = new FormData();
  Object.entries(fields).forEach(([k, v]) => form.append(k, v));
  form.append("file", blob);
  const res = await fetch(url, { method: "POST", body: form });
  if (!res.ok) throw new Error(`upload ${res.status}`);
}

export const api = {
  // auth
  users: () => request("/auth/users"),
  login: (user_id, pin) => post("/auth/login", { user_id, pin }),
  // owner: payments
  payments: () => request("/payments"),
  health: () => request("/feed/health"),
  paste: (text) => post("/sms/paste", { text }),
  importHistory: (image_base64, media_type) => post("/payments/import-history", { image_base64, media_type }),
  confirmPayment: (id) => post(`/payments/${encodeURIComponent(id)}/confirm`),
  // helper (and owner): checks
  /** Upload a JPEG blob via presigned POST, then run the Pakka Check. */
  checkScreenshot: async (blob, onStage) => {
    onStage?.("uploading");
    const target = await post("/checks/upload-url");
    await uploadToS3(target, blob);
    onStage?.("checking");
    return post("/checks", { s3_key: target.s3_key });
  },
  getCheck: (id) => request(`/checks/${encodeURIComponent(id)}`),
  todayChecks: () => request("/checks"),
  release: (id, reason, text, customer_phone) =>
    post(`/checks/${encodeURIComponent(id)}/release`, { reason, text, customer_phone: customer_phone || undefined }),
  // owner: staff
  decide: (id, decision) => post(`/checks/${encodeURIComponent(id)}/decision`, { decision }),
  alerts: () => request("/alerts"),
  alertsSeen: () => post("/alerts/seen"),
  sampleData: () => request("/admin/sample-data"),
  resetSample: () => post("/admin/sample-data/reset", { confirm: "RESET" }),
};

// Step 5 (owner)
api.reconciliation = (date) => request(`/reconciliation?date=${encodeURIComponent(date)}`);
api.auditVerify = () => request("/audit/verify");
api.audit = (date, helper) =>
  request(`/audit?date=${encodeURIComponent(date)}${helper ? `&helper=${encodeURIComponent(helper)}` : ""}`);
api.checksOn = (day) => request(`/checks?day=${encodeURIComponent(day)}`);

// Step 6 (owner)
api.dashboard = () => request("/dashboard");

// Step 7 (owner): approved reminders. The app never sends anything; it only makes a WhatsApp link.
api.reminderDraft = (item_id, tone, lang) => post("/reminders/draft", { item_id, tone, lang });
api.reminderApprove = (id, text) => post(`/reminders/${encodeURIComponent(id)}/approve`, { text });
api.reminderOpened = (id, via) => post(`/reminders/${encodeURIComponent(id)}/opened`, { via });
