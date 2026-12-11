"""Mask personal data before it leaves the API."""
from __future__ import annotations

import re


def mask_name(name: str | None) -> str | None:
    if not name:
        return None
    return " ".join(w[0] + "*" * max(len(w) - 1, 1) for w in name.split())


def mask_handle(handle: str | None) -> str | None:
    """'alikhan000' -> 'al********@nayapay' (the wallet domain is not secret, the person's handle is)."""
    if not handle:
        return None
    user = handle.split("@")[0]
    return user[:2] + "*" * max(len(user) - 2, 3) + "@nayapay"


def mask_number(number: str | None) -> str | None:
    if not number:
        return None
    digits = re.sub(r"\D", "", number)
    if len(digits) < 8:
        return "*" * len(digits)
    return digits[:4] + "*" * (len(digits) - 7) + digits[-3:]


def mask_txn(txn_id: str) -> str:
    return "••••" + txn_id[-4:] if len(txn_id) > 4 else txn_id


def public_payment(item: dict) -> dict:
    """Shape a stored payment for API responses. Never returns raw_sms (it holds balances)."""
    out = {
        "txn_ref": mask_txn(item["txn_id"]),
        "amount": int(item["amount"]),
        "received_at": item["received_at"],
        "sender_name": mask_name(item.get("sender_name")),
        "sender_number": mask_number(item.get("sender_number")),
        "sender_handle": mask_handle(item.get("sender_handle")),
        "wallet": item.get("wallet", "unknown"),
        "source": item.get("source"),
        "status": item.get("status", "unused"),
        "sample": bool(item.get("sample")),
    }
    if out["status"] == "incoming_pending":
        out["confirm_id"] = item["txn_id"]  # owner-only list: needed for "confirm by hand"
    return out
