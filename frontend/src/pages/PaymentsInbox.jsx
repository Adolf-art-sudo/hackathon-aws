import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { marginTime, rs, shrinkImage, walletName } from "../format.js";
import { T, ts, useLang } from "../i18n.jsx";

const FEED = {
  live: { icon: "✓", k: "feedLive", cls: "ok" },
  quiet: { icon: "⏳", k: "feedQuiet", cls: "wait" },
  stale: { icon: "⚠", k: "feedStale", cls: "stop" },
  never: { icon: "⚠", k: "feedNever", cls: "wait" },
};

function FeedBadge({ health }) {
  if (!health) return null;
  const f = FEED[health.status] || FEED.never;
  const last = health.last_sms_at ? marginTime(health.last_sms_at) : null;
  return (
    <p className={`feed ${f.cls}`} role="status">
      <span aria-hidden="true" className="feed-icon">{f.icon}</span>
      <T k={f.k} />
      {last && (
        <T k="feedLast" className="feed-last" vars={{ t: last.date ? `${last.date} ${last.time}` : last.time }} />
      )}
    </p>
  );
}

function ResultLine({ result }) {
  if (!result) return null;
  if (result.error) return <T k="error" as="p" className="result stop" role="alert" />;
  const parts = ["added", "duplicates", "ignored", "unreadable"].filter((k) => result[k] > 0);
  if (!parts.length) return <T k="nothingFound" as="p" className="result" role="status" />;
  return (
    <p className="result" role="status">
      {parts.map((k, i) => (
        <span key={k}>
          {i > 0 && " · "}
          <T k={k} vars={{ n: result[k] }} />
        </span>
      ))}
    </p>
  );
}

function LedgerRow({ p }) {
  const { time, date } = marginTime(p.received_at);
  const meta = [p.sender_name, p.sender_number, walletName(p.wallet), p.txn_ref].filter(Boolean).join(" · ");
  return (
    <li className="ledger-row">
      <div className="margin num">
        <span>{time}</span>
        {date && <small>{date}</small>}
      </div>
      <div className="entry">
        <div className="amount num">{rs(p.amount)}</div>
        <div className="meta num">{meta}</div>
        {p.status === "used" && <T k="used" className="meta used" />}
      </div>
    </li>
  );
}

export default function PaymentsInbox() {
  const lang = useLang();
  const [payments, setPayments] = useState(null);
  const [health, setHealth] = useState(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(null); // "paste" | "import" | null
  const [result, setResult] = useState(null);
  const fileRef = useRef(null);

  const refresh = useCallback(async () => {
    try {
      const [p, h] = await Promise.all([api.payments(), api.health()]);
      setPayments(p.payments);
      setHealth(h);
    } catch {
      setPayments((cur) => cur ?? []);
    }
  }, []);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 60_000);
    return () => clearInterval(id);
  }, [refresh]);

  async function run(kind, fn) {
    setBusy(kind);
    setResult(null);
    try {
      setResult(await fn());
      await refresh();
    } catch {
      setResult({ error: true });
    } finally {
      setBusy(null);
    }
  }

  function onPaste(e) {
    e.preventDefault();
    if (!text.trim()) return;
    run("paste", async () => {
      const r = await api.paste(text);
      setText("");
      return r;
    });
  }

  function onFile(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    run("import", async () => {
      const { base64, type } = await shrinkImage(file);
      return api.importHistory(base64, type);
    });
  }

  return (
    <section aria-labelledby="inbox-title">
      <div className="inbox-head">
        <T k="inboxTitle" as="h2" id="inbox-title" />
        <FeedBadge health={health} />
      </div>

      <form onSubmit={onPaste} className="paste">
        <T k="pasteLabel" as="label" htmlFor="sms-text" />
        <textarea
          id="sms-text"
          rows={4}
          value={text}
          onChange={(e) => setText(e.target.value)}
          dir="auto"
          spellCheck={false}
        />
        <button type="submit" disabled={!!busy || !text.trim()}>
          {busy === "paste" ? <T k="working" /> : <T k="pasteButton" />}
        </button>
      </form>

      <div className="import">
        <input ref={fileRef} type="file" accept="image/*" hidden onChange={onFile} />
        <button type="button" disabled={!!busy} onClick={() => fileRef.current?.click()}>
          {busy === "import" ? <T k="working" /> : <T k="importButton" />}
        </button>
        <T k="importHint" as="p" className="hint" />
      </div>

      <div aria-live="polite">
        <ResultLine result={result} />
      </div>

      {payments && payments.length === 0 && <T k="empty" as="p" className="empty" />}
      {payments && payments.length > 0 && (
        <ul className="ledger" aria-label={ts("inboxTitle", lang)}>
          {payments.map((p) => (
            <LedgerRow key={p.txn_ref + p.received_at} p={p} />
          ))}
        </ul>
      )}
    </section>
  );
}
