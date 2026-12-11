import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import ErrorLine from "../components/ErrorLine.jsx";
import RetryBanner from "../components/RetryBanner.jsx";
import { LangToggle, storedLang } from "../components/LangToggle.jsx";
import { MiniStamp, Stamp } from "../components/Stamp.jsx";
import { dateTime, marginTime, normalisePkMobile, rs, shrinkToBlob } from "../format.js";
import { LangContext, T, ts, useLang } from "../i18n.jsx";
import { logout } from "../session.js";
import { feedback, unlockAudio, VERDICTS } from "../verdicts.js";

const WAITING = new Set(["NOT_YET", "NOT_FOUND", "PROBABLE"]);
const REASONS = ["rush", "regular", "owner_ok", "other"];

const POLL_MS = 15_000;
const RECHECK_TOTAL_S = 300;

function CountdownRing({ seconds }) {
  const r = 26;
  const c = 2 * Math.PI * r;
  const frac = Math.max(0, Math.min(1, seconds / RECHECK_TOTAL_S));
  const mm = Math.floor(seconds / 60);
  const ss = String(seconds % 60).padStart(2, "0");
  return (
    <div className="ring" role="timer" aria-live="off">
      <svg viewBox="0 0 64 64" width="64" height="64" aria-hidden="true">
        <circle cx="32" cy="32" r={r} className="ring-track" />
        <circle cx="32" cy="32" r={r} className="ring-left" strokeDasharray={c} strokeDashoffset={c * (1 - frac)}
          transform="rotate(-90 32 32)" />
      </svg>
      <span className="ring-text num">{mm}:{ss}</span>
      <T k="timeLeft" className="sr-only" />
    </div>
  );
}

// "Will be received" SMS seen, not credited yet: no fixed deadline, so no countdown ring (keeps polling).
const isPending = (check) => check?.verdict === "NOT_YET" && !!check.detail?.pending;

function VerdictLine({ check }) {
  const ex = check.extracted || {};
  const d = check.detail || {};
  const vars = {
    x: rs(ex.amount),
    y: rs(d.actual_amount),
    when: dateTime(d.used_at),
  };
  const tone = VERDICTS[check.verdict]?.tone || "wait";
  return (
    <p className={`verdict-line ${tone}`} role="status">
      {check.verdict === "NOT_PAYMENT" && <span aria-hidden="true" className="np-icon">? </span>}
      <T k={isPending(check) ? "NOT_YET_PENDING" : check.verdict} vars={vars} />
    </p>
  );
}

function Extracted({ check }) {
  if (check.verdict === "NOT_PAYMENT") return null;
  const ex = check.extracted || {};
  return (
    <T k="onScreenshot" as="p" className="extracted"
      vars={{ amount: ex.amount != null ? rs(ex.amount) : "—", txn: ex.txn_id || "—" }} />
  );
}

function CheckRow({ c }) {
  const { time } = marginTime(c.created_at);
  const amount = c.extracted?.amount;
  return (
    <li className="ledger-row">
      <div className="margin num"><span>{time}</span></div>
      <div className="entry entry-row">
        <div className="amount num">{amount != null ? rs(amount) : "—"}</div>
        <MiniStamp verdict={c.verdict} />
        {c.released && <T k="releasedMark" className="meta released-mark" />}
      </div>
    </li>
  );
}

