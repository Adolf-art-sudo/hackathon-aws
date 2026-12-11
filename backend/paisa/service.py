"""Feature 1 logic, independent of Lambda/HTTP so it can be unit-tested with fakes."""
from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Callable

from . import parser
from .masking import public_payment
from .parser import ParsedPayment
from .store import now_iso

log = logging.getLogger(__name__)

LIVE_HOURS = 2
STALE_HOURS = 24


SAMPLE_WORD = re.compile(r"\bSAMPLE\b")  # all made-up demo data is labelled SAMPLE (capitals)


def is_sample(source: str, raw_text: str | None, wallet: str | None = None) -> bool:
    """Demo data the owner's "Reset SAMPLE demo data" may delete. Real data never matches."""
    return (source == "sample_seed" or bool(raw_text and SAMPLE_WORD.search(raw_text))
            or "demopay" in re.sub(r"[^a-z]", "", str(wallet or "").lower()))


def _item(p: ParsedPayment, source: str, raw_sms: str | None, sample: bool = False) -> dict:
    return {
        "sample": sample or is_sample(source, raw_sms),
        **p.to_dict(),
        "raw_sms": raw_sms,
        "source": source,
        "status": p.status,  # "unused" (credited) or "incoming_pending" (kacha)
        "claimed_by_check_id": None,
        "created_at": now_iso(),
    }


def _save(store, payments: list[tuple[ParsedPayment, str | None]], source: str, actor: str, result: dict,
          sample: bool = False) -> None:
    for p, raw in payments:
        if store.add_payment(_item(p, source, raw, sample)):
            result["added"].append(p)
            store.append_audit("PAYMENT_ADDED", actor, {"txn_id": p.txn_id, "amount": p.amount, "source": source,
                                                        "status": p.status})
            continue
        if p.status == "unused":
            # A credited SMS for a TID we only knew as "will be received" makes it pakka (same amount only).
            outcome = store.promote_pending(p.txn_id, p.amount, now_iso(), source)
            if outcome == "promoted":
                result["credited"] += 1
                store.append_audit("PAYMENT_CREDITED", actor, {"txn_id": p.txn_id, "amount": p.amount, "source": source})
                continue
            if outcome == "amount_conflict":
                result["conflicts"] += 1
                store.append_audit("PAYMENT_AMOUNT_CONFLICT", actor, {"txn_id": p.txn_id, "credited_amount": p.amount,
                                                                     "source": source})
                continue
        result["duplicates"] += 1


def ingest_sms_text(store, text: str, source: str, actor: str, ai_parse: Callable[[str], dict | None]) -> dict:
    """Parse one or many SMS, dedupe, save. Regex first; AI only for unknown payment-looking chunks."""
    result = _new_result()
    arrived_at = now_iso()
    to_save: list[tuple[ParsedPayment, str | None]] = []
    is_email = source == "email"  # one e-mail per request: never split on blank lines
    for chunk in ([parser.clean_email(text)] if is_email else parser.split_messages(text)):
        if is_email:
            parsed = parser.parse_email(chunk, arrived_at)
            if parsed is not None:
                if not parsed:  # recognised NayaPay e-mail, but amounts conflict or no valid Transaction ID
                    result["unreadable"] += 1
                    store.append_audit("SMS_UNREADABLE", actor, {"source": source, "chars": len(chunk)})
                to_save.extend(parsed)
                continue
        known = parser.parse_known(chunk, arrived_at)
        if known:
            to_save.extend((p, chunk) for p in known)
            continue
        if not parser.looks_like_payment(chunk):
            result["ignored"] += 1
            continue
        try:
            raw = ai_parse(chunk)
        except Exception:  # AI unavailable must not lose the SMS silently
            log.exception("AI SMS parse failed")
            raw = None
            result["unreadable"] += 1
            store.append_audit("SMS_UNREADABLE", actor, {"source": source, "chars": len(chunk)})
            continue
        p = parser.validate_ai_payment(raw, chunk, arrived_at) if raw else None
        if p:
            to_save.append((p, chunk))
        elif raw:
            result["unreadable"] += 1
        else:
            result["ignored"] += 1
    _save(store, to_save, source, actor, result)
    return _summary(result)


def _new_result() -> dict:
    return {"added": [], "duplicates": 0, "ignored": 0, "unreadable": 0, "credited": 0, "conflicts": 0}


def import_history(store, rows: list[dict], actor: str) -> dict:
    result = _new_result()
    to_save = []
    for row in rows:
        p = parser.validate_ai_payment(row, None)
        if p:
            to_save.append((p, None))
        else:
            result["unreadable"] += 1
    # A history screenshot of the fictional DemoPay wallet (stamped SAMPLE) is demo data.
    sample = any(is_sample("history_screenshot", None, r.get("wallet")) for r in rows)
    _save(store, to_save, "history_screenshot", actor, result, sample)
    store.append_audit("HISTORY_IMPORT", actor, {"rows": len(rows), "added": len(result["added"])})
    return _summary(result)


def _summary(result: dict) -> dict:
    return {
        "added": len(result["added"]),
        "duplicates": result["duplicates"],
        "ignored": result["ignored"],
        "unreadable": result["unreadable"],
        "credited": result["credited"],
        "conflicts": result["conflicts"],
        "payments": [public_payment({**p.to_dict(), "source": None}) for p in result["added"]],
    }


def feed_health(store, now: datetime) -> dict:
    last_email = store.last_event_time("EMAIL_INGEST")
    last_sms = max(filter(None, [store.last_event_time("SMS_INGEST"), last_email]), default=None)  # SMS or e-mail
    last_payment = store.last_event_time("PAYMENT_ADDED")
    if not last_sms:
        status = "never"
    else:
        hours = (now - datetime.fromisoformat(last_sms)).total_seconds() / 3600
        status = "live" if hours < LIVE_HOURS else "quiet" if hours < STALE_HOURS else "stale"
    return {"status": status, "last_sms_at": last_sms, "last_email_at": last_email,
            "last_payment_at": last_payment}
