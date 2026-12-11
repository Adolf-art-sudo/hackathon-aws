"""Reset the live site to a clean, realistic SAMPLE demo day.

1. Deletes ONLY items marked sample=true, by calling the owner's own reset endpoint
   (POST /admin/sample-data/reset, {"confirm": "RESET"}): payments, checks + their screenshots, alerts. It never
   touches anything not marked sample, and never touches the audit log (append-only; it records SAMPLE_RESET).
2. Seeds today's demo day (see scripts/demo_data.py), every item sample=true with made-up names:
   6 PAKKA payments, 1 unpaid release (SAMPLE phone 03000000001), 1 kacha "will be received" payment,
   1 PROBABLE awaiting the owner, 1 payment with no check, plus the payment for the live "genuine" screenshot.
3. Renders samples/demo/ screenshots with times = now.

Usage:  AWS_PROFILE=haffi-dev python scripts/demo_reset.py [--dry-run | --seed-only]
"""
import os
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import requests  # noqa: E402

import live_test_checks as lt  # noqa: E402  (outputs, login helper; no side effects on import)
from demo_data import (DEMO_IMAGES, KACHA_PENDING, NO_CHECK, PAKKA, PROBABLE, SHOP_NAME,  # noqa: E402
                       UNPAID_RELEASE)

os.environ.setdefault("AWS_DEFAULT_REGION", "ap-southeast-2")
OUT = lt.OUT
for env, key in (("PAYMENTS_TABLE", "PaymentsTable"), ("AUDIT_TABLE", "AuditTable"), ("CHECKS_TABLE", "ChecksTable"),
                 ("ALERTS_TABLE", "AlertsTable"), ("AUDIT_CHAIN_TABLE", "AuditChainTable"),
                 ("USERS_TABLE", "UsersTable")):
    os.environ[env] = OUT[key]

from paisa import businessday, checks, phone  # noqa: E402
from paisa.store import Store  # noqa: E402


def stamps(now: datetime):
    """minutes_ago -> a time inside today's business day (compressed if the day only just started)."""
    start, _ = businessday.window(businessday.business_date(now))
    room = (now - start).total_seconds() / 60 - 2
    scale = min(1.0, room / 230) if room > 0 else 0.01
    return lambda minutes: (now - timedelta(minutes=minutes * scale)).replace(microsecond=0)


def payment(txn, amount, sender, number, received, status="unused", **extra):
    return {"txn_id": txn, "amount": amount, "received_at": received.isoformat(timespec="seconds"),
            "sender_name": sender, "sender_number": number, "wallet": "DemoPay",
            "raw_sms": f"SAMPLE demo payment from {sender}", "source": "sample_seed", "status": status,
            "sample": True, "claimed_by_check_id": None,
            "created_at": received.isoformat(timespec="seconds"), **extra}


def check(helper_id, helper_name, created, amount, txn, sender, number, verdict, matched=None, detail=None, **extra):
    return {"check_id": uuid.uuid4().hex, "helper_id": helper_id, "helper_name": helper_name,
            "created_at": created.isoformat(timespec="seconds"), "day": created.date().isoformat(),
            "extracted": {"is_payment": True, "amount": amount, "txn_id": txn,
                          "time": created.isoformat(timespec="seconds"), "sender_name": sender,
                          "sender_number": number, "wallet": "DemoPay"},
            "verdict": verdict, "matched_txn_id": matched, "detail": detail or {}, "released": False,
            "release_reason": None, "model_id": "sample_seed", "sample": True, **extra}


