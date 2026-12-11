"""Step 6: owner dashboard = the Step 5 reconciliation for today + a ranked chase list. No math of its own."""
import json
from datetime import date, datetime

from conftest import FakeStore, http
from paisa import handler, owner_api, recon
from paisa.parser import PKT
from test_recon_audit import chk, pay, sample_day, t

DAY = date(2026, 12, 11)
NOW = datetime(2026, 12, 11, 20, 0, tzinfo=PKT)  # inside business day 11 Dec


def dash(store, now=NOW):
    captured = {}
    owner_api.dashboard({}, lambda code, body: captured.update(code=code, body=body) or body, store, {"sub": "owner"}, now)
    return captured["body"]


def test_totals_equal_reconciliation_for_the_same_day():
    s = sample_day()
    d = dash(s)
    r = recon.compute(s, DAY, NOW)
    assert d["totals"]["pakka"] == r["totals"]["pakka"] == 9850
    assert d["totals"]["kacha"] == r["totals"]["kacha"] == 29600
    assert d["totals"]["kacha_by_kind"] == r["totals"]["kacha_by_kind"]
    assert sum(i["amount"] for i in d["chase"]) == d["totals"]["kacha"]  # the list adds up to the headline


def test_chase_list_ranked_by_amount_then_age_and_covers_every_source():
    d = dash(sample_day())
    assert [(i["kind"], i["amount"]) for i in d["chase"]] == [
        ("pending_payment", 20000), ("pending_payment", 5000), ("released_unpaid", 4000),
        ("probable_awaiting", 600)]  # c6's candidate (Rs 3,000) already arrived: Pakka, so not chased
    first_release = next(i for i in d["chase"] if i["kind"] == "released_unpaid")
    assert first_release["ref"]["helper_name"] == "Usman" and first_release["ref"]["reason"]["code"] == "rush"
    assert first_release["at"] == t("11 13:00")


def test_release_linked_to_pending_payment_is_one_chase_line():
    d = dash(sample_day())
    assert sum(1 for i in d["chase"] if i["key"] == "txn:110000000006") == 1  # c5 + P6 = Rs 5,000 once


def test_equal_amounts_oldest_first():
    s = FakeStore()
    s.payments = {p["txn_id"]: p for p in [pay("110000000001", 1000, "11 15:00", "incoming_pending"),
                                           pay("110000000002", 1000, "11 09:00", "incoming_pending")]}
    d = dash(s)
    assert [i["ref"]["txn_ref"] for i in d["chase"]] == ["••••0002", "••••0001"]


def test_empty_state_everything_pakka():
    s = FakeStore()
    s.payments = {"110000000001": pay("110000000001", 2500, "11 10:00", "used", claimed_by_check_id="c1")}
    s.checks["c1"] = chk("c1", "bilal", "PAKKA", "11 10:01", 2500, "110000000001", "110000000001")
    d = dash(s)
    assert d["totals"] == {"pakka": 2500, "kacha": 0, "kacha_by_kind": {}}
    assert d["chase"] == [] and d["older"] == []


def test_older_unpaid_releases_listed_apart_from_totals():
    s = sample_day()
    rel = {"released": True, "release_reason": {"code": "regular", "text": None}, "released_at": t("08 15:30")}
    s.checks["c11"] = chk("c11", "bilal", "NOT_FOUND", "08 15:00", 1500, "999000111333", **rel)
    s.checks["c12"] = chk("c12", "bilal", "PAKKA", "09 10:00", 900, "110000000002", "110000000002", **rel)  # paid
    before = dash(sample_day())
    d = dash(s)
    assert [(i["amount"], i["ref"]["check_id"]) for i in d["older"]] == [(1500, "c11")]
    assert d["totals"] == before["totals"] and d["chase"] == before["chase"]  # totals unchanged by older items


def test_older_release_vanishes_when_its_payment_arrives():
    s = sample_day()
    rel = {"released": True, "release_reason": {"code": "rush", "text": None}, "released_at": t("08 15:30")}
    s.checks["c11"] = chk("c11", "bilal", "NOT_FOUND", "08 15:00", 1500, "110000000099", **rel)
    s.payments["110000000099"] = pay("110000000099", 1500, "11 16:00", "unused")
    assert dash(s)["older"] == []


def test_endpoint_owner_only_and_returns_shape():
    s = sample_day()
    import paisa.handler as h
    h._store = s
    r = h.main(http("GET", "/dashboard"))
    assert r["statusCode"] == 200
    body = json.loads(r["body"])
    assert set(body) == {"date", "generated_at", "totals", "chase", "older", "alerts_unseen"}
    for user in ("bilal", None):
        assert h.main(http("GET", "/dashboard", user=user))["statusCode"] in (401, 403)
    assert h.main(http("GET", "/dashboard", user="bilal"))["statusCode"] == 403
