"""End-to-end Pakka Check scenarios against the DEPLOYED API, using fresh DemoPay SAMPLE receipts.

Seeds SAMPLE payments (source="sample_seed") straight into the payments table, then exercises every verdict.
Usage: AWS_PROFILE=haffi-dev python scripts/live_test_checks.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
import requests

ROOT = Path(__file__).resolve().parents[1]
PKT = timezone(timedelta(hours=5))
OUT = json.loads((ROOT / "infra/cdk.out/outputs.json").read_text())["PaisaPakka"]
API = OUT["ApiUrl"]
AWS = boto3.Session(profile_name=os.environ.get("AWS_PROFILE", "haffi-dev"), region_name="ap-southeast-2")
payments = AWS.resource("dynamodb").Table(OUT["PaymentsTable"])


def login(user_id: str) -> dict:
    """Log in with the PIN from SSM (never printed). Returns the /auth/login response."""
    pin = AWS.client("ssm").get_parameter(Name=f"/paisa-pakka/pins/{user_id}", WithDecryption=True)["Parameter"]["Value"]
    r = requests.post(f"{API}/auth/login", json={"user_id": user_id, "pin": pin}, timeout=20)
    r.raise_for_status()
    return r.json()


def session_for(user_id: str) -> requests.Session:
    s = requests.Session()
    s.headers["authorization"] = f"Bearer {login(user_id)['token']}"
    return s


HELPER = None  # requests.Session logged in as the SAMPLE helper Bilal (set in main)


def seed(txn_id, amount, minutes_ago=1, name="Imran Saleem", number="03015550101"):
    payments.put_item(Item={
        "txn_id": txn_id, "amount": amount,
        "received_at": (datetime.now(PKT) - timedelta(minutes=minutes_ago)).replace(microsecond=0).isoformat(),
        "sender_name": name, "sender_number": number, "wallet": "unknown",
        "raw_sms": "SAMPLE seeded payment (DemoPay test)", "source": "sample_seed", "status": "unused", "sample": True,
        "claimed_by_check_id": None, "created_at": datetime.now(PKT).replace(microsecond=0).isoformat(),
    })


def _h() -> requests.Session:
    global HELPER
    if HELPER is None:
        HELPER = session_for("bilal")
    return HELPER


def upload(path: Path) -> str:
    target = _h().post(f"{API}/checks/upload-url", json={}, timeout=20).json()
    assert path.suffix == ".jpg", path
    body = path.read_bytes()
    r = requests.post(target["url"], data=target["fields"], files={"file": ("s.jpg", body, "image/jpeg")}, timeout=30)
    assert r.status_code in (200, 204), (r.status_code, r.text[:200])
    return target["s3_key"]



def check(key):
    t0 = time.monotonic()
    r = _h().post(f"{API}/checks", json={"s3_key": key}, timeout=40)
    return r.status_code, r.json(), time.monotonic() - t0


def main():
    tmp = Path(tempfile.mkdtemp(prefix="pp-live-"))
    subprocess.run([sys.executable, str(ROOT / "scripts/make_receipts.py"), str(tmp), "--live"], check=True)
    truth = json.loads((tmp / "truth.json").read_text(encoding="utf-8"))
    T = {name.split(".")[0]: (tmp / name, t) for name, t in truth.items()}
    results = []

    def record(name, expected, got, secs, extra=""):
        ok = got == expected
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  {name:34s} expected {expected:16s} got {got:16s} {secs:4.1f}s {extra}")

    # PAKKA, then reuse of the same screenshot -> ALREADY_USED
    p, t = T["r01_clear"]
    seed(t["txn_id"], t["amount"])
    key = upload(p)
    _, b, s = check(key)
    record("genuine -> PAKKA", "PAKKA", b["verdict"], s)
    _, b, s = check(upload(p))
    record("same screenshot again", "ALREADY_USED", b["verdict"], s, f"used_at={b['detail']['used_at']}")

    # Race: two simultaneous checks of one screenshot -> exactly one PAKKA
    p, t = T["r03_big_amount"]
    seed(t["txn_id"], t["amount"], name="Muhammad Usman Tariq", number="03332224446")
    key = upload(p)
    with ThreadPoolExecutor(2) as pool:
        both = list(pool.map(lambda _: check(key), range(2)))
    verdicts = sorted(r[1]["verdict"] for r in both)
    record("race: 2 simultaneous claims", "ALREADY_USED+PAKKA", "+".join(verdicts), max(r[2] for r in both))
    claimed = payments.get_item(Key={"txn_id": t["txn_id"]}, ConsistentRead=True)["Item"]
    pakka_id = next(r[1]["check_id"] for r in both if r[1]["verdict"] == "PAKKA")
    record("race: claim held by the PAKKA check", "yes", "yes" if claimed["claimed_by_check_id"] == pakka_id else "no", 0)

    # Edited amount: real payment Rs 1,200, screenshot says Rs 12,000
    p, t = T["r09_edited_amount"]
    seed(t["txn_id"], 1200, name="Sana Javed", number="03457778881")
    _, b, s = check(upload(p))
    record("edited amount", "AMOUNT_MISMATCH", b["verdict"], s, f"screenshot={b['extracted']['amount']} actual={b['detail']['actual_amount']}")

    # NOT_YET, then the payment arrives -> GET upgrades to PAKKA
    p, t = T["r10_unknown_ref"]
    _, b, s = check(upload(p))
    record("payment not arrived yet", "NOT_YET", b["verdict"], s, f"recheck_until={b['recheck_until']}")
    seed(t["txn_id"], t["amount"])
    r = _h().get(f"{API}/checks/{b['check_id']}", timeout=20).json()
    record("re-check after SMS arrives", "PAKKA", r["verdict"], 0)

    # Old screenshot with unknown ref -> NOT_FOUND
    p, _ = T["r11_old_unknown_ref"]
    _, b, s = check(upload(p))
    record("old + unknown ref", "NOT_FOUND", b["verdict"], s)

    # Blurred ref: same amount/time/sender exists -> PROBABLE, and it must NOT be claimed
    p, t = T["r05_blurred_ref"]
    probable_txn = t["time"][:4] + "55500005"  # any ref; the screenshot's ref is unreadable
    seed(probable_txn, t["amount"], minutes_ago=2)
    _, b, s = check(upload(p))
    record("blurred ref -> PROBABLE", "PROBABLE", b["verdict"], s, f"txn read={b['extracted']['txn_id']}")
    st = payments.get_item(Key={"txn_id": probable_txn}, ConsistentRead=True)["Item"]["status"]
    record("PROBABLE leaves payment unused", "unused", st, 0)

    # Not a payment screenshot
    p, _ = T["r06_not_payment"]
    _, b, s = check(upload(p))
    record("promo screen", "NOT_PAYMENT", b["verdict"], s)

    # Today's list + validation
    lst = _h().get(f"{API}/checks", timeout=20).json()["checks"]
    record("today's list has checks", "yes", "yes" if len(lst) >= 9 else f"no({len(lst)})", 0)
    code = _h().post(f"{API}/checks", json={"s3_key": "../../etc/passwd"}, timeout=20).status_code
    record("rejects foreign s3 key", "400", str(code), 0)

    print(f"\n{sum(results)}/{len(results)} passed  (receipts in {tmp})")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
