"""Browser smoke test of the Step 5 Staff tab (day's hisaab + audit) on the DEPLOYED site at 360px.
Read-only: it changes no data. Usage: AWS_PROFILE=haffi-dev python scripts/ui_smoke_step5.py OUT_DIR
"""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_test_checks import OUT, login  # noqa: E402

ok = True


def report(passed, label):
    global ok
    ok &= bool(passed)
    print(f"{'PASS' if passed else 'FAIL'}  {label}")


def main():
    shots = Path(sys.argv[1])
    shots.mkdir(parents=True, exist_ok=True)
    auth = login("owner")
    session_js = json.dumps(json.dumps({"token": auth["token"], "exp": auth["exp"], **auth["user"]}))
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")
        for lang, words in (("roman", {"pakka": "Pakka", "audit": "Audit", "bilal": "Bilal", "verified": "tasdeeq shuda",
                                       "nocheck": "Payments jin ka koi check nahi"}),
                            ("ur", {"pakka": "پکا", "audit": "آڈٹ", "bilal": "Bilal", "verified": "تصدیق شدہ",
                                    "nocheck": "پیمنٹ جن کا کوئی چیک نہیں"})):
            ctx = b.new_context(viewport={"width": 360, "height": 780}, device_scale_factor=2, is_mobile=True,
                                has_touch=True)
            ctx.add_init_script(f"localStorage.setItem('pp.lang','{lang}');localStorage.setItem('pp.session',{session_js})")
            pg = ctx.new_page()
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
            pg.goto(OUT["WebUrl"] + "/#staff", wait_until="networkidle")
            pg.wait_for_selector(".total-amount")
            pg.wait_for_selector(".audit-line")
            pg.evaluate("document.fonts.ready")
            report(words["verified"] in pg.inner_text(".audit-line"), f"[{lang}] audit verified line")
            report(pg.locator(".total-amount").count() == 2, f"[{lang}] Pakka + Kacha totals: "
                   + " / ".join(pg.locator(".total-amount").all_inner_texts()))
            report(pg.locator(".helper-title:has-text('Bilal')").count() == 1, f"[{lang}] per-helper block for Bilal")
            report(pg.locator(f"text={words['nocheck']}").count() == 1, f"[{lang}] payments-with-no-check section")
            report(pg.locator(".ledger-row.unpaid").count() >= 1, f"[{lang}] unpaid release in red ink")
            w = pg.evaluate("document.documentElement.scrollWidth")
            report(w <= 360, f"[{lang}] no horizontal scroll (scrollWidth {w})")
            pg.screenshot(path=str(shots / f"staff-hisaab-{lang}.png"))
            pg.screenshot(path=str(shots / f"staff-hisaab-{lang}-full.png"), full_page=True)

            today = pg.input_value(".day-picker input")
            pg.click(".day-picker button >> nth=0")  # previous day
            pg.wait_for_function("(d) => document.querySelector('.day-picker input').value !== d", arg=today)
            pg.wait_for_selector(".total-amount")
            report(pg.input_value(".day-picker input") < today,
                   f"[{lang}] previous day loads: {pg.input_value('.day-picker input')} "
                   + " / ".join(pg.locator(".total-amount").all_inner_texts()))
            pg.click(".day-picker button >> nth=1")  # back to today
            pg.wait_for_selector(".total-amount")

            pg.click(f".view-switch button:has-text('{words['audit']}')")
            pg.wait_for_selector(".ledger-row .seq", timeout=15_000)
            rows = f"section[aria-label='{words['audit']}'] .ledger-row"
            n_all = pg.locator(rows).count()
            pg.click(".chips:not(.view-switch) button:has-text('Bilal')")
            pg.wait_for_timeout(2500)
            actors = set(pg.locator(f"{rows} .entry-row > span:first-child").all_inner_texts())
            n_bilal = pg.locator(rows).count()
            report(0 < n_bilal < n_all and actors == {"Bilal"},
                   f"[{lang}] audit timeline filters to Bilal ({n_bilal} of {n_all}, actors {actors})")
            pg.evaluate("document.fonts.ready")
            pg.screenshot(path=str(shots / f"staff-audit-{lang}.png"))
            report(not errors, f"[{lang}] no browser errors {errors[:2]}")
            ctx.close()
        b.close()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
