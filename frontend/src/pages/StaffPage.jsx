import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { MiniStamp } from "../components/Stamp.jsx";
import { marginTime, rs } from "../format.js";
import { T, ts, useLang } from "../i18n.jsx";

function ReasonText({ reason }) {
  if (!reason) return null;
  if (reason.code === "other") return <span className="meta reason-text" dir="auto">“{reason.text}”</span>;
  return <T k={`reason_${reason.code}`} className="meta reason-text" />;
}

function AlertRow({ a }) {
  const { time, date } = marginTime(a.created_at);
  return (
    <li className="ledger-row">
      <div className="margin num">
        <span>{time}</span>
        {date && <small>{date}</small>}
      </div>
      <div className="entry">
        <div className="entry-row">
          <div className="amount num">{a.amount != null ? rs(a.amount) : "—"}</div>
          <MiniStamp verdict={a.current_verdict} />
        </div>
        <T k="alertBy" className="meta" vars={{ name: a.helper_name }} />
        {" · "}
        <ReasonText reason={a.reason} />
        <div>
          {a.paid_later ? <T k="paidLater" className="ok status-line" /> : <T k="stillMissing" className="stop status-line" />}
          {!a.seen && <T k="newMark" className="new-mark" />}
        </div>
      </div>
    </li>
  );
}

function CheckRow({ c, onDecided }) {
  const { time } = marginTime(c.created_at);
  const [busy, setBusy] = useState(false);
  const decided = c.detail?.decided_by_owner;
  async function decide(decision) {
    setBusy(true);
    try {
      onDecided(await api.decide(c.check_id, decision));
    } catch {
      onDecided(null);
    } finally {
      setBusy(false);
    }
  }
  return (
    <li className="ledger-row">
      <div className="margin num"><span>{time}</span></div>
      <div className="entry">
        <div className="entry-row">
          <div className="amount num">{c.extracted?.amount != null ? rs(c.extracted.amount) : "—"}</div>
          <MiniStamp verdict={c.verdict} />
        </div>
        <div className="meta">
          <span>{c.helper_name}</span>
          {c.detail?.actual_amount != null && c.verdict !== "PAKKA" && (
            <>{" · "}<T k="actualAmount" vars={{ y: rs(c.detail.actual_amount) }} /></>
          )}
          {c.released && <>{" · "}<T k="releasedMark" className="released-mark" /></>}
          {decided && <>{" · "}<T k={`decided_${decided}`} /></>}
          {c.sample && <span className="sample-tag"> SAMPLE</span>}
        </div>
        {c.verdict === "PROBABLE" && (
          <div className="row-actions">
            <T k="probableAsk" as="p" className="meta" />
            <button type="button" className="primary" disabled={busy} onClick={() => decide("confirm")}>
              <T k="confirmBtn" />
            </button>
            <button type="button" disabled={busy} onClick={() => decide("reject")}>
              <T k="rejectBtn" />
            </button>
          </div>
        )}
      </div>
    </li>
  );
}

function SampleReset() {
  const [counts, setCounts] = useState(null);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);
  const [failed, setFailed] = useState(false);

  const load = useCallback(() => api.sampleData().then(setCounts).catch(() => setCounts(null)), []);
  useEffect(() => {
    load();
  }, [load]);

  const total = counts ? counts.payments + counts.checks + counts.alerts : 0;
  async function reset() {
    setBusy(true);
    setFailed(false);
    try {
      const r = await api.resetSample();
      setDone(Object.values(r.deleted).reduce((a, b) => a + b, 0));
      setAsking(false);
      await load();
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="sample-box" aria-labelledby="sample-title">
      <T k="sampleTitle" as="h2" className="section-title" id="sample-title" />
      {counts && (total > 0
        ? <T k="sampleCounts" as="p" className="meta" vars={{ p: counts.payments, c: counts.checks, a: counts.alerts }} />
        : <T k="sampleNone" as="p" className="meta" />)}
      {done != null && <T k="sampleDone" as="p" className="ok" role="status" vars={{ n: done }} />}
      {failed && <T k="error" as="p" className="stop" role="alert" />}
      {!asking && (
        <button type="button" disabled={!total} onClick={() => { setAsking(true); setDone(null); }}>
          <T k="sampleReset" />
        </button>
      )}
      {asking && (
        <div className="row-actions" role="alertdialog" aria-labelledby="sample-sure">
          <T k="sampleSure" as="p" id="sample-sure" className="stop" />
          <button type="button" className="danger" disabled={busy} onClick={reset}><T k="sampleYes" /></button>
          <button type="button" className="quiet" disabled={busy} onClick={() => setAsking(false)}><T k="cancel" /></button>
        </div>
      )}
    </section>
  );
}

export default function StaffPage({ onAlertsSeen }) {
  const lang = useLang();
  const [alerts, setAlerts] = useState(null);
  const [checks, setChecks] = useState(null);
  const [helper, setHelper] = useState("");
  const [failed, setFailed] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [a, c] = await Promise.all([api.alerts(), api.todayChecks()]);
      setAlerts(a.alerts);
      setChecks(c.checks);
      setFailed(false);
      if (a.unseen) {
        await api.alertsSeen(); // "Naya" stays visible for this visit; badge clears
        onAlertsSeen?.();
      }
    } catch {
      setFailed(true);
    }
  }, [onAlertsSeen]);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 30_000);
    return () => clearInterval(id);
  }, [refresh]);

  const helpers = [...new Map((checks || []).map((c) => [c.helper_id, c.helper_name])).entries()];
  const shown = (checks || []).filter((c) => !helper || c.helper_id === helper);
  const onDecided = (updated) => {
    if (updated) setChecks((cs) => cs.map((c) => (c.check_id === updated.check_id ? { ...c, ...updated } : c)));
    refresh();
  };

  return (
    <>
      {failed && <T k="error" as="p" className="stop" role="alert" />}
      <section aria-labelledby="alerts-title">
        <T k="alertsTitle" as="h2" className="section-title" id="alerts-title" />
        {alerts && alerts.length === 0 && <T k="noAlerts" as="p" className="empty" />}
        {alerts && alerts.length > 0 && <ul className="ledger">{alerts.map((a) => <AlertRow key={a.alert_id} a={a} />)}</ul>}
      </section>

      <section aria-labelledby="checks-title">
        <T k="staffChecks" as="h2" className="section-title" id="checks-title" />
        {helpers.length > 1 && (
          <div className="chips" role="group" aria-label={ts("tabStaff", lang)}>
            <button type="button" aria-pressed={!helper} onClick={() => setHelper("")}><T k="allHelpers" /></button>
            {helpers.map(([id, name]) => (
              <button key={id} type="button" aria-pressed={helper === id} onClick={() => setHelper(id)}>{name}</button>
            ))}
          </div>
        )}
        {checks && shown.length === 0 && <T k="noChecks" as="p" className="empty" />}
        {shown.length > 0 && (
          <ul className="ledger">{shown.map((c) => <CheckRow key={c.check_id} c={c} onDecided={onDecided} />)}</ul>
        )}
      </section>

      <SampleReset />
    </>
  );
}
