/* UI strings. Urdu (ur) lines are DRAFT – to be checked by a native reader (see docs/DESIGN.md).
 * Placeholders like {n} are filled by t(); in Urdu they are wrapped in <bdi dir="ltr"> so numbers don't flip. */
import { createContext, useContext } from "react";

export const LANGS = [
  { id: "roman", label: "Roman" },
  { id: "ur", label: "اردو" },
  { id: "en", label: "English" },
];

const S = {
  appName: { roman: "Paisa Pakka", ur: "پیسہ پکا", en: "Paisa Pakka" },
  language: { roman: "Zabaan", ur: "زبان", en: "Language" },
  inboxTitle: { roman: "Aaye hue paisay", ur: "آئے ہوئے پیسے", en: "Payments received" },
  pasteLabel: {
    roman: "Payment SMS yahan paste karein (aik ya zyada)",
    ur: "پیمنٹ ایس ایم ایس یہاں پیسٹ کریں (ایک یا زیادہ)",
    en: "Paste payment SMS here (one or many)",
  },
  pasteButton: { roman: "Shamil karein", ur: "شامل کریں", en: "Add" },
  importButton: {
    roman: "📷 History screenshot lagao",
    ur: "📷 ہسٹری اسکرین شاٹ لگائیں",
    en: "📷 Import history screenshot",
  },
  importHint: {
    roman: "Wallet app ki transaction history ka aik screenshot",
    ur: "والٹ ایپ کی ٹرانزیکشن ہسٹری کا ایک اسکرین شاٹ",
    en: "One screenshot of your wallet's transaction history",
  },
  working: { roman: "Parh rahe hain…", ur: "پڑھ رہے ہیں…", en: "Reading…" },
  added: { roman: "{n} nayi payment", ur: "{n} نئی پیمنٹ", en: "{n} new" },
  duplicates: { roman: "{n} pehle se thi", ur: "{n} پہلے سے تھی", en: "{n} already in list" },
  ignored: { roman: "{n} payment SMS nahi tha", ur: "{n} پیمنٹ ایس ایم ایس نہیں تھا", en: "{n} not a payment SMS" },
  unreadable: { roman: "{n} parhi nahi gayi", ur: "{n} پڑھی نہیں گئی", en: "{n} could not be read" },
  nothingFound: { roman: "Koi payment nahi mili", ur: "کوئی پیمنٹ نہیں ملی", en: "No payments found" },
  error: {
    roman: "Kuch masla hua — dobara koshish karein",
    ur: "کچھ مسئلہ ہوا — دوبارہ کوشش کریں",
    en: "Something went wrong — try again",
  },
  empty: {
    roman: "Abhi koi payment nahi. Upar SMS paste karein.",
    ur: "ابھی کوئی پیمنٹ نہیں۔ اوپر ایس ایم ایس پیسٹ کریں۔",
    en: "No payments yet. Paste an SMS above.",
  },
  used: { roman: "Istemal ho chuki", ur: "استعمال ہو چکی", en: "Already used" },
  feedLive: { roman: "SMS aa rahe hain", ur: "ایس ایم ایس آ رہے ہیں", en: "SMS feed live" },
  feedQuiet: { roman: "Kuch der se SMS nahi aaya", ur: "کچھ دیر سے ایس ایم ایس نہیں آیا", en: "No SMS for a while" },
  feedStale: { roman: "SMS feed band lagti hai", ur: "ایس ایم ایس فیڈ بند لگتی ہے", en: "SMS feed looks down" },
  feedNever: { roman: "SMS feed abhi set nahi", ur: "ایس ایم ایس فیڈ ابھی سیٹ نہیں", en: "SMS feed not set up" },
  feedLast: { roman: "Aakhri: {t}", ur: "آخری: {t}", en: "Last: {t}" },
  tabHisaab: { roman: "Hisaab", ur: "حساب", en: "Hisaab" },
  tabPaisay: { roman: "Paisay", ur: "پیسے", en: "Paisay" },
  tabCheque: { roman: "Cheque", ur: "چیک", en: "Cheque" },
  tabStaff: { roman: "Staff", ur: "اسٹاف", en: "Staff" },
  soon: { roman: "Jald", ur: "جلد", en: "Soon" },
};

export const LangContext = createContext("ur");
export const useLang = () => useContext(LangContext);

/** Returns a React node for key k with {placeholders} filled. */
export function t(k, lang, vars = {}) {
  const s = S[k]?.[lang] ?? S[k]?.en ?? k;
  const parts = s.split(/(\{\w+\})/);
  return parts.map((p, i) => {
    const m = p.match(/^\{(\w+)\}$/);
    if (!m) return p;
    return (
      <bdi key={i} dir="ltr" className="num">
        {vars[m[1]]}
      </bdi>
    );
  });
}

/** A text line in the current language: Urdu gets lang/dir/Nastaliq; others stay LTR. */
export function T({ k, vars, as: Tag = "span", className = "", ...rest }) {
  const lang = useLang();
  const ur = lang === "ur";
  return (
    <Tag lang={ur ? "ur" : "en"} dir={ur ? "rtl" : "ltr"} className={`${ur ? "ur " : ""}${className}`} {...rest}>
      {t(k, lang, vars)}
    </Tag>
  );
}

/** Plain string version (for aria-label / placeholder attributes). */
export function ts(k, lang) {
  return S[k]?.[lang] ?? S[k]?.en ?? k;
}
