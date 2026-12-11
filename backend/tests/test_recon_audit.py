"""Step 5: business day, reconciliation math (every case, no rupee counted twice), hash-chained audit log."""
import json
from datetime import date, datetime

import pytest

from conftest import FakeStore, http, make_payment
from paisa import audit_chain, businessday, handler, owner_api, recon
from paisa.parser import PKT

DAY = date(2026, 12, 11)  # business day 11 Dec 04:00 -> 12 Dec 04:00 PKT
NOW = datetime(2026, 12, 12, 4, 0, 30, tzinfo=PKT)


def t(s):  # "11 10:00" -> ISO PKT
    d, hm = s.split()
    return f"2026-12-{d}T{hm}:00+05:00"


def pay(txn, amount, when, status="unused", **kw):
    p = make_payment(txn_id=txn, amount=amount, received_at=t(when), status=status)
    p.update(kw)
    return p


def chk(cid, helper, verdict, when, amount, txn=None, matched=None, **kw):
    item = {"check_id": cid, "helper_id": helper, "helper_name": helper.title(), "created_at": t(when),
            "day": t(when)[:10], "extracted": {"is_payment": True, "amount": amount, "txn_id": txn,
                                                "time": t(when), "sender_name": None, "sender_number": None,
                                                "wallet": "DemoPay"},
            "verdict": verdict, "matched_txn_id": matched, "detail": {}, "recheck_until": None,
            "released": False, "release_reason": None}
    item.update(kw)
    return item


def sample_day():
    s = FakeStore()
    payments = [
        pay("110000000001", 2500, "11 10:00", "used", claimed_by_check_id="c1"),   # P1 claimed by PAKKA c1
        pay("110000000002", 1800, "11 11:00"),                                    # P2 no check
        pay("110000000003", 900, "12 03:00"),                                     # P3 after midnight, still day 11
        pay("110000000004", 700, "12 04:30"),                                     # P4 next business day
        pay("110000000005", 20000, "11 12:00", "incoming_pending"),               # P5 kacha
        pay("110000000006", 5000, "11 12:35", "incoming_pending"),                # P6 kacha, linked to release c5
        pay("110000000007", 3000, "11 13:00"),                                    # P7 candidate of PROBABLE c6
        pay("110000000010", 1000, "11 15:00", "used", claimed_by_check_id="c8"),  # P10 paid after release c8
        pay("110000000011", 650, "10 20:00", "unused", credited_at=t("11 09:00")),  # promoted kacha -> pakka day 11
    ]
    s.payments = {p["txn_id"]: p for p in payments}
    rel = lambda code: {"released": True, "release_reason": {"code": code, "text": None}, "released_at": t("11 13:00")}
    for c in [
        chk("c1", "bilal", "PAKKA", "11 10:01", 2500, "110000000001", "110000000001", detail={"actual_amount": 2500}),
        chk("c2", "bilal", "AMOUNT_MISMATCH", "11 10:30", 12000, "110000000099", "110000000099",
            detail={"actual_amount": 1200, "screenshot_amount": 12000}),
        chk("c3", "usman", "ALREADY_USED", "11 11:30", 2500, "110000000001", "110000000001"),
        chk("c4", "usman", "NOT_FOUND", "11 12:30", 4000, "999000111222", **rel("rush")),
        chk("c5", "bilal", "NOT_YET", "11 12:40", 5000, "110000000006", "110000000006",
            detail={"pending": True, "actual_amount": 5000}, recheck_until=t("11 13:15"), **rel("regular")),
        chk("c6", "bilal", "PROBABLE", "11 13:10", 3000, None, "110000000007", detail={"actual_amount": 3000}),
        chk("c7", "usman", "PROBABLE", "11 14:00", 600, None, None),
        chk("c8", "bilal", "PAKKA", "11 14:30", 1000, "110000000010", "110000000010",
            detail={"actual_amount": 1000}, **rel("owner_ok")),
        chk("c9", "bilal", "NOT_PAYMENT", "12 03:59", None),
        chk("c10", "bilal", "PAKKA", "12 04:00", 700, "110000000004", "110000000004"),  # next business day
    ]:
        s.checks[c["check_id"]] = c
    return s


