"""Browser smoke test of the deployed /helper screen at 360px (installed Edge via Playwright).

Uses fresh DemoPay SAMPLE receipts + seeded SAMPLE payments. Saves screenshots to OUT_DIR.
Usage: AWS_PROFILE=haffi-dev python scripts/ui_smoke_helper.py OUT_DIR
"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_test_checks import OUT, login, seed  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WEB = OUT["WebUrl"] + "/helper"


def main():
    shots = Path(sys.argv[1])
    shots.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="pp-ui-"))
    subprocess.run([sys.executable, str(ROOT / "scripts/make_receipts.py"), str(tmp), "--live"], check=True)
    truth = json.loads((tmp / "truth.json").read_text(encoding="utf-8"))
    T = {n.split(".")[0]: (tmp / n, t) for n, t in truth.items()}
    ok = True

    auth = login("bilal")  # SAMPLE helper; PIN read from SSM, token kept in memory only
    session_js = json.dumps(json.dumps({"token": auth["token"], "exp": auth["exp"], **auth["user"]}))

    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")

        def page_in(lang):
            ctx = b.new_context(viewport={"width": 360, "height": 780}, device_scale_factor=2, is_mobile=True,
                                has_touch=True)
            ctx.add_init_script(f"localStorage.setItem('pp.helper.lang','{lang}');"
                                f"localStorage.setItem('pp.session', {session_js})")
            pg = ctx.new_page()
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
            pg.goto(WEB, wait_until="networkidle")
            pg.evaluate("document.fonts.ready")
            return pg, errors

        def upload(pg, name):
            pg.set_input_files("input[type=file]", str(T[name][0]))

        def expect(pg, verdict_text, label, timeout=30_000):
            nonlocal ok
            try:
                pg.get_by_text(verdict_text, exact=False).first.wait_for(timeout=timeout)
                pg.wait_for_timeout(400)  # let the 250ms stamp press finish
                print(f"PASS  {label}")
            except Exception:
                ok = False
                print(f"FAIL  {label}: '{verdict_text}' not shown")

        # Roman Urdu: idle -> PAKKA -> NOT_YET (ring) -> upgraded to PAKKA by polling
        pg, errors = page_in("roman")
        pg.screenshot(path=str(shots / "helper-idle-roman.png"), full_page=True)
        seed(T["r01_clear"][1]["txn_id"], T["r01_clear"][1]["amount"])
        upload(pg, "r01_clear")
        expect(pg, "Paisay aa gaye", "PAKKA shown (roman)")
        pg.screenshot(path=str(shots / "helper-pakka-roman.png"), full_page=True)

        upload(pg, "r10_unknown_ref")
        expect(pg, "thora intezar karein", "NOT_YET shown with ring (roman)")
        ring = pg.locator(".ring").count()
        print(("PASS" if ring else "FAIL") + "  countdown ring visible")
        ok &= bool(ring)
        pg.screenshot(path=str(shots / "helper-notyet-roman.png"), full_page=True)
        t0 = time.monotonic()
        seed(T["r10_unknown_ref"][1]["txn_id"], T["r10_unknown_ref"][1]["amount"])
        expect(pg, "Paisay aa gaye", "poll upgrades NOT_YET -> PAKKA", timeout=25_000)
        print(f"      upgrade seen after {time.monotonic() - t0:.0f}s (poll every 15s)")
        pg.screenshot(path=str(shots / "helper-upgraded-roman.png"), full_page=True)
        if errors:
            ok = False
            print("FAIL  browser errors:", errors[:3])

        # Urdu: amount mismatch (bidi numbers)
        pg, errors = page_in("ur")
        seed(T["r09_edited_amount"][1]["txn_id"], 1200, name="Sana Javed", number="03457778881")
        upload(pg, "r09_edited_amount")
        expect(pg, "رقم غلط ہے", "AMOUNT_MISMATCH shown (ur)")
        pg.screenshot(path=str(shots / "helper-mismatch-ur.png"), full_page=True)

        # English: not a payment screenshot (no stamp)
        pg, errors = page_in("en")
        upload(pg, "r06_not_payment")
        expect(pg, "This is not a payment screenshot", "NOT_PAYMENT shown (en)")
        stamps = pg.locator(".stamp-wrap").count()
        print(("PASS" if stamps == 0 else "FAIL") + "  no stamp for NOT_PAYMENT")
        ok &= stamps == 0
        pg.screenshot(path=str(shots / "helper-notpayment-en.png"), full_page=True)
        sw = pg.evaluate("document.documentElement.scrollWidth")
        print(("PASS" if sw <= 360 else "FAIL") + f"  no horizontal scroll at 360px (scrollWidth {sw})")
        ok &= sw <= 360
        b.close()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
