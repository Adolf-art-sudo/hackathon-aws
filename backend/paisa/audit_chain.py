"""Tamper-evident audit log: a hash chain over append-only entries.

Each entry stores seq (1, 2, 3, ...), prev_hash (the previous entry's hash) and hash = SHA-256 of
prev_hash + a canonical JSON of the entry's content. Editing an entry breaks its own hash; deleting one
leaves a gap in seq (or, for the newest entry, leaves the chain head pointing past the last entry).
Entries written before the chain existed carry no seq and are reported as "unchained", not as broken.
"""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal

GENESIS = "0" * 64
CONTENT_FIELDS = ("seq", "day", "sk", "ts", "event", "actor", "details")


def _plain(value):
    """DynamoDB returns Decimal; hash the same bytes whether the entry was just written or read back."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else str(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def canonical(entry: dict) -> str:
    body = {k: _plain(entry.get(k)) for k in CONTENT_FIELDS}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def entry_hash(prev_hash: str, entry: dict) -> str:
    return hashlib.sha256((prev_hash + "|" + canonical(entry)).encode()).hexdigest()


def seal(entry: dict, prev_seq: int, prev_hash: str) -> dict:
    """Return the entry with seq, prev_hash and hash filled in."""
    sealed = {**entry, "seq": prev_seq + 1, "prev_hash": prev_hash}
    sealed["hash"] = entry_hash(prev_hash, sealed)
    return sealed


def verify(entries: list[dict], head: dict | None) -> dict:
    """Re-check the whole chain. head = {"seq", "head_hash"} from the chain table (None if never written)."""
    chained = sorted((e for e in entries if e.get("seq") is not None), key=lambda e: int(e["seq"]))
    unchained = len(entries) - len(chained)
    prev_seq, prev_hash = 0, GENESIS
    for e in chained:
        seq = int(e["seq"])
        if seq != prev_seq + 1:
            return _broken(prev_seq + 1, "missing", len(chained), unchained)  # deleted entry
        if e.get("prev_hash") != prev_hash:
            return _broken(seq, "link", len(chained), unchained)
        if entry_hash(prev_hash, e) != e.get("hash"):
            return _broken(seq, "edited", len(chained), unchained)
        prev_seq, prev_hash = seq, e["hash"]
    head_seq = int(head["seq"]) if head else 0
    if head_seq != prev_seq or (head and head.get("head_hash") != prev_hash):
        return _broken(prev_seq + 1, "missing", len(chained), unchained)  # newest entries deleted
    return {"ok": True, "entries": len(chained), "unchained": unchained, "last_seq": prev_seq}


def _broken(seq: int, reason: str, entries: int, unchained: int) -> dict:
    return {"ok": False, "broken_at": seq, "reason": reason, "entries": entries, "unchained": unchained}
