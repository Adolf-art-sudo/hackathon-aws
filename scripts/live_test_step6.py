"""Step 6 against the DEPLOYED API: dashboard == reconciliation, ranked chase list, owner-only. SAMPLE data only."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_test_checks import API, session_for  # noqa: E402
from live_test_step5 import business_today  # noqa: E402

results = []


def record(name, expected, got):
    ok = str(expected) == str(got)
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name:46s} expected {str(expected):18s} got {got}")


def main():
    owner, bilal = session_for("owner"), session_for("bilal")
    r = owner.get(f"{API}/dashboard", timeout=60)
    record("owner gets the dashboard", 200, r.status_code)
    d = r.json()
    rec = owner.get(f"{API}/reconciliation", params={"date": business_today()}, timeout=60).json()
    record("Pakka == reconciliation", rec["totals"]["pakka"], d["totals"]["pakka"])
    record("Kacha == reconciliation", rec["totals"]["kacha"], d["totals"]["kacha"])
    record("chase list adds up to Kacha", d["totals"]["kacha"], sum(i["amount"] for i in d["chase"]))
    order = [(-i["amount"], i["at"]) for i in d["chase"]]
    record("ranked: amount desc, then oldest", True, order == sorted(order))
    record("older items outside the totals", True, all(i["key"] not in {c["key"] for c in d["chase"]} for i in d["older"]))
    record("helper blocked (403)", 403, bilal.get(f"{API}/dashboard", timeout=30).status_code)
    import requests
    record("no login blocked (401)", 401, requests.get(f"{API}/dashboard", timeout=30).status_code)
    print(f"\n{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
