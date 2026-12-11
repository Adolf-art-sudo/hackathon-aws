import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import ErrorLine from "../components/ErrorLine.jsx";
import { MiniStamp } from "../components/Stamp.jsx";
import { addDays, businessDate, dateTime, dayLabel, marginTime, rs, walletName } from "../format.js";
import { T, ts, useLang } from "../i18n.jsx";

/* Staff tab (owner): day picker -> the day's hisaab (facts only, per helper) or the audit timeline.
 * Layout per docs/DESIGN.md: ledger lines, red margin with the time, stamps as the only bold element. */

function ReasonText({ reason }) {
  if (!reason) return null;
  if (reason.code === "other") return <span className="meta reason-text" dir="auto">“{reason.text}”</span>;
  return <T k={`reason_${reason.code}`} className="meta reason-text" />;
}

function Margin({ iso }) {
  const { time, date } = marginTime(iso);
  return (
    <div className="margin num">
      <span>{time}</span>
      {date && <small>{date}</small>}
    </div>
  );
}

function AlertRow({ a, onOpenDay }) {
  if (a.kind === "daily") {
    return (
      <li className="ledger-row">
        <Margin iso={a.created_at} />
        <div className="entry entry-row">
          <T k="dailyAlert" className="meta" vars={{ d: dayLabel(a.date) }} />
          {!a.seen && <T k="newMark" className="new-mark" />}
          <button type="button" onClick={() => onOpenDay(a.date)}><T k="openDay" /></button>
        </div>
      </li>
    );
  }
  return (
    <li className="ledger-row">
      <Margin iso={a.created_at} />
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
  const [busy, setBusy] = useState(false);
  const decided = c.detail?.decided_by_owner;
  async function decide(decision) {
    setBusy(true);
    try {
      await api.decide(c.check_id, decision);
    } finally {
      setBusy(false);
      onDecided();
    }
  }
  return (
    <li className="ledger-row">
      <Margin iso={c.created_at} />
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

function PaymentRow({ p }) {
  const meta = [p.sender_name, p.sender_handle, walletName(p.wallet), p.txn_ref].filter(Boolean).join(" · ");
  return (
    <li className="ledger-row">
      <Margin iso={p.received_at} />
      <div className="entry">
        <div className={`amount num${p.status === "incoming_pending" ? " kacha" : ""}`}>{rs(p.amount)}</div>
        <div className="meta num">{meta}{p.sample && <span className="sample-tag"> SAMPLE</span>}</div>
      </div>
    </li>
  );
}

function ReleaseRow({ r }) {
  return (
    <li className={`ledger-row ${r.paid_later ? "" : "unpaid"}`}>
      <Margin iso={r.released_at || r.created_at} />
      <div className="entry">
        <div className="entry-row">
          <div className="amount num">{rs(r.amount)}</div>
          <MiniStamp verdict={r.current_verdict} />
        </div>
        <ReasonText reason={r.reason} />
        <div>{r.paid_later ? <T k="paidLater" className="ok status-line" /> : <T k="stillMissing" className="stop status-line" />}</div>
      </div>
    </li>
  );
}

function List({ title, hint, items, render, empty = "noneLine" }) {
  return (
    <section className="recon-block">
      <T k={title} as="h3" className="block-title" />
      {hint && <T k={hint} as="p" className="meta" />}
      {items.length ? <ul className="ledger">{items.map(render)}</ul> : <T k={empty} as="p" className="meta none" />}
    </section>
  );
}

/** A line made of several translated pieces: in Urdu the pieces themselves must flow right-to-left. */
function Line({ className, children, ...rest }) {
  const ur = useLang() === "ur";
  return <p className={className} dir={ur ? "rtl" : "ltr"} {...rest}>{children}</p>;
}

function HelperBlock({ h }) {
  const unpaid = h.releases.filter((r) => !r.paid_later);
  const later = h.releases.filter((r) => r.paid_later);
  return (
    <section className="helper-block" aria-label={h.helper_name}>
      <h3 className="helper-title">{h.helper_name}</h3>
      <T k="helperSummary" as="p" className="summary" vars={{ c: h.checks, p: h.pakka_count, t: rs(h.pakka_total) }} />
      {(h.amount_mismatch > 0 || h.already_used > 0) && (
        <Line className="summary stop">
          {h.amount_mismatch > 0 && <T k="mismatchCount" vars={{ n: h.amount_mismatch }} />}
          {h.amount_mismatch > 0 && h.already_used > 0 && " · "}
          {h.already_used > 0 && <T k="usedCount" vars={{ n: h.already_used }} />}
        </Line>
      )}
      {h.releases.length > 0 && (
        <>
          <T k="releasesTitle" as="h4" className="block-title" />
          <ul className="ledger">{[...unpaid, ...later].map((r) => <ReleaseRow key={r.check_id} r={r} />)}</ul>
        </>
      )}
    </section>
  );
}

function AuditLine({ verify }) {
  if (!verify) return null;
  return (
    <Line className={`audit-line ${verify.ok ? "ok" : "stop"}`} role="status">
      {verify.ok ? <T k="auditOk" /> : <T k="auditBroken" vars={{ n: verify.broken_at }} />}
      {verify.unchained > 0 && <> <T k="auditOld" className="meta" vars={{ n: verify.unchained }} /></>}
    </Line>
  );
}

function Hisaab({ day, onDecided }) {
  const [r, setR] = useState(null);
  const [failed, setFailed] = useState(false);
  const [checks, setChecks] = useState(null);
  const load = useCallback(async () => {
    try {
      setR(await api.reconciliation(day));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [day]);
  useEffect(() => {
    setR(null);
    setChecks(null);
    load();
  }, [load]);
  const decided = () => {
    load();
    onDecided?.();
  };
  if (failed) return <ErrorLine onRetry={load} />;
  if (!r) return <T k="loading" as="p" className="meta" role="status" />;
  return (
    <>
      <div className="totals">
        <div className="total ok">
          <T k="pakkaTotal" className="total-label" />
          <span className="total-amount num">{rs(r.totals.pakka)}</span>
        </div>
        <div className="total kacha">
          <T k="kachaTotal" className="total-label" />
          <span className="total-amount num">{rs(r.totals.kacha)}</span>
        </div>
      </div>
      <T k="kachaHint" as="p" className="meta" />

      {r.helpers.map((h) => <HelperBlock key={h.helper_id} h={h} />)}

      <List title="probableTitle" items={r.probable_awaiting}
        render={(c) => <CheckRow key={c.check_id} c={c} onDecided={decided} />} />
      <List title="noCheckTitle" hint="noCheckHint" items={r.payments_without_check}
        render={(p) => <PaymentRow key={p.txn_ref + p.received_at} p={p} />} />
      <List title="pendingTitle" items={r.pending_payments}
        render={(p) => <PaymentRow key={p.txn_ref + p.received_at} p={p} />} />

      <details className="recon-block" onToggle={(e) => e.target.open && !checks &&
        api.checksOn(day).then((x) => setChecks(x.checks)).catch(() => setChecks([]))}>
        <summary><T k="allChecks" /></summary>
        {checks && (checks.length
          ? <ul className="ledger">{checks.map((c) => <CheckRow key={c.check_id} c={c} onDecided={decided} />)}</ul>
          : <T k="noChecks" as="p" className="meta" />)}
      </details>
      <p className="meta window-line">
        <T k="dayWindow" vars={{ a: dateTime(r.window.start), b: dateTime(r.window.end) }} />
      </p>
    </>
  );
}

function Audit({ day, people }) {
  const lang = useLang();
  const [who, setWho] = useState("");
  const [entries, setEntries] = useState(null);
  const [failed, setFailed] = useState(false);
  const load = useCallback(() => {
    setEntries(null);
    setFailed(false);
    api.audit(day, who).then((r) => setEntries(r.entries)).catch(() => setFailed(true));
  }, [day, who]);
  useEffect(load, [load]);
  const name = (id) => people[id] || id;
  return (
    <section aria-label={ts("viewAudit", lang)}>
      <div className="chips" role="group">
        <button type="button" aria-pressed={!who} onClick={() => setWho("")}><T k="everyone" /></button>
        {Object.entries(people).map(([id, n]) => (
          <button key={id} type="button" aria-pressed={who === id} onClick={() => setWho(id)}>{n}</button>
        ))}
      </div>
      {!entries && !failed && <T k="loading" as="p" className="meta" role="status" />}
      {failed && <ErrorLine onRetry={load} />}
      {entries && entries.length === 0 && <T k="noAudit" as="p" className="empty" />}
      {entries && entries.length > 0 && (
        <ul className="ledger">
          {entries.map((e, i) => {
            const d = e.details || {};
            const verdict = d.verdict || d.to || d.result;
            return (
              <li key={`${e.ts}-${i}`} className="ledger-row">
                <Margin iso={e.ts} />
                <div className="entry">
                  <div className="entry-row">
                    <span>{name(e.actor)}</span>
                    {verdict && <MiniStamp verdict={verdict} />}
                  </div>
                  <div className="meta">
                    {ts(`ev_${e.event}`, lang) !== `ev_${e.event}` ? <T k={`ev_${e.event}`} /> : <span>{e.event}</span>}
                    {d.amount != null && <span className="num"> · {rs(d.amount)}</span>}
                    {d.reason && <> · <ReasonText reason={d.reason} /></>}
                    {e.seq != null && <span className="num seq"> #{e.seq}</span>}
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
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
      let n = 0;
      for (let i = 0; i < 50; i++) { // each call clears a batch within the server's time budget; repeat until done
        const r = await api.resetSample();
        n += Object.values(r.deleted).reduce((a, b) => a + b, 0);
        if (!r.remaining) break;
      }
      setDone(n);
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
  const today = businessDate(4);
  const [day, setDay] = useState(today);
  const [view, setView] = useState("hisaab");
  const [alerts, setAlerts] = useState(null);
  const [alertsFailed, setAlertsFailed] = useState(false);
  const [verify, setVerify] = useState(null);
  const [people, setPeople] = useState({});

  const loadAlerts = useCallback(async () => {
    try {
      const a = await api.alerts();
      setAlerts(a.alerts);
      setAlertsFailed(false);
      if (a.unseen) {
        await api.alertsSeen(); // "Naya" stays visible for this visit; badge clears
        onAlertsSeen?.();
      }
    } catch {
      setAlertsFailed(true);
    }
  }, [onAlertsSeen]);

  useEffect(() => {
    loadAlerts();
    api.auditVerify().then(setVerify).catch(() => setVerify(null));
    api.users().then((r) => setPeople(Object.fromEntries(r.users.map((u) => [u.user_id, u.name])))).catch(() => {});
    const id = setInterval(loadAlerts, 30_000);
    return () => clearInterval(id);
  }, [loadAlerts]);

  return (
    <>
      <div className="day-picker" role="group" aria-label={ts("viewHisaab", lang)}>
        <button type="button" aria-label={ts("prevDay", lang)} onClick={() => setDay(addDays(day, -1))}>‹</button>
        <input type="date" value={day} max={today} onChange={(e) => e.target.value && setDay(e.target.value)}
          aria-label={dayLabel(day)} />
        <button type="button" aria-label={ts("nextDay", lang)} disabled={day >= today}
          onClick={() => setDay(addDays(day, 1))}>›</button>
      </div>
      <AuditLine verify={verify} />
      <div className="chips view-switch" role="group">
        <button type="button" aria-pressed={view === "hisaab"} onClick={() => setView("hisaab")}><T k="viewHisaab" /></button>
        <button type="button" aria-pressed={view === "audit"} onClick={() => setView("audit")}><T k="viewAudit" /></button>
      </div>

      {view === "hisaab" && <Hisaab day={day} onDecided={loadAlerts} />}
      {view === "audit" && <Audit day={day} people={people} />}

      <section aria-labelledby="alerts-title" className="recon-block">
        <T k="alertsTitle" as="h2" className="section-title" id="alerts-title" />
        {!alerts && !alertsFailed && <T k="loading" as="p" className="meta" role="status" />}
        {alertsFailed && <ErrorLine onRetry={loadAlerts} />}
        {alerts && alerts.length === 0 && <T k="noAlerts" as="p" className="empty" />}
        {alerts && alerts.length > 0 && (
          <ul className="ledger">
            {alerts.map((a) => <AlertRow key={a.alert_id} a={a} onOpenDay={(d) => { setDay(d); setView("hisaab"); }} />)}
          </ul>
        )}
      </section>

      <SampleReset />
    </>
  );
}
