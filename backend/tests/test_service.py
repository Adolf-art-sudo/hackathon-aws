import json
from datetime import datetime, timedelta, timezone

import pytest

from paisa import handler, masking, service
from conftest import FakeStore, http
from test_parser import EASY, JAZZ

OTP = "Your OTP for JazzCash login is 482913."


def no_ai(_):
    raise AssertionError("AI must not be called for known/ignored formats")


def test_paste_many_dedupes_and_ignores():
    s = FakeStore()
    r = service.ingest_sms_text(s, f"{JAZZ}\n\n{EASY}\n\n{OTP}", "paste", "owner", no_ai)
    assert (r["added"], r["duplicates"], r["ignored"]) == (2, 0, 1)
    r2 = service.ingest_sms_text(s, JAZZ, "paste", "owner", no_ai)
    assert (r2["added"], r2["duplicates"]) == (0, 1)
    item = s.payments["012345678901"]
    assert item["status"] == "unused" and item["claimed_by_check_id"] is None and item["raw_sms"] == JAZZ
    assert [a["event"] for a in s.audit] == ["PAYMENT_ADDED", "PAYMENT_ADDED"]


def test_unknown_format_uses_ai_and_grounding():
    s = FakeStore()
    sms = "PKR 700 credited to your wallet by Hamza. Ref 99887766"
    ai = lambda _: {"txn_id": "99887766", "amount": 700, "received_at": "2026-12-11T16:05:00+05:00"}
    assert service.ingest_sms_text(s, sms, "paste", "owner", ai)["added"] == 1


def test_ai_failure_counts_unreadable_not_crash():
    s = FakeStore()
    def boom(_):
        raise RuntimeError("bedrock down")
    r = service.ingest_sms_text(s, "PKR 700 credited to your wallet. Ref 99887766", "paste", "owner", boom)
    assert r["unreadable"] == 1 and r["added"] == 0
    assert s.audit[-1]["event"] == "SMS_UNREADABLE"


def test_summary_is_masked():
    r = service.ingest_sms_text(FakeStore(), JAZZ, "paste", "owner", no_ai)
    p = r["payments"][0]
    assert p["sender_name"] == "A** R***" and p["sender_number"] == "0300****567"
    assert p["txn_ref"] == "••••8901" and "raw_sms" not in p


def test_history_import_rows():
    s = FakeStore()
    rows = [
        {"txn_id": "55554444", "amount": "1,200", "received_at": "2026-12-10T10:00:00+05:00", "wallet": "easypaisa"},
        {"txn_id": None, "amount": 300, "received_at": "2026-12-10T11:00:00+05:00"},
    ]
    r = service.import_history(s, rows, "owner")
    assert (r["added"], r["unreadable"]) == (1, 1)
    assert s.payments["55554444"]["source"] == "history_screenshot"


@pytest.mark.parametrize("last,expected", [(None, "never"), (1, "live"), (5, "quiet"), (30, "stale")])
def test_feed_health(last, expected):
    s = FakeStore()
    now = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
    if last is not None:
        s.last_event_time = lambda e: (now - timedelta(hours=last)).isoformat() if e == "SMS_INGEST" else None
    assert service.feed_health(s, now)["status"] == expected


@pytest.mark.parametrize("name,expected", [("Ali Raza", "A** R***"), ("M", "M*"), (None, None)])
def test_mask_name(name, expected):
    assert masking.mask_name(name) == expected


# ---- handler routing / auth -------------------------------------------------


@pytest.fixture
def fake(monkeypatch):
    s = FakeStore()
    monkeypatch.setattr(handler, "_store", s)
    monkeypatch.setattr(handler, "_token", "s3cret-token")
    return s


def test_ingest_rejects_bad_token(fake):
    assert handler.main(http("POST", "/sms/ingest", {"from": "x", "text": JAZZ}, {"token": "nope"}))["statusCode"] == 401
    assert handler.main(http("POST", "/sms/ingest", {"from": "x", "text": JAZZ}))["statusCode"] == 401
    assert fake.payments == {}


def test_ingest_ok_logs_feed_event(fake):
    r = handler.main(http("POST", "/sms/ingest", {"from": "8558", "text": JAZZ}, {"token": "s3cret-token"}))
    assert r["statusCode"] == 200 and json.loads(r["body"])["added"] == 1
    assert fake.audit[0]["event"] == "SMS_INGEST"


def test_list_payments_never_returns_raw_sms(fake):
    handler.main(http("POST", "/sms/paste", {"text": JAZZ}))
    body = json.loads(handler.main(http("GET", "/payments"))["body"])
    assert body["payments"][0]["amount"] == 2500
    assert "raw_sms" not in body["payments"][0] and "10,250" not in json.dumps(body)


def test_bad_json_and_unknown_route(fake):
    bad = http("POST", "/sms/paste")
    bad["body"] = "{not json"
    assert handler.main(bad)["statusCode"] == 400
    assert handler.main(http("GET", "/nope"))["statusCode"] == 404


def test_import_history_rejects_bad_media(fake):
    r = handler.main(http("POST", "/payments/import-history", {"media_type": "text/html", "image_base64": "AA=="}))
    assert r["statusCode"] == 400


# ---- incoming_pending (kacha) lifecycle ---------------------------------------------------------
from test_parser import REAL_PENDING  # noqa: E402

CREDITED = "SAMPLE Rs 20,000 received from KHAN TRADERS in your NayaPay. TID: 708500000003"


def credited_ai(amount=20000):
    return lambda _: {"is_payment_received": True, "txn_id": "708500000003", "amount": amount}


def test_pending_stored_as_kacha_then_credited_sms_promotes_it():
    s = FakeStore()
    r = service.ingest_sms_text(s, REAL_PENDING, "forwarder", "forwarder", no_ai)
    assert r["added"] == 1 and s.payments["708500000003"]["status"] == "incoming_pending"
    r = service.ingest_sms_text(s, CREDITED, "forwarder", "forwarder", credited_ai())
    assert (r["added"], r["credited"]) == (0, 1)
    assert s.payments["708500000003"]["status"] == "unused"
    assert [a["event"] for a in s.audit][-1] == "PAYMENT_CREDITED"


def test_credited_amount_differs_keeps_pending_and_logs_conflict():
    s = FakeStore()
    service.ingest_sms_text(s, REAL_PENDING, "forwarder", "forwarder", no_ai)
    r = service.ingest_sms_text(s, CREDITED.replace("20,000", "2,000"), "forwarder", "forwarder", credited_ai(2000))
    assert r["conflicts"] == 1 and s.payments["708500000003"]["status"] == "incoming_pending"
    assert s.audit[-1]["event"] == "PAYMENT_AMOUNT_CONFLICT"


def test_pending_sms_twice_is_duplicate():
    s = FakeStore()
    service.ingest_sms_text(s, REAL_PENDING, "paste", "owner", no_ai)
    assert service.ingest_sms_text(s, REAL_PENDING, "paste", "owner", no_ai)["duplicates"] == 1
