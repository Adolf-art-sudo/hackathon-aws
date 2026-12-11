"""Step 4: login + lockout, server-side role enforcement, release flow, owner decisions, SAMPLE reset."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from conftest import FakeStore, add_user, bearer, http, make_payment
from paisa import auth, checks, checks_api, handler

TXN = "77001234567"


def call(method, path, body=None, qs=None, user="owner", headers=None):
    r = handler.main(http(method, path, body, qs, user, headers))
    return r["statusCode"], json.loads(r["body"])


@pytest.fixture
def s(monkeypatch):
    store = FakeStore()
    for uid, pin in (("owner", "482915"), ("bilal", "1357"), ("usman", "975310")):
        add_user(store, uid, pin)
    monkeypatch.setattr(handler, "_store", store)
    monkeypatch.setattr(checks_api, "_s3", DeletingS3())
    monkeypatch.setenv("SCREENSHOTS_BUCKET", "b")
    return store


class DeletingS3:
    def __init__(self):
        self.deleted = []

    def delete_objects(self, Bucket, Delete):
        self.deleted += [o["Key"] for o in Delete["Objects"]]


def put_check(store, check_id, verdict, helper="bilal", txn=None, amount=2500, **kw):
    item = {"check_id": check_id, "helper_id": helper, "helper_name": helper.title(), "day": "2026-12-11",
            "created_at": "2026-12-11T14:00:00+05:00", "screenshot_s3_key": f"checks/2026-12-11/{helper}/{check_id}.jpg",
            "extracted": {"is_payment": True, "amount": amount, "txn_id": txn, "time": "2026-12-11T14:00:00+05:00",
                          "sender_name": None, "sender_number": None, "wallet": "DemoPay"},
            "verdict": verdict, "matched_txn_id": None, "detail": {}, "recheck_until": None,
            "released": False, "release_reason": None, **kw}
    store.checks[check_id] = item
    return item


def cid(n):
    return f"{n:032x}"


# ---- login + lockout --------------------------------------------------------------------------
def test_pins_are_hashed_never_plain(s):
    u = s.users["bilal"]
    assert "1357" not in json.dumps(u) and len(u["pin_hash"]) == 64 and len(u["salt"]) == 32


def test_login_ok_returns_role_token(s):
    code, body = call("POST", "/auth/login", {"user_id": "bilal", "pin": "1357"}, user=None)
    assert code == 200 and body["user"] == {"user_id": "bilal", "name": "Bilal", "role": "helper"}
    session = auth.read_token(body["token"])
    assert session["role"] == "helper" and session["sub"] == "bilal"
    assert body["exp"] - time.time() <= 12 * 3600 + 5


def test_users_list_has_no_secrets(s):
    _, body = call("GET", "/auth/users", user=None)
    assert [u["name"] for u in body["users"]][0] == "Maalik"
    assert "pin" not in json.dumps(body) and "salt" not in json.dumps(body)


def test_lockout_after_5_wrong_pins_for_5_minutes(s):
    for i in range(4):
        assert call("POST", "/auth/login", {"user_id": "bilal", "pin": "0000"}, user=None)[0] == 401
    code, body = call("POST", "/auth/login", {"user_id": "bilal", "pin": "0000"}, user=None)
    assert code == 423 and body["locked_until"] - time.time() == pytest.approx(300, abs=5)
    # even the right PIN is refused while locked
    assert call("POST", "/auth/login", {"user_id": "bilal", "pin": "1357"}, user=None)[0] == 423
    assert [a["event"] for a in s.audit].count("LOGIN_LOCKED") == 1
    # 5 minutes later the right PIN works and the counter resets
    assert auth.login(s, "bilal", "1357", now=time.time() + 301)["user"]["user_id"] == "bilal"
    assert s.users["bilal"]["failed"] == 0


def test_parallel_guesses_cannot_exceed_5(s):
    barrier = Barrier(20)

    def guess(i):
        barrier.wait()
        try:
            return "ok" if auth.login(s, "usman", f"{100000 + i}") else "wrong"
        except auth.Locked:
            return "locked"
    with ThreadPoolExecutor(20) as pool:
        results = list(pool.map(guess, range(20)))
    assert results.count("wrong") + results.count("locked") == 20
    assert len([a for a in s.audit if a["event"] == "LOGIN_FAILED"]) == 5  # only 5 PINs ever checked


def test_success_resets_failed_counter(s):
    auth.login(s, "bilal", "0000")
    auth.login(s, "bilal", "0000")
    assert auth.login(s, "bilal", "1357") and s.users["bilal"]["failed"] == 0


def test_unknown_user_and_bad_pin_shape(s):
    assert call("POST", "/auth/login", {"user_id": "nobody", "pin": "1234"}, user=None)[0] == 401
    assert call("POST", "/auth/login", {"user_id": "../x", "pin": "1234"}, user=None)[0] == 401
    assert call("POST", "/auth/login", {"user_id": "bilal", "pin": "12"}, user=None)[0] == 401


# ---- tokens + role enforcement ----------------------------------------------------------------
OWNER_ENDPOINTS = [
    ("POST", "/sms/paste", {"text": "x"}),
    ("POST", "/payments/import-history", {}),
    ("GET", "/payments", None),
    ("GET", "/feed/health", None),
    ("GET", "/alerts", None),
    ("POST", "/alerts/seen", {}),
    ("GET", "/admin/sample-data", None),
    ("POST", "/admin/sample-data/reset", {"confirm": "RESET"}),
    ("POST", f"/checks/{cid(1)}/decision", {"decision": "confirm"}),
    ("POST", f"/payments/{TXN}/confirm", None),
]


@pytest.mark.parametrize("method,path,body", OWNER_ENDPOINTS)
def test_helper_gets_403_on_every_owner_endpoint(s, method, path, body):
    s.payments[TXN] = make_payment(status="incoming_pending")
    s.payments[TXN]["sample"] = True
    put_check(s, cid(1), "PROBABLE", sample=True)
    before = json.dumps([s.payments, s.checks], default=str)
    assert call(method, path, body, user="bilal")[0] == 403
    assert json.dumps([s.payments, s.checks], default=str) == before  # nothing happened
    assert s.audit[-1]["event"] == "ACCESS_DENIED"


@pytest.mark.parametrize("method,path,body", OWNER_ENDPOINTS + [("GET", "/checks", None), ("GET", "/auth/me", None)])
def test_no_token_or_bad_token_is_401(s, method, path, body):
    assert call(method, path, body, user=None)[0] == 401
    good = bearer("owner")["authorization"]
    tampered = good[:-3] + ("AAA" if not good.endswith("AAA") else "BBB")
    assert call(method, path, body, headers={"authorization": tampered})[0] == 401


def test_forged_role_in_payload_is_rejected(s):
    token, _ = auth.make_token(s.users["bilal"])
    body, sig = token.split(".")
    payload = json.loads(auth._unb64(body))
    payload["role"] = "owner"
    forged = auth._b64(json.dumps(payload).encode()) + "." + sig
    assert call("GET", "/payments", headers={"authorization": f"Bearer {forged}"})[0] == 401


def test_expired_token_rejected():
    token, exp = auth.make_token({"user_id": "owner", "role": "owner", "name": "M"}, now=time.time() - 13 * 3600)
    assert auth.read_token(token) is None


def test_helper_sees_only_own_checks(s):
    put_check(s, cid(1), "PAKKA", helper="bilal")
    put_check(s, cid(2), "PAKKA", helper="usman")
    _, mine = call("GET", "/checks", qs={"day": "2026-12-11"}, user="bilal")
    assert [c["check_id"] for c in mine["checks"]] == [cid(1)]
    assert "helper_name" not in mine["checks"][0]  # owner-only field
    assert call("GET", f"/checks/{cid(2)}", user="bilal")[0] == 403
    _, everyone = call("GET", "/checks", qs={"day": "2026-12-11"})
    assert len(everyone["checks"]) == 2 and everyone["checks"][0]["helper_name"]


def test_helper_cannot_release_someone_elses_check(s):
    put_check(s, cid(2), "NOT_FOUND", helper="usman")
    assert call("POST", f"/checks/{cid(2)}/release", {"reason": "rush"}, user="bilal")[0] == 403
    assert not s.checks[cid(2)]["released"]


# ---- release flow -----------------------------------------------------------------------------
@pytest.mark.parametrize("verdict", ["NOT_YET", "NOT_FOUND", "PROBABLE"])
def test_release_flow_logs_and_alerts(s, verdict):
    put_check(s, cid(1), verdict, recheck_until="2999-01-01T00:00:00+05:00")
    code, body = call("POST", f"/checks/{cid(1)}/release", {"reason": "regular"}, user="bilal")
    assert code == 200 and body["released"] and body["release_reason"] == {"code": "regular", "text": None}
    [alert] = s.alerts.values()
    assert (alert["helper_id"], alert["amount"], alert["verdict_at_release"]) == ("bilal", 2500, verdict)
    released = [a for a in s.audit if a["event"] == "CHECK_RELEASED"]
    assert released and released[0]["actor"] == "bilal"
    # cannot be undone / repeated
    assert call("POST", f"/checks/{cid(1)}/release", {"reason": "rush"}, user="bilal")[0] == 409
    assert len(s.alerts) == 1 and s.checks[cid(1)]["release_reason"]["code"] == "regular"


def test_release_requires_a_reason(s):
    put_check(s, cid(1), "NOT_FOUND")
    for body in ({}, {"reason": "because"}, {"reason": "other"}, {"reason": "other", "text": "   "}):
        assert call("POST", f"/checks/{cid(1)}/release", body, user="bilal")[0] == 400
    code, out = call("POST", f"/checks/{cid(1)}/release", {"reason": "other", "text": "Bhai ka dost  hai"},
                     user="bilal")
    assert code == 200 and out["release_reason"] == {"code": "other", "text": "Bhai ka dost hai"}


@pytest.mark.parametrize("verdict", ["PAKKA", "AMOUNT_MISMATCH", "ALREADY_USED", "NOT_PAYMENT"])
def test_release_only_on_waiting_verdicts(s, verdict):
    put_check(s, cid(1), verdict)
    assert call("POST", f"/checks/{cid(1)}/release", {"reason": "rush"}, user="bilal")[0] == 409
    assert not s.alerts


def test_released_check_upgrades_when_payment_arrives_later(s):
    put_check(s, cid(1), "NOT_FOUND", txn=TXN)
    call("POST", f"/checks/{cid(1)}/release", {"reason": "owner_ok"}, user="bilal")
    _, alerts = call("GET", "/alerts")
    assert alerts["alerts"][0]["current_verdict"] == "NOT_FOUND" and not alerts["alerts"][0]["paid_later"]
    assert alerts["unseen"] == 1
    s.payments[TXN] = make_payment()  # the money finally arrives
    _, alerts = call("GET", "/alerts")
    a = alerts["alerts"][0]
    assert (a["current_verdict"], a["paid_later"], a["reason"]["code"]) == ("PAKKA", True, "owner_ok")
    assert s.payments[TXN]["claimed_by_check_id"] == cid(1)
    assert call("GET", f"/checks/{cid(1)}", user="bilal")[1]["verdict"] == "PAKKA"
    call("POST", "/alerts/seen", {})
    assert call("GET", "/alerts")[1]["unseen"] == 0


def test_late_payment_via_sms_ingest_settles_released_check(s, monkeypatch):
    monkeypatch.setattr(handler, "_token", "tok")
    put_check(s, cid(1), "NOT_FOUND", txn="012345678901")
    call("POST", f"/checks/{cid(1)}/release", {"reason": "rush"}, user="bilal")
    from test_parser import JAZZ
    code, _ = call("POST", "/sms/ingest", {"from": "x", "text": JAZZ}, qs={"token": "tok"}, user=None)
    assert code == 200 and s.checks[cid(1)]["verdict"] == "PAKKA"


# ---- owner decisions --------------------------------------------------------------------------
def test_probable_confirm_race_exactly_one_wins(s):
    s.payments[TXN] = make_payment()
    for n in (1, 2):
        put_check(s, cid(n), "PROBABLE", matched_txn_id=TXN)
        s.checks[cid(n)]["matched_txn_id"] = TXN
    s.claim_delay = 0.05
    barrier = Barrier(2)

    def confirm(n):
        barrier.wait()
        return call("POST", f"/checks/{cid(n)}/decision", {"decision": "confirm"})[1]["verdict"]
    with ThreadPoolExecutor(2) as pool:
        verdicts = sorted(pool.map(confirm, (1, 2)))
    assert verdicts == ["ALREADY_USED", "PAKKA"]
    winner = next(c for c in s.checks.values() if c["verdict"] == "PAKKA")
    assert s.payments[TXN]["claimed_by_check_id"] == winner["check_id"]
    assert [a["event"] for a in s.audit].count("PROBABLE_CONFIRM") == 2


def test_same_probable_confirmed_twice_at_once(s):
    s.payments[TXN] = make_payment()
    put_check(s, cid(1), "PROBABLE")
    s.checks[cid(1)]["matched_txn_id"] = TXN
    s.claim_delay = 0.05
    barrier = Barrier(2)

    def confirm(_):
        barrier.wait()
        return call("POST", f"/checks/{cid(1)}/decision", {"decision": "confirm"})[0]
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(pool.map(confirm, range(2)))
    assert codes == [200, 409] and s.checks[cid(1)]["verdict"] == "PAKKA"


def test_probable_reject_does_not_claim(s):
    s.payments[TXN] = make_payment()
    put_check(s, cid(1), "PROBABLE")
    s.checks[cid(1)]["matched_txn_id"] = TXN
    code, body = call("POST", f"/checks/{cid(1)}/decision", {"decision": "reject"})
    assert code == 200 and body["verdict"] == "NOT_FOUND" and body["detail"]["decided_by_owner"] == "rejected"
    assert s.payments[TXN]["status"] == "unused" and s.audit[-1]["event"] == "PROBABLE_REJECT"
    assert call("POST", f"/checks/{cid(1)}/decision", {"decision": "confirm"})[0] == 409


def test_owner_confirms_pending_payment_then_check_goes_pakka(s):
    s.payments[TXN] = make_payment(status="incoming_pending")
    put_check(s, cid(1), "NOT_YET", txn=TXN, recheck_until="2999-01-01T00:00:00+05:00")
    s.checks[cid(1)]["detail"] = {"pending": True}
    assert call("GET", f"/checks/{cid(1)}", user="bilal")[1]["verdict"] == "NOT_YET"
    code, _ = call("POST", f"/payments/{TXN}/confirm")
    assert code == 200 and s.payments[TXN]["status"] == "unused"
    assert s.audit[-1]["event"] == "PAYMENT_CONFIRMED_BY_OWNER"
    assert call("GET", f"/checks/{cid(1)}", user="bilal")[1]["verdict"] == "PAKKA"
    assert call("POST", f"/payments/{TXN}/confirm")[0] == 409


# ---- SAMPLE reset -----------------------------------------------------------------------------
def test_reset_deletes_only_sample_items(s):
    real = make_payment(txn_id="REAL0001234")
    demo = {**make_payment(txn_id="SAMP0001234"), "sample": True}
    s.payments.update({"REAL0001234": real, "SAMP0001234": demo})
    put_check(s, cid(1), "PAKKA", sample=True)
    put_check(s, cid(2), "PAKKA")  # not marked: must survive
    s.alerts["a1"] = {"alert_id": "a1", "check_id": cid(1), "created_at": "x", "sample": True}
    _, counts = call("GET", "/admin/sample-data")
    assert counts == {"payments": 1, "checks": 1, "alerts": 1}
    assert call("POST", "/admin/sample-data/reset", {})[0] == 400  # needs explicit confirmation
    code, body = call("POST", "/admin/sample-data/reset", {"confirm": "RESET"})
    assert code == 200 and body["deleted"] == {"payments": 1, "checks": 1, "alerts": 1}
    assert set(s.payments) == {"REAL0001234"} and set(s.checks) == {cid(2)} and not s.alerts
    assert checks_api._s3.deleted == [f"checks/2026-12-11/bilal/{cid(1)}.jpg"]
    assert s.audit[-1]["event"] == "SAMPLE_RESET" and s.audit[-1]["actor"] == "owner"


def test_new_data_is_marked_sample_by_rule():
    from paisa import service
    assert service.is_sample("sample_seed", None)
    assert service.is_sample("paste", "SAMPLE Rs 500 received ...")
    assert service.is_sample("history_screenshot", None, "DemoPay")
    assert not service.is_sample("forwarder", "Rs 500 received from a sample shop")  # lower-case word: real
    assert checks_api.is_demo_wallet("Demo Pay") and not checks_api.is_demo_wallet("NayaPay")


# ---- SAMPLE reset: reliability (a live 500 was caused by DynamoDB's reserved word "sample") -------------------
def test_reset_is_batched_and_resumable(s):
    for i in range(250):
        s.payments[f"SAMP{i:07d}"] = {**make_payment(txn_id=f"SAMP{i:07d}"), "sample": True}
    s.payments["REAL0001234"] = make_payment(txn_id="REAL0001234")
    reply = lambda code, body: (code, body)  # noqa: E731
    calls, total = 0, 0
    while True:
        calls += 1
        code, body = checks_api.reset_sample({}, reply, lambda e: {"confirm": "RESET"}, s, {"sub": "owner"}, budget=0)
        assert code == 200 and body["failed"] == 0
        assert body["deleted"]["payments"] in (100, 50)  # budget 0 still finishes one batch: every call makes progress
        total += body["deleted"]["payments"]
        if not body["remaining"]:
            break
        assert calls < 10
    assert total == 250 and calls == 3 and set(s.payments) == {"REAL0001234"}


def test_reset_survives_one_bad_item(s, monkeypatch):
    s.payments["SAMP1"] = {**make_payment(txn_id="SAMP1"), "sample": True}
    s.payments["SAMP2"] = {**make_payment(txn_id="SAMP2"), "sample": True}
    real_delete = s.delete_sample

    def flaky(kind, key):
        if key == "SAMP1":
            raise RuntimeError("boom")
        return real_delete(kind, key)
    monkeypatch.setattr(s, "delete_sample", flaky)
    code, body = checks_api.reset_sample({}, lambda c, b: (c, b), lambda e: {"confirm": "RESET"}, s, {"sub": "owner"})
    assert code == 200 and body["failed"] == 1 and body["deleted"]["payments"] == 1 and set(s.payments) == {"SAMP1"}


def test_conditional_delete_does_not_use_the_reserved_word_sample():
    """DynamoDB rejects a bare `sample` in an expression ("reserved keyword"). Check the request that is sent."""
    import boto3
    from botocore.stub import Stubber
    from paisa.store import Store
    ddb = boto3.resource("dynamodb", region_name="ap-southeast-2", aws_access_key_id="x", aws_secret_access_key="x")
    stub = Stubber(ddb.meta.client)
    stub.add_response("delete_item", {}, {
        "TableName": "pay", "Key": {"txn_id": "T1"}, "ConditionExpression": "#smp = :t",
        "ExpressionAttributeNames": {"#smp": "sample"}, "ExpressionAttributeValues": {":t": True}})
    stub.add_response("update_item", {}, {
        "TableName": "chk", "Key": {"check_id": "C1"},
        "UpdateExpression": "SET verdict = :v, matched_txn_id = :m, detail = :d, updated_at = :u, #smp = :t",
        "ConditionExpression": "verdict = :prev", "ExpressionAttributeNames": {"#smp": "sample"},
        "ExpressionAttributeValues": {":v": "PAKKA", ":m": "T1", ":d": {}, ":u": "u",
                                      ":prev": "NOT_YET", ":t": True}})
    with stub:
        st = Store("pay", "aud", "chk", ddb=ddb)
        assert st.delete_sample("payments", "T1") is True
        st.update_check_verdict("C1", "PAKKA", "T1", {}, "u", sample=True)
        stub.assert_no_pending_responses()


def test_checks_by_sample_helpers_are_sample(s):
    s.users["bilal"] = {"user_id": "bilal", "name": "Bilal", "role": "helper", "sample_user": True}
    s.users["real1"] = {"user_id": "real1", "name": "Real", "role": "helper", "sample_user": False}
    assert checks_api._sample_user(s, "bilal") is True
    assert checks_api._sample_user(s, "real1") is False
    assert checks_api._sample_user(s, "nobody") is False
