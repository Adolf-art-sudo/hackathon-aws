"""Parser tests.

SAMPLE (made-up) formats plus the owner's REAL formats, redacted by the owner (names, numbers and IDs
replaced; wording and amounts exact). Keep everything redacted: the repo is public.
"""
import pytest

from paisa import parser

JAZZ = ("You have received Rs 2,500.00 from ALI RAZA 03001234567 on 11-Dec-2026 at 14:32. "
        "TID: 012345678901. Your JazzCash balance is Rs 10,250.00")
EASY = ("Rs. 1,500.00 received from SANA KHAN (03451234567) in your Easypaisa account. "
        "Trx ID 31234567890 at 11/12/2026 14:35. Balance: Rs. 8,000.00")

SAMPLE_FORMATS = [
    (JAZZ, dict(txn_id="012345678901", amount=2500, received_at="2026-12-11T14:32:00+05:00",
                sender_name="Ali Raza", sender_number="03001234567", wallet="jazzcash", status="unused", sender_handle=None)),
    (EASY, dict(txn_id="31234567890", amount=1500, received_at="2026-12-11T14:35:00+05:00",
                sender_name="Sana Khan", sender_number="03451234567", wallet="easypaisa", status="unused", sender_handle=None)),
]
@pytest.mark.parametrize("sms,expected", SAMPLE_FORMATS)
def test_known_formats(sms, expected):
    [p] = parser.parse_known(sms)
    assert p.to_dict() == expected


def test_many_sms_pasted_together_without_blank_lines():
    found = parser.parse_known(JAZZ + "\n" + EASY)
    assert {p.txn_id for p in found} == {"012345678901", "31234567890"}


def test_same_txn_twice_in_paste_is_returned_once():
    assert len(parser.parse_known(JAZZ + "\n\n" + JAZZ)) == 1


def test_amount_without_decimals_and_pkr_prefix():
    sms = JAZZ.replace("Rs 2,500.00", "PKR 2500")
    assert parser.parse_known(sms)[0].amount == 2500


def test_plus92_number_normalised():
    sms = JAZZ.replace("03001234567", "+923001234567")
    assert parser.parse_known(sms)[0].sender_number == "03001234567"


@pytest.mark.parametrize("text", [
    "Your OTP for JazzCash login is 482913. Do not share it with anyone.",
    "You have sent Rs 1,000.00 to USMAN ALI 03111234567 on 11-Dec-2026 at 15:10. TID: 012345679001.",
    "Get 10GB bundle for Rs 300 only! Dial *123#",
    "Salam bhai kal milte hain",
])
def test_non_payment_sms_not_parsed_and_not_sent_to_ai(text):
    assert parser.parse_known(text) == []
    assert parser.looks_like_payment(text) is False


def test_unknown_payment_format_is_flagged_for_ai():
    assert parser.looks_like_payment("PKR 700 credited to your wallet by Hamza. Ref 99887766") is True


def test_split_messages_on_blank_lines():
    assert parser.split_messages("a\n\n\nb\r\n\r\nc") == ["a", "b", "c"]


class TestValidateAi:
    SMS = "PKR 700 credited to your wallet by Hamza 03001112223. Ref 99887766 on 11 Dec 2026 4:05pm"

    def test_grounded_payment_accepted(self):
        p = parser.validate_ai_payment(
            {"txn_id": "99887766", "amount": 700, "received_at": "2026-12-11T16:05:00",
             "sender_name": "hamza", "sender_number": "03001112223", "wallet": "JazzCash"}, self.SMS)
        assert p.txn_id == "99887766" and p.amount == 700 and p.wallet == "jazzcash"
        assert p.received_at == "2026-12-11T16:05:00+05:00"  # naive time assumed PKT

    def test_hallucinated_txn_rejected(self):
        assert parser.validate_ai_payment(
            {"txn_id": "11112222", "amount": 700, "received_at": "2026-12-11T16:05:00+05:00"}, self.SMS) is None

    def test_hallucinated_amount_rejected(self):
        assert parser.validate_ai_payment(
            {"txn_id": "99887766", "amount": 7000, "received_at": "2026-12-11T16:05:00+05:00"}, self.SMS) is None

    @pytest.mark.parametrize("bad", [
        {"txn_id": None, "amount": 700, "received_at": "2026-12-11T16:05:00"},
        {"txn_id": "99887766", "amount": None, "received_at": "2026-12-11T16:05:00"},
        {"txn_id": "99887766", "amount": 700, "received_at": "yesterday"},
        {"txn_id": "99887766", "amount": -5, "received_at": "2026-12-11T16:05:00"},
    ])
    def test_incomplete_rejected(self, bad):
        assert parser.validate_ai_payment(bad, None) is None


