"""Browser smoke test of Step 7 on the DEPLOYED site at 360px: helper release sheet with the optional customer number,
and the owner's reminder flow (draft -> edit -> approve -> WhatsApp link). The WhatsApp link is checked, NEVER opened.
Usage: AWS_PROFILE=haffi-dev python scripts/ui_smoke_step7.py OUT_DIR"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_test_checks import API, OUT, ROOT, login, session_for  # noqa: E402

ok = True


def report(passed, label):
    global ok
    ok &= bool(passed)
    print(f"{'PASS' if passed else 'FAIL'}  {label}")


def init_script(lang, auth, lang_key="pp.lang"):
    sess = json.dumps(json.dumps({"token": auth["token"], "exp": auth["exp"], **auth["user"]}))
    return f"localStorage.setItem('{lang_key}','{lang}');localStorage.setItem('pp.session',{sess})"


def main():
    shots = Path(sys.argv[1])
    shots.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="pp-ui7-"))
    subprocess.run([sys.executable, str(ROOT / "scripts/make_receipts.py"), str(tmp), "--live"], check=True,
                   stdout=subprocess.DEVNULL)
    truth = json.loads((tmp / "truth.json").read_text(encoding="utf-8"))
    img = next(tmp / n for n in truth if n.startswith("r11_old_unknown_ref"))
    bilal_auth, owner_auth = login("bilal"), login("owner")
    bilal = session_for("bilal")
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")

        # ---- helper: optional customer number on the release sheet -------------------------------------
        ctx = b.new_context(viewport={"width": 360, "height": 780}, device_scale_factor=2, is_mobile=True, has_touch=True)
        ctx.add_init_script(init_script("roman", bilal_auth, "pp.helper.lang"))
        pg = ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(OUT["WebUrl"] + "/helper", wait_until="networkidle")
        pg.set_input_files("input[type=file]", str(img))
        pg.wait_for_selector(".release-btn", timeout=60_000)
        pg.click(".release-btn")
        pg.click(".reason >> nth=1")
        pg.wait_for_selector("#cust-phone")
        pg.evaluate("document.fonts.ready")
        report(pg.locator("label[for=cust-phone]").inner_text().lower().startswith("customer ka whatsapp"),
               "release sheet has the optional WhatsApp number field")
        pg.fill("#cust-phone", "123")
        report(pg.locator("[role=alert]").count() == 1 and pg.locator(".sheet-actions .primary").is_disabled(),
               "bad number: error shown, Send disabled")
        pg.fill("#cust-phone", "0300 0000002")
        report(pg.locator("[role=alert]").count() == 0 and pg.locator(".sheet-actions .primary").is_enabled(),
               "valid number: Send enabled")
        pg.screenshot(path=str(shots / "helper-release-phone.png"), full_page=True)
        pg.click(".sheet-actions .primary")
        pg.wait_for_selector(".released-line")
        pg.wait_for_selector("text=0300****002")
        report(True, "after release the number shows masked (0300****002)")
        report(pg.evaluate("document.documentElement.scrollWidth") <= 360, "helper: no horizontal scroll")
        report(not errors, f"helper: no browser errors {errors[:2]}")
        ctx.close()

        # ---- owner: reminder flow on the chase list -----------------------------------------------------
        for lang in ("roman", "ur"):
            if lang == "ur":  # a second unpaid release for the second language run
                t = bilal.post(f"{API}/checks/upload-url", json={}, timeout=20).json()
                requests.post(t["url"], data=t["fields"], files={"file": ("s.jpg", img.read_bytes(), "image/jpeg")}, timeout=30)
                c = bilal.post(f"{API}/checks", json={"s3_key": t["s3_key"]}, timeout=60).json()
                bilal.post(f"{API}/checks/{c['check_id']}/release", json={"reason": "rush", "customer_phone": "0300 0000003"},
                           timeout=30).raise_for_status()
            ctx = b.new_context(viewport={"width": 360, "height": 780}, device_scale_factor=2, is_mobile=True, has_touch=True)
            ctx.add_init_script(init_script(lang, owner_auth))
            pg = ctx.new_page()
            errors, opened = [], []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.on("popup", lambda p_: opened.append(p_.url))
            pg.goto(OUT["WebUrl"] + "/", wait_until="networkidle")
            pg.wait_for_selector(".total-amount")
            row = pg.locator(".ledger-row:has(.status-line.stop):has-text('0300****0'):has(.row-actions button)").first  # saved number, not yet reminded
            remind = row.locator(".row-actions button").first
            remind.scroll_into_view_if_needed()
            report(remind.bounding_box()["height"] >= 56, f"[{lang}] 'Yaad dilayein' button >= 56px")
            remind.click()
            pg.wait_for_selector(".remind-panel .chips")
            report(pg.locator(".remind-panel .chips button").count() == 5, f"[{lang}] tone + language choices")
            pg.locator(".remind-panel .chips").nth(1).locator("button").nth(0 if lang == "roman" else 1).click()
            pg.locator(".remind-panel .primary").click()
            pg.wait_for_selector("#remind-text", timeout=60_000)
            draft = pg.input_value("#remind-text")
            report("1,500" in draft and len(draft) <= 320, f"[{lang}] editable draft with the exact amount ({len(draft)} chars)")
            pg.evaluate("document.fonts.ready")
            pg.screenshot(path=str(shots / f"owner-remind-draft-{lang}.png"), full_page=True)
            # a threat typed by the owner is refused, a clean edit is approved
            pg.fill("#remind-text", "Rs 1,500 do warna police ko bata denge")
            pg.locator(".remind-panel .row-actions .primary").click()
            pg.wait_for_selector(".remind-panel [role=alert]")
            report(True, f"[{lang}] unsafe edit refused in the UI")
            pg.fill("#remind-text", draft + " Shukriya.")
            pg.locator(".remind-panel .row-actions .primary").click()
            try:
                pg.wait_for_selector("a.whatsapp-btn", timeout=20_000)
            except Exception:
                alert = pg.locator(".remind-panel [role=alert]")
                print("DEBUG alert:", alert.inner_text() if alert.count() else None, "| text:", pg.input_value("#remind-text"))
                pg.screenshot(path=str(shots / f"debug-{lang}.png"), full_page=True)
                raise
            href = pg.get_attribute("a.whatsapp-btn", "href")
            report(href.startswith("https://wa.me/92300000000") and "?text=" in href, f"[{lang}] WhatsApp link built: {href[:40]}...")
            report(pg.locator("a.whatsapp-btn").bounding_box()["height"] >= 56, f"[{lang}] WhatsApp button >= 56px")
            pg.screenshot(path=str(shots / f"owner-remind-approved-{lang}.png"), full_page=True)
            report(not opened, f"[{lang}] link was NOT opened by the test (owner presses it)")
            report(pg.evaluate("document.documentElement.scrollWidth") <= 360, f"[{lang}] no horizontal scroll")
            report(not errors, f"[{lang}] no browser errors {errors[:2]}")
            ctx.close()
        b.close()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
