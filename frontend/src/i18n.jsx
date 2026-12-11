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
  credited: { roman: "{n} kacha se pakka hui", ur: "{n} کچے سے پکی ہوئی", en: "{n} now credited" },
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

  // ---- helper screen ----
  helperName: { roman: "Helper", ur: "ہیلپر", en: "Helper" },
  screenshotButton: { roman: "📷 Screenshot lagao", ur: "📷 اسکرین شاٹ لگائیں", en: "📷 Add screenshot" },
  idle: {
    roman: "Customer ka payment screenshot lagayein",
    ur: "گاہک کا پیمنٹ اسکرین شاٹ لگائیں",
    en: "Add the customer's payment screenshot",
  },
  uploading: { roman: "Bhej rahe hain…", ur: "بھیج رہے ہیں…", en: "Sending…" },
  checking: { roman: "Check kar rahe hain…", ur: "چیک کر رہے ہیں…", en: "Checking…" },
  onScreenshot: { roman: "Screenshot mein: {amount} · TID {txn}", ur: "اسکرین شاٹ میں: {amount} · TID {txn}", en: "On screenshot: {amount} · TID {txn}" },
  todayChecks: { roman: "Aaj ke checks", ur: "آج کے چیک", en: "Today's checks" },
  noChecks: { roman: "Aaj abhi tak koi check nahi", ur: "آج ابھی تک کوئی چیک نہیں", en: "No checks yet today" },
  timeLeft: { roman: "Baqi waqt", ur: "باقی وقت", en: "Time left" },

  // ---- verdicts (docs/DESIGN.md; Urdu is draft – to be checked by native reader) ----
  PAKKA: { roman: "Paisay aa gaye", ur: "پیسے آ گئے", en: "Payment received" },
  AMOUNT_MISMATCH: {
    roman: "Raqam ghalat hai — screenshot {x}, asal {y}",
    ur: "رقم غلط ہے — اسکرین شاٹ میں {x}، اصل میں {y}",
    en: "Amount doesn't match — screenshot {x}, received {y}",
  },
  ALREADY_USED: {
    roman: "Yeh raseed pehle istemal ho chuki — {when}",
    ur: "یہ رسید پہلے استعمال ہو چکی ہے — {when}",
    en: "This receipt was already used — {when}",
  },
  NOT_YET: {
    roman: "Abhi paisay nahi aaye — thora intezar karein",
    ur: "ابھی پیسے نہیں آئے — تھوڑا انتظار کریں",
    en: "Payment not received yet — please wait a little",
  },
  NOT_YET_PENDING: {
    roman: "Paisay raste mein hain — abhi pakka nahi",
    ur: "پیسے راستے میں ہیں — ابھی پکے نہیں",
    en: "Money is on the way — not confirmed yet",
  },
  NOT_FOUND: { roman: "Paisay nahi mile — maalik ko batayein", ur: "پیسے نہیں ملے — مالک کو بتائیں", en: "Payment not found — tell the owner" },
  PROBABLE: { roman: "Shayad sahi hai — maalik confirm karein", ur: "شاید درست ہے — مالک تصدیق کرے", en: "Probably correct — owner must confirm" },
  NOT_PAYMENT: {
    roman: "Yeh payment ka screenshot nahi hai",
    ur: "یہ پیمنٹ کا اسکرین شاٹ نہیں ہے",
    en: "This is not a payment screenshot",
  },
  stampPakka: { roman: "PAKKA", ur: "پکا", en: "PAKKA" },
  stampRuko: { roman: "RUKO", ur: "رکیں", en: "RUKO" },
  stampIntezar: { roman: "INTEZAR", ur: "انتظار", en: "INTEZAR" },

  // ---- login ----
  loginTitle: { roman: "Aap kaun hain?", ur: "آپ کون ہیں؟", en: "Who are you?" },
  roleOwner: { roman: "Maalik", ur: "مالک", en: "Owner" },
  roleHelper: { roman: "Helper", ur: "ہیلپر", en: "Helper" },
  pinPrompt: { roman: "{name} — apna PIN daalein", ur: "{name} — اپنا پن ڈالیں", en: "{name} — enter your PIN" },
  pinLabel: { roman: "PIN", ur: "پن", en: "PIN" },
  loginButton: { roman: "Andar jayein", ur: "اندر جائیں", en: "Log in" },
  wrongPin: { roman: "PIN ghalat hai", ur: "پن غلط ہے", en: "Wrong PIN" },
  locked: {
    roman: "{n} dafa ghalat PIN — {m} minute baad koshish karein",
    ur: "{n} دفعہ غلط پن — {m} منٹ بعد کوشش کریں",
    en: "{n} wrong PINs — try again in {m} min",
  },
  back: { roman: "Wapas", ur: "واپس", en: "Back" },
  deleteDigit: { roman: "Mitayein", ur: "مٹائیں", en: "Delete" },
  logout: { roman: "Bahar niklein", ur: "باہر نکلیں", en: "Log out" },
  loggedInAs: { roman: "{name}", ur: "{name}", en: "{name}" },

  // ---- release without confirmation (helper) ----
  releaseButton: { roman: "Customer ko jane diya", ur: "گاہک کو جانے دیا", en: "Let the customer go" },
  releaseTitle: { roman: "Kyun jane diya?", ur: "کیوں جانے دیا؟", en: "Why did you let them go?" },
  reason_rush: { roman: "Customer jaldi mein tha", ur: "گاہک جلدی میں تھا", en: "Customer was in a hurry" },
  reason_regular: { roman: "Regular customer hai", ur: "پرانا گاہک ہے", en: "Regular customer" },
  reason_owner_ok: { roman: "Maalik ne phone par haan kaha", ur: "مالک نے فون پر ہاں کہا", en: "Owner said yes on the phone" },
  reason_other: { roman: "Kuch aur", ur: "کچھ اور", en: "Something else" },
  reasonOtherLabel: { roman: "Wajah likhein", ur: "وجہ لکھیں", en: "Write the reason" },
  releaseNote: {
    roman: "Yeh wapas nahi hoga — maalik ko khabar jayegi",
    ur: "یہ واپس نہیں ہوگا — مالک کو خبر جائے گی",
    en: "This can't be undone — the owner will be told",
  },
  releaseSend: { roman: "Bhej dein", ur: "بھیج دیں", en: "Send" },
  cancel: { roman: "Nahi", ur: "نہیں", en: "Cancel" },
  releasedLine: {
    roman: "Customer ko jane diya — maalik ko bata diya",
    ur: "گاہک کو جانے دیا — مالک کو بتا دیا",
    en: "Customer let go — owner informed",
  },
  releasedMark: { roman: "Jane diya", ur: "جانے دیا", en: "Let go" },

  // ---- owner: placeholders ----
  comingSoon: { roman: "Jald aa raha hai", ur: "جلد آ رہا ہے", en: "Coming soon" },

  // ---- owner: kacha payments ----
  kacha: { roman: "Kacha — raste mein", ur: "کچا — راستے میں", en: "Kacha — on the way" },
  confirmPayment: { roman: "Aa gaye — pakka karein", ur: "آ گئے — پکا کریں", en: "Received — confirm" },
  confirmSure: { roman: "Pakka? Haan, aa gaye", ur: "پکا؟ ہاں، آ گئے", en: "Sure? Yes, received" },

  // ---- owner: staff tab ----
  alertsTitle: { roman: "Bina tasdeeq jane diya", ur: "بغیر تصدیق جانے دیا", en: "Released without confirmation" },
  noAlerts: { roman: "Koi alert nahi", ur: "کوئی الرٹ نہیں", en: "No alerts" },
  newMark: { roman: "Naya", ur: "نیا", en: "New" },
  alertBy: { roman: "{name} ne jane diya", ur: "{name} نے جانے دیا", en: "Let go by {name}" },
  paidLater: { roman: "Baad mein aa gaye", ur: "بعد میں آ گئے", en: "Paid later" },
  stillMissing: { roman: "Abhi tak nahi aaye", ur: "ابھی تک نہیں آئے", en: "Still not received" },
  staffChecks: { roman: "Aaj ke checks", ur: "آج کے چیک", en: "Today's checks" },
  allHelpers: { roman: "Sab", ur: "سب", en: "All" },
  probableAsk: { roman: "Kya yeh payment sahi hai?", ur: "کیا یہ پیمنٹ درست ہے؟", en: "Is this payment right?" },
  confirmBtn: { roman: "Haan, pakka", ur: "ہاں، پکا", en: "Yes, confirm" },
  rejectBtn: { roman: "Nahi, ghalat", ur: "نہیں، غلط", en: "No, reject" },
  decided_confirmed: { roman: "Maalik ne pakka kiya", ur: "مالک نے پکا کیا", en: "Confirmed by owner" },
  decided_rejected: { roman: "Maalik ne mana kiya", ur: "مالک نے رد کیا", en: "Rejected by owner" },
  actualAmount: { roman: "Asal: {y}", ur: "اصل: {y}", en: "Received: {y}" },
  sampleTitle: { roman: "SAMPLE demo data", ur: "SAMPLE ڈیمو ڈیٹا", en: "SAMPLE demo data" },
  sampleCounts: {
    roman: "{p} payments · {c} checks · {a} alerts",
    ur: "{p} پیمنٹ · {c} چیک · {a} الرٹ",
    en: "{p} payments · {c} checks · {a} alerts",
  },
  sampleReset: { roman: "SAMPLE data mitayein", ur: "SAMPLE ڈیٹا مٹائیں", en: "Reset SAMPLE demo data" },
  sampleSure: {
    roman: "Pakka? Sirf SAMPLE data mitega, asli data nahi.",
    ur: "پکا؟ صرف SAMPLE ڈیٹا مٹے گا، اصل ڈیٹا نہیں۔",
    en: "Sure? Only SAMPLE data is deleted, never real data.",
  },
  sampleYes: { roman: "Haan, mitayein", ur: "ہاں، مٹائیں", en: "Yes, delete" },
  sampleDone: { roman: "{n} cheezein mita di gayin", ur: "{n} چیزیں مٹا دی گئیں", en: "{n} items deleted" },
  sampleNone: { roman: "Koi SAMPLE data nahi", ur: "کوئی SAMPLE ڈیٹا نہیں", en: "No SAMPLE data" },

  // ---- Step 5: daily hisaab (reconciliation) ----
  viewHisaab: { roman: "Din ka hisaab", ur: "دن کا حساب", en: "Day's hisaab" },
  viewAudit: { roman: "Audit", ur: "آڈٹ", en: "Audit" },
  prevDay: { roman: "Pichla din", ur: "پچھلا دن", en: "Previous day" },
  nextDay: { roman: "Agla din", ur: "اگلا دن", en: "Next day" },
  dayWindow: { roman: "{a} se {b} tak", ur: "{a} سے {b} تک", en: "{a} to {b}" },
  chaseTitle: { roman: "Wasool karna baaqi", ur: "وصول کرنا باقی", en: "Still to collect" },
  olderTitle: { roman: "Purane baaqi", ur: "پرانے باقی", en: "Older, still unpaid" },
  allPakka: { roman: "Sab pakka hai ✓", ur: "سب پکا ہے ✓", en: "All pakka ✓" },
  chasePending: {
    roman: "{who} ke paisay raste mein hain — abhi pakka nahi",
    ur: "{who} کے پیسے راستے میں ہیں — ابھی پکے نہیں",
    en: "Money from {who} is on the way — not confirmed yet",
  },
  chaseProbable: {
    roman: "{name} ka check: shayad sahi hai — aap faisla karein",
    ur: "{name} کا چیک: شاید درست ہے — آپ فیصلہ کریں",
    en: "{name}'s check: probably right — you decide",
  },
  alertLine: { roman: "{n} naye alert — Staff dekhein", ur: "{n} نئے الرٹ — اسٹاف دیکھیں", en: "{n} new alerts — open Staff" },
  kind_pending_payment: { roman: "Raste mein", ur: "راستے میں", en: "On the way" },
  kind_released_unpaid: { roman: "Bina tasdeeq", ur: "بغیر تصدیق", en: "Released unpaid" },
  kind_probable_awaiting: { roman: "Aap ke faisle ka intezar", ur: "آپ کے فیصلے کا انتظار", en: "Awaiting your decision" },
  pakkaTotal: { roman: "Pakka", ur: "پکا", en: "Pakka" },
  kachaTotal: { roman: "Kacha", ur: "کچا", en: "Kacha" },
  kachaHint: {
    roman: "Kacha = raste mein, bina tasdeeq jane diya, ya maalik ki haan baqi",
    ur: "کچا = راستے میں، بغیر تصدیق جانے دیا، یا مالک کی ہاں باقی",
    en: "Kacha = on the way, let go unconfirmed, or awaiting owner",
  },
  auditOk: { roman: "Audit: tasdeeq shuda ✓", ur: "آڈٹ: تصدیق شدہ ✓", en: "Audit: verified ✓" },
  auditBroken: {
    roman: "Audit: entry #{n} mein farq hai ⚠",
    ur: "آڈٹ: اندراج #{n} میں فرق ہے ⚠",
    en: "Audit: entry #{n} does not match ⚠",
  },
  auditOld: { roman: "({n} purani entries chain se pehle ki)", ur: "({n} پرانے اندراج چین سے پہلے کے)", en: "({n} older entries before the chain)" },
  helperSummary: {
    roman: "{c} checks · {p} pakka ({t})",
    ur: "{c} چیک · {p} پکے ({t})",
    en: "{c} checks · {p} pakka ({t})",
  },
  mismatchCount: { roman: "{n} raqam ghalat", ur: "{n} رقم غلط", en: "{n} amount mismatch" },
  usedCount: { roman: "{n} pehle istemal shuda", ur: "{n} پہلے استعمال شدہ", en: "{n} already used" },
  releasesTitle: { roman: "Bina tasdeeq jane diya", ur: "بغیر تصدیق جانے دیا", en: "Let go without confirmation" },
  noReleases: { roman: "Kisi ko bina tasdeeq nahi jane diya", ur: "کسی کو بغیر تصدیق نہیں جانے دیا", en: "No one let go unconfirmed" },
  noCheckTitle: { roman: "Payments jin ka koi check nahi", ur: "پیمنٹ جن کا کوئی چیک نہیں", en: "Payments with no check" },
  noCheckHint: {
    roman: "Paisay aaye, lekin kisi helper ne screenshot check nahi kiya",
    ur: "پیسے آئے، لیکن کسی ہیلپر نے اسکرین شاٹ چیک نہیں کیا",
    en: "Money arrived, but no helper checked a screenshot for it",
  },
  probableTitle: { roman: "Maalik ki haan baqi", ur: "مالک کی ہاں باقی", en: "Awaiting your confirmation" },
  pendingTitle: { roman: "Kacha — abhi raste mein", ur: "کچا — ابھی راستے میں", en: "Kacha — still on the way" },
  noneLine: { roman: "Koi nahi", ur: "کوئی نہیں", en: "None" },
  allChecks: { roman: "Is din ke sab checks", ur: "اس دن کے سب چیک", en: "All checks this day" },
  dailyAlert: { roman: "Aaj ka hisaab tayar hai — {d}", ur: "آج کا حساب تیار ہے — {d}", en: "Day's hisaab is ready — {d}" },
  openDay: { roman: "Dekhein", ur: "دیکھیں", en: "Open" },
  everyone: { roman: "Sab", ur: "سب", en: "Everyone" },
  noAudit: { roman: "Is din koi entry nahi", ur: "اس دن کوئی اندراج نہیں", en: "No entries this day" },

  // audit timeline: facts only
  ev_CHECK_CREATED: { roman: "Screenshot check kiya", ur: "اسکرین شاٹ چیک کیا", en: "Checked a screenshot" },
  ev_CHECK_UPDATED: { roman: "Check ka nateeja badla", ur: "چیک کا نتیجہ بدلا", en: "Check result changed" },
  ev_CHECK_RELEASED: { roman: "Customer ko jane diya", ur: "گاہک کو جانے دیا", en: "Let the customer go" },
  ev_PAYMENT_CLAIMED: { roman: "Payment check se jori", ur: "پیمنٹ چیک سے جوڑی", en: "Payment matched to a check" },
  ev_PAYMENT_ADDED: { roman: "Payment aayi", ur: "پیمنٹ آئی", en: "Payment recorded" },
  ev_PAYMENT_CREDITED: { roman: "Kacha payment pakki hui", ur: "کچی پیمنٹ پکی ہوئی", en: "Kacha payment credited" },
  ev_PAYMENT_CONFIRMED_BY_OWNER: { roman: "Maalik ne payment pakki ki", ur: "مالک نے پیمنٹ پکی کی", en: "Owner confirmed payment" },
  ev_PAYMENT_AMOUNT_CONFLICT: { roman: "Payment ki raqam mein farq", ur: "پیمنٹ کی رقم میں فرق", en: "Payment amount differs" },
  ev_PROBABLE_CONFIRM: { roman: "Maalik ne haan ki", ur: "مالک نے ہاں کی", en: "Owner confirmed" },
  ev_PROBABLE_REJECT: { roman: "Maalik ne mana kiya", ur: "مالک نے رد کیا", en: "Owner rejected" },
  ev_LOGIN_OK: { roman: "Login kiya", ur: "لاگ اِن کیا", en: "Logged in" },
  ev_LOGIN_FAILED: { roman: "Ghalat PIN", ur: "غلط پن", en: "Wrong PIN" },
  ev_LOGIN_LOCKED: { roman: "5 minute ke liye band", ur: "۵ منٹ کے لیے بند", en: "Locked for 5 minutes" },
  ev_ACCESS_DENIED: { roman: "Is ki ijazat nahi thi", ur: "اس کی اجازت نہیں تھی", en: "Not allowed" },
  ev_SMS_INGEST: { roman: "SMS aaya", ur: "ایس ایم ایس آیا", en: "SMS received" },
  ev_SMS_UNREADABLE: { roman: "SMS parha nahi gaya", ur: "ایس ایم ایس پڑھا نہیں گیا", en: "SMS unreadable" },
  ev_HISTORY_IMPORT: { roman: "History screenshot", ur: "ہسٹری اسکرین شاٹ", en: "History screenshot" },
  ev_SAMPLE_RESET: { roman: "SAMPLE data mitaya", ur: "SAMPLE ڈیٹا مٹایا", en: "SAMPLE data reset" },
  ev_RECONCILIATION_READY: { roman: "Din ka hisaab tayar", ur: "دن کا حساب تیار", en: "Day's hisaab ready" },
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