# ---- business day -----------------------------------------------------------------------------
@pytest.mark.parametrize("moment,expected", [
    ("2026-12-12T03:59:59+05:00", date(2026, 12, 11)),
    ("2026-12-12T04:00:00+05:00", date(2026, 12, 12)),
    ("2026-12-11T04:00:00+05:00", date(2026, 12, 11)),
    ("2026-12-11T22:59:00+00:00", date(2026, 12, 11)),  # 03:59 PKT next morning, given in UTC
    ("2026-12-11T23:00:00+00:00", date(2026, 12, 12)),
])
def test_business_day_cutoff(moment, expected):
    assert businessday.business_date(datetime.fromisoformat(moment)) == expected


def test_cutoff_is_configurable(monkeypatch):
    monkeypatch.setenv("BUSINESS_DAY_START_HOUR", "0")
    assert businessday.business_date(datetime.fromisoformat("2026-12-12T01:30:00+05:00")) == date(2026, 12, 12)
    assert businessday.window(DAY)[0].isoformat() == "2026-12-11T00:00:00+05:00"


def test_window_and_calendar_days():
    start, end = businessday.window(DAY)
    assert (start.isoformat(), end.isoformat()) == ("2026-12-11T04:00:00+05:00", "2026-12-12T04:00:00+05:00")
    assert businessday.calendar_days(DAY) == ["2026-12-11", "2026-12-12"]


# ---- reconciliation ---------------------------------------------------------------------------
def test_reconciliation_sample_day_every_case():
    r = recon.compute(sample_day(), DAY, NOW)
    # Pakka: P1 2500 + P2 1800 + P3 900 (02:00-04:00 belongs to the day) + P7 3000 + P10 1000 + P11 650 (credited
    # on the 11th) = 9850. Not P4 (next business day).
    assert r["totals"]["pakka"] == 9850
    # Kacha: P5 20000 + P6 5000 (release c5 links to P6: counted once) + c4 4000 (released, unpaid)
    # + c7 600 (PROBABLE, no payment yet). c6's candidate P7 already arrived -> Pakka only.
    assert r["totals"]["kacha"] == 29600
    assert r["totals"]["kacha_by_kind"] == {"pending_payment": 25000, "released_unpaid": 4000, "probable_awaiting": 600}
    assert r["totals"]["checks"] == 9  # c10 at 04:00 is the next day

    h = {x["helper_id"]: x for x in r["helpers"]}
    assert {k: h["bilal"][k] for k in ("checks", "pakka_count", "pakka_total", "amount_mismatch", "already_used",
                                         "not_payment")} == dict(checks=6, pakka_count=2, pakka_total=3500,
                                                                 amount_mismatch=1, already_used=0, not_payment=1)
    assert {k: h["usman"][k] for k in ("checks", "pakka_count", "already_used", "not_found")} == \
        dict(checks=3, pakka_count=0, already_used=1, not_found=1)
    rel = {x["check_id"]: x for x in h["bilal"]["releases"] + h["usman"]["releases"]}
    assert (rel["c8"]["paid_later"], rel["c8"]["current_verdict"]) == (True, "PAKKA")  # "baad mein aa gaye"
    assert (rel["c4"]["paid_later"], rel["c4"]["amount"], rel["c4"]["reason"]["code"]) == (False, 4000, "rush")
    assert rel["c5"]["current_verdict"] == "NOT_YET" and not rel["c5"]["paid_later"]

    assert sorted(p["amount"] for p in r["payments_without_check"]) == [650, 900, 1800]  # not P7: c6 refers to it
    assert sorted(c["check_id"] for c in r["probable_awaiting"]) == ["c6", "c7"]
    assert sorted(p["amount"] for p in r["pending_payments"]) == [5000, 20000]
    assert "fraud" not in json.dumps(r).lower() and "fake" not in json.dumps(r).lower()


