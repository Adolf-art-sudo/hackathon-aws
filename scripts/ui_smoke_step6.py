"""Browser smoke test of the owner Hisaab home (Step 6) on the DEPLOYED site at 360px. Read-only.
Usage: AWS_PROFILE=haffi-dev python scripts/ui_smoke_step6.py OUT_DIR"""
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
        for lang in ("ur", "roman"):
            ctx = b.new_context(viewport={"width": 360, "height": 780}, device_scale_factor=2, is_mobile=True, has_touch=True)
            ctx.add_init_script(f"localStorage.setItem('pp.lang','{lang}');localStorage.setItem('pp.session',{session_js})")
            pg = ctx.new_page()
            errors, calls = [], []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
            pg.on("request", lambda r: "/dashboard" in r.url and calls.append(r.url))
            pg.goto(OUT["WebUrl"] + "/", wait_until="networkidle")
            pg.wait_for_selector(".total-amount")
            pg.evaluate("document.fonts.ready")
            report(pg.locator("nav.tabbar button[aria-current=page] .tab-icon").inner_text().startswith("📒"),
                   f"[{lang}] opens on Hisaab tab")
            amounts = pg.locator(".total-amount").all_inner_texts()
            report(len(amounts) == 2, f"[{lang}] huge Pakka + Kacha: {amounts}")
            size = pg.eval_on_selector(".total-amount", "e => parseFloat(getComputedStyle(e).fontSize)")
            report(size >= 40, f"[{lang}] amount font size {size}px")
            report(pg.evaluate("document.documentElement.scrollWidth") <= 360, f"[{lang}] no horizontal scroll")
            rows = pg.locator(".ledger-row").count()
            report(rows > 0 or pg.locator(".all-pakka").count() == 1, f"[{lang}] chase rows ({rows}) or empty state")
            tap = pg.eval_on_selector_all(".row-actions button", "els => els.map(e => e.getBoundingClientRect().height)")
            report(all(h >= 56 for h in tap), f"[{lang}] action buttons >= 56px {tap[:3]}")
            before = len(calls)
            pg.wait_for_timeout(31_500)
            report(len(calls) > before, f"[{lang}] auto-refresh every 30 s ({before} -> {len(calls)} calls)")
            pg.screenshot(path=str(shots / f"hisaab-{lang}.png"))
            pg.screenshot(path=str(shots / f"hisaab-{lang}-full.png"), full_page=True)
            report(not errors, f"[{lang}] no browser errors {errors[:2]}")
            ctx.close()
        b.close()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