def seed(store: Store, now: datetime) -> dict:
    t = stamps(now)
    n = {"payments": 0, "checks": 0, "alerts": 0}

    def add(p=None, c=None, a=None):
        if p:
            assert store.add_payment(p), f"payment {p['txn_id']} already exists (not a SAMPLE?)"
            n["payments"] += 1
        if c:
            store.put_check(c)
            n["checks"] += 1
        if a:
            store.put_alert(a)
            n["alerts"] += 1

    for txn, amount, sender, number, hid, hname, ago in PAKKA:                       # 6 x PAKKA
        received = t(ago)
        c = check(hid, hname, received + timedelta(minutes=1), amount, txn, sender, number, checks.PAKKA, txn,
                  {"actual_amount": amount})
        add(payment(txn, amount, sender, number, received, "used", claimed_by_check_id=c["check_id"],
                    claimed_at=c["created_at"]), c)

    txn, amount, sender, number, ago = NO_CHECK                                       # payment with no check
    add(payment(txn, amount, sender, number, t(ago)))

    txn, amount, sender, number, ago = KACHA_PENDING                                  # kacha: will be received
    add(payment(txn, amount, sender, number, t(ago), "incoming_pending"))

    txn, amount, sender, number, ago = PROBABLE["payment"]                            # PROBABLE awaiting owner
    add(payment(txn, amount, sender, number, t(ago)))
    add(c=check(PROBABLE["helper_id"], PROBABLE["helper_name"], t(PROBABLE["check_minutes_ago"]), amount, None,
                sender, number, checks.PROBABLE, txn, {"actual_amount": amount}))

    u = UNPAID_RELEASE                                                                # unpaid release + SAMPLE phone
    created = t(u["minutes_ago"])
    released_at = (created + timedelta(minutes=6)).isoformat(timespec="seconds")
    reason = {"code": u["reason"], "text": None}
    c = check(u["helper_id"], u["helper_name"], created, u["amount"], u["txn_id"], u["sender"], u["sender_number"],
              checks.NOT_FOUND, released=True, release_reason=reason, released_by=u["helper_id"],
              released_at=released_at, customer_phone=phone.normalise(u["customer_phone"]))
    add(c=c, a={"alert_id": uuid.uuid4().hex, "created_at": released_at, "check_id": c["check_id"],
                "helper_id": u["helper_id"], "helper_name": u["helper_name"], "amount": u["amount"],
                "verdict_at_release": checks.NOT_FOUND, "reason": reason, "seen": False, "sample": True})

    # The payment the live "genuine" screenshot (a) will be matched to: received, not yet claimed.
    g = DEMO_IMAGES["a_genuine_pakka"]
    add(payment(g["txn_id"], g["amount"], g["sender"], g["number"], now - timedelta(minutes=g["seed_minutes_ago"])))

    store.append_audit("DEMO_SEEDED", "demo_reset", {**n, "shop": SHOP_NAME})
    return n


def main():
    dry = "--dry-run" in sys.argv
    store = Store()
    if dry:
        print("DRY RUN: nothing is changed. Sample items currently in the database:")
        for kind in store.SAMPLE_TABLES:
            print(f"  {kind}: {len(store.list_sample(kind))}")
        return
    if "--seed-only" in sys.argv:  # adds sample items only; deletes nothing (used to test the demo flow)
        print("seeded:", seed(store, checks.now_pkt()))
        import make_demo_images
        make_demo_images.render()
        return
    owner = lt.login("owner")
    total = {"payments": 0, "checks": 0, "alerts": 0}
    for _ in range(100):  # each call clears a batch within the server's time budget; repeat until nothing remains
        r = requests.post(f"{lt.API}/admin/sample-data/reset", json={"confirm": "RESET"},
                          headers={"authorization": f"Bearer {owner['token']}"}, timeout=120)
        r.raise_for_status()
        body = r.json()
        for k, v in body["deleted"].items():
            total[k] += v
        if body.get("failed"):
            sys.exit(f"reset: {body['failed']} items could not be deleted; see the Lambda logs")
        if not body.get("remaining"):
            break
    else:
        sys.exit("reset did not finish after 100 calls")
    print("deleted (sample=true only):", total)
    n = seed(store, checks.now_pkt())
    print("seeded:", n)
    import make_demo_images
    make_demo_images.render()
    print(f"demo screenshots written to {make_demo_images.OUT}")
    print("Re-run `python scripts/make_demo_images.py` if more than ~8 minutes pass before the live NOT_YET step.")


if __name__ == "__main__":
    main()
