"""Feature 5: daily reconciliation for one business day (see businessday.py).

Facts only: counts, amounts, times and current statuses. Nothing here judges a person.

Money buckets (each rupee is counted in at most one bucket):
- Pakka: money that actually arrived (credited payments) during the day, claimed by a check or not.
- Kacha: money expected but not confirmed, gathered from KACHA_SOURCES in order:
    incoming_pending payments, released-but-unpaid checks, PROBABLE checks awaiting the owner
    (Step 8 appends post-dated cheques not yet cleared).
  Every Kacha item carries a money key: the payment's txn_id when it is linked to one, else the check id.
  A key that is Pakka (payment credited, on any day) is never Kacha; a key already counted by an earlier
  Kacha source is not counted again. So a release linked to a "will be received" payment counts once.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from typing import Callable, Iterable

from . import businessday, checks, checks_api, phone
from .masking import public_payment

CREDITED = ("unused", "used")


@dataclass
class KachaItem:
    key: str  # "txn:<id>" or "check:<id>" (Step 8: "cheque:<id>")
    amount: int
    kind: str  # pending_payment | released_unpaid | probable_awaiting (| cheque)
    ref: dict
    at: str | None = None  # when the item arose (ISO); the chase list ranks equal amounts oldest first


def _amount(v) -> int:
    return int(v) if v is not None else 0


def _check_amount(c: dict) -> int:
    detail, ex = c.get("detail") or {}, c.get("extracted") or {}
    return _amount(detail.get("actual_amount") if detail.get("actual_amount") is not None else ex.get("amount"))


def _check_key(c: dict) -> str:
    txn = c.get("matched_txn_id") or (c.get("extracted") or {}).get("txn_id")
    return f"txn:{txn}" if txn else f"check:{c['check_id']}"


def credit_time(p: dict) -> str:
    """When the money became pakka: the credited SMS / owner confirmation for promoted payments."""
    return p.get("credited_at") or p["received_at"]


def _check_ref(c: dict) -> dict:
    """What the owner needs to see on a chase line. No personal data beyond the helper's name."""
    return {"check_id": c["check_id"], "helper_id": c.get("helper_id"),
            "helper_name": c.get("helper_name") or c.get("helper_id"), "reason": c.get("release_reason"),
            "created_at": c["created_at"], "released_at": c.get("released_at"), "verdict": c["verdict"],
            "sample": bool(c.get("sample")), "phone_masked": phone.mask(c.get("customer_phone"))}


# ---- Kacha sources (append Step 8 cheques here) -------------------------------------------------
@dataclass
class Ctx:
    day: date
    start: datetime
    end: datetime
    payments: dict  # txn_id -> payment
    day_checks: list  # checks created during the day (already re-matched)


def pending_payments(ctx: Ctx) -> Iterable[KachaItem]:
    for p in ctx.payments.values():
        if p.get("status") == "incoming_pending" and datetime.fromisoformat(p["received_at"]) < ctx.end:
            yield KachaItem(f"txn:{p['txn_id']}", _amount(p["amount"]), "pending_payment", public_payment(p),
                            p["received_at"])


def released_unpaid(ctx: Ctx) -> Iterable[KachaItem]:
    for c in ctx.day_checks:
        if c.get("released") and c["verdict"] != checks.PAKKA:
            yield KachaItem(_check_key(c), _check_amount(c), "released_unpaid", _check_ref(c),
                            c.get("released_at") or c["created_at"])


def probable_awaiting(ctx: Ctx) -> Iterable[KachaItem]:
    for c in ctx.day_checks:
        if c["verdict"] == checks.PROBABLE:
            yield KachaItem(_check_key(c), _check_amount(c), "probable_awaiting", _check_ref(c), c["created_at"])


KACHA_SOURCES: list[Callable[[Ctx], Iterable[KachaItem]]] = [pending_payments, released_unpaid, probable_awaiting]


def kacha(ctx: Ctx, sources=None, seen: set | None = None) -> tuple[int, dict, list[KachaItem]]:
    """Deduplicated Kacha total, per-kind totals and the counted items.
    `seen` = money keys already counted elsewhere (it is extended), so nothing is counted twice across calls."""
    seen = set() if seen is None else seen
    counted: list[KachaItem] = []
    for source in (sources or KACHA_SOURCES):
        for item in source(ctx):
            if item.key in seen:
                continue
            if item.key.startswith("txn:"):
                p = ctx.payments.get(item.key[4:])
                if p and p.get("status") in CREDITED:
                    continue  # the money arrived: it is Pakka (on its own day), never Kacha too
            seen.add(item.key)
            counted.append(item)
    by_kind: dict[str, int] = {}
    for item in counted:
        by_kind[item.kind] = by_kind.get(item.kind, 0) + item.amount
    return sum(i.amount for i in counted), by_kind, counted


