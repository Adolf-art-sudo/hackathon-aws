import { ts, useLang } from "../i18n.jsx";
import { VERDICTS } from "../verdicts.js";

/* Rubber-stamp impression (docs/DESIGN.md): the ONLY bold element and the ONLY animation.
 * Ink texture = SVG fractal-noise mask. Rotation -4deg. `pressKey` changes re-trigger the press. */
export function Stamp({ verdict, pressKey }) {
  const lang = useLang();
  const v = VERDICTS[verdict];
  if (!v?.stamp) return null;
  const ur = lang === "ur";
  const word = ts(v.stamp, lang);
  return (
    <div className={`stamp-wrap ${v.tone}`} key={pressKey} role="img" aria-label={`${v.icon} ${word}`}>
      <svg className="stamp" viewBox="0 0 340 160" aria-hidden="true">
        <defs>
          <filter id="ink" x="0" y="0" width="100%" height="100%">
            <feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves="2" seed="7" result="noise" />
            <feColorMatrix in="noise" type="matrix"
              values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  -2.4 0 0 0 1.75" result="mask" />
            <feComposite in="SourceGraphic" in2="mask" operator="in" />
          </filter>
        </defs>
        <g filter="url(#ink)" fill="currentColor" stroke="currentColor">
          <rect x="6" y="6" width="328" height="148" rx="10" fill="none" strokeWidth="6" />
          <rect x="16" y="16" width="308" height="128" rx="6" fill="none" strokeWidth="2" />
          <text x="170" y="52" textAnchor="middle" fontSize="32" strokeWidth="0.5" className="stamp-icon">{v.icon}</text>
          <text
            x="170"
            y={ur ? 128 : 124}
            textAnchor="middle"
            fontSize={ur ? 56 : 64}
            strokeWidth="1.6"
            className={ur ? "stamp-word ur-stamp" : "stamp-word"}
            direction={ur ? "rtl" : "ltr"}
            textLength={ur ? undefined : word.length > 5 ? 290 : undefined}
            lengthAdjust="spacingAndGlyphs"
          >
            {word}
          </text>
        </g>
      </svg>
    </div>
  );
}

export function MiniStamp({ verdict }) {
  const lang = useLang();
  const v = VERDICTS[verdict];
  if (!v) return null;
  if (!v.stamp) {
    return <span className={`mini-stamp ${v.tone}`} aria-label="?">?</span>;
  }
  const ur = lang === "ur";
  return (
    <span className={`mini-stamp ${v.tone} ${ur ? "ur" : ""}`} lang={ur ? "ur" : "en"}>
      <span aria-hidden="true">{v.icon}</span> {ts(v.stamp, lang)}
    </span>
  );
}
