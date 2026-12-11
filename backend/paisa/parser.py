"""Parse incoming-money SMS into payment records. Wallet-agnostic: banks via RAAST, NayaPay, SadaPay,
JazzCash, Easypaisa, ...

Regex first for known formats; callers fall back to AI (see ai.py) only for text that looks like
incoming money but matches no known pattern.

Direction matters:
- "received / credited"            -> status "unused"            (pakka, claimable by a check)
- "WILL be received within N min"  -> status "incoming_pending"  (kacha: never PAKKA until credited or
                                                                   the owner confirms it)
- "sent to / debited"              -> ignored
"""
from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone

PKT = timezone(timedelta(hours=5))  # Pakistan Standard Time, no DST

AMOUNT = r"(?:Rs\.?|PKR)\s*(?P<amount>[\d,]+(?:\.\d{1,2})?)"
NAME = r"(?P<name>[A-Za-z][A-Za-z .'\-]{0,60}?)"
NUMBER = r"(?P<number>(?:\+92|0)3\d{2}[-\s]?\d{7})"


@dataclass
class ParsedPayment:
    txn_id: str
    amount: int  # whole rupees
    received_at: str  # ISO 8601 with +05:00
    sender_name: str | None
    sender_number: str | None
    wallet: str  # see WALLETS
    status: str = "unused"  # "unused" (credited, claimable) | "incoming_pending" (announced, not credited)
    sender_handle: str | None = None  # e.g. NayaPay "alikhan000@nayapay"; masked in API responses

    def to_dict(self) -> dict:
        return asdict(self)


PENDING = "incoming_pending"
WALLETS = ("jazzcash", "easypaisa", "nayapay", "sadapay", "raast", "bank", "unknown")


def normalize_wallet(name: str | None) -> str:
    n = re.sub(r"[^a-z]", "", (name or "").lower())
    for w in WALLETS[:-1]:
        if w in n:
            return w
    return "bank" if "bank" in n or n.endswith("bl") else "unknown"


@dataclass
class Format:
    wallet: str  # fixed wallet, or "" to read it from the (?P<wallet>...) group
    pattern: re.Pattern
    time_formats: tuple[str, ...]  # empty = SMS has no time: use the arrival time
    status: str = "unused"


def _fmt(wallet: str, regex: str, *time_formats: str, status: str = "unused") -> Format:
    return Format(wallet, re.compile(regex, re.IGNORECASE | re.DOTALL), time_formats, status)


KNOWN_FORMATS: list[Format] = [
    # REAL (owner's, redacted) — incoming but NOT yet credited -> incoming_pending (kacha):
    # "Rs 20,000.00 will be received within 30 minutes from KHAN TRADERS JazzCash A/C: 03001234567
    #  in your NAYAPAY A/C: 03007654321. TID: 708500000003"
    _fmt(
        "",
        rf"{AMOUNT}\s+will\s+be\s+received\s+within\s+\d+\s+min\w*\s+from\s+{NAME}\s+(?P<from_wallet>[A-Za-z]+)\s+"
        rf"A/?C[:\s]*{NUMBER}\s+in\s+your\s+(?P<wallet>[A-Za-z]+)\s+A/?C[:\s]*[\d*]+\.?\s+TID[:\s]*(?P<txn>\d{{8,20}})",
        status=PENDING,
    ),
    # SAMPLE (made-up) JazzCash-style:
    # "You have received Rs 2,500.00 from ALI RAZA 03001234567 on 11-Dec-2026 at 14:32.
    #  TID: 012345678901. Your JazzCash balance is Rs 10,250.00"
    _fmt(
        "jazzcash",
        rf"received\s+{AMOUNT}\s+from\s+{NAME}\s+{NUMBER}\s+on\s+(?P<date>\d{{1,2}}-[A-Za-z]{{3}}-\d{{4}})"
        rf"\s+at\s+(?P<time>\d{{1,2}}:\d{{2}}(?::\d{{2}})?)\.?\s+TID[:\s]*(?P<txn>\d{{8,20}})",
        "%d-%b-%Y %H:%M", "%d-%b-%Y %H:%M:%S",
    ),
    # SAMPLE (made-up) Easypaisa-style:
    # "Rs. 1,500.00 received from SANA KHAN (03451234567) in your Easypaisa account.
    #  Trx ID 31234567890 at 11/12/2026 14:35. Balance: Rs. 8,000.00"
    _fmt(
        "easypaisa",
        rf"{AMOUNT}\s+received\s+from\s+{NAME}\s*\(\s*{NUMBER}\s*\)\s+in\s+your\s+Easypaisa\s+account\.?"
        rf"\s+Trx\s*ID[:\s]*(?P<txn>\d{{8,20}})\s+at\s+(?P<date>\d{{1,2}}/\d{{1,2}}/\d{{4}})\s+(?P<time>\d{{1,2}}:\d{{2}}(?::\d{{2}})?)",
        "%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S",
    ),
]

