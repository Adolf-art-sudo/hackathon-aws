"""Feature 8: approved reminders. The AI only DRAFTS; every guardrail below runs in code on the generated text
(and again on the owner's edited text). Nothing is ever sent automatically: the owner opens a WhatsApp
click-to-chat link and presses Send himself.

Facts only: amount, date/time and shop name. A draft that fails any rule is regenerated (max ATTEMPTS), then a
built-in respectful template is used, so the owner always gets a safe draft."""
from __future__ import annotations

import os
import re
from urllib.parse import quote

ATTEMPTS = 3
MAX_CHARS = 320  # "about 300"
TONES = ("polite", "firm")
LANGS = ("roman", "urdu", "english")
DEFAULT_SHOP = "hamari dukaan"

# Threats, legal/police language, shaming. Matched as whole words, case-insensitive, in all three scripts.
BANNED_WORDS = [
    # English
    "police", "fir", "case", "court", "legal", "lawyer", "lawsuit", "sue", "jail", "prison", "arrest", "fraud",
    "fake", "cheat", "cheater", "thief", "scam", "scammer", "criminal", "threat", "warning", "consequences",
    "shame", "disgrace", "humiliate", "expose", "blacklist",
    # Roman Urdu
    "chor", "chori", "dhoka", "dhokha", "dhokebaaz", "pulis", "thana", "adalat", "muqadma", "muqadmah", "wakeel",
    "qanooni", "qanuni", "giraftar", "jaali", "jali", "badnam", "beizzat", "zaleel", "dhamki", "dhamkiyan",
    "warna", "kaarwai", "karwai", "kaarrawai", "nateeja", "bhugtna", "bhugtein",
    # Urdu script
    "پولیس", "تھانہ", "تھانے", "ایف", "عدالت", "کیس", "جیل", "قانونی", "قانون", "وکیل", "مقدمہ", "گرفتار",
    "چور", "چوری", "دھوکہ", "دھوکا", "دھوکے", "فراڈ", "جعلی", "بدنام", "بے عزت", "ذلیل", "دھمکی", "ورنہ",
    "کارروائی", "کاروائی", "نتیجہ",
]
_BANNED = re.compile(r"(?<![\w])(?:" + "|".join(re.escape(w) for w in BANNED_WORDS) + r")(?![\w])",
                     re.IGNORECASE)
_DIGIT_RUN = re.compile(r"[\d٠-٩۰-۹][\d٠-٩۰-۹,]*")
_URL = re.compile(r"https?:|www\.|\.com\b|@", re.IGNORECASE)


def shop_name() -> str:
    return (os.environ.get("SHOP_NAME") or DEFAULT_SHOP).strip()[:60]


def _ascii_digits(s: str) -> str:
    return s.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))


def amount_text(amount: int) -> str:
    return f"{int(amount):,}"


def has_amount(text: str, amount: int) -> bool:
    """The exact amount appears as its own number: 2500 / 2,500 (not 12,500 or 25000)."""
    grouped = re.escape(amount_text(amount)).replace(",", ",?") if amount >= 1000 else str(int(amount))
    return bool(re.search(rf"(?<![\d,.]){grouped}(?!\d|,\d)", _ascii_digits(text)))


ROMAN_MARKERS = {"aap", "aapka", "aapki", "aapke", "ka", "ki", "ke", "hai", "hain", "se", "ko", "kar", "karein",
                 "karen", "dein", "den", "baaqi", "baqi", "abhi", "shukriya", "meherbani", "mehrbani", "taraf",
                 "bhej", "bata", "batayein", "chuke", "nahi", "tak", "mein", "ada", "yaad", "dahani", "hua", "hue"}


def language_ok(text: str, lang: str | None) -> bool:
    """Is the draft really in the requested language? (Models sometimes answer Roman Urdu in plain English.)"""
    if lang == "urdu":
        letters = [ch for ch in text if ch.isalpha()]
        return bool(letters) and sum("\u0600" <= ch <= "\u06ff" for ch in letters) / len(letters) >= 0.5
    if lang == "roman":
        words = set(re.findall(r"[a-z]+", text.lower()))
        return len(words & ROMAN_MARKERS) >= 4 and not re.search(r"\bremind me\b|\bpay me\b", text, re.IGNORECASE)
    return True


