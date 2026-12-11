"""Parse wallet "money received" SMS into payment records.

Regex first for known formats; callers fall back to AI (see ai.py) only for
text that looks like a payment but matches no known pattern.

FORMATS BELOW ARE SAMPLE (made-up). Replace/add the owner's real redacted
formats in KNOWN_FORMATS and in tests/test_parser.py when they arrive.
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
    wallet: str  # jazzcash | easypaisa | unknown

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Format:
    wallet: str
    pattern: re.Pattern
    time_formats: tuple[str, ...]


def _fmt(wallet: str, regex: str, *time_formats: str) -> Format:
    return Format(wallet, re.compile(regex, re.IGNORECASE | re.DOTALL), time_formats)


KNOWN_FORMATS: list[Format] = [
    # SAMPLE JazzCash:
    # "You have received Rs 2,500.00 from ALI RAZA 03001234567 on 11-Dec-2026 at 14:32.
    #  TID: 012345678901. Your JazzCash balance is Rs 10,250.00"
    _fmt(
        "jazzcash",
        rf"received\s+{AMOUNT}\s+from\s+{NAME}\s+{NUMBER}\s+on\s+(?P<date>\d{{1,2}}-[A-Za-z]{{3}}-\d{{4}})"
        rf"\s+at\s+(?P<time>\d{{1,2}}:\d{{2}}(?::\d{{2}})?)\.?\s+TID[:\s]*(?P<txn>\d{{8,20}})",
        "%d-%b-%Y %H:%M", "%d-%b-%Y %H:%M:%S",
    ),
    # SAMPLE Easypaisa:
    # "Rs. 1,500.00 received from SANA KHAN (03451234567) in your Easypaisa account.
    #  Trx ID 31234567890 at 11/12/2026 14:35. Balance: Rs. 8,000.00"
    _fmt(
        "easypaisa",
        rf"{AMOUNT}\s+received\s+from\s+{NAME}\s*\(\s*{NUMBER}\s*\)\s+in\s+your\s+Easypaisa\s+account\.?"
        rf"\s+Trx\s*ID[:\s]*(?P<txn>\d{{8,20}})\s+at\s+(?P<date>\d{{1,2}}/\d{{1,2}}/\d{{4}})\s+(?P<time>\d{{1,2}}:\d{{2}}(?::\d{{2}})?)",
        "%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S",
    ),
]

# Text that is clearly not "money received": never parse, never send to AI.
NOT_RECEIVED = re.compile(
    r"\b(OTP|one[-\s]?time\s+(?:password|pin)|verification\s+code|you\s+have\s+(?:sent|paid|transferred)|"
    r"sent\s+Rs|paid\s+Rs|bill\s+payment|cash\s*out|withdraw|offer|discount|bundle|package)\b",
    re.IGNORECASE,
)
# Hints that text MIGHT be a payment in an unknown format (worth an AI call).
PAYMENT_HINT = re.compile(r"(?:Rs\.?|PKR)\s*[\d,]+", re.IGNORECASE)
RECEIVED_HINT = re.compile(r"\b(received|receive|credited|aa\s*gaye|mili|wusool)\b|موصول", re.IGNORECASE)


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


def parse_known(text: str) -> list[ParsedPayment]:
    """Return every known-format payment found in text (handles many SMS pasted together)."""
    found: dict[str, ParsedPayment] = {}
    for fmt in KNOWN_FORMATS:
        for m in fmt.pattern.finditer(text):
            try:
                received_at = parse_time(m["date"], m["time"], fmt.time_formats)
            except ValueError:
                continue
            p = ParsedPayment(
                txn_id=m["txn"],
                amount=to_rupees(m["amount"]),
                received_at=received_at,
                sender_name=" ".join(m["name"].split()).title() or None,
                sender_number=normalize_number(m["number"]),
                wallet=fmt.wallet,
            )
            found.setdefault(p.txn_id, p)
    return list(found.values())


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


def validate_ai_payment(raw: dict, source_text: str | None) -> ParsedPayment | None:
    """Accept an AI-extracted payment only if it is complete and (for SMS) grounded in the text."""
    try:
        txn_id = re.sub(r"\s", "", str(raw.get("txn_id") or ""))
        amount = parse_amount(raw.get("amount"))
        if amount is None:
            return None
        received_at = datetime.fromisoformat(parse_any_time(raw.get("received_at")) or "invalid")
    except (TypeError, ValueError):
        return None
    if not re.fullmatch(r"[A-Za-z0-9]{6,24}", txn_id) or amount <= 0:
        return None
    if source_text is not None:
        compact = re.sub(r"[\s,]", "", source_text)
        if txn_id not in compact or str(amount) not in compact:
            return None  # model invented something not in the SMS
    if received_at.tzinfo is None:
        received_at = received_at.replace(tzinfo=PKT)
    wallet = str(raw.get("wallet") or "unknown").lower()
    return ParsedPayment(
        txn_id=txn_id,
        amount=amount,
        received_at=received_at.isoformat(),
        sender_name=(str(raw["sender_name"]).strip().title() if raw.get("sender_name") else None),
        sender_number=normalize_number(raw.get("sender_number")),
        wallet=wallet if wallet in ("jazzcash", "easypaisa") else "unknown",
    )
