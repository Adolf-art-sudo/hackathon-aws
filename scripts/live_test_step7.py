"""Step 7 against the DEPLOYED API: release with a customer number, Bedrock reminder drafts (guardrails in code),
approve -> wa.me link, 1/day limit, owner-only, audit trail. SAMPLE data and a made-up number only.
Nothing is ever sent: the link is only built, never opened here."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_test_checks import API, ROOT, session_for  # noqa: E402

sys.path.insert(0, str(ROOT / "backend"))
from paisa import reminders  # noqa: E402

results = []
FAKE_NUMBER = "0300-0000001"  # made up: never a real customer


def record(name, expected, got):
    ok = str(expected) == str(got)
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name:50s} expected {str(expected):20s} got {got}")


def new_unpaid_release(bilal, T, phone):
    target = bilal.post(f"{API}/checks/upload-url", json={}, timeout=20).json()
    requests.post(target["url"], data=target["fields"],
                  files={"file": ("s.jpg", T.read_bytes(), "image/jpeg")}, timeout=30).raise_for_status()
    c = bilal.post(f"{API}/checks", json={"s3_key": target["s3_key"]}, timeout=60).json()
    r = bilal.post(f"{API}/checks/{c['check_id']}/release", json={"reason": "regular", "customer_phone": phone}, timeout=30)
    return c, r


def main():
    owner, bilal = session_for("owner"), session_for("bilal")
    tmp = Path(tempfile.mkdtemp(prefix="pp-live7-"))
    subprocess.run([sys.executable, str(ROOT / "scripts/make_receipts.py"), str(tmp), "--live"], check=True,
                   stdout=subprocess.DEVNULL)
    truth = json.loads((tmp / "truth.json").read_text(encoding="utf-8"))
    img = next(tmp / n for n in truth if n.startswith("r11_old_unknown_ref"))

    # customer number: validated, normalised, masked
    c0, bad = new_unpaid_release(bilal, img, "12345")
    record("bad customer number refused", 400, bad.status_code)
    c, r = new_unpaid_release(bilal, img, FAKE_NUMBER)
    record("release with number accepted, masked", "200 0300****001", f"{r.status_code} {r.json().get('customer_phone')}")
    record("full number never in release reply", False, "923000000001" in r.text)
    cid = c["check_id"]

    # owner-only
    for path, body in (("/reminders/draft", {"item_id": cid, "tone": "polite", "lang": "roman"}),
                       (f"/reminders/{cid}~abcd1234/approve", {"text": "x"}), (f"/reminders/{cid}~abcd1234/opened", {})):
        record(f"helper 403 {path.split('/')[2][:8]}", 403, bilal.post(API + path, json=body, timeout=30).status_code)
    record("no login 401", 401, requests.post(f"{API}/reminders/draft", json={}, timeout=30).status_code)

    dash = owner.get(f"{API}/dashboard", timeout=60).json()
    line = next((i for i in dash["chase"] + dash["older"] if i["ref"].get("check_id") == cid), None)
    record("chase item shows masked phone", "0300****001", line and line["ref"]["phone_masked"])
    record("chase item: not yet reminded", False, line and line["reminder"]["reminded_today"])
    amount = line["amount"]

    # Bedrock drafts: every one must pass the code guardrails; print them for a human to judge
    print("\n--- sample drafts (Nova Lite) ---")
    drafts = []
    for tone, lang in [("polite", "roman"), ("firm", "roman"), ("polite", "urdu"), ("firm", "english"), ("polite", "roman")]:
        d = owner.post(f"{API}/reminders/draft", json={"item_id": cid, "tone": tone, "lang": lang}, timeout=90).json()
        drafts.append((tone, lang, d))
        print(f"[{tone}/{lang}/{d['source']}] {d['text']}".encode("ascii", "backslashreplace").decode())
    print()
    when = reminders.numbers_in("0")  # facts numbers are re-derived server-side; here check the strict parts
    record("every draft has the exact amount", True, all(reminders.has_amount(d["text"], amount) for _, _, d in drafts))
    record("no draft has banned words/links", True, all(
        not reminders._BANNED.search(d["text"]) and not reminders._URL.search(d["text"]) for _, _, d in drafts))
    record("every draft <= 320 chars", True, all(len(d["text"]) <= reminders.MAX_CHARS for _, _, d in drafts))
    print(f"      ({sum(d['source'] == 'ai' for _, _, d in drafts)} of 5 came from the AI, the rest from the safe template)")

    # unsafe edit refused; clean edit approved
    rid = drafts[0][2]["reminder_id"]
    bad = owner.post(f"{API}/reminders/{rid}/approve", json={"text": f"Rs {amount:,} do warna police aayegi"}, timeout=30)
    record("unsafe edit refused (guardrail)", "422 banned_word", f"{bad.status_code} {bad.json().get('reason')}")
    text = drafts[0][2]["text"] + " Jazakallah."
    ok = owner.post(f"{API}/reminders/{rid}/approve", json={"text": text}, timeout=30)
    link = ok.json().get("link", "")
    record("approved: wa.me link to 92300...", True, link.startswith("https://wa.me/923000000001?text="))
    record("link text round-trips", True, unquote(link.split("?text=")[1]) == text)
    record("owner reply masks the number", "0300****001", ok.json().get("phone_masked"))
    record("link-open logged", 200, owner.post(f"{API}/reminders/{rid}/opened", json={"via": "whatsapp"}, timeout=30).status_code)

    # 1 per item per day
    again = owner.post(f"{API}/reminders/draft", json={"item_id": cid, "tone": "polite", "lang": "roman"}, timeout=60)
    record("second reminder today refused", "409 already reminded today", f"{again.status_code} {again.json().get('error')}")
    other = drafts[1][2]["reminder_id"]
    r2 = owner.post(f"{API}/reminders/{other}/approve", json={"text": drafts[1][2]["text"]}, timeout=30)
    record("older draft can't be approved too", 409, r2.status_code)
    dash = owner.get(f"{API}/dashboard", timeout=60).json()
    line = next(i for i in dash["chase"] + dash["older"] if i["ref"].get("check_id") == cid)
    record("dashboard: reminded today + history", "True 1", f"{line['reminder']['reminded_today']} {len(line['reminder']['history'])}")

    # audit
    day = line["reminder"]["history"][0]["day"]
    tl = owner.get(f"{API}/audit", params={"date": day}, timeout=30).json()["entries"]
    ev = [e["event"] for e in tl if e["event"].startswith("REMINDER") and e["details"].get("item_id") == cid]
    record("audit: drafted/edited/approved/opened", "True True True True",
           " ".join(str(x in ev) for x in ("REMINDER_DRAFTED", "REMINDER_EDITED", "REMINDER_APPROVED", "REMINDER_LINK_OPENED")))
    record("audit holds no full phone number", False, "923000000001" in json.dumps(tl))
    record("audit chain intact", True, owner.get(f"{API}/audit/verify", timeout=30).json()["ok"])
    print(f"\n{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
