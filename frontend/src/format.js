const TZ = "Asia/Karachi";

/** "Rs 2,500" */
export function rs(amount) {
  return "Rs " + Number(amount || 0).toLocaleString("en-US", { maximumFractionDigits: 0 });
}

function dayKey(d) {
  return d.toLocaleDateString("en-CA", { timeZone: TZ });
}

/** Margin label: "14:32" today, "10 Dec" + time otherwise. */
export function marginTime(iso) {
  const d = new Date(iso);
  const time = d.toLocaleTimeString("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit" });
  if (dayKey(d) === dayKey(new Date())) return { time, date: null };
  const date = d.toLocaleDateString("en-GB", { timeZone: TZ, day: "numeric", month: "short" });
  return { time, date };
}

const WALLETS = { jazzcash: "JazzCash", easypaisa: "Easypaisa", nayapay: "NayaPay", sadapay: "SadaPay", raast: "RAAST", bank: "Bank" };
export function walletName(w) {
  return WALLETS[w] || "Wallet";
}

/** Business day (YYYY-MM-DD) a moment belongs to: the day starts at startHour:00 Pakistan time. */
export function businessDate(startHour = 4, moment = new Date()) {
  const shifted = new Date(moment.getTime() + (5 - startHour) * 3600_000); // PKT = UTC+5, no DST
  return shifted.toISOString().slice(0, 10);
}

export function addDays(ymd, n) {
  const d = new Date(`${ymd}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

/** "Fri 11 Dec" for a YYYY-MM-DD business date. */
export function dayLabel(ymd) {
  return new Date(`${ymd}T12:00:00Z`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
}

/** "11 Dec, 14:32" in Pakistan time. */
export function dateTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  const date = d.toLocaleDateString("en-GB", { timeZone: TZ, day: "numeric", month: "short" });
  const time = d.toLocaleTimeString("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit" });
  return `${date}, ${time}`;
}

/** Downscale to ~1280px JPEG for slow data; returns a Blob for presigned upload. */
export async function shrinkToBlob(file, maxSide = 1280, quality = 0.8) {
  const { base64 } = await shrinkImage(file, maxSide, quality);
  const bin = atob(base64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return new Blob([bytes], { type: "image/jpeg" });
}

/** Downscale a photo to keep uploads small on slow data. Returns { base64, type }. */
export async function shrinkImage(file, maxSide = 1600, quality = 0.85) {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise((resolve, reject) => {
      const i = new Image();
      i.onload = () => resolve(i);
      i.onerror = () => reject(new Error("image"));
      i.src = url;
    });
    const scale = Math.min(1, maxSide / Math.max(img.naturalWidth, img.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(img.naturalWidth * scale);
    canvas.height = Math.round(img.naturalHeight * scale);
    canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
    const dataUrl = canvas.toDataURL("image/jpeg", quality);
    return { base64: dataUrl.split(",")[1], type: "image/jpeg" };
  } finally {
    URL.revokeObjectURL(url);
  }
}

/** Pakistani mobile -> "923001234567", or null. Mirrors backend/paisa/phone.py (server re-validates). */
export function normalisePkMobile(text) {
  let d = String(text || "").replace(/[\s\-().]/g, "");
  if (d.startsWith("+")) d = d.slice(1);
  if (!/^[0-9]+$/.test(d)) return null;
  if (d.startsWith("0092")) d = d.slice(4);
  else if (d.startsWith("92")) d = d.slice(2);
  else if (d.startsWith("0")) d = d.slice(1);
  return /^3[0-4][0-9]{8}$/.test(d) ? `92${d}` : null;
}
