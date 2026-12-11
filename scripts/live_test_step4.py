"""Step 4 checks against the DEPLOYED API: login, server-side roles, release + alerts, late payment,
PROBABLE confirm, kacha (incoming_pending) payments, wallet-agnostic SMS parsing. SAMPLE data only.

Logs in as the owner and the SAMPLE helpers with PINs read from SSM (never printed).
The lockout check uses the SAMPLE helper Usman: he stays locked for 5 minutes afterwards.
Usage: AWS_PROFILE=haffi-dev python scripts/live_test_step4.py [--skip-lockout]
"""
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_test_checks import API, ROOT, payments, seed, session_for  # noqa: E402

results = []


def record(name, expected, got, extra=""):
    ok = str(got) == str(expected)
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name:44s} expected {str(expected):14s} got {str(got):14s} {extra}")


def main():
    owner, bilal, usman = session_for("owner"), session_for("bilal"), session_for("usman")
    anon = requests.Session()

    # ---- roles, enforced server-side --------------------------------------------------------
    owner_only = [("GET", "/payments"), ("GET", "/feed/health"), ("GET", "/alerts"), ("POST", "/sms/paste"),
                  ("GET", "/admin/sample-data"), ("POST", "/admin/sample-data/reset"), ("POST", "/alerts/seen"),
                  ("POST", "/payments/123456789012/confirm"), ("POST", f"/checks/{'0' * 32}/decision")]
    codes = {bilal.request(m, API + path, json={}, timeout=20).status_code for m, path in owner_only}
    record("helper on 9 owner endpoints", "{403}", codes)
    codes = {anon.request(m, API + path, json={}, timeout=20).status_code for m, path in owner_only + [("GET", "/checks")]}
    record("no login on 10 endpoints", "{401}", codes)
    bad = requests.Session()
    bad.headers["authorization"] = bilal.headers["authorization"][:-4] + "AAAA"
    record("tampered token", 401, bad.get(f"{API}/checks", timeout=20).status_code)
    record("owner can list payments", 200, owner.get(f"{API}/payments", timeout=20).status_code)
    users = anon.get(f"{API}/auth/users", timeout=20).json()["users"]
    record("login picker shows 3 users, no secrets", "3 True",
           f"{len(users)} {all(set(u) == {'user_id', 'name', 'role'} for u in users)}")

    # ---- receipts -------------------------------------------------------------------------------
    tmp = Path(tempfile.mkdtemp(prefix="pp-live4-"))
    subprocess.run([sys.executable, str(ROOT / "scripts/make_receipts.py"), str(tmp), "--live"], check=True,
                   stdout=subprocess.DEVNULL)
    truth = json.loads((tmp / "truth.json").read_text(encoding="utf-8"))
    T = {n.split(".")[0]: (tmp / n, t) for n, t in truth.items()}

    def check_as(sess, name):
        target = sess.post(f"{API}/checks/upload-url", json={}, timeout=20).json()
        r = requests.post(target["url"], data=target["fields"],
                          files={"file": ("s.jpg", T[name][0].read_bytes(), "image/jpeg")}, timeout=30)
        r.raise_for_status()
        return target["s3_key"], sess.post(f"{API}/checks", json={"s3_key": target["s3_key"]}, timeout=40).json()

    # helper_id = logged-in helper; other helpers can't see or reuse it
    key, b = check_as(bilal, "r11_old_unknown_ref")
    record("old unknown ref -> NOT_FOUND", "NOT_FOUND", b["verdict"])
    cid = b["check_id"]
    record("key carries helper id", True, "/bilal/" in key)
    record("Usman can't read Bilal's check", 403, usman.get(f"{API}/checks/{cid}", timeout=20).status_code)
    record("Usman can't submit Bilal's upload", 403,
           usman.post(f"{API}/checks", json={"s3_key": key}, timeout=20).status_code)
    mine = [c["check_id"] for c in usman.get(f"{API}/checks", timeout=20).json()["checks"]]
    record("Usman's list excludes Bilal's check", False, cid in mine)

    # ---- release without confirmation, then the payment arrives later -----------------------------
    record("release needs a reason", 400,
           bilal.post(f"{API}/checks/{cid}/release", json={"reason": "other", "text": " "}, timeout=20).status_code)
    r = bilal.post(f"{API}/checks/{cid}/release", json={"reason": "regular"}, timeout=20)
    record("helper releases NOT_FOUND", "200 True", f"{r.status_code} {r.json().get('released')}")
    record("release can't be repeated", 409,
           bilal.post(f"{API}/checks/{cid}/release", json={"reason": "rush"}, timeout=20).status_code)
    alerts = owner.get(f"{API}/alerts", timeout=20).json()
    mine = next((a for a in alerts["alerts"] if a["check_id"] == cid), None)
    record("owner alert created", "Bilal regular False",
           f"{mine and mine['helper_name']} {mine and mine['reason']['code']} {mine and mine['paid_later']}")
    record("alert badge counts it", True, alerts["unseen"] >= 1)
    t = T["r11_old_unknown_ref"][1]
    seed(t["txn_id"], t["amount"], minutes_ago=200)  # the money finally shows up
    alerts = owner.get(f"{API}/alerts", timeout=20).json()
    mine = next(a for a in alerts["alerts"] if a["check_id"] == cid)
    record("later payment -> PAKKA, 'baad mein aa gaye'", "PAKKA True", f"{mine['current_verdict']} {mine['paid_later']}")
    record("helper sees PAKKA too", "PAKKA", bilal.get(f"{API}/checks/{cid}", timeout=20).json()["verdict"])

    # ---- PROBABLE: owner confirms (conditional claim) -------------------------------------------------
    p, t = T["r05_blurred_ref"]
    probable_txn = f"{random.randint(1000, 9999)}55500005"
    seed(probable_txn, t["amount"], minutes_ago=2)
    _, b = check_as(usman, "r05_blurred_ref")
    record("blurred ref -> PROBABLE", "PROBABLE", b["verdict"])
    record("helper can't decide", 403,
           usman.post(f"{API}/checks/{b['check_id']}/decision", json={"decision": "confirm"}, timeout=20).status_code)
    d = owner.post(f"{API}/checks/{b['check_id']}/decision", json={"decision": "confirm"}, timeout=20).json()
    held = payments.get_item(Key={"txn_id": probable_txn}, ConsistentRead=True)["Item"]
    record("owner confirm -> PAKKA + claim", "PAKKA used", f"{d['verdict']} {held['status']}")
    record("second decision refused", 409, owner.post(f"{API}/checks/{b['check_id']}/decision",
                                                      json={"decision": "reject"}, timeout=20).status_code)

    # ---- kacha: "will be received" SMS (owner's real format, SAMPLE values) ------------------------------
    p, t = T["r01_clear"]
    sms = (f"SAMPLE Rs {t['amount']:,}.00 will be received within 30 minutes from KHAN TRADERS JazzCash A/C: "
           f"03001234567 in your NAYAPAY A/C: 03007654321. TID: {t['txn_id']}")
    outgoing = ("SAMPLE Dear ALI KHAN, an amount of Rs. 1460 has been successfully sent to BILAL AHMED of IBAN No: "
                f"**1234 on 2026-11-21 at 02:47:56. TID:{random.randint(10**11, 10**12 - 1)} via RAAST")
    r = owner.post(f"{API}/sms/paste", json={"text": sms + "\n\n" + outgoing}, timeout=40).json()
    record("paste: pending added, outgoing ignored", "1 1", f"{r['added']} {r['ignored']}")
    stored = payments.get_item(Key={"txn_id": t["txn_id"]}, ConsistentRead=True)["Item"]
    record("stored as incoming_pending, SAMPLE", "incoming_pending True nayapay",
           f"{stored['status']} {stored.get('sample')} {stored['wallet']}")
    _, b = check_as(bilal, "r01_clear")
    record("check on kacha payment -> NOT_YET pending", "NOT_YET True", f"{b['verdict']} {b['detail']['pending']}")
    record("no countdown deadline is NOT_FOUND later", "NOT_YET",
           bilal.get(f"{API}/checks/{b['check_id']}", timeout=20).json()["verdict"])
    record("helper can't confirm payment", 403,
           bilal.post(f"{API}/payments/{t['txn_id']}/confirm", timeout=20).status_code)
    record("owner confirms kacha by hand", 200, owner.post(f"{API}/payments/{t['txn_id']}/confirm", timeout=20).status_code)
    record("check then -> PAKKA", "PAKKA", bilal.get(f"{API}/checks/{b['check_id']}", timeout=20).json()["verdict"])

    # ---- SAMPLE reset summary (counts only; the owner runs the reset from the Staff tab) -------------------
    counts = owner.get(f"{API}/admin/sample-data", timeout=20).json()
    record("SAMPLE summary counts new test data", True, counts["payments"] >= 4 and counts["checks"] >= 3,
           json.dumps(counts))
    record("reset needs explicit confirm", 400,
           owner.post(f"{API}/admin/sample-data/reset", json={}, timeout=20).status_code)

    # ---- lockout (SAMPLE helper Usman stays locked 5 minutes) ------------------------------------------
    if "--skip-lockout" not in sys.argv:
        codes = [anon.post(f"{API}/auth/login", json={"user_id": "usman", "pin": "000000"}, timeout=20).status_code
                 for _ in range(5)]
        record("5 wrong PINs -> locked", "[401, 401, 401, 401, 423]", codes)
        record("locked even with a 6th try", 423,
               anon.post(f"{API}/auth/login", json={"user_id": "usman", "pin": "000001"}, timeout=20).status_code)

    print(f"\n{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
