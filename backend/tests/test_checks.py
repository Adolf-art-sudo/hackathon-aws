"""Pakka Check matching: every verdict, the claim race, re-checks and extraction validation."""
import base64
import io
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier

import pytest

from conftest import FakeStore, http, make_payment
from paisa import checks, checks_api, handler
from paisa.checks import Extracted
from paisa.parser import PKT

NOW = datetime(2026, 12, 11, 14, 5, tzinfo=PKT)
TXN = "77001234567"


def ex(**kw):
    base = dict(is_payment=True, amount=2500, txn_id=TXN, time="2026-12-11T14:00:00+05:00",
                sender_name="Imran Saleem", sender_number="03015550101", wallet="DemoPay")
    base.update(kw)
    return Extracted(**base)


def store_with(*payments, **kw):
    s = FakeStore(**kw)
    for p in payments:
        s.payments[p["txn_id"]] = p
    return s


def run(s, e, check_id="c1", created=NOW, now=NOW):
    return checks.match(s, e, check_id, created, now)


# ---- the verdicts -----------------------------------------------------------
def test_pakka_claims_the_payment():
    s = store_with(make_payment())
    r = run(s, ex())
    assert (r.verdict, r.matched_txn_id) == ("PAKKA", TXN)
    assert s.payments[TXN]["status"] == "used" and s.payments[TXN]["claimed_by_check_id"] == "c1"


def test_already_used_shows_when():
    s = store_with(make_payment())
    run(s, ex(), "c1")
    r = run(s, ex(), "c2")
    assert r.verdict == "ALREADY_USED" and r.detail["used_at"] == NOW.isoformat()
    assert s.payments[TXN]["claimed_by_check_id"] == "c1"


def test_amount_mismatch_does_not_claim():
    s = store_with(make_payment(amount=1200))
    r = run(s, ex(amount=12000))
    assert r.verdict == "AMOUNT_MISMATCH"
    assert r.detail == {"actual_amount": 1200, "screenshot_amount": 12000}
    assert s.payments[TXN]["status"] == "unused"


def test_not_yet_when_recent_and_missing():
    r = run(FakeStore(), ex(time=(NOW - timedelta(minutes=9)).isoformat()))
    assert r.verdict == "NOT_YET"
    assert checks.recheck_until(r, NOW) == (NOW + timedelta(minutes=5)).isoformat()


def test_not_found_when_old_and_missing():
    assert run(FakeStore(), ex(time=(NOW - timedelta(minutes=11)).isoformat())).verdict == "NOT_FOUND"


def test_unreadable_time_uses_upload_time():
    assert run(FakeStore(), ex(time=None), created=NOW, now=NOW + timedelta(minutes=1)).verdict == "NOT_YET"
    assert run(FakeStore(), ex(time=None), created=NOW, now=NOW + timedelta(minutes=11)).verdict == "NOT_FOUND"


def test_future_screenshot_time_counts_as_recent():
    assert run(FakeStore(), ex(time=(NOW + timedelta(minutes=30)).isoformat())).verdict == "NOT_YET"


def test_probable_on_unreadable_txn_never_claims():
    s = store_with(make_payment(received_at="2026-12-11T14:10:00+05:00"))
    r = run(s, ex(txn_id=None))
    assert (r.verdict, r.matched_txn_id) == ("PROBABLE", TXN)
    assert s.payments[TXN]["status"] == "unused"


@pytest.mark.parametrize("change", [
    dict(amount=2400),                                                   # different amount
    dict(time="2026-12-11T13:40:00+05:00"),                              # 20 min away
    dict(sender_name="Bilal Khan", sender_number="03449998887"),         # different sender
])
def test_fallback_needs_amount_time_and_sender(change):
    s = store_with(make_payment())
    r = run(s, ex(txn_id=None, **change), created=NOW, now=NOW + timedelta(minutes=20))
    assert r.verdict == "NOT_FOUND"


def test_fallback_ignores_used_payments():
    s = store_with(make_payment(status="used"))
    assert run(s, ex(txn_id=None)).verdict == "NOT_YET"


def test_fallback_sender_by_number_only():
    s = store_with(make_payment(sender_name=None))
    assert run(s, ex(txn_id=None, sender_name="I. S.")).verdict == "PROBABLE"


def test_txn_found_but_amount_unreadable_is_probable_not_pakka():
    s = store_with(make_payment())
    r = run(s, ex(amount=None))
    assert r.verdict == "PROBABLE" and s.payments[TXN]["status"] == "unused"