def test_release_linked_to_incoming_pending_counted_once():
    s = FakeStore()
    s.payments["110000000006"] = pay("110000000006", 5000, "11 12:35", "incoming_pending")
    s.checks["c5"] = chk("c5", "bilal", "NOT_YET", "11 12:40", 5000, "110000000006", "110000000006",
                         detail={"pending": True, "actual_amount": 5000}, recheck_until=t("11 13:15"),
                         released=True, release_reason={"code": "regular", "text": None}, released_at=t("11 12:41"))
    r = recon.compute(s, DAY, NOW)
    assert r["totals"]["kacha"] == 5000 and r["totals"]["kacha_by_kind"] == {"pending_payment": 5000}
    assert r["totals"]["pakka"] == 0
    # ...and once the credited SMS arrives the same 5000 moves to Pakka, leaving Kacha empty.
    s.payments["110000000006"].update(status="unused", credited_at=t("11 16:00"))
    r = recon.compute(s, DAY, NOW)
    assert (r["totals"]["pakka"], r["totals"]["kacha"]) == (5000, 0)


def test_two_releases_of_one_receipt_counted_once():
    s = FakeStore()
    for cid in ("a", "b"):
        s.checks[cid] = chk(cid, "bilal", "NOT_FOUND", "11 12:00", 4000, "999000111222", released=True,
                            release_reason={"code": "rush", "text": None}, released_at=t("11 12:01"))
    assert recon.compute(s, DAY, NOW)["totals"]["kacha"] == 4000


def test_kacha_sources_are_extensible(monkeypatch):
    s = sample_day()
    cheque = lambda ctx: [recon.KachaItem("cheque:1", 15000, "cheque", {})]
    monkeypatch.setattr(recon, "KACHA_SOURCES", recon.KACHA_SOURCES + [cheque])
    assert recon.compute(s, DAY, NOW)["totals"]["kacha"] == 29600 + 15000


def test_reconciliation_endpoint_owner_only(monkeypatch):
    s = sample_day()
    monkeypatch.setattr(handler, "_store", s)
    r = handler.main(http("GET", "/reconciliation", qs={"date": "2026-12-11"}))
    assert r["statusCode"] == 200 and json.loads(r["body"])["totals"]["pakka"] == 9850
    assert handler.main(http("GET", "/reconciliation", qs={"date": "2026-12-11"}, user="bilal"))["statusCode"] == 403
    assert handler.main(http("GET", "/reconciliation", qs={"date": "11-12-2026"}))["statusCode"] == 400
    for path in ("/audit", "/audit/verify"):
        assert handler.main(http("GET", path, user="bilal"))["statusCode"] == 403


def test_daily_task_snapshot_alert_idempotent(monkeypatch):
    s = sample_day()
    monkeypatch.setattr(handler, "_store", s)
    out = handler.main({"task": "daily_reconciliation"})  # how EventBridge Scheduler invokes the Lambda
    assert set(out) == {"date", "totals"}
    out = owner_api.daily_task(s, NOW)
    assert out == {"date": "2026-12-11", "totals": recon.compute(s, DAY, NOW)["totals"]}
    owner_api.daily_task(s, NOW)  # retry: no second alert
    daily = [a for a in s.alerts.values() if a.get("kind") == "daily" and a["date"] == "2026-12-11"]
    assert len(daily) == 1 and json.loads(s.snapshots["2026-12-11"]["report"])["totals"]["pakka"] == 9850
    body = json.loads(handler.main(http("GET", "/alerts"))["body"])
    assert any(a["kind"] == "daily" and a["date"] == "2026-12-11" for a in body["alerts"])


def test_http_event_cannot_trigger_daily_task(monkeypatch):
    monkeypatch.setattr(handler, "_store", FakeStore())
    ev = http("GET", "/nope", user=None)
    ev["task"] = "daily_reconciliation"
    assert handler.main(ev)["statusCode"] == 404


def test_helper_today_list_uses_business_day(monkeypatch):
    s = sample_day()
    monkeypatch.setattr(handler, "_store", s)
    body = json.loads(handler.main(http("GET", "/checks", qs={"day": "2026-12-11"}, user="bilal"))["body"])
    ids = {c["check_id"] for c in body["checks"]}
    assert "c9" in ids and "c10" not in ids  # 03:59 yes, 04:00 belongs to the next day