/** Feature 4: "Customer ko jane diya" + a required reason. One-way; the server alerts the owner. */
function ReleasePanel({ check, onReleased }) {
  const lang = useLang();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState(null);
  const [text, setText] = useState("");
  const [phone, setPhone] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  if (check.released) {
    return (
      <>
        <T k="releasedLine" as="p" className="verdict-line released-line" role="status" />
        {check.customer_phone && <T k="remindTo" as="p" className="meta" vars={{ p: check.customer_phone }} />}
      </>
    );
  }
  if (!WAITING.has(check.verdict)) return null;
  if (!open) {
    return (
      <button type="button" className="release-btn" onClick={() => setOpen(true)}>
        <T k="releaseButton" />
      </button>
    );
  }
  const phoneBad = phone.trim() !== "" && !normalisePkMobile(phone);
  const ready = reason && (reason !== "other" || text.trim()) && !phoneBad;
  async function send(e) {
    e.preventDefault();
    if (!ready || busy) return;
    setBusy(true);
    setFailed(false);
    try {
      onReleased(await api.release(check.check_id, reason, reason === "other" ? text.trim() : undefined, phone.trim()));
    } catch (err) {
      if (err.status === 409 && err.body?.check) onReleased(err.body.check);
      else setFailed(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="release-sheet" onSubmit={send}>
      <fieldset>
        <T k="releaseTitle" as="legend" />
        {REASONS.map((r) => (
          <button key={r} type="button" className="reason" aria-pressed={reason === r} onClick={() => setReason(r)}>
            <T k={`reason_${r}`} />
          </button>
        ))}
      </fieldset>
      {reason === "other" && (
        <>
          <T k="reasonOtherLabel" as="label" htmlFor="reason-text" />
          <textarea id="reason-text" rows={2} maxLength={140} dir="auto" value={text}
            onChange={(e) => setText(e.target.value)} placeholder={ts("reasonOtherLabel", lang)} />
        </>
      )}
      <T k="phoneLabel" as="label" htmlFor="cust-phone" />
      <input id="cust-phone" type="tel" inputMode="tel" autoComplete="off" maxLength={20} dir="ltr"
        className="phone-input num" placeholder="03XX XXXXXXX" value={phone} aria-invalid={phoneBad}
        onChange={(e) => setPhone(e.target.value)} />
      {phoneBad && <T k="phoneBad" as="p" className="stop" role="alert" />}
      <T k="releaseNote" as="p" className="note" />
      {failed && <T k="error" as="p" className="stop" role="alert" />}
      <div className="sheet-actions">
        <button type="submit" className="primary" disabled={!ready || busy}><T k="releaseSend" /></button>
        <button type="button" className="quiet" onClick={() => setOpen(false)}><T k="cancel" /></button>
      </div>
    </form>
  );
}

export default function HelperScreen({ session }) {
  const [lang, setLangState] = useState(() => storedLang("pp.helper.lang", "roman"));
  const [stage, setStage] = useState(null); // uploading | checking | error | null
  const [check, setCheck] = useState(null);
  const [press, setPress] = useState(0);
  const [today, setToday] = useState([]);
  const [todayFailed, setTodayFailed] = useState(false);
  const [left, setLeft] = useState(0);
  const offset = useRef(0); // server clock - device clock (ms)
  const fileRef = useRef(null);

  const setLang = (l) => {
    localStorage.setItem("pp.helper.lang", l);
    setLangState(l);
  };
  useEffect(() => {
    document.documentElement.lang = lang === "ur" ? "ur" : "en";
  }, [lang]);

  const loadToday = useCallback(async () => {
    try {
      setToday((await api.todayChecks()).checks);
      setTodayFailed(false);
    } catch {
      setTodayFailed(true); // keep the last list, but say so
    }
  }, []);

  useEffect(() => {
    loadToday();
    const id = setInterval(loadToday, 60_000);
    return () => clearInterval(id);
  }, [loadToday]);

  const show = useCallback((c, announce) => {
    offset.current = new Date(c.server_now).getTime() - Date.now();
    setCheck(c);
    if (announce) {
      setPress((n) => n + 1);
      feedback(c.verdict);
    }
  }, []);

  // While NOT_YET: poll every 15 s and tick the countdown ring each second.
  useEffect(() => {
    if (check?.verdict !== "NOT_YET" || !check.recheck_until) return;
    const until = new Date(check.recheck_until).getTime();
    const tick = () => setLeft(Math.max(0, Math.round((until - (Date.now() + offset.current)) / 1000)));
    tick();
    const t = setInterval(tick, 1000);
    const poll = async () => {
      try {
        const next = await api.getCheck(check.check_id);
        if (next.verdict !== check.verdict) {
          show(next, true);
          loadToday();
        }
      } catch {
        /* retry on next tick */
      }
    };
    const p = setInterval(poll, POLL_MS);
    const final = setTimeout(poll, Math.max(0, until - (Date.now() + offset.current)) + 1500);
    return () => {
      clearInterval(t);
      clearInterval(p);
      clearTimeout(final);
    };
  }, [check, show, loadToday]);

  function pick() {
    unlockAudio(); // must happen inside the tap
    fileRef.current?.click();
  }

  async function onFile(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setStage("uploading");
    try {
      const blob = await shrinkToBlob(file);
      const c = await api.checkScreenshot(blob, setStage);
      setStage(null);
      show(c, true);
      loadToday();
    } catch {
      setStage("error");
    }
  }

  const busy = stage === "uploading" || stage === "checking";
  const stampVerdict = check && VERDICTS[check.verdict]?.stamp ? check.verdict : null;

  return (
    <LangContext.Provider value={lang}>
      <div className="helper">
        <header className="topbar">
          <h1 className="brand">{session?.name || ts("helperName", lang)}</h1>
          <LangToggle lang={lang} setLang={setLang} />
        </header>

        <RetryBanner />
        <main className="page helper-page">
          <section className="verdict-area" aria-live="polite">
            {busy && <T k={stage} as="p" className="stage" />}
            {stage === "error" && <T k="error" as="p" className="verdict-line stop" role="alert" />}
            {!busy && stage !== "error" && !check && <T k="idle" as="p" className="stage" />}
            {!busy && check && (
              <>
                {stampVerdict && <Stamp verdict={stampVerdict} pressKey={press} />}
                <VerdictLine check={check} />
                {check.verdict === "NOT_YET" && !isPending(check) && <CountdownRing seconds={left} />}
                <Extracted check={check} />
                <ReleasePanel key={check.check_id} check={check} onReleased={(c) => { setCheck(c); loadToday(); }} />
              </>
            )}
          </section>

          <T k="todayChecks" as="h2" className="section-title" />
          {todayFailed && <ErrorLine onRetry={loadToday} />}
          {today.length === 0 && !todayFailed ? (
            <T k="noChecks" as="p" className="empty" />
          ) : (
            <ul className="ledger">{today.map((c) => <CheckRow key={c.check_id} c={c} />)}</ul>
          )}
          <div className="whoami">
            <span>{session?.name}</span>
            <button type="button" className="quiet" onClick={logout}><T k="logout" /></button>
          </div>
        </main>

        <div className="shoot-bar">
          <input ref={fileRef} type="file" accept="image/*" hidden onChange={onFile} />
          <button type="button" className="shoot" onClick={pick} disabled={busy}>
            <T k="screenshotButton" />
          </button>
        </div>
      </div>
    </LangContext.Provider>
  );
}
