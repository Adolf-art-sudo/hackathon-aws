"""NayaPay "You got Rs. X" e-mail: parser, ID rule, masking, ingest source and feed health.
All data is the owner's redacted sample (ALI KHAN is a made-up name)."""
from datetime import datetime, timezone

import pytest

from conftest import FakeStore, http
from paisa import handler, parser, service
from paisa.masking import public_payment
from paisa.parser import PKT


@pytest.fixture
def store():
    return FakeStore()


@pytest.fixture
def fake(monkeypatch):
    s = FakeStore()
    monkeypatch.setattr(handler, "_store", s)
    monkeypatch.setattr(handler, "_token", "s3cret-token")
    return s

TXN = "0a00aa0aa0aaa0000aa00a00"
SUBJECT = "You got Rs. 1 from ALI KHAN 🎉"
PLAIN = " 1 ALI KHAN 0a00aa0aa0aaa0000aa00a00 08 Dec 2026, 03:35 PM alikhan000 "
HTML_TEXT = ("Cha-Ching! ALI KHAN alikhan000@nayapay 08 Dec 2026, 03:35 PM Rs. 1 ... Principal Amount Rs. 1 "
             "Service Fee (Incl. Tax) Rs. 0 Amount Received Rs. 1 ... Transaction ID 0a00aa0aa0aaa0000aa00a00")
EMAIL = f"{SUBJECT}\n{PLAIN}\n{HTML_TEXT}"
FOOTER = "\nNeed help? Contact us at support. Unsubscribe | Privacy Policy © NayaPay"


def no_ai(_text):
    raise AssertionError("regex must handle this e-mail; the AI must not be called")


def test_sample_email_parses():
    [(p, raw)] = parser.parse_email(EMAIL)
    assert p.to_dict() == dict(txn_id=TXN, amount=1, received_at="2026-12-08T15:35:00+05:00", sender_name="Ali Khan",
                               sender_number=None, wallet="nayapay", status="unused", sender_handle="alikhan000")
    assert "Rs. 1" in raw and TXN in raw and "Cha-Ching" not in raw


def test_footer_and_emoji_stripped():
    [(p, _)] = parser.parse_email(EMAIL + FOOTER)
    assert p.txn_id == TXN
    cleaned = parser.clean_email(EMAIL + FOOTER)
    assert "Unsubscribe" not in cleaned and "🎉" not in cleaned


def test_subject_only_fallback_needs_an_id():
    assert parser.parse_email(f"{SUBJECT}\n{PLAIN}")[0][0].amount == 1  # bare 24-hex ID in the plain text
    assert parser.parse_email("You got Rs. 1,250 from ALI KHAN\n") == []  # no Transaction ID -> unreadable


def test_amount_from_body_preferred_and_conflict_rejected():
    ok = parser.parse_email(EMAIL.replace("Rs. 1 from", "Rs. 1,250.00 from").replace("Amount Received Rs. 1",
                                                                                      "Amount Received Rs. 1,250"))
    assert ok[0][0].amount == 1250
    assert parser.parse_email(EMAIL.replace("Amount Received Rs. 1", "Amount Received Rs. 900")) == []


def test_time_is_karachi_and_missing_time_uses_arrival():
    [(p, _)] = parser.parse_email(EMAIL.replace("03:35 PM", "12:05 AM"))
    assert p.received_at == "2026-12-08T00:05:00+05:00"
    arrived = datetime(2026, 12, 9, 10, 0, tzinfo=PKT).isoformat()
    no_time = EMAIL.replace("08 Dec 2026, 03:35 PM", "")
    assert parser.parse_email(no_time, arrived)[0][0].received_at == arrived


def test_not_a_nayapay_email_is_none():
    assert parser.parse_email("Your electricity bill is ready. Rs. 4,000 due.") is None
    assert parser.parse_email("") is None


@pytest.mark.parametrize("txn,ok", [("0a00aa0aa0aaa0000aa00a00", True), ("TX1234", True), ("708500000003", True),
                                    ("SAMPLE", False), ("PAYMENT", False), ("ABCDEFG", False), ("12345", False),
                                    ("AB 1234", False), ("", False), (None, False)])
def test_txn_id_rule(txn, ok):
    assert parser.valid_txn_id(txn) is ok


def test_ai_path_rejects_word_ids():
    base = {"amount": 500, "received_at": "2026-12-08T10:00:00+05:00", "wallet": "bank"}
    assert parser.validate_ai_payment({**base, "txn_id": "SAMPLE"}, None) is None
    assert parser.validate_ai_payment({**base, "txn_id": "TX1234"}, None).txn_id == "TX1234"


def test_ingest_stores_source_email_and_dedupes(store):
    r = service.ingest_sms_text(store, EMAIL, "email", "forwarder", no_ai)
    assert (r["added"], r["duplicates"], r["unreadable"]) == (1, 0, 0)
    item = store.payments[TXN]
    assert item["source"] == "email" and item["wallet"] == "nayapay" and item["status"] == "unused"
    assert "Cha-Ching" not in item["raw_sms"]
    r2 = service.ingest_sms_text(store, EMAIL, "email", "forwarder", no_ai)  # same e-mail forwarded twice
    assert (r2["added"], r2["duplicates"]) == (0, 1)


def test_conflicting_email_creates_nothing(store):
    bad = EMAIL.replace("Amount Received Rs. 1", "Amount Received Rs. 900")
    r = service.ingest_sms_text(store, bad, "email", "forwarder", no_ai)
    assert (r["added"], r["unreadable"]) == (0, 1) and not store.payments


def test_api_masks_payer_name_and_handle(store):
    service.ingest_sms_text(store, EMAIL, "email", "forwarder", no_ai)
    out = public_payment(store.payments[TXN])
    assert out["sender_name"] == "A** K***" and out["sender_handle"] == "al********@nayapay"
    blob = str(out).lower()
    assert "alikhan000" not in blob and "ali khan" not in blob and TXN not in blob


def test_feed_health_counts_email(store):
    now = datetime(2026, 12, 11, 10, 30, tzinfo=timezone.utc)  # FakeStore stamps audit events 15:00 PKT = 10:00 UTC
    assert service.feed_health(store, now)["status"] == "never"
    store.append_audit("EMAIL_INGEST", "forwarder", {"source": "email"})
    h = service.feed_health(store, now)
    assert h["status"] == "live" and h["last_email_at"] and h["last_sms_at"] == h["last_email_at"]


def test_ingest_endpoint_whitelists_source(fake):
    def post(body):
        return handler.main(http("POST", "/sms/ingest", body, {"token": "s3cret-token"}, user=None))
    r = post({"from": "service@nayapay.com", "text": EMAIL, "source": "email"})
    assert r["statusCode"] == 200 and fake.payments[TXN]["source"] == "email"
    assert any(a["event"] == "EMAIL_INGEST" for a in fake.audit)
    sms = "Rs. 1,500.00 received from SANA KHAN (03451234567) in your Easypaisa account. Trx ID 31234567890 at 11/12/2026 14:35."
    post({"text": sms, "source": "something-else"})
    assert fake.payments["31234567890"]["source"] == "forwarder"
