import { useEffect, useState } from "react";
import { api } from "../api.js";
import ErrorLine from "../components/ErrorLine.jsx";
import RetryBanner from "../components/RetryBanner.jsx";
import { LangToggle, storedLang } from "../components/LangToggle.jsx";
import { LangContext, T, ts } from "../i18n.jsx";
import { getSession, homeFor, saveSession } from "../session.js";

const PIN_MAX = 6;
const KEYS = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "del", "0", "ok"];

function nextPath(role) {
  const next = new URLSearchParams(window.location.search).get("next");
  // Only same-site paths; an owner may open /helper, a helper only /helper.
  if (next === "/helper" || (role === "owner" && next === "/")) return next;
  return homeFor(role);
}

export default function LoginScreen() {
  const [lang, setLangState] = useState(() => storedLang("pp.login.lang", "roman"));
  const [users, setUsers] = useState(null);
  const [user, setUser] = useState(null);
  const [pin, setPin] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null); // {k, vars}

  const setLang = (l) => {
    localStorage.setItem("pp.login.lang", l);
    setLangState(l);
  };
  useEffect(() => {
    document.documentElement.lang = lang === "ur" ? "ur" : "en";
  }, [lang]);

  useEffect(() => {
    const s = getSession();
    if (s) {
      window.location.replace(nextPath(s.role));
      return;
    }
    loadUsers();
  }, []);

  function loadUsers() {
    setError(null);
    api.users().then((r) => setUsers(r.users)).catch(() => setError({ k: "error", load: true }));
  }

  function press(key) {
    setError(null);
    if (key === "del") setPin((p) => p.slice(0, -1));
    else if (key === "ok") submit();
    else setPin((p) => (p.length < PIN_MAX ? p + key : p));
  }

  async function submit(e) {
    e?.preventDefault();
    if (pin.length < 4 || busy) return;
    setBusy(true);
    try {
      const r = await api.login(user.user_id, pin);
      saveSession(r);
      window.location.replace(nextPath(r.user.role));
    } catch (err) {
      setPin("");
      if (err.status === 423) {
        const mins = Math.max(1, Math.ceil((err.body.locked_until * 1000 - Date.now()) / 60000));
        setError({ k: "locked", vars: { n: 5, m: mins } });
      } else if (err.status === 401) setError({ k: "wrongPin" });
      else setError({ k: "error" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <LangContext.Provider value={lang}>
      <header className="topbar">
        <T k="appName" as="h1" className="brand" />
        <LangToggle lang={lang} setLang={setLang} />
      </header>

      <RetryBanner />
      <main className="page login-page">
        {!user && (
          <>
            <T k="loginTitle" as="h2" className="section-title" />
            {error?.load && <ErrorLine onRetry={loadUsers} />}
            {error && !error.load && <T k={error.k} as="p" className="verdict-line stop" role="alert" />}
            {!users && !error && <T k="loading" as="p" className="meta" role="status" />}
            <ul className="ledger">
              {(users || []).map((u) => (
                <li key={u.user_id} className="ledger-row">
                  <div className="margin" aria-hidden="true">{u.role === "owner" ? "★" : ""}</div>
                  <button type="button" className="entry user-pick" onClick={() => setUser(u)}>
                    <span className="user-name">{u.name}</span>
                    <T k={u.role === "owner" ? "roleOwner" : "roleHelper"} className="meta" />
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}

        {user && (
          <form className="pin-form" onSubmit={submit}>
            <T k="pinPrompt" as="h2" className="section-title" vars={{ name: user.name }} />
            <div className="pin-dots" role="img" aria-label={`${ts("pinLabel", lang)}: ${pin.length}`}>
              {Array.from({ length: PIN_MAX }, (_, i) => (
                <span key={i} className={i < pin.length ? "dot on" : "dot"} />
              ))}
            </div>
            {/* hidden real input so password managers / screen readers / hardware keyboards work */}
            <label className="sr-only" htmlFor="pin">{ts("pinLabel", lang)}</label>
            <input id="pin" className="sr-only" type="password" inputMode="numeric" autoComplete="current-password"
              pattern="[0-9]*" maxLength={PIN_MAX} value={pin}
              onChange={(e) => setPin(e.target.value.replace(/\D/g, "").slice(0, PIN_MAX))} />
            <div aria-live="assertive">
              {error && <T k={error.k} vars={error.vars} as="p" className="verdict-line stop" role="alert" />}
            </div>
            <div className="keypad">
              {KEYS.map((k) =>
                k === "ok" ? (
                  <button key={k} type="submit" className="key ok-key" disabled={pin.length < 4 || busy}>
                    <T k="loginButton" />
                  </button>
                ) : k === "del" ? (
                  <button key={k} type="button" className="key" onClick={() => press("del")}
                    aria-label={ts("deleteDigit", lang)}>⌫</button>
                ) : (
                  <button key={k} type="button" className="key num" onClick={() => press(k)} disabled={busy}>{k}</button>
                ),
              )}
            </div>
            <button type="button" className="quiet" onClick={() => { setUser(null); setPin(""); setError(null); }}>
              <T k="back" />
            </button>
          </form>
        )}
      </main>
    </LangContext.Provider>
  );
}
