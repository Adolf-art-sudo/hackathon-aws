"""Feature 2: Pakka Check — validate AI-extracted receipt fields and match them against real payments.

Rules (docs/SPEC.md):
- txn found + unused + same amount        -> PAKKA (claimed with a conditional update; lost race -> ALREADY_USED)
- txn found + different amount            -> AMOUNT_MISMATCH
- txn found + already used                -> ALREADY_USED (with when)
- txn found but only "will be received"   -> NOT_YET with detail.pending (never PAKKA until credited or owner-confirmed)
- txn not found, screenshot recent        -> NOT_YET (re-checked until recheck_until)
- txn not found, not recent / window over -> NOT_FOUND
- txn unreadable: unused payment with same amount, time within ±15 min, similar sender -> PROBABLE (never claimed)
- image is not a payment screenshot       -> NOT_PAYMENT (not a verdict; nothing matched)
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta

from .parser import PKT, normalize_number, parse_amount, parse_any_time

PAKKA = "PAKKA"
AMOUNT_MISMATCH = "AMOUNT_MISMATCH"
ALREADY_USED = "ALREADY_USED"
NOT_YET = "NOT_YET"
NOT_FOUND = "NOT_FOUND"
PROBABLE = "PROBABLE"
NOT_PAYMENT = "NOT_PAYMENT"

RECENT_WINDOW = timedelta(minutes=10)
RECHECK_WINDOW = timedelta(minutes=5)
PENDING_RECHECK_WINDOW = timedelta(minutes=35)  # "will be received within 30 minutes" + margin
PROBABLE_WINDOW = timedelta(minutes=15)


@dataclass
class Extracted:
    is_payment: bool
    amount: int | None = None
    txn_id: str | None = None
    time: str | None = None  # ISO, +05:00
    sender_name: str | None = None
    sender_number: str | None = None
    wallet: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Result:
    verdict: str
    matched_txn_id: str | None = None
    detail: dict = field(default_factory=dict)  # actual_amount / used_at for the copy line


def validate_extraction(raw: dict | None) -> Extracted:
    """Turn raw model output into trusted-shape fields. Anything malformed becomes None (= unknown)."""
    raw = raw or {}
    if raw.get("is_payment_screenshot") is not True:
        return Extracted(is_payment=False)

    amount = parse_amount(raw.get("amount"))

    txn = re.sub(r"[\s-]", "", str(raw.get("txn_id") or ""))
    # Real wallet IDs are digit-heavy; this also rejects words read off stamps/labels (e.g. "SAMPLE").
    txn_id = txn if re.fullmatch(r"[A-Za-z0-9]{6,24}", txn) and len(re.findall(r"\d", txn)) >= 6 else None

    time = parse_any_time(raw.get("time"))

    def clean(v, n=60):
        v = str(v or "").strip()
        return v[:n] or None

    return Extracted(
        is_payment=True,
        amount=amount,
        txn_id=txn_id,
        time=time,
        sender_name=clean(raw.get("sender_name")),
        sender_number=normalize_number(clean(raw.get("sender_number"), 20)),
        wallet=clean(raw.get("wallet"), 30),
    )


# ---- helpers ---------------------------------------------------------------
def _dt(iso: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(iso) if iso else None
    except ValueError:
        return None


def _name_tokens(name: str | None) -> set[str]:
    return {t for t in re.findall(r"[a-z]+", (name or "").lower()) if len(t) >= 3}


def sender_similar(ex: Extracted, payment: dict) -> bool:
    """True if sender info agrees, or if either side has none to compare (owner confirms PROBABLE anyway)."""
    ex_num, p_num = ex.sender_number, normalize_number(payment.get("sender_number"))
    ex_names, p_names = _name_tokens(ex.sender_name), _name_tokens(payment.get("sender_name"))
    comparable = False
    if ex_num and p_num:
        comparable = True
        if ex_num[-4:] == p_num[-4:]:
            return True
    if ex_names and p_names:
        comparable = True
        if ex_names & p_names:
            return True
    return not comparable


def _not_found_yet(ex: Extracted, created_at: datetime, now: datetime) -> Result:
    ref = _dt(ex.time) or created_at
    if now - ref <= RECENT_WINDOW:  # includes future times (phone clock skew)
        return Result(NOT_YET)
    return Result(NOT_FOUND)


def _fallback(store, ex: Extracted, created_at: datetime) -> Result | None:
    if ex.amount is None:
        return None
    ref = _dt(ex.time) or created_at
    best, best_gap = None, None
    for p in store.find_unused_by_amount(ex.amount):
        received = _dt(p.get("received_at"))
        if not received:
            continue
        gap = abs(received - ref)
        if gap <= PROBABLE_WINDOW and sender_similar(ex, p) and (best_gap is None or gap < best_gap):
            best, best_gap = p, gap
    if best is None:
        return None
    return Result(PROBABLE, best["txn_id"], {"actual_amount": int(best["amount"])})


def match(store, ex: Extracted, check_id: str, created_at: datetime, now: datetime) -> Result:
    if not ex.is_payment:
        return Result(NOT_PAYMENT)

    if ex.txn_id:
        p = store.get_payment(ex.txn_id)
        if p is None:
            return _not_found_yet(ex, created_at, now)
        actual = int(p["amount"])
        if ex.amount is None:
            # Can't verify the amount: never auto-approve a weak match.
            return Result(PROBABLE, ex.txn_id, {"actual_amount": actual})
        if ex.amount != actual:
            return Result(AMOUNT_MISMATCH, ex.txn_id, {"actual_amount": actual, "screenshot_amount": ex.amount})
        if p.get("status") == "incoming_pending":
            # Kacha: announced, not credited. Never claimable (claim_payment requires status "unused").
            return Result(NOT_YET, ex.txn_id, {"pending": True, "actual_amount": actual})
        if p.get("status") != "used" and store.claim_payment(ex.txn_id, check_id, now.isoformat(timespec="seconds")):
            return Result(PAKKA, ex.txn_id, {"actual_amount": actual})
        # Already used, or we lost the race between read and write. If THIS check holds the claim
        # (e.g. two polls of the same check), it is still PAKKA — matching is idempotent per check.
        p = store.get_payment(ex.txn_id) or p
        if p.get("claimed_by_check_id") == check_id:
            return Result(PAKKA, ex.txn_id, {"actual_amount": actual})
        return Result(ALREADY_USED, ex.txn_id, {"used_at": p.get("claimed_at")})

    return _fallback(store, ex, created_at) or _not_found_yet(ex, created_at, now)


def _window(result: Result) -> timedelta:
    return PENDING_RECHECK_WINDOW if result.detail.get("pending") else RECHECK_WINDOW


def recheck_until(result: Result, created_at: datetime) -> str | None:
    return (created_at + _window(result)).isoformat(timespec="seconds") if result.verdict == NOT_YET else None


WAITING = (NOT_YET, NOT_FOUND, PROBABLE)  # verdicts a helper may release the customer on


def rematch(store, check: dict, now: datetime) -> Result | None:
    """Re-run matching on a NOT_YET check, or on a *released* NOT_FOUND check (the customer already left, so
    the payment may still arrive later: "baad mein aa gaye"). Returns a new Result if it changed."""
    verdict = check.get("verdict")
    late = bool(check.get("released")) and verdict == NOT_FOUND
    if verdict != NOT_YET and not late:
        return None
    stored = dict(check["extracted"])
    if stored.get("amount") is not None:
        stored["amount"] = int(stored["amount"])  # DynamoDB returns Decimal
    ex = Extracted(**stored)
    created_at = datetime.fromisoformat(check["created_at"])
    result = match(store, ex, check["check_id"], created_at, now)
    if late:
        if result.verdict in (NOT_YET, NOT_FOUND) and not result.detail.get("pending"):
            return None
        return result
    if result.detail.get("pending"):
        # Still "on the way": stays NOT_YET (never NOT_FOUND, never PAKKA) until credited or owner-confirmed.
        was_pending = bool((check.get("detail") or {}).get("pending"))
        return None if was_pending else result
    if result.verdict in (NOT_YET, NOT_FOUND):
        until = _dt(check.get("recheck_until")) or created_at + RECHECK_WINDOW
        result = Result(NOT_YET) if now < until else Result(NOT_FOUND)
    return None if result.verdict == NOT_YET else result


def now_pkt() -> datetime:
    return datetime.now(PKT).replace(microsecond=0)