# ---- the report ---------------------------------------------------------------------------------
OLDER_SOURCES = [released_unpaid, probable_awaiting]


def chase_order(items: list[KachaItem]) -> list[KachaItem]:
    """Biggest amount first; equal amounts: oldest first."""
    return sorted(items, key=lambda i: (-i.amount, i.at or ""))


def compute(store, day: date, now: datetime | None = None, lookback_days: int = 0) -> dict:
    now = now or checks.now_pkt()
    start, end = businessday.window(day)
    # Re-match waiting checks first so statuses are current ("baad mein aa gaye").
    day_checks = [checks_api._apply_rematch(store, c, now) for c in store.checks_between(start, end)]
    payments = {p["txn_id"]: p for p in store.list_payments(limit=100_000)}
    ctx = Ctx(day, start, end, payments, day_checks)

    # Pakka: credited during the day.
    pakka_payments = [p for p in payments.values()
                      if p.get("status") in CREDITED and businessday.contains(day, credit_time(p))]
    seen: set = set()
    kacha_total, kacha_by_kind, counted = kacha(ctx, seen=seen)
    older: list[KachaItem] = []
    if lookback_days:
        # Unpaid releases / PROBABLE checks from earlier days still need chasing. They are listed separately and
        # NOT added to the day's totals (so the totals equal the plain reconciliation for the day).
        ostart = start - timedelta(days=lookback_days)
        older_checks = [checks_api._apply_rematch(store, c, now) for c in store.checks_between(ostart, start)]
        _, _, older = kacha(Ctx(day, ostart, start, payments, older_checks), sources=OLDER_SOURCES, seen=seen)

    # Per helper.
    helpers: dict[str, dict] = {}
    for c in sorted(day_checks, key=lambda c: c["created_at"]):
        h = helpers.setdefault(c.get("helper_id") or "?", {
            "helper_id": c.get("helper_id"), "helper_name": c.get("helper_name") or c.get("helper_id"),
            "checks": 0, "pakka_count": 0, "pakka_total": 0, "amount_mismatch": 0, "already_used": 0,
            "not_found": 0, "not_payment": 0, "releases": []})
        h["checks"] += 1
        v = c["verdict"]
        if v == checks.PAKKA:
            h["pakka_count"] += 1
            h["pakka_total"] += _check_amount(c)
        h["amount_mismatch"] += v == checks.AMOUNT_MISMATCH
        h["already_used"] += v == checks.ALREADY_USED
        h["not_found"] += v == checks.NOT_FOUND
        h["not_payment"] += v == checks.NOT_PAYMENT
        if c.get("released"):
            h["releases"].append({
                "check_id": c["check_id"], "amount": _check_amount(c), "reason": c.get("release_reason"),
                "released_at": c.get("released_at"), "created_at": c["created_at"],
                "current_verdict": v, "paid_later": v == checks.PAKKA})

    # Payments credited during the day that no check refers to (possible unlogged sales).
    referenced = set()
    for c in store.checks_between(start, end + (end - start)):  # include next day's late checks
        referenced.update(filter(None, [c.get("matched_txn_id"), (c.get("extracted") or {}).get("txn_id")]))
    no_check = [p for p in pakka_payments
                if p.get("status") == "unused" and not p.get("claimed_by_check_id") and p["txn_id"] not in referenced]

    return {
        "date": day.isoformat(),
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "totals": {"pakka": sum(_amount(p["amount"]) for p in pakka_payments), "kacha": kacha_total,
                   "kacha_by_kind": kacha_by_kind, "checks": len(day_checks)},
        "helpers": list(helpers.values()),
        "payments_without_check": [public_payment(p) for p in sorted(no_check, key=credit_time)],
        "probable_awaiting": [checks_api.public_check(c, now, True)
                              for c in day_checks if c["verdict"] == checks.PROBABLE],
        "pending_payments": [public_payment(p) for p in payments.values()
                             if p.get("status") == "incoming_pending"
                             and datetime.fromisoformat(p["received_at"]) < end],
        "kacha_items": [as_dict(i) for i in chase_order(counted)],
        **({"older_unpaid": [as_dict(i) for i in chase_order(older)]} if lookback_days else {}),
        "generated_at": now.isoformat(timespec="seconds"),
    }


def as_dict(item: KachaItem) -> dict:
    return asdict(item)
