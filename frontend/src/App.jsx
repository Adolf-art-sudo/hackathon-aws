import { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";
import { LangToggle, storedLang } from "./components/LangToggle.jsx";
import { LangContext, T } from "./i18n.jsx";
import HisaabPage from "./pages/HisaabPage.jsx";
import PaymentsInbox from "./pages/PaymentsInbox.jsx";
import StaffPage from "./pages/StaffPage.jsx";
import { logout } from "./session.js";

const TABS = [
  { id: "hisaab", icon: "📒", k: "tabHisaab" },
  { id: "paisay", icon: "💵", k: "tabPaisay" },
  { id: "cheque", icon: "🧾", k: "tabCheque" },
  { id: "staff", icon: "👥", k: "tabStaff" },
];

function Placeholder() {
  return <T k="comingSoon" as="p" className="empty placeholder" />;
}

export default function App({ session }) {
  // Owner default language is Urdu (docs/DESIGN.md).
  const [lang, setLang] = useState(() => storedLang("pp.lang", "ur"));
  const [tab, setTab] = useState(() => (window.location.hash === "#staff" ? "staff" : "hisaab"));
  const [unseen, setUnseen] = useState(0);

  useEffect(() => {
    localStorage.setItem("pp.lang", lang);
    document.documentElement.lang = lang === "ur" ? "ur" : "en";
  }, [lang]);

  // Alert badge on every owner screen: helpers releasing customers without a confirmed payment.
  const loadBadge = useCallback(() => api.alerts().then((r) => setUnseen(r.unseen)).catch(() => {}), []);
  useEffect(() => {
    loadBadge();
    const id = setInterval(loadBadge, 60_000);
    return () => clearInterval(id);
  }, [loadBadge]);
  const clearBadge = useCallback(() => setUnseen(0), []);

  return (
    <LangContext.Provider value={lang}>
      <header className="topbar">
        <T k="appName" as="h1" className="brand" />
        <LangToggle lang={lang} setLang={setLang} />
      </header>

      <main className="page">
        {tab === "hisaab" && <HisaabPage onOpenStaff={() => setTab("staff")} />}
        {tab === "paisay" && <PaymentsInbox />}
        {tab === "staff" && <StaffPage onAlertsSeen={clearBadge} />}
        {tab === "cheque" && <Placeholder />}
        <div className="whoami">
          <span>{session?.name}</span>
          <button type="button" className="quiet" onClick={logout}><T k="logout" /></button>
        </div>
      </main>

      <nav className="tabbar" aria-label="Owner">
        {TABS.map((tb) => (
          <button
            key={tb.id}
            type="button"
            aria-current={tab === tb.id ? "page" : undefined}
            onClick={() => setTab(tb.id)}
          >
            <span aria-hidden="true" className="tab-icon">
              {tb.icon}
              {tb.id === "staff" && unseen > 0 && <span className="badge num">{unseen}</span>}
            </span>
            <T k={tb.k} className="tab-word" />
            {tb.id === "staff" && unseen > 0 && <span className="sr-only">({unseen})</span>}
            {tb.id === "cheque" && <T k="soon" className="tab-soon" />}
          </button>
        ))}
      </nav>
    </LangContext.Provider>
  );
}
