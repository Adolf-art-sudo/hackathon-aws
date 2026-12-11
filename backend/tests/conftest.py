import json
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from datetime import datetime  # noqa: E402

from paisa import audit_chain, auth  # noqa: E402

auth._secret = b"test-only-token-secret"  # never touches SSM in tests

USERS = {
    "owner": {"user_id": "owner", "name": "Maalik", "role": "owner"},
    "bilal": {"user_id": "bilal", "name": "Bilal", "role": "helper"},
    "usman": {"user_id": "usman", "name": "Usman", "role": "helper"},
}


def bearer(user_id="owner") -> dict:
    token, _ = auth.make_token(USERS[user_id])
    return {"authorization": f"Bearer {token}"}


def http(method, path, body=None, qs=None, user="owner", headers=None):
    """API Gateway v2 event. user=None sends no Authorization header."""
    return {"requestContext": {"http": {"method": method}}, "rawPath": path, "queryStringParameters": qs,
            "headers": headers if headers is not None else (bearer(user) if user else {}),
            "body": json.dumps(body) if body is not None else None}


class FakeStore:
    """In-memory stand-in for paisa.store.Store (same method names)."""

    def __init__(self, claim_delay: float = 0.0):
        self.payments: dict[str, dict] = {}
        self.audit: list[dict] = []
        self.checks: dict[str, dict] = {}
        self.users: dict[str, dict] = {}
        self.alerts: dict[str, dict] = {}
        self.head = None  # audit chain head {"seq", "head_hash"}
        self.snapshots: dict[str, dict] = {}
        self._lock = threading.Lock()  # stands in for DynamoDB's per-item conditional write atomicity
        self.claim_delay = claim_delay  # widen the read->write gap to provoke races in tests

    def add_payment(self, item):
        if item["txn_id"] in self.payments:
            return False
        self.payments[item["txn_id"]] = item
        return True

    def list_payments(self, limit=200):
        return sorted(self.payments.values(), key=lambda i: i["received_at"], reverse=True)[:limit]

    def append_audit(self, event, actor, details=None, ts=None):
        with self._lock:  # stands in for the chain-head transaction
            n = len(self.audit)
            ts = ts or f"2026-12-11T15:{n // 60:02d}:{n % 60:02d}+05:00"
            prev_seq = int(self.head["seq"]) if self.head else 0
            prev_hash = self.head["head_hash"] if self.head else audit_chain.GENESIS
            entry = audit_chain.seal({"day": ts[:10], "sk": f"{ts}#{n:08x}", "ts": ts, "event": event,
                                      "actor": actor, "details": details or {}}, prev_seq, prev_hash)
            self.audit.append(entry)
            self.head = {"seq": entry["seq"], "head_hash": entry["hash"]}
            return entry

    def audit_entries(self):
        return [dict(e) for e in self.audit]

    def audit_head(self):
        return dict(self.head) if self.head else None

    def audit_for_days(self, days):
        return [dict(e) for e in self.audit if e["day"] in days]

    def checks_between(self, start, end):
        return sorted((dict(c) for c in self.checks.values()
                       if start <= datetime.fromisoformat(c["created_at"]) < end),
                      key=lambda c: c["created_at"], reverse=True)

    def checks_with_verdict(self, verdict):
        return [dict(c) for c in self.checks.values() if c["verdict"] == verdict]

    def put_recon_snapshot(self, item):
        self.snapshots[item["date"]] = dict(item)

    def get_recon_snapshot(self, date):
        return self.snapshots.get(date)

    def last_event_time(self, event):
        times = [a["ts"] for a in self.audit if a["event"] == event]
        return max(times) if times else None

    def promote_pending(self, txn_id, amount, at, source):
        with self._lock:
            p = self.payments.get(txn_id)
            if not p or p["status"] != "incoming_pending":
                return "no_pending"
            if p["amount"] != amount:
                return "amount_conflict"
            p.update(status="unused", credited_at=at, credited_source=source)
            return "promoted"

    def get_payment(self, txn_id):
        p = self.payments.get(txn_id)
        return dict(p) if p else None

    def claim_payment(self, txn_id, check_id, claimed_at):
        time.sleep(self.claim_delay)
        with self._lock:
            p = self.payments.get(txn_id)
            if not p or p["status"] != "unused":
                return False
            p.update(status="used", claimed_by_check_id=check_id, claimed_at=claimed_at)
            return True

    def find_unused_by_amount(self, amount):
        return [dict(p) for p in self.payments.values() if p["amount"] == amount and p["status"] == "unused"]

    def put_check(self, item):
        assert item["check_id"] not in self.checks
        self.checks[item["check_id"]] = dict(item)

    def get_check(self, check_id):
        c = self.checks.get(check_id)
        return dict(c) if c else None

    def update_check_verdict(self, check_id, verdict, matched_txn_id, detail, updated_at, prev="NOT_YET",
                             sample=False):
        from botocore.exceptions import ClientError
        with self._lock:
            c = self.checks[check_id]
            if c["verdict"] != prev:
                raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem")
            c.update(verdict=verdict, matched_txn_id=matched_txn_id, detail=detail, updated_at=updated_at)
            if sample:
                c["sample"] = True

    def release_check(self, check_id, reason, released_by, at, helper_id, customer_phone=None):
        with self._lock:
            c = self.checks.get(check_id)
            if (not c or c.get("released") or c["verdict"] not in ("NOT_YET", "NOT_FOUND", "PROBABLE")
                    or (helper_id is not None and c.get("helper_id") != helper_id)):
                return False
            c.update(released=True, release_reason=reason, released_by=released_by, released_at=at)
            if customer_phone:
                c["customer_phone"] = customer_phone
            return True

    def confirm_pending_payment(self, txn_id, by, at):
        with self._lock:
            p = self.payments.get(txn_id)
            if not p or p["status"] != "incoming_pending":
                return False
            p.update(status="unused", credited_at=at, credited_source=f"owner:{by}")
            return True

    # users
    def get_user(self, user_id):
        u = self.users.get(user_id)
        return dict(u) if u else None

    def list_users(self):
        return [{k: u[k] for k in ("user_id", "name", "role")} for u in self.users.values()]

    def reserve_login_attempt(self, user_id, now, max_failed):
        with self._lock:
            u = self.users.get(user_id)
            if not u or u.get("locked_until", 0) > now or u.get("failed", 0) >= max_failed:
                return None
            u["failed"] = u.get("failed", 0) + 1
            return u["failed"]

    def reset_login_attempts(self, user_id):
        self.users[user_id]["failed"] = 0
        self.users[user_id].pop("locked_until", None)

    def lock_user(self, user_id, until):
        self.users[user_id].update(failed=0, locked_until=until)

    # alerts
    # reminders
    def put_reminder(self, item):
        self.reminders = getattr(self, "reminders", {})
        self.reminders[(item["item_id"], item["reminder_id"])] = dict(item)

    def get_reminder(self, item_id, reminder_id):
        r = getattr(self, "reminders", {}).get((item_id, reminder_id))
        return dict(r) if r else None

    def list_reminders(self, item_id):
        return [dict(v) for (i, rid), v in getattr(self, "reminders", {}).items()
                if i == item_id and not rid.startswith("day#")]

    def approve_reminder(self, item_id, reminder_id, day, text, edited, at, by):
        with self._lock:  # stands in for the DynamoDB transaction (day lock + draft -> approved)
            store = self.__dict__.setdefault("reminders", {})
            if (item_id, f"day#{day}") in store:
                return "already_today"
            r = store.get((item_id, reminder_id))
            if not r or r["status"] != "draft":
                return "not_draft"
            store[(item_id, f"day#{day}")] = {"item_id": item_id, "reminder_id": f"day#{day}", "locked_by": reminder_id}
            r.update(status="approved", final_text=text, edited=edited, approved_at=at, approved_by=by)
            return "ok"

    def put_alert(self, item):
        if item["alert_id"] in self.alerts:
            from botocore.exceptions import ClientError
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem")
        self.alerts[item["alert_id"]] = dict(item)

    def list_alerts(self):
        return sorted((dict(a) for a in self.alerts.values()), key=lambda a: a["created_at"], reverse=True)

    def mark_alert_seen(self, alert_id):
        self.alerts[alert_id]["seen"] = True

    # SAMPLE reset
    SAMPLE_TABLES = {"payments": "txn_id", "checks": "check_id", "alerts": "alert_id"}

    def list_sample(self, kind):
        return [dict(i) for i in getattr(self, kind).values() if i.get("sample") is True]

    def delete_sample(self, kind, key):
        table = getattr(self, kind)
        if table.get(key, {}).get("sample") is True:
            del table[key]
            return True
        return False

    def list_checks(self, day, limit=200):
        return sorted((dict(c) for c in self.checks.values() if c["day"] == day),
                      key=lambda c: c["created_at"], reverse=True)[:limit]


def add_user(store, user_id, pin, **kw):
    store.users[user_id] = {**USERS[user_id], **auth.hash_pin(pin, iterations=1000), **kw}


def make_payment(txn_id="77001234567", amount=2500, received_at="2026-12-11T14:00:00+05:00",
                 sender_name="Imran Saleem", sender_number="03015550101", status="unused"):
    return {"txn_id": txn_id, "amount": amount, "received_at": received_at, "sender_name": sender_name,
            "sender_number": sender_number, "wallet": "unknown", "source": "test", "status": status,
            "claimed_by_check_id": None}
