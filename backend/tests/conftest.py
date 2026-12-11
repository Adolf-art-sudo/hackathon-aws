import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class FakeStore:
    """In-memory stand-in for paisa.store.Store (same method names)."""

    def __init__(self):
        self.payments: dict[str, dict] = {}
        self.audit: list[dict] = []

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
