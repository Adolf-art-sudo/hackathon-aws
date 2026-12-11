import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { LangToggle, storedLang } from "../components/LangToggle.jsx";
import { MiniStamp, Stamp } from "../components/Stamp.jsx";
import { dateTime, marginTime, rs, shrinkToBlob } from "../format.js";
import { LangContext, T } from "../i18n.jsx";
import { feedback, unlockAudio, VERDICTS } from "../verdicts.js";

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
      <T k={check.verdict} vars={vars} />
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
      </div>
    </li>
  );
}

export default function HelperScreen() {
  const [lang, setLangState] = useState(() => storedLang("pp.helper.lang", "roman"));
  const [stage, setStage] = useState(null); // uploading | checking | error | null
  const [check, setCheck] = useState(null);
  const [press, setPress] = useState(0);
  const [today, setToday] = useState([]);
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
    } catch {
      /* keep last list on flaky data */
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
          <T k="helperName" as="h1" className="brand" />
          <LangToggle lang={lang} setLang={setLang} />
        </header>

        <main className="page helper-page">
          <section className="verdict-area" aria-live="polite">
            {busy && <T k={stage} as="p" className="stage" />}
            {stage === "error" && <T k="error" as="p" className="verdict-line stop" role="alert" />}
            {!busy && stage !== "error" && !check && <T k="idle" as="p" className="stage" />}
            {!busy && check && (
              <>
                {stampVerdict && <Stamp verdict={stampVerdict} pressKey={press} />}
                <VerdictLine check={check} />
                {check.verdict === "NOT_YET" && <CountdownRing seconds={left} />}
                <Extracted check={check} />
              </>
            )}
          </section>

          <T k="todayChecks" as="h2" className="section-title" />
          {today.length === 0 ? (
            <T k="noChecks" as="p" className="empty" />
          ) : (
            <ul className="ledger">{today.map((c) => <CheckRow key={c.check_id} c={c} />)}</ul>
          )}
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
