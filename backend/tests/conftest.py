import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class FakeStore:
    """In-memory stand-in for paisa.store.Store (same method names)."""

    def __init__(self, claim_delay: float = 0.0):
        self.payments: dict[str, dict] = {}
        self.audit: list[dict] = []
        self.checks: dict[str, dict] = {}
        self._lock = threading.Lock()  # stands in for DynamoDB's per-item conditional write atomicity
        self.claim_delay = claim_delay  # widen the read->write gap to provoke races in tests

    def add_payment(self, item):
        if item["txn_id"] in self.payments:
            return False
        self.payments[item["txn_id"]] = item
        return True

    def list_payments(self, limit=200):
        return sorted(self.payments.values(), key=lambda i: i["received_at"], reverse=True)[:limit]

    def append_audit(self, event, actor, details=None):
        self.audit.append({"event": event, "actor": actor, "details": details or {}, "ts": f"2026-12-11T15:00:{len(self.audit):02d}+05:00"})

    def last_event_time(self, event):
        times = [a["ts"] for a in self.audit if a["event"] == event]
        return max(times) if times else None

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

    def update_check_verdict(self, check_id, verdict, matched_txn_id, detail, updated_at):
        c = self.checks[check_id]
        assert c["verdict"] == "NOT_YET"
        c.update(verdict=verdict, matched_txn_id=matched_txn_id, detail=detail, updated_at=updated_at)

    def list_checks(self, day, limit=200):
        return sorted((dict(c) for c in self.checks.values() if c["day"] == day),
                      key=lambda c: c["created_at"], reverse=True)[:limit]


def make_payment(txn_id="77001234567", amount=2500, received_at="2026-12-11T14:00:00+05:00",
                 sender_name="Imran Saleem", sender_number="03015550101", status="unused"):
    return {"txn_id": txn_id, "amount": amount, "received_at": received_at, "sender_name": sender_name,
            "sender_number": sender_number, "wallet": "unknown", "source": "test", "status": status,
            "claimed_by_check_id": None}
