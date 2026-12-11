import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import ErrorLine from "../components/ErrorLine.jsx";
import { MiniStamp } from "../components/Stamp.jsx";
import { dayLabel, marginTime, rs, walletName } from "../format.js";
import { T, ts, useLang } from "../i18n.jsx";
import { ConfirmKacha } from "./PaymentsInbox.jsx";

/* Owner home (docs/DESIGN.md "Owner screens"): huge Pakka / Kacha, then the chase list as ledger lines.
 * One API call (GET /dashboard) every 30 s. No AI. */

/** Direction of lines made of several translated pieces: in Urdu the pieces must flow right-to-left. */
const useDir = () => (useLang() === "ur" ? "rtl" : "ltr");

function Margin({ iso }) {
  const { time, date } = marginTime(iso);
  return (
    <div className="margin num">
      <span>{time}</span>
      {date && <small>{date}</small>}
    </div>
  );
}

function ReasonText({ reason }) {
  if (!reason) return null;
  if (reason.code === "other") return <span className="meta reason-text" dir="auto">“{reason.text}”</span>;
  return <T k={`reason_${reason.code}`} className="meta reason-text" />;
}

function Decide({ checkId, onDone }) {
  const [busy, setBusy] = useState(false);
  async function decide(decision) {
    setBusy(true);
    try {
      await api.decide(checkId, decision);
    } catch {
      /* 409 = already decided elsewhere; the refresh below shows the truth */
    } finally {
      setBusy(false);
      onDone();
    }
  }
  return (
    <div className="row-actions">
      <button type="button" className="primary" disabled={busy} onClick={() => decide("confirm")}><T k="confirmBtn" /></button>
      <button type="button" disabled={busy} onClick={() => decide("reject")}><T k="rejectBtn" /></button>
    </div>
  );
}

const TONES = ["polite", "firm"];
const LANG_IDS = [["roman", "Roman"], ["urdu", "اردو"], ["english", "English"]];

/** Feature 8: draft -> owner edits -> approve -> WhatsApp link (owner presses Send). Nothing is sent by the app. */
function ReminderBox({ item, onChange }) {
  const lang = useLang();
  const dir = useDir();
  const ref = item.ref;
  const [open, setOpen] = useState(false);
  const [tone, setTone] = useState("polite");
  const [rlang, setRlang] = useState("roman");
  const [stage, setStage] = useState("pick"); // pick | drafting | edit | approved
  const [draft, setDraft] = useState(null);
  const [text, setText] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [copied, setCopied] = useState(false);
  const rem = item.reminder || { reminded_today: false, history: [] };

  const history = rem.history.length > 0 && (
    <ul className="remind-hist">
      {rem.history.map((h) => (
        <li key={h.approved_at}><T k="remindHist" className="meta" vars={{ day: dayLabel(h.day), tone: ts(`tone_${h.tone}`, lang) }} /></li>
      ))}
    </ul>
  );

  async function makeDraft() {
    setStage("drafting");
    setError(null);
    try {
      const d = await api.reminderDraft(ref.check_id, tone, rlang);
      setDraft(d);
      setText(d.text);
      setStage("edit");
    } catch (e) {
      setStage("pick");
      if (e.status === 409) onChange(); // already reminded / paid meanwhile: the refresh shows the truth
      else setError({ key: "remindErr_generic" });
    }
  }

  async function approve() {
    setError(null);
    try {
      setResult(await api.reminderApprove(draft.reminder_id, text.trim()));
      setStage("approved");
    } catch (e) {
      const why = e.body?.reason;
      setError(e.status === 422 && ts(`remindErr_${why}`, lang) !== `remindErr_${why}`
        ? { key: `remindErr_${why}`, vars: { a: rs(draft.amount) } } : { key: "remindErr_generic" });
    }
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(result.text);
    } catch {
      const ta = document.getElementById("remind-final");
      ta?.select();
      document.execCommand?.("copy");
    }
    setCopied(true);
    api.reminderOpened(draft.reminder_id, "copy").catch(() => {});
  }

  if (stage === "approved" && result) {
    return (
      <div className="remind-panel" dir={dir}>
        <textarea id="remind-final" readOnly rows={4} dir="auto" value={result.text} />
        {result.link ? (
          <>
            <T k="remindTo" as="p" className="meta" vars={{ p: result.phone_masked }} />
            <a className="whatsapp-btn" href={result.link} target="_blank" rel="noopener noreferrer"
              onClick={() => api.reminderOpened(draft.reminder_id, "whatsapp").catch(() => {})}>
              <T k="remindOpenWa" />
            </a>
            <T k="remindSendYourself" as="p" className="meta" />
          </>
        ) : (
          <>
            <T k="remindNoPhone" as="p" className="meta" />
            <button type="button" className="primary" onClick={copy}><T k={copied ? "remindCopied" : "remindCopy"} /></button>
          </>
        )}
      </div>
    );
  }
  if (rem.reminded_today) {
    return <>{history}<T k="remindedToday" as="p" className="ok status-line" /></>;
  }
  if (!open) {
    return (
      <>
        {history}
        <div className="row-actions">
          <button type="button" onClick={() => setOpen(true)}><T k="remindBtn" /></button>
        </div>
      </>
    );
  }
  return (
    <div className="remind-panel" dir={dir}>
      {ref.phone_masked
        ? <T k="remindTo" as="p" className="meta" vars={{ p: ref.phone_masked }} />
        : <T k="remindNoPhone" as="p" className="meta" />}
      {stage !== "edit" && (
        <>
          <T k="remindTone" as="p" className="meta" />
          <div className="chips" role="group">
            {TONES.map((t) => (
              <button key={t} type="button" aria-pressed={tone === t} onClick={() => setTone(t)}><T k={`tone_${t}`} /></button>
            ))}
          </div>
          <T k="language" as="p" className="meta" />
          <div className="chips" role="group">
            {LANG_IDS.map(([id, label]) => (
              <button key={id} type="button" aria-pressed={rlang === id} onClick={() => setRlang(id)}>{label}</button>
            ))}
          </div>
          <button type="button" className="primary" disabled={stage === "drafting"} onClick={makeDraft}>
            <T k={stage === "drafting" ? "remindDrafting" : "remindMake"} />
          </button>
        </>
      )}
      {stage === "edit" && (
        <>
          <T k="remindEditLabel" as="label" htmlFor="remind-text" />
          <textarea id="remind-text" rows={5} maxLength={400} dir="auto" value={text}
            onChange={(e) => setText(e.target.value)} />
          <T k="remindNote" as="p" className="meta" />
          <div className="row-actions">
            <button type="button" className="primary" disabled={!text.trim()} onClick={approve}><T k="remindApprove" /></button>
            <button type="button" onClick={() => { setStage("pick"); setError(null); }}><T k="remindRedo" /></button>
          </div>
        </>
      )}
      {error && <T k={error.key} vars={error.vars} as="p" className="stop" role="alert" />}
      <button type="button" className="quiet" onClick={() => { setOpen(false); setStage("pick"); setError(null); }}>
        <T k="cancel" />
      </button>
    </div>
  );
}