# Text that is clearly not incoming money: never parse, never send to AI.
# Includes the owner's REAL outgoing RAAST format: "... has been successfully sent to BILAL AHMED of IBAN ..."
NOT_RECEIVED = re.compile(
    r"\b(OTP|one[-\s]?time\s+(?:password|pin)|verification\s+code|you\s+have\s+(?:sent|paid|transferred)|"
    r"sent\s+Rs|paid\s+Rs|sent\s+to\s+(?!your\b)|transferred\s+to\s+(?!your\b)|debited|"
    r"bill\s+payment|cash\s*out|withdraw|offer|discount|bundle|package)\b",
    re.IGNORECASE,
)
# Announced-but-not-credited wording: must never be stored as received.
PENDING_HINT = re.compile(
    r"will\s+be\s+(?:received|credited|transferred)|within\s+\d+\s+min|in\s+process|being\s+processed|"
    r"on\s+(?:its|the)\s+way|pending",
    re.IGNORECASE,
)
# Hints that text MIGHT be a payment in an unknown format (worth an AI call).
PAYMENT_HINT = re.compile(r"(?:Rs\.?|PKR)\s*[\d,]+", re.IGNORECASE)
RECEIVED_HINT = re.compile(r"\b(received|receive|credited|aa\s*gaye|mili|wusool)\b|موصول", re.IGNORECASE)


def valid_txn_id(txn_id: str | None) -> bool:
    """Alphanumeric, 6-32 chars, at least one digit. Rejects words such as SAMPLE or PAYMENT."""
    t = txn_id or ""
    return bool(re.fullmatch(r"[A-Za-z0-9]{6,32}", t) and re.search(r"\d", t))


def to_rupees(amount: str) -> int:
    value = float(amount.replace(",", ""))
    return int(round(value))


def parse_amount(value) -> int | None:
    """'Rs 2,500.00' / 2500.0 / '2500' -> 2500. Negative or unreadable -> None (minus often means money sent)."""
    if value is None or isinstance(value, bool):
        return None
    text = str(value)
    if "-" in text.strip()[:3] or text.strip().startswith("("):
        return None
    digits = re.sub(r"[^\d.,]", "", text)
    try:
        amount = to_rupees(digits)
    except ValueError:
        return None
    return amount if 0 < amount < 10_000_000 else None


def normalize_number(number: str | None) -> str | None:
    if not number:
        return None
    digits = re.sub(r"\D", "", number)
    if digits.startswith("92"):
        digits = "0" + digits[2:]
    return digits


def parse_time(date: str, time: str, formats: tuple[str, ...]) -> str:
    for f in formats:
        try:
            return datetime.strptime(f"{date} {time}", f).replace(tzinfo=PKT).isoformat()
        except ValueError:
            continue
    raise ValueError(f"unrecognised date/time: {date} {time}")


def parse_known(text: str, arrived_at: str | None = None) -> list[ParsedPayment]:
    """Return every known-format payment found in text (handles many SMS pasted together).
    arrived_at: when the SMS arrived (ISO); used for formats that carry no time of their own."""
    found: dict[str, ParsedPayment] = {}
    for fmt in KNOWN_FORMATS:
        for m in fmt.pattern.finditer(text):
            if fmt.time_formats:
                try:
                    received_at = parse_time(m["date"], m["time"], fmt.time_formats)
                except ValueError:
                    continue
            else:
                received_at = arrived_at or datetime.now(PKT).replace(microsecond=0).isoformat()
            p = ParsedPayment(
                txn_id=m["txn"],
                amount=to_rupees(m["amount"]),
                received_at=received_at,
                sender_name=" ".join(m["name"].split()).title() or None,
                sender_number=normalize_number(m["number"]),
                wallet=fmt.wallet or normalize_wallet(m["wallet"]),
                status=fmt.status,
            )
            found.setdefault(p.txn_id, p)
    return list(found.values())