@pytest.mark.parametrize("text,expected", [
    ("2026-12-11T14:03:00+05:00", "2026-12-11T14:03:00+05:00"),
    ("2026-12-11T14:03:00", "2026-12-11T14:03:00+05:00"),
    ("11 Dec 2026, 02:03 PM", "2026-12-11T14:03:00+05:00"),
    ("11 dec 2026 2:03 pm", "2026-12-11T14:03:00+05:00"),
    ("11 December 2026, 14:03", "2026-12-11T14:03:00+05:00"),
    ("11-Dec-2026 14:03", "2026-12-11T14:03:00+05:00"),
    ("11/12/2026 14:03", "2026-12-11T14:03:00+05:00"),
    ("Dec 11, 2026 2:03 PM", "2026-12-11T14:03:00+05:00"),
    ("yesterday", None), (None, None), ("", None),
])
def test_parse_any_time(text, expected):
    assert parser.parse_any_time(text) == expected


@pytest.mark.parametrize("value,expected", [
    (2500, 2500), (2500.0, 2500), ("2,500.00", 2500), ("Rs 2,500", 2500), ("PKR 640", 640),
    (-5, None), ("-1,000", None), ("- Rs 200.00", None), (None, None), ("abc", None), (0, None), (True, None),
])
def test_parse_amount(value, expected):
    assert parser.parse_amount(value) == expected


# ---- Owner's REAL formats (redacted by the owner: names/numbers/IDs replaced; wording + amounts exact) ----
REAL_OUT_1 = ("Dear ALI KHAN, an amount of Rs. 1460 has been successfully sent to BILAL AHMED of IBAN No: **1234 "
              "on 2026-11-21 at 02:47:56. TID:496000000001 via RAAST")
REAL_OUT_2 = ("Dear ALI KHAN, an amount of Rs. 200 has been successfully sent to USMAN TARIQ of IBAN No: **5678 "
              "on 2026-11-20 at 22:41:40. TID:496000000002 via RAAST")
REAL_PENDING = ("Rs 20,000.00 will be received within 30 minutes from KHAN TRADERS JazzCash A/C: 03001234567 "
                "in your NAYAPAY A/C: 03007654321. TID: 708500000003")
ARRIVED = "2026-12-11T21:30:00+05:00"


@pytest.mark.parametrize("sms", [REAL_OUT_1, REAL_OUT_2])
def test_real_outgoing_raast_is_ignored(sms):
    assert parser.parse_known(sms) == []
    assert parser.looks_like_payment(sms) is False  # never even sent to AI


def test_real_pending_is_incoming_pending_not_received():
    [p] = parser.parse_known(REAL_PENDING, ARRIVED)
    assert p.to_dict() == dict(txn_id="708500000003", amount=20000, received_at=ARRIVED, sender_name="Khan Traders",
                               sender_number="03001234567", wallet="nayapay", status="incoming_pending", sender_handle=None)


def test_real_formats_pasted_together():
    found = parser.parse_known("\n\n".join([REAL_OUT_1, REAL_PENDING, REAL_OUT_2]), ARRIVED)
    assert [(p.txn_id, p.status) for p in found] == [("708500000003", "incoming_pending")]


def test_sent_to_your_account_is_not_treated_as_outgoing():
    assert parser.looks_like_payment("Rs 500 has been sent to your account by ALI. Ref 12345678 received") is True


@pytest.mark.parametrize("wallet,expected", [("NAYAPAY", "nayapay"), ("SadaPay", "sadapay"), ("Raast", "raast"),
                                             ("Meezan Bank", "bank"), ("JazzCash", "jazzcash"), (None, "unknown")])
def test_wallet_agnostic(wallet, expected):
    assert parser.normalize_wallet(wallet) == expected


def test_ai_cannot_turn_will_be_received_into_received():
    sms = "PKR 4,000 will be credited to your SadaPay shortly from AMIR. Ref 55554444"
    raw = {"is_payment_received": True, "is_pending": False, "txn_id": "55554444", "amount": 4000}
    p = parser.validate_ai_payment(raw, sms, ARRIVED)
    assert p.status == "incoming_pending" and p.received_at == ARRIVED and p.wallet == "unknown"
