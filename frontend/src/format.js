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

export function walletName(w) {
  return w === "jazzcash" ? "JazzCash" : w === "easypaisa" ? "Easypaisa" : "Wallet";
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