def check_draft(text: str, amount: int, allowed_numbers: set[int], lang: str | None = None) -> tuple[bool, str]:
    """(ok, reason_code). reason_code is machine-readable and never contains the text itself.
    `lang` is given for AI drafts only (the owner may edit freely in any language)."""
    t = (text or "").strip()
    if not t:
        return False, "empty"
    if len(t) > MAX_CHARS:
        return False, "too_long"
    if _BANNED.search(t):
        return False, "banned_word"
    if _URL.search(t):
        return False, "link_or_address"
    if not has_amount(t, amount):
        return False, "amount_missing"
    allowed = {int(amount)} | allowed_numbers
    for run in _DIGIT_RUN.findall(_ascii_digits(t)):
        n = run.replace(",", "")
        if n and int(n) not in allowed:
            return False, "unknown_number"  # only the amount and the date/time facts may appear
    if lang and not language_ok(t, lang):
        return False, "wrong_language"
    return True, "ok"


def numbers_in(text: str) -> set[int]:
    return {int(r.replace(",", "")) for r in _DIGIT_RUN.findall(_ascii_digits(text)) if r.replace(",", "")}


def template(lang: str, tone: str, shop: str, amount: int, when: str) -> str:
    a = amount_text(amount)
    if lang == "urdu":
        return (f"السلام علیکم! {shop} کی طرف سے یاد دہانی: {when} کے Rs {a} ابھی باقی ہیں۔ اگر آپ بھیج چکے ہیں "
                f"تو مہربانی کر کے بتا دیں۔ شکریہ!" if tone == "polite" else
                f"السلام علیکم۔ {shop} کی طرف سے: {when} کے Rs {a} ابھی تک موصول نہیں ہوئے۔ مہربانی کر کے آج ہی "
                f"ادا کر دیں یا بتا دیں کب تک ہو جائیں گے۔ شکریہ۔")
    if lang == "english":
        return (f"Assalam o Alaikum! A gentle reminder from {shop}: Rs {a} from {when} is still pending. If you "
                f"have already sent it, please let us know. Thank you!" if tone == "polite" else
                f"Assalam o Alaikum. From {shop}: Rs {a} from {when} has not been received yet. Please pay today "
                f"or tell us when we can expect it. Thank you.")
    return (f"Assalam o Alaikum! {shop} ki taraf se yaad dahani: {when} ke Rs {a} abhi baaqi hain. Agar aap bhej "
            f"chuke hain to meherbani karke bata dein. Shukriya!" if tone == "polite" else
            f"Assalam o Alaikum. {shop} ki taraf se: {when} ke Rs {a} abhi tak mausool nahi hue. Meherbani karke "
            f"aaj hi ada kar dein ya bata dein kab tak ho jayenge. Shukriya.")


def generate(ai_draft, lang: str, tone: str, shop: str, amount: int, when: str) -> tuple[str, str, int]:
    """-> (text, source 'ai' | 'template', attempts). The AI text is used only if it passes check_draft."""
    allowed = numbers_in(when)
    rejected: list[str] = []
    for attempt in range(1, ATTEMPTS + 1):
        try:
            text = " ".join((ai_draft(lang, tone, shop, amount, when, rejected) or "").split())
        except Exception:  # Bedrock down / throttled: fall back, never fail the owner's request
            break
        ok, why = check_draft(text, amount, allowed, lang)
        if ok:
            return text, "ai", attempt
        rejected.append(why)
    return template(lang, tone, shop, amount, when), "template", len(rejected) or ATTEMPTS


def whatsapp_link(phone: str | None, text: str) -> str | None:
    if not phone:
        return None
    return f"https://wa.me/{phone}?text={quote(text, safe='')}"


def public_history(items: list[dict], today: str) -> dict:
    approved = sorted((i for i in items if i.get("status") == "approved"), key=lambda i: i["approved_at"], reverse=True)
    return {"reminded_today": any(i["day"] == today for i in approved),
            "history": [{"day": i["day"], "approved_at": i["approved_at"], "tone": i["tone"], "lang": i["lang"]}
                        for i in approved[:5]]}