def test_not_a_payment_screenshot():
    s = store_with(make_payment())
    assert run(s, Extracted(is_payment=False)).verdict == "NOT_PAYMENT"
    assert s.payments[TXN]["status"] == "unused"


# ---- the race -----------------------------------------------------------------
def test_race_two_simultaneous_claims_exactly_one_pakka():
    s = store_with(make_payment(), claim_delay=0.05)  # both read 'unused' before either writes
    gate = Barrier(2)

    def attempt(cid):
        gate.wait()
        return run(s, ex(), cid).verdict

    with ThreadPoolExecutor(2) as pool:
        verdicts = sorted(pool.map(attempt, ["a", "b"]))
    assert verdicts == ["ALREADY_USED", "PAKKA"]


def test_same_check_matched_twice_stays_pakka():
    s = store_with(make_payment())
    assert run(s, ex(), "c1").verdict == "PAKKA"
    assert run(s, ex(), "c1").verdict == "PAKKA"  # concurrent polls of one check must not flip it


# ---- re-check (GET /checks/{id}) ------------------------------------------------
def not_yet_check(store, created=NOW, e=None):
    e = e or ex(time=created.isoformat())
    r = run(store, e, "c9", created, created)
    assert r.verdict == "NOT_YET"
    item = {"check_id": "c9", "helper_id": "helper", "created_at": created.isoformat(), "day": "2026-12-11",
            "extracted": e.to_dict(), "verdict": r.verdict, "matched_txn_id": None, "detail": {},
            "recheck_until": checks.recheck_until(r, created)}
    store.put_check(item)
    return item


def test_recheck_upgrades_to_pakka_when_payment_arrives():
    s = FakeStore()
    item = not_yet_check(s)
    assert checks.rematch(s, item, NOW + timedelta(minutes=1)) is None  # still waiting
    s.payments[TXN] = make_payment()
    r = checks.rematch(s, item, NOW + timedelta(minutes=2))
    assert r.verdict == "PAKKA" and s.payments[TXN]["claimed_by_check_id"] == "c9"


def test_recheck_turns_not_found_after_window():
    s = FakeStore()
    item = not_yet_check(s)
    assert checks.rematch(s, item, NOW + timedelta(minutes=5, seconds=1)).verdict == "NOT_FOUND"


def test_recheck_ignores_settled_checks():
    s = FakeStore()
    assert checks.rematch(s, {"verdict": "PAKKA"}, NOW) is None


# ---- extraction validation ---------------------------------------------------------
def test_validate_rejects_non_payment_and_garbage():
    assert checks.validate_extraction(None).is_payment is False
    assert checks.validate_extraction({"is_payment_screenshot": "yes"}).is_payment is False
    e = checks.validate_extraction({"is_payment_screenshot": True, "amount": "abc", "txn_id": "12 34",
                                    "time": "yesterday", "sender_number": "+92 301 5550101"})
    assert (e.amount, e.txn_id, e.time, e.sender_number) == (None, None, None, "03015550101")


def test_validate_cleans_good_fields():
    e = checks.validate_extraction({"is_payment_screenshot": True, "amount": "2,500.00",
                                    "txn_id": "7700-1234-567", "time": "2026-12-11T14:00:00"})
    assert (e.amount, e.txn_id, e.time) == (2500, "77001234567", "2026-12-11T14:00:00+05:00")


# ---- HTTP layer ---------------------------------------------------------------------------
class FakeS3:
    def __init__(self, objects):
        self.objects = objects

    def get_object(self, Bucket, Key):
        from botocore.exceptions import ClientError
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        body = self.objects[Key]
        return {"ContentLength": len(body), "Body": io.BytesIO(body)}

    def generate_presigned_post(self, Bucket, Key, Fields, Conditions, ExpiresIn):
        assert ["content-length-range", 1, 3 * 1024 * 1024] in Conditions
        return {"url": "https://bucket.s3.ap-southeast-2.amazonaws.com/", "fields": {"key": Key, **Fields}}


KEY = "checks/2026-12-11/bilal/" + "a" * 32 + ".jpg"


@pytest.fixture
def api(monkeypatch):
    s = store_with(make_payment(received_at=checks.now_pkt().isoformat()))
    monkeypatch.setattr(handler, "_store", s)
    monkeypatch.setattr(checks_api, "_s3", FakeS3({KEY: b"\xff\xd8jpeg"}))
    monkeypatch.setenv("SCREENSHOTS_BUCKET", "b")
    monkeypatch.setattr(checks_api.ai, "extract_receipt", lambda *a, **k: {
        "is_payment_screenshot": True, "amount": 2500, "txn_id": TXN, "time": checks.now_pkt().isoformat()})
    return s


