import { useEffect, useState } from "react";
import { LANGS, LangContext, T, ts } from "./i18n.jsx";
import PaymentsInbox from "./pages/PaymentsInbox.jsx";

const TABS = [
  { id: "hisaab", icon: "📒", k: "tabHisaab" },
  { id: "paisay", icon: "💵", k: "tabPaisay" },
  { id: "cheque", icon: "🧾", k: "tabCheque" },
  { id: "staff", icon: "👥", k: "tabStaff" },
];
const READY = new Set(["paisay"]); // other owner tabs arrive in later steps

export default function App() {
  // Owner default language is Urdu (docs/DESIGN.md).
  const [lang, setLang] = useState(() => localStorage.getItem("pp.lang") || "ur");
  const [tab, setTab] = useState("paisay");

  useEffect(() => {
    localStorage.setItem("pp.lang", lang);
    document.documentElement.lang = lang === "ur" ? "ur" : "en";
  }, [lang]);

  return (
    <LangContext.Provider value={lang}>
      <header className="topbar">
        <T k="appName" as="h1" className="brand" />
        <div className="lang-toggle" role="group" aria-label={ts("language", lang)}>
          {LANGS.map((l) => (
            <button
              key={l.id}
              type="button"
              className={l.id === "ur" ? "ur" : ""}
              lang={l.id === "ur" ? "ur" : "en"}
              aria-pressed={lang === l.id}
              onClick={() => setLang(l.id)}
            >
              {l.label}
            </button>
          ))}
        </div>
      </header>

      <main className="page">{tab === "paisay" && <PaymentsInbox />}</main>

      <nav className="tabbar" aria-label="Owner">
        {TABS.map((tb) => {
          const ready = READY.has(tb.id);
          return (
            <button
              key={tb.id}
              type="button"
              aria-current={tab === tb.id ? "page" : undefined}
              disabled={!ready}
              onClick={() => setTab(tb.id)}
            >
              <span aria-hidden="true" className="tab-icon">{tb.icon}</span>
              <T k={tb.k} className="tab-word" />
              {!ready && <T k="soon" className="tab-soon" />}
            </button>
          );
        })}
      </nav>
    </LangContext.Provider>
  );
}
