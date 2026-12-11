/* Per-verdict look + feedback (docs/DESIGN.md). Color is never the only signal: icon + word always. */
export const VERDICTS = {
  PAKKA: { tone: "ok", icon: "✓", stamp: "stampPakka", sound: [[660, 0, 0.12, "sine"], [990, 0.13, 0.22, "sine"]], vibrate: [80] },
  AMOUNT_MISMATCH: { tone: "stop", icon: "⚠", stamp: "stampRuko", sound: [[330, 0, 0.14, "square"], [220, 0.18, 0.22, "square"]], vibrate: [200, 100, 200] },
  ALREADY_USED: { tone: "stop", icon: "⚠", stamp: "stampRuko", sound: [[260, 0, 0.08, "square"], [260, 0.13, 0.08, "square"], [260, 0.26, 0.08, "square"]], vibrate: [100, 60, 100, 60, 100] },
  NOT_YET: { tone: "wait", icon: "⏳", stamp: "stampIntezar", sound: [[520, 0, 0.18, "triangle"]], vibrate: [60, 120, 60] },
  NOT_FOUND: { tone: "stop", icon: "✕", stamp: "stampRuko", sound: [[180, 0, 0.5, "sawtooth"]], vibrate: [400] },
  PROBABLE: { tone: "wait", icon: "?", stamp: "stampIntezar", sound: [[440, 0, 0.12, "triangle"], [554, 0.14, 0.16, "triangle"]], vibrate: [60, 60, 60] },
  NOT_PAYMENT: { tone: "wait", icon: "?", stamp: null, sound: [[392, 0, 0.1, "triangle"]], vibrate: [40] },
};

let ctx = null;

/** Call inside a tap handler so mobile browsers allow audio later. */
export function unlockAudio() {
  try {
    ctx = ctx || new (window.AudioContext || window.webkitAudioContext)();
    if (ctx.state === "suspended") ctx.resume();
  } catch {
    ctx = null;
  }
}

export function feedback(verdict) {
  const v = VERDICTS[verdict];
  if (!v) return;
  if (navigator.vibrate) navigator.vibrate(v.vibrate);
  if (!ctx) return;
  const t0 = ctx.currentTime + 0.02;
  for (const [freq, start, dur, type] of v.sound) {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.value = freq;
    gain.gain.setValueAtTime(0.0001, t0 + start);
    gain.gain.exponentialRampToValueAtTime(0.25, t0 + start + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, t0 + start + dur);
    osc.connect(gain).connect(ctx.destination);
    osc.start(t0 + start);
    osc.stop(t0 + start + dur + 0.02);
  }
}