function ChaseRow({ item, onChange }) {
  const r = item.ref;
  const dir = useDir();
  const money = <div className="amount num kacha">{rs(item.amount)}</div>;
  let body;
  if (item.kind === "pending_payment") {
    body = (
      <>
        <T k="chasePending" as="p" className="meta" vars={{ who: r.sender_name || walletName(r.wallet) }} />
        {r.confirm_id && <ConfirmKacha id={r.confirm_id} onDone={onChange} />}
      </>
    );
  } else if (item.kind === "probable_awaiting") {
    body = (
      <>
        <T k="chaseProbable" as="p" className="meta" vars={{ name: r.helper_name }} />
        <Decide checkId={r.check_id} onDone={onChange} />
      </>
    );
  } else {
    body = (
      <>
        <p className="meta" dir={dir}>
          <T k="alertBy" vars={{ name: r.helper_name }} /> · <ReasonText reason={r.reason} />
        </p>
        <T k="stillMissing" as="p" className="stop status-line" />
        {r.phone_masked && <T k="remindTo" as="p" className="meta num" vars={{ p: r.phone_masked }} />}
        <ReminderBox item={item} onChange={onChange} />
      </>
    );
  }
  return (
    <li className="ledger-row">
      <Margin iso={item.at} />
      <div className="entry">
        <div className="entry-row">
          {money}
          {item.kind !== "pending_payment" && <MiniStamp verdict={r.verdict} />}
        </div>
        {body}
        {(r.sample) && <span className="sample-tag meta">SAMPLE</span>}
      </div>
    </li>
  );
}

const KINDS = ["pending_payment", "released_unpaid", "probable_awaiting"];

export default function HisaabPage({ onOpenStaff }) {
  const lang = useLang();
  const dir = useDir();
  const [d, setD] = useState(null);
  const [failed, setFailed] = useState(false);

  const load = useCallback(async () => {
    try {
      setD(await api.dashboard());
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, []);

  useEffect(() => {
    load();
    const id = setInterval(load, 30_000);
    return () => clearInterval(id);
  }, [load]);

  if (!d) return failed ? <ErrorLine onRetry={load} /> : <T k="loading" as="p" className="meta" role="status" />;
  const empty = d.chase.length === 0 && d.older.length === 0;
  const by = d.totals.kacha_by_kind;
  return (
    <>
      {failed && <ErrorLine onRetry={load} />}{/* the numbers below are the last good ones */}
      {d.alerts_unseen > 0 && (
        <button type="button" className="alert-line" dir={dir} onClick={onOpenStaff}>
          <span aria-hidden="true">🔔 </span><T k="alertLine" vars={{ n: d.alerts_unseen }} />
        </button>
      )}
      <div className="totals big" aria-live="polite">
        <div className="total ok">
          <T k="pakkaTotal" className="total-label" />
          <span className="total-amount num">{rs(d.totals.pakka)}</span>
        </div>
        <div className="total kacha">
          <T k="kachaTotal" className="total-label" />
          <span className="total-amount num">{rs(d.totals.kacha)}</span>
          {KINDS.some((k) => by[k]) && (
            <ul className="kind-list" dir={dir}>
              {KINDS.filter((k) => by[k]).map((k) => (
                <li key={k}><T k={`kind_${k}`} /> <span className="num">{rs(by[k])}</span></li>
              ))}
            </ul>
          )}
        </div>
      </div>
      <T k="kachaHint" as="p" className="meta" />

      {empty && <T k="allPakka" as="p" className="all-pakka" role="status" />}
      {d.chase.length > 0 && (
        <section className="recon-block" aria-label={ts("chaseTitle", lang)}>
          <T k="chaseTitle" as="h2" className="section-title" />
          <ul className="ledger">
            {d.chase.map((i) => <ChaseRow key={i.key} item={i} onChange={load} />)}
          </ul>
        </section>
      )}
      {d.older.length > 0 && (
        <section className="recon-block" aria-label={ts("olderTitle", lang)}>
          <T k="olderTitle" as="h2" className="section-title" />
          <ul className="ledger">
            {d.older.map((i) => <ChaseRow key={i.key} item={i} onChange={load} />)}
          </ul>
        </section>
      )}
    </>
  );
}
