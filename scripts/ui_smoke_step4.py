"""Browser smoke test of Step 4 on the DEPLOYED site at 360px (installed Edge via Playwright).

Login (PIN pad) -> helper releases a customer with a reason -> owner sees the badge + alert, confirms a
PROBABLE, confirms a kacha payment, opens (and CANCELS) the SAMPLE reset. SAMPLE data only; nothing deleted.
Usage: AWS_PROFILE=haffi-dev python scripts/ui_smoke_step4.py OUT_DIR
"""
import json
import random
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_test_checks import AWS, OUT, PKT, ROOT, payments, seed, session_for  # noqa: E402

WEB = OUT["WebUrl"]
ok = True


def report(passed, label):
    global ok
    ok &= bool(passed)
    print(f"{'PASS' if passed else 'FAIL'}  {label}")


def pin_of(user_id):
    return AWS.client("ssm").get_parameter(Name=f"/paisa-pakka/pins/{user_id}", WithDecryption=True)["Parameter"]["Value"]


def main():
    shots = Path(sys.argv[1])
    shots.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="pp-ui4-"))
    subprocess.run([sys.executable, str(ROOT / "scripts/make_receipts.py"), str(tmp), "--live"], check=True,
                   stdout=subprocess.DEVNULL)
    truth = json.loads((tmp / "truth.json").read_text(encoding="utf-8"))
    T = {n.split(".")[0]: (tmp / n, t) for n, t in truth.items()}

    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")

        def new_page(lang_key, lang):
            ctx = b.new_context(viewport={"width": 360, "height": 780}, device_scale_factor=2, is_mobile=True,
                                has_touch=True)
            ctx.add_init_script(f"localStorage.setItem('{lang_key}','{lang}')")
            pg = ctx.new_page()
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.on("console", lambda m: m.type == "error" and "401" not in m.text and errors.append(m.text))
            return pg, errors

        def no_hscroll(pg, label):
            w = pg.evaluate("document.documentElement.scrollWidth")
            report(w <= 360, f"no horizontal scroll: {label} (scrollWidth {w})")

        def type_pin(pg, pin):
            for d in pin:
                pg.click(f".keypad button:text-is('{d}')")

        # ---- helper: redirected to login, wrong PIN, then right PIN ----------------------------------
        pg, errors = new_page("pp.login.lang", "roman")
        pg.goto(WEB + "/helper", wait_until="networkidle")
        report("/login" in pg.url, "logged-out /helper redirects to /login")
        pg.wait_for_selector(".user-pick")
        pg.evaluate("document.fonts.ready")
        pg.screenshot(path=str(shots / "login-pick-roman.png"), full_page=True)
        no_hscroll(pg, "login")
        pg.click(".user-pick:has-text('Bilal')")
        type_pin(pg, "0000")
        pg.click(".ok-key")
        pg.wait_for_selector("text=PIN ghalat hai")
        report(True, "wrong PIN message")
        pin = pin_of("bilal")
        type_pin(pg, pin)
        pg.screenshot(path=str(shots / "login-pin-roman.png"), full_page=True)
        pg.click(".ok-key")
        pg.wait_for_url("**/helper")
        pg.wait_for_selector("h1.brand:has-text('Bilal')")
        report(True, "helper lands on /helper with own name")
        pg.goto(WEB + "/", wait_until="networkidle")
        report(pg.url.rstrip("/").endswith("/helper"), "helper opening owner page is sent to /helper")

        # ---- helper: NOT_FOUND -> release with "Kuch aur" reason -------------------------------------
        pg.set_input_files("input[type=file]", str(T["r11_old_unknown_ref"][0]))
        pg.wait_for_selector(".release-btn", timeout=40_000)
        report(True, "release button on NOT_FOUND")
        pg.click(".release-btn")
        pg.click(".reason:has-text('Kuch aur')")
        pg.fill("#reason-text", "SAMPLE: bhai ka dost hai, kal dega")
        pg.evaluate("document.fonts.ready")
        pg.screenshot(path=str(shots / "helper-release-sheet-roman.png"), full_page=True)
        no_hscroll(pg, "release sheet")
        pg.click(".release-sheet button[type=submit]")
        pg.wait_for_selector("text=Customer ko jane diya — maalik ko bata diya")
        report(True, "released line shown, button gone")
        report(pg.locator(".released-mark").count() >= 1, "ledger row marked 'Jane diya'")
        pg.screenshot(path=str(shots / "helper-released-roman.png"), full_page=True)
        report(not errors, f"helper: no browser errors {errors[:2]}")

        # ---- data for the owner: a PROBABLE check and a kacha payment ---------------------------------
        bilal = session_for("bilal")
        _, t5 = T["r05_blurred_ref"]
        seed(f"{random.randint(1000, 9999)}55500005", t5["amount"], minutes_ago=2)
        target = bilal.post(f"{OUT['ApiUrl']}/checks/upload-url", json={}, timeout=20).json()
        import requests
        requests.post(target["url"], data=target["fields"],
                      files={"file": ("s.jpg", T["r05_blurred_ref"][0].read_bytes(), "image/jpeg")}, timeout=30)
        probable = bilal.post(f"{OUT['ApiUrl']}/checks", json={"s3_key": target["s3_key"]}, timeout=40).json()
        report(probable["verdict"] == "PROBABLE", "PROBABLE check prepared")
        kacha_txn = f"{random.randint(10**11, 10**12 - 1)}"
        now = datetime.now(PKT).replace(microsecond=0).isoformat()
        payments.put_item(Item={"txn_id": kacha_txn, "amount": 20000, "received_at": now, "sender_name": "Khan Traders",
                                "sender_number": "03001234567", "wallet": "nayapay", "status": "incoming_pending",
                                "raw_sms": "SAMPLE will be received", "source": "sample_seed", "sample": True,
                                "claimed_by_check_id": None, "created_at": now})

        # ---- owner (Urdu): badge, staff tab, confirm PROBABLE, kacha, SAMPLE reset dialog ----------------
        pg, errors = new_page("pp.login.lang", "ur")
        pg.add_init_script("localStorage.setItem('pp.lang','ur')")
        pg.goto(WEB + "/", wait_until="networkidle")
        pg.wait_for_selector(".user-pick")
        pg.click(".user-pick:has-text('Maalik')")
        type_pin(pg, pin_of("owner"))
        pg.click(".ok-key")
        pg.wait_for_selector(".tabbar")
        pg.wait_for_selector(".badge", timeout=15_000)
        report(True, f"owner alert badge shows {pg.inner_text('.badge')}")
        pg.click(".tabbar button:has-text('پیسے')")  # since Step 6 the owner lands on Hisaab, not Paisay
        pg.wait_for_selector(".kacha-line")
        pg.evaluate("document.fonts.ready")
        report(pg.locator("text=کچا — راستے میں").count() >= 1, "kacha payment labelled in Paisay (ur)")
        pg.screenshot(path=str(shots / "owner-paisay-kacha-ur.png"))
        no_hscroll(pg, "owner paisay")
        row = pg.locator(".ledger-row", has=pg.locator(".kacha-line")).first
        row.locator("button").first.click()
        row.locator("button.primary").click()
        pg.wait_for_timeout(2500)
        st = payments.get_item(Key={"txn_id": kacha_txn}, ConsistentRead=True)["Item"]["status"]
        report(st == "unused", f"owner confirmed kacha payment by hand ({st})")

        pg.click(".tabbar button:has-text('اسٹاف')")
        pg.wait_for_selector("text=بغیر تصدیق جانے دیا")
        pg.wait_for_selector(".reason-text")
        report(pg.locator("text=SAMPLE: bhai ka dost hai").count() >= 1, "alert shows helper's free-text reason")
        report(pg.locator(".new-mark").count() >= 1, "new alert marked")
        pg.evaluate("document.fonts.ready")
        pg.screenshot(path=str(shots / "owner-staff-ur.png"), full_page=True)
        no_hscroll(pg, "owner staff")
        pg.wait_for_timeout(1500)
        report(pg.locator(".badge").count() == 0, "badge clears after opening Staff")
        prow = pg.locator(".ledger-row", has=pg.locator("button.primary")).first
        prow.locator("button.primary").click()
        pg.wait_for_timeout(2500)
        got = bilal.get(f"{OUT['ApiUrl']}/checks/{probable['check_id']}", timeout=20).json()["verdict"]
        report(got == "PAKKA", f"owner confirmed PROBABLE -> {got}")

        pg.click(".sample-box button")
        pg.wait_for_selector("[role=alertdialog]")
        pg.screenshot(path=str(shots / "owner-sample-reset-dialog-ur.png"), full_page=True)
        pg.click("[role=alertdialog] button.quiet")  # CANCEL: the owner runs the reset before the demo
        report(pg.locator("[role=alertdialog]").count() == 0, "reset dialog cancelled, nothing deleted")
        pg.click(".tabbar button:has-text('حساب')")
        pg.wait_for_selector(".total-amount")
        report(pg.locator(".total-amount").count() == 2, "Hisaab home shows Pakka + Kacha")
        report(not errors, f"owner: no browser errors {errors[:2]}")
        b.close()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
