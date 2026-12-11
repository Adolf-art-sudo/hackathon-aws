"""Feature 1 logic, independent of Lambda/HTTP so it can be unit-tested with fakes."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Callable

from . import parser
from .masking import public_payment
from .parser import ParsedPayment
from .store import now_iso

log = logging.getLogger(__name__)

LIVE_HOURS = 2
STALE_HOURS = 24


def _item(p: ParsedPayment, source: str, raw_sms: str | None) -> dict:
    return {
        **p.to_dict(),
        "raw_sms": raw_sms,
        "source": source,
        "status": "unused",
        "claimed_by_check_id": None,
        "created_at": now_iso(),
    }


def _save(store, payments: list[tuple[ParsedPayment, str | None]], source: str, actor: str, result: dict) -> None:
    for p, raw in payments:
        if store.add_payment(_item(p, source, raw)):
            result["added"].append(p)
            store.append_audit("PAYMENT_ADDED", actor, {"txn_id": p.txn_id, "amount": p.amount, "source": source})
        else:
            result["duplicates"] += 1


def ingest_sms_text(store, text: str, source: str, actor: str, ai_parse: Callable[[str], dict | None]) -> dict:
    """Parse one or many SMS, dedupe, save. Regex first; AI only for unknown payment-looking chunks."""
    result = {"added": [], "duplicates": 0, "ignored": 0, "unreadable": 0}
    to_save: list[tuple[ParsedPayment, str | None]] = []
    for chunk in parser.split_messages(text):
        known = parser.parse_known(chunk)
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
        p = parser.validate_ai_payment(raw, chunk) if raw else None
        if p:
            to_save.append((p, chunk))
        elif raw:
            result["unreadable"] += 1
        else:
            result["ignored"] += 1
    _save(store, to_save, source, actor, result)
    return _summary(result)


def import_history(store, rows: list[dict], actor: str) -> dict:
    result = {"added": [], "duplicates": 0, "ignored": 0, "unreadable": 0}
    to_save = []
    for row in rows:
        p = parser.validate_ai_payment(row, None)
        if p:
            to_save.append((p, None))
        else:
            result["unreadable"] += 1
    _save(store, to_save, "history_screenshot", actor, result)
    store.append_audit("HISTORY_IMPORT", actor, {"rows": len(rows), "added": len(result["added"])})
    return _summary(result)


def _summary(result: dict) -> dict:
    return {
        "added": len(result["added"]),
        "duplicates": result["duplicates"],
        "ignored": result["ignored"],
        "unreadable": result["unreadable"],
        "payments": [
            public_payment({**p.to_dict(), "source": None, "status": "unused"}) for p in result["added"]
        ],
    }


def feed_health(store, now: datetime) -> dict:
    last_sms = store.last_event_time("SMS_INGEST")
    last_payment = store.last_event_time("PAYMENT_ADDED")
    if not last_sms:
        status = "never"
    else:
        hours = (now - datetime.fromisoformat(last_sms)).total_seconds() / 3600
        status = "live" if hours < LIVE_HOURS else "quiet" if hours < STALE_HOURS else "stale"
    return {"status": status, "last_sms_at": last_sms, "last_payment_at": last_payment}