# ---- hash-chained audit log -------------------------------------------------------------------
def chained(n=6):
    s = FakeStore()
    for i in range(n):
        s.append_audit("CHECK_CREATED", "bilal" if i % 2 else "usman", {"check_id": f"c{i}", "amount": 100 * i})
    return s


def test_chain_verifies_ok():
    s = chained()
    assert audit_chain.verify(s.audit_entries(), s.audit_head()) == {"ok": True, "entries": 6, "unchained": 0,
                                                                    "last_seq": 6}


def test_chain_detects_edited_entry():
    s = chained()
    s.audit[2]["details"]["amount"] = 999999  # someone edits entry #3 in the table
    r = audit_chain.verify(s.audit_entries(), s.audit_head())
    assert (r["ok"], r["broken_at"], r["reason"]) == (False, 3, "edited")


def test_chain_detects_edit_with_recomputed_hash():
    s = chained()
    e = s.audit[2]
    e["actor"] = "owner"
    e["hash"] = audit_chain.entry_hash(e["prev_hash"], e)  # forger fixes this entry's hash...
    r = audit_chain.verify(s.audit_entries(), s.audit_head())
    assert (r["ok"], r["broken_at"], r["reason"]) == (False, 4, "link")  # ...but the next link breaks


def test_chain_detects_deleted_entry():
    s = chained()
    del s.audit[3]
    r = audit_chain.verify(s.audit_entries(), s.audit_head())
    assert (r["ok"], r["broken_at"], r["reason"]) == (False, 4, "missing")


def test_chain_detects_deleted_newest_entry():
    s = chained()
    s.audit.pop()
    r = audit_chain.verify(s.audit_entries(), s.audit_head())
    assert (r["ok"], r["broken_at"], r["reason"]) == (False, 6, "missing")


def test_old_unchained_entries_reported_not_broken():
    s = chained(3)
    s.audit.insert(0, {"day": "2026-12-10", "sk": "x", "ts": "2026-12-10T10:00:00+05:00", "event": "OLD",
                       "actor": "owner", "details": {}})
    r = audit_chain.verify(s.audit_entries(), s.audit_head())
    assert r["ok"] and r["unchained"] == 1 and r["entries"] == 3


def test_hash_survives_dynamodb_decimals():
    from decimal import Decimal
    s = chained(2)
    e = dict(s.audit[1])
    e["seq"], e["details"] = Decimal(e["seq"]), {k: Decimal(v) if isinstance(v, int) else v
                                                 for k, v in e["details"].items()}
    assert audit_chain.entry_hash(e["prev_hash"], e) == e["hash"]


def test_verify_and_timeline_endpoints(monkeypatch):
    s = FakeStore()
    monkeypatch.setattr(handler, "_store", s)
    s.append_audit("CHECK_CREATED", "bilal", {"check_id": "a"}, ts="2026-12-11T23:30:00+05:00")
    s.append_audit("CHECK_RELEASED", "bilal", {"check_id": "a"}, ts="2026-12-12T01:00:00+05:00")
    s.append_audit("CHECK_CREATED", "usman", {"check_id": "b"}, ts="2026-12-12T05:00:00+05:00")
    body = json.loads(handler.main(http("GET", "/audit/verify"))["body"])
    assert body["ok"] is True
    body = json.loads(handler.main(http("GET", "/audit", qs={"date": "2026-12-11", "helper": "bilal"}))["body"])
    assert [e["event"] for e in body["entries"]] == ["CHECK_CREATED", "CHECK_RELEASED"]
    body = json.loads(handler.main(http("GET", "/audit", qs={"date": "2026-12-11", "helper": "usman"}))["body"])
    assert body["entries"] == []


def test_manual_rerun_only_for_finished_days():
    s = sample_day()
    assert owner_api.daily_task(s, datetime(2026, 12, 12, 22, 0, tzinfo=PKT), day="2026-12-11")["date"] == "2026-12-11"
    with pytest.raises(ValueError):
        owner_api.daily_task(s, datetime(2026, 12, 11, 22, 0, tzinfo=PKT), day="2026-12-11")  # day not over yet