def call(method, path, body=None, qs=None, user="bilal"):
    r = handler.main(http(method, path, body, qs, user))
    return r["statusCode"], json.loads(r["body"])


def test_api_full_flow_and_reuse(api):
    code, up = call("POST", "/checks/upload-url")
    assert code == 200 and up["s3_key"].startswith("checks/") and "/bilal/" in up["s3_key"] and up["fields"]["Content-Type"] == "image/jpeg"
    code, first = call("POST", "/checks", {"s3_key": KEY})
    assert code == 200 and first["verdict"] == "PAKKA" and first["extracted"]["txn_id"] == TXN
    _, second = call("POST", "/checks", {"s3_key": KEY})
    assert second["verdict"] == "ALREADY_USED" and second["detail"]["used_at"]
    code, got = call("GET", f"/checks/{first['check_id']}")
    assert code == 200 and got["verdict"] == "PAKKA"
    _, listing = call("GET", "/checks")
    assert [c["verdict"] for c in listing["checks"]] and len(listing["checks"]) == 2
    events = [a["event"] for a in api.audit]
    assert events.count("CHECK_CREATED") == 2 and events.count("PAYMENT_CLAIMED") == 1


def test_api_rejects_foreign_keys_and_missing_uploads(api):
    assert call("POST", "/checks", {"s3_key": "../etc/passwd"})[0] == 400
    assert call("POST", "/checks", {"s3_key": "checks/2026-12-11/bilal/" + "b" * 32 + ".jpg"})[0] == 404
    assert call("POST", "/checks", {"s3_key": KEY}, user="usman")[0] == 403  # Bilal's upload, not Usman's
    assert call("GET", "/checks/not-an-id")[0] == 404


def test_api_not_payment(api, monkeypatch):
    monkeypatch.setattr(checks_api.ai, "extract_receipt", lambda *a, **k: {"is_payment_screenshot": False})
    _, body = call("POST", "/checks", {"s3_key": KEY})
    assert body["verdict"] == "NOT_PAYMENT" and api.payments[TXN]["status"] == "unused"


def test_api_ai_failure_is_502(api, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("bedrock down")
    monkeypatch.setattr(checks_api.ai, "extract_receipt", boom)
    assert call("POST", "/checks", {"s3_key": KEY})[0] == 502


def test_helper_response_has_no_sender_details(api):
    _, body = call("POST", "/checks", {"s3_key": KEY})
    assert "sender" not in json.dumps(body)


@pytest.mark.parametrize("txn,expected", [("SAMPLE", None), ("REFNUMBER", None), ("AB12345", None),
                                          ("770012345671", "770012345671"), ("TX12345678", "TX12345678")])
def test_txn_must_be_digit_heavy(txn, expected):
    assert checks.validate_extraction({"is_payment_screenshot": True, "txn_id": txn}).txn_id == expected


def test_display_time_is_converted():
    e = checks.validate_extraction({"is_payment_screenshot": True, "time": "11 Dec 2026, 01:59 PM"})
    assert e.time == "2026-12-11T13:59:00+05:00"


# ---- incoming_pending: NOT_YET, never PAKKA on its own -------------------------------------------
def test_pending_payment_gives_not_yet_and_is_never_claimed():
    s = store_with(make_payment(status="incoming_pending"))
    r = run(s, ex())
    assert r.verdict == "NOT_YET" and r.detail["pending"] is True
    assert checks.recheck_until(r, NOW) == (NOW + timedelta(minutes=35)).isoformat()
    assert s.payments[TXN]["status"] == "incoming_pending"


def test_pending_check_stays_not_yet_after_5_minutes_then_upgrades_when_credited():
    s = store_with(make_payment(status="incoming_pending"))
    r = run(s, ex(), "c9")
    item = {"check_id": "c9", "created_at": NOW.isoformat(), "extracted": ex().to_dict(), "verdict": r.verdict,
            "detail": r.detail, "recheck_until": checks.recheck_until(r, NOW)}
    assert checks.rematch(s, item, NOW + timedelta(minutes=20)) is None  # not NOT_FOUND, not PAKKA
    assert checks.rematch(s, item, NOW + timedelta(hours=3)) is None
    s.payments[TXN]["status"] = "unused"  # credited SMS arrived
    assert checks.rematch(s, item, NOW + timedelta(hours=3)).verdict == "PAKKA"


def test_pending_not_used_for_probable_fallback():
    s = store_with(make_payment(status="incoming_pending"))
    assert run(s, ex(txn_id=None)).verdict == "NOT_YET"