# ---- NayaPay "You got Rs. X from NAME" e-mail ---------------------------------------------------------
# The forwarder sends: subject + "\n" + plain-text body + "\n" + HTML converted to text. SAMPLE (redacted):
#   subject: "You got Rs. 1 from ALI KHAN 🎉"
#   html-text: "Cha-Ching! ALI KHAN alikhan000@nayapay 08 Dec 2026, 03:35 PM Rs. 1 ... Amount Received Rs. 1 ...
#               Transaction ID 0a00aa0aa0aaa0000aa00a00"
_EMOJI = re.compile("[\U0001F000-\U0001FFFF\u2600-\u27BF\uFE0F\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
_MONEY = r"(?:Rs\.?|PKR)\s*(?P<amount>[\d,]+(?:\.\d{1,2})?)"
EMAIL_SUBJECT = re.compile(rf"You\s+got\s+{_MONEY}(?:\s+from\s+(?P<name>[A-Za-z][A-Za-z .'\-]*?))?\s*$", re.IGNORECASE | re.MULTILINE)
EMAIL_BODY_AMOUNT = re.compile(rf"Amount\s+Received\s+{_MONEY}", re.IGNORECASE)
EMAIL_TXN = re.compile(r"Transaction\s*ID\s*[:\-]?\s*(?P<txn>[A-Za-z0-9]{6,32})", re.IGNORECASE)
EMAIL_BARE_ID = re.compile(r"\b[0-9a-f]{24}\b", re.IGNORECASE)
EMAIL_TIME = re.compile(r"\b\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4},?\s+\d{1,2}:\d{2}\s*[AaPp][Mm]\b")
EMAIL_HANDLE = re.compile(r"(?<![\w.])(?P<h>[A-Za-z0-9._\-]{2,40})@nayapay\b", re.IGNORECASE)
# Footer / marketing text after the transaction details; dropped before anything is stored or sent to the AI.
EMAIL_FOOTER = re.compile(r"\b(?:Need\s+help|Contact\s+us|Unsubscribe|Download\s+the|Follow\s+us|Privacy\s+Policy|"
                          r"Terms\s+(?:&|and)\s+Conditions|Copyright)\b|©", re.IGNORECASE)


def clean_email(text: str) -> str:
    """Remove emoji/invisible characters, collapse whitespace per line, drop the footer after the details."""
    text = _EMOJI.sub("", text or "").replace("\r\n", "\n")
    text = "\n".join(" ".join(line.split()) for line in text.split("\n"))
    text = re.sub(r"\n{2,}", "\n", text).strip()
    m = EMAIL_TXN.search(text)
    footer = EMAIL_FOOTER.search(text, m.end() if m else 0)
    return (text[:footer.start()] if footer else text).strip()[:4000]


def parse_email(text: str, arrived_at: str | None = None) -> list[tuple[ParsedPayment, str]] | None:
    """NayaPay "payment received" e-mail -> [(payment, short stored text)].
    None = not a NayaPay received e-mail (caller may try other parsers); [] = recognised but unreadable
    (conflicting amounts, no valid Transaction ID): no payment is created."""
    text = clean_email(text)
    subject = EMAIL_SUBJECT.search(text)
    body = EMAIL_BODY_AMOUNT.search(text)
    if not subject and not body:
        return None
    amounts = {to_rupees(m["amount"]) for m in (subject, body) if m}
    if len(amounts) != 1:
        return []  # subject and body disagree: never guess
    amount = to_rupees((body or subject)["amount"])
    txn = EMAIL_TXN.search(text)
    txn_id = txn["txn"] if txn and valid_txn_id(txn["txn"]) else None
    if not txn_id:
        bare = next((m.group(0) for m in EMAIL_BARE_ID.finditer(text) if valid_txn_id(m.group(0))), None)
        txn_id = bare.lower() if bare else None
    if not txn_id or amount <= 0:
        return []
    when = EMAIL_TIME.search(text)
    received_at = (parse_any_time(when.group(0)) if when else None) or arrived_at \
        or datetime.now(PKT).replace(microsecond=0).isoformat()
    handle = EMAIL_HANDLE.search(text)
    raw_name = " ".join((subject["name"] if subject and subject["name"] else "").split())
    p = ParsedPayment(
        txn_id=txn_id, amount=amount, received_at=received_at,
        sender_name=raw_name.title() or None, sender_number=None, wallet="nayapay",
        sender_handle=handle["h"].lower() if handle else None,
    )
    stored = f"NayaPay email: Rs. {amount} from {raw_name or '?'}" + (f" ({handle['h']}@nayapay)" if handle else "") \
        + f" {when.group(0) if when else ''} ID {txn_id}"
    return [(p, " ".join(stored.split()))]


def looks_like_payment(text: str) -> bool:
    """Cheap gate before spending an AI call on an unknown format."""
    if NOT_RECEIVED.search(text):
        return False
    return bool(PAYMENT_HINT.search(text) and RECEIVED_HINT.search(text))


def split_messages(text: str) -> list[str]:
    """Split pasted text into individual SMS chunks on blank lines."""
    chunks = [c.strip() for c in re.split(r"\n\s*\n", text.replace("\r\n", "\n"))]
    return [c for c in chunks if c]


DISPLAY_TIME_FORMATS = (
    "%d %b %Y, %I:%M %p", "%d %b %Y %I:%M %p", "%d %b %Y, %H:%M", "%d %b %Y %H:%M",
    "%d %B %Y, %I:%M %p", "%d %B %Y %I:%M %p", "%d %B %Y, %H:%M", "%d %B %Y %H:%M",
    "%d-%b-%Y %H:%M", "%d-%b-%Y %I:%M %p", "%d-%b-%Y %H:%M:%S",
    "%d/%m/%Y %H:%M", "%d/%m/%Y %I:%M %p", "%d/%m/%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d-%m-%Y %I:%M %p",
    "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%b %d, %Y %I:%M %p", "%b %d, %Y, %I:%M %p",
)


def parse_any_time(value) -> str | None:
    """ISO 8601 or a common on-screen date-time ('11 Dec 2026, 02:03 PM') -> ISO with +05:00, else None.
    Models sometimes copy the display text instead of converting it."""
    if not value:
        return None
    text = " ".join(str(value).replace("\u202f", " ").split())
    for parse in [datetime.fromisoformat, *[lambda s, f=f: datetime.strptime(s, f) for f in DISPLAY_TIME_FORMATS]]:
        try:
            t = parse(text)  # strptime matches month names and AM/PM case-insensitively
            break
        except ValueError:
            continue
    else:
        return None
    return (t if t.tzinfo else t.replace(tzinfo=PKT)).isoformat()


def validate_ai_payment(raw: dict, source_text: str | None, arrived_at: str | None = None) -> ParsedPayment | None:
    """Accept an AI-extracted payment only if it is complete and (for SMS) grounded in the text.
    For SMS, a missing time falls back to the arrival time; "will be received" wording forces incoming_pending."""
    try:
        txn_id = re.sub(r"\s", "", str(raw.get("txn_id") or ""))
        amount = parse_amount(raw.get("amount"))
        if amount is None:
            return None
        when = parse_any_time(raw.get("received_at")) or (arrived_at if source_text is not None else None)
        received_at = datetime.fromisoformat(when or "invalid")
    except (TypeError, ValueError):
        return None
    if not valid_txn_id(txn_id) or amount <= 0:
        return None
    if source_text is not None:
        compact = re.sub(r"[\s,]", "", source_text)
        if txn_id not in compact or str(amount) not in compact:
            return None  # model invented something not in the SMS
    if received_at.tzinfo is None:
        received_at = received_at.replace(tzinfo=PKT)
    pending = raw.get("is_pending") is True or bool(source_text and PENDING_HINT.search(source_text))
    return ParsedPayment(
        txn_id=txn_id,
        amount=amount,
        received_at=received_at.isoformat(),
        sender_name=(str(raw["sender_name"]).strip().title() if raw.get("sender_name") else None),
        sender_number=normalize_number(raw.get("sender_number")),
        wallet=normalize_wallet(raw.get("wallet")),
        status=PENDING if pending else "unused",
    )
