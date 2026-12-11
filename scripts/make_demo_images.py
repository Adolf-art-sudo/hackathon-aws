"""Render the five live-demo screenshots into samples/demo/ (fictional wallet "DemoPay", SAMPLE stamp on each).

  a_genuine_pakka.jpg      -> PAKKA            (its payment is seeded by demo_reset.py)
  b_same_again.jpg         -> ALREADY_USED     (byte-identical copy of (a), uploaded second)
  c_edited_amount.jpg      -> AMOUNT_MISMATCH  (reference of a seeded Rs 750 payment, amount edited to Rs 7,500)
  d_not_yet.jpg            -> NOT_YET          (reference the database does not know; time = now)
  e_not_a_payment.jpg      -> NOT_PAYMENT      (a promo screen)

The time printed on each image is "now": NOT_YET needs a screenshot from the last 10 minutes. demo_reset.py runs
this at the end; if the demo starts more than ~8 minutes later, run it again (it changes no data):
  python scripts/make_demo_images.py
"""
import json
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_receipts as mr  # noqa: E402
from demo_data import DEMO_IMAGES, SHOP_NAME, SHOP_PHONE  # noqa: E402

PKT = timezone(timedelta(hours=5))
OUT = Path(__file__).resolve().parents[1] / "samples" / "demo"


def render(out: Path = OUT, now: datetime | None = None) -> dict:
    now = (now or datetime.now(PKT)).replace(second=0, microsecond=0)
    out.mkdir(parents=True, exist_ok=True)
    mr.SHOP = (SHOP_NAME, SHOP_PHONE)
    base = dict(kind="receipt", cls="", amount=0, txn_id="", time_dt=now)
    cases = {
        "a_genuine_pakka": dict(base, **{**DEMO_IMAGES["a_genuine_pakka"], "time_dt": now - timedelta(minutes=2)}),
        "c_edited_amount": dict(base, **{**DEMO_IMAGES["c_edited_amount"], "time_dt": now - timedelta(minutes=3)}),
        "d_not_yet": dict(base, **{**DEMO_IMAGES["d_not_yet"], "time_dt": now - timedelta(minutes=1)}),
        "e_not_a_payment": dict(base, kind="promo", amount=None, txn_id=None),
    }
    truth = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 400, "height": 600}, device_scale_factor=2)
        for name, c in cases.items():
            c = dict(c, sender_name=c.get("sender"), sender_number=c.get("number"))
            page.set_content(f'<html class=""><head><meta charset="utf-8"><style>{mr.CSS}</style></head>'
                             f'<body>{mr.receipt(c)}</body></html>')
            path = out / f"{name}.jpg"
            page.locator(".phone").screenshot(path=str(path), type="jpeg", quality=90)
            is_pay = c["kind"] == "receipt"
            truth[path.name] = {"is_payment_screenshot": is_pay, "amount": c["amount"] if is_pay else None,
                                "txn_id": c["txn_id"] if is_pay else None,
                                "SAMPLE": "fictional DemoPay wallet, made-up data"}
        browser.close()
    shutil.copyfile(out / "a_genuine_pakka.jpg", out / "b_same_again.jpg")  # same image, second upload
    truth["b_same_again.jpg"] = dict(truth["a_genuine_pakka.jpg"], note="byte-identical copy of a_genuine_pakka.jpg")
    (out / "truth.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")
    return truth


if __name__ == "__main__":
    t = render()
    print(f"wrote {len(t)} demo screenshots to {OUT}")
