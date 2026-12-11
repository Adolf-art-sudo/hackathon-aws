"""Step 5 checks against the DEPLOYED API: reconciliation (incl. the no-double-count rule), the hash-chained
audit log under concurrent writes, the audit timeline, and the daily scheduled task. SAMPLE data only.

Usage: AWS_PROFILE=haffi-dev python scripts/live_test_step5.py
"""
import json
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_test_checks import API, AWS, OUT, PKT, ROOT, payments, session_for  # noqa: E402

results = []


def record(name, expected, got, extra=""):
    ok = str(got) == str(expected)
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name:46s} expected {str(expected):14s} got {str(got):14s} {extra}")


def business_today(start_hour=4):
    return (datetime.now(PKT) - timedelta(hours=start_hour)).date().isoformat()


def main():
    owner, bilal = session_for("owner"), session_for("bilal")
    today = business_today()

    # ---- audit chain ------------------------------------------------------------------------------
    v0 = owner.get(f"{API}/audit/verify", timeout=30).json()
    record("audit chain verifies", True, v0["ok"], json.dumps(v0))
    # 8 audited actions at the same moment (helper hitting an owner endpoint -> ACCESS_DENIED entries).
    # 8, not more: this project's Lambda concurrency quota is 10; extra parallel calls get 503 from AWS.
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda _: bilal.get(f"{API}/payments", timeout=30).status_code, range(8)))
    record("8 concurrent audited requests", "{403}", set(codes))
    v1 = owner.get(f"{API}/audit/verify", timeout=30).json()
    record("chain intact after concurrent appends", True, v1["ok"], json.dumps(v1))
    record("no fork: one entry per request", 8, v1.get("last_seq", 0) - v0.get("last_seq", 0))

    # ---- reconciliation: release linked to a kacha payment counts once -------------------------------
    before = owner.get(f"{API}/reconciliation", params={"date": today}, timeout=60).json()
    record("helper can't open reconciliation", 403,
           bilal.get(f"{API}/reconciliation", params={"date": today}, timeout=30).status_code)
    tmp = Path(tempfile.mkdtemp(prefix="pp-live5-"))
    subprocess.run([sys.executable, str(ROOT / "scripts/make_receipts.py"), str(tmp), "--live"], check=True,
                   stdout=subprocess.DEVNULL)
    truth = json.loads((tmp / "truth.json").read_text(encoding="utf-8"))
    path, t = next((tmp / n, x) for n, x in truth.items() if n.startswith("r01"))
    now = datetime.now(PKT).replace(microsecond=0).isoformat()
    payments.put_item(Item={"txn_id": t["txn_id"], "amount": t["amount"], "received_at": now,
                            "sender_name": "Imran Saleem", "sender_number": "03015550101", "wallet": "nayapay",
                            "status": "incoming_pending", "raw_sms": "SAMPLE will be received", "source": "sample_seed",
                            "sample": True, "claimed_by_check_id": None, "created_at": now})
    target = bilal.post(f"{API}/checks/upload-url", json={}, timeout=20).json()
    requests.post(target["url"], data=target["fields"], files={"file": ("s.jpg", path.read_bytes(), "image/jpeg")},
                  timeout=30).raise_for_status()
    chk = bilal.post(f"{API}/checks", json={"s3_key": target["s3_key"]}, timeout=40).json()
    record("check on kacha payment", "NOT_YET True", f"{chk['verdict']} {chk['detail']['pending']}")
    bilal.post(f"{API}/checks/{chk['check_id']}/release", json={"reason": "regular"}, timeout=20).raise_for_status()
    mid = owner.get(f"{API}/reconciliation", params={"date": today}, timeout=60).json()
    record("kacha up by the amount ONCE", t["amount"], mid["totals"]["kacha"] - before["totals"]["kacha"])
    record("pakka unchanged", 0, mid["totals"]["pakka"] - before["totals"]["pakka"])
    rel = [r for h in mid["helpers"] for r in h["releases"] if r["check_id"] == chk["check_id"]]
    record("release listed under Bilal, unpaid", "False regular",
           f"{rel and rel[0]['paid_later']} {rel and rel[0]['reason']['code']}")

    owner.post(f"{API}/payments/{t['txn_id']}/confirm", timeout=20).raise_for_status()  # money confirmed
    after = owner.get(f"{API}/reconciliation", params={"date": today}, timeout=60).json()
    record("kacha back down", before["totals"]["kacha"], after["totals"]["kacha"])
    record("same rupees now pakka", t["amount"], after["totals"]["pakka"] - before["totals"]["pakka"])
    rel = [r for h in after["helpers"] for r in h["releases"] if r["check_id"] == chk["check_id"]]
    record("release now 'baad mein aa gaye'", "True PAKKA", f"{rel[0]['paid_later']} {rel[0]['current_verdict']}")

    # payment with no check
    lonely = f"{random.randint(10**11, 10**12 - 1)}"
    payments.put_item(Item={"txn_id": lonely, "amount": 4321, "received_at": now, "sender_name": "Sana Javed",
                            "sender_number": "03457778881", "wallet": "sadapay", "status": "unused",
                            "raw_sms": "SAMPLE received", "source": "sample_seed", "sample": True,
                            "claimed_by_check_id": None, "created_at": now})
    r = owner.get(f"{API}/reconciliation", params={"date": today}, timeout=60).json()
    record("payment with no check is listed", True, any(p["txn_ref"].endswith(lonely[-4:]) and p["amount"] == 4321
                                                        for p in r["payments_without_check"]))
    record("report never labels people", False, any(w in json.dumps(r).lower() for w in ("fraud", "fake", "thief", "chor")))

    # ---- audit timeline -------------------------------------------------------------------------------
    tl = owner.get(f"{API}/audit", params={"date": today, "helper": "bilal"}, timeout=30).json()["entries"]
    events = {e["event"] for e in tl}
    record("timeline for Bilal has his release", True, "CHECK_RELEASED" in events and all(e["actor"] == "bilal" for e in tl))

    # ---- daily scheduled task -------------------------------------------------------------------------
    yesterday = (datetime.fromisoformat(today) - timedelta(days=1)).date().isoformat()
    lam = AWS.client("lambda")
    fn = next(f["FunctionName"] for f in lam.list_functions()["Functions"] if f["FunctionName"].startswith("PaisaPakka-Api"))
    out = json.loads(lam.invoke(FunctionName=fn, Payload=json.dumps({"task": "daily_reconciliation", "date": yesterday}))
                     ["Payload"].read())
    record("manual daily task for yesterday", yesterday, out.get("date"), json.dumps(out)[:120])
    alerts = owner.get(f"{API}/alerts", timeout=30).json()["alerts"]
    record("'hisaab tayar' alert", True, any(a.get("kind") == "daily" and a.get("date") == yesterday for a in alerts))
    snap = owner.get(f"{API}/reconciliation", params={"date": yesterday}, timeout=60).json()["snapshot_saved_at"]
    record("snapshot saved", True, bool(snap))
    sched = [s for s in AWS.client("scheduler").list_schedules()["Schedules"] if "DailyRecon" in s["Name"]]
    detail = AWS.client("scheduler").get_schedule(Name=sched[0]["Name"]) if sched else {}
    record("schedule: 04:01 Asia/Karachi daily", "cron(1 4 * * ? *) Asia/Karachi ENABLED",
           f"{detail.get('ScheduleExpression')} {detail.get('ScheduleExpressionTimezone')} {detail.get('State')}")

    v2 = owner.get(f"{API}/audit/verify", timeout=30).json()
    record("chain still intact at the end", True, v2["ok"], json.dumps(v2))
    print(f"\n{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
