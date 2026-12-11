import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { MiniStamp } from "../components/Stamp.jsx";
import { marginTime, rs, walletName } from "../format.js";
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

function ChaseRow({ item, onChange, actions }) {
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
        {actions?.(item)}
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

export default function HisaabPage({ onOpenStaff, renderActions }) {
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

  if (!d) return failed ? <T k="error" as="p" className="stop" role="alert" /> : <T k="working" as="p" className="meta" />;
  const empty = d.chase.length === 0 && d.older.length === 0;
  const by = d.totals.kacha_by_kind;
  return (
    <>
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
            {d.chase.map((i) => <ChaseRow key={i.key} item={i} onChange={load} actions={renderActions} />)}
          </ul>
        </section>
      )}
      {d.older.length > 0 && (
        <section className="recon-block" aria-label={ts("olderTitle", lang)}>
          <T k="olderTitle" as="h2" className="section-title" />
          <ul className="ledger">
            {d.older.map((i) => <ChaseRow key={i.key} item={i} onChange={load} actions={renderActions} />)}
          </ul>
        </section>
      )}
    </>
  );
}
