import { LANGS, ts } from "../i18n.jsx";

export function LangToggle({ lang, setLang }) {
  return (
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
  );
}

/** Language state persisted per role (helper default Roman Urdu, owner default Urdu). */
export function storedLang(key, fallback) {
  const v = localStorage.getItem(key);
  return LANGS.some((l) => l.id === v) ? v : fallback;
}
