"""Live check of the NayaPay e-mail path against the DEPLOYED API. Made-up SAMPLE e-mail only.
Usage: AWS_PROFILE=haffi-dev python scripts/live_test_email.py"""
import json
import secrets
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_test_checks import API, AWS, session_for  # noqa: E402

results = []


def record(name, expected, got):
    ok = str(expected) == str(got)
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name:46s} expected {str(expected):22s} got {got}")


def main():
    token = AWS.client("ssm").get_parameter(Name="/paisa-pakka/ingest-token", WithDecryption=True)["Parameter"]["Value"]
    owner = session_for("owner")
    txn = secrets.token_hex(12)  # 24 hex chars, like NayaPay's
    text = (f"You got Rs. 1,250 from DEMO SAMPLE 🎉\n 1250 DEMO SAMPLE {txn} 11 Dec 2026, 09:15 PM demosample01 \n"
            f"Cha-Ching! DEMO SAMPLE demosample01@nayapay 11 Dec 2026, 09:15 PM Rs. 1,250 Principal Amount Rs. 1,250 "
            f"Service Fee (Incl. Tax) Rs. 0 Amount Received Rs. 1,250 Transaction ID {txn} Need help? Unsubscribe")
    body = {"from": "service@nayapay.com", "text": text, "source": "email"}
    url = f"{API}/sms/ingest"
    record("wrong token refused", 401, requests.post(url, params={"token": "nope"}, json=body, timeout=30).status_code)
    r = requests.post(url, params={"token": token}, json=body, timeout=60)
    record("email accepted", "200 1", f"{r.status_code} {r.json().get('added')}")
    r2 = requests.post(url, params={"token": token}, json=body, timeout=60).json()
    record("same email again is a duplicate", "0 1", f"{r2['added']} {r2['duplicates']}")
    bad = {**body, "text": text.replace("Amount Received Rs. 1,250", "Amount Received Rs. 900")}
    r3 = requests.post(url, params={"token": token}, json=bad, timeout=60).json()
    record("conflicting amounts create nothing", "0 1", f"{r3['added']} {r3['unreadable']}")

    pays = owner.get(f"{API}/payments", timeout=30).json()["payments"]
    mine = [p for p in pays if p["txn_ref"].endswith(txn[-4:]) and p["source"] == "email"]
    record("payment listed, nayapay, 1250, SAMPLE", "nayapay 1250 True",
           f"{mine[0]['wallet']} {mine[0]['amount']} {mine[0]['sample']}" if mine else "missing")
    blob = json.dumps(mine)
    record("payer + handle masked, no full ID", "False False False",
           f"{'demosample01' in blob} {'DEMO' in blob.upper() and 'SAMPLE' in blob.upper().replace('S*****', '')} {txn in blob}")
    record("handle shown masked", "de**********@nayapay", mine[0].get("sender_handle") if mine else None)
    h = owner.get(f"{API}/feed/health", timeout=30).json()
    record("feed health counts email", "live True", f"{h['status']} {bool(h.get('last_email_at'))}")
    v = owner.get(f"{API}/audit/verify", timeout=30).json()
    record("audit chain intact", True, v["ok"])
    print(f"\n{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
