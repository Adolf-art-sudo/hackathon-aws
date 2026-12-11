"""Render SAMPLE payment receipts for the FICTIONAL wallet "DemoPay" (never imitate real wallet screens).

Every image carries a visible SAMPLE stamp. Each PNG/JPG gets a ground-truth entry in truth.json.

Usage:
  python scripts/make_receipts.py samples/receipts                 # fixed set (committed)
  python scripts/make_receipts.py OUT_DIR --live                    # same cases, times = now (for live tests)
"""
import json
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

PKT = timezone(timedelta(hours=5))
SHOP = ("Ali General Store", "0300-1112223")

CSS = """
body{margin:0;background:#eef1f4;font:15px/1.4 Arial,Helvetica,sans-serif;color:#1d2733}
.phone{width:380px;background:#fff;position:relative;overflow:hidden;padding-bottom:18px}
.bar{background:#22303f;color:#fff;padding:12px 16px;font-size:17px;display:flex;justify-content:space-between;align-items:center}
.bar small{font-size:11px;background:#f4d35e;color:#000;padding:2px 6px;border-radius:3px}
.ok{margin:18px 16px 6px;color:#0f6e74;font-size:17px}
.amt{margin:0 16px 12px;font-size:36px;font-weight:bold}
.row{display:flex;justify-content:space-between;gap:12px;margin:0 16px;padding:9px 0;border-bottom:1px solid #e6e9ee}
.row span:first-child{color:#677384}.row span:last-child{text-align:right}
.stamp{position:absolute;right:-6px;bottom:6px;transform:rotate(-14deg);border:5px solid rgba(200,16,46,.5);
  color:rgba(200,16,46,.5);font:bold 40px/1 Arial;letter-spacing:5px;padding:4px 14px}
.dark .phone{background:#1b222b;color:#e8edf2}.dark .row{border-color:#2d3743}.dark .row span:first-child{color:#9aa6b4}
.dark .ok{color:#5cc8cf}
.small{font-size:12px}.small .amt{font-size:24px}
.blur-ref .ref{filter:blur(3.2px)}
.photo .phone{transform:rotate(2.2deg) scale(.97);filter:contrast(.85) brightness(1.06) saturate(.8)}
.photo body{background:#8f8a80}
.ur .lbl{font-size:16px}
"""


def receipt(c):
    when = c["time_dt"].strftime("%d %b %Y, %I:%M %p")
    if c["kind"] == "promo":
        return f"""<div class="phone"><div class="bar">DemoPay <small>SAMPLE</small></div>
        <div class="ok">Weekend offer!</div><div class="amt">20% cashback</div>
        <div class="row"><span>Your balance</span><span>Rs 12,480.00</span></div>
        <div class="row"><span>Offer ends</span><span>{when}</span></div>
        <div class="row"><span>Code</span><span>DEMO20</span></div>
        <div class="stamp">SAMPLE</div></div>"""
    lbl = c.get("labels") or {}
    L = lambda k, d: f'<span class="lbl">{lbl.get(k, d)}</span>'
    sender = f'{c["sender_name"]}<br>{c["sender_number"]}'
    return f"""<div class="phone"><div class="bar">DemoPay <small>SAMPLE · fictional wallet</small></div>
    <div class="ok">{lbl.get("ok", "Transfer successful")}</div>
    <div class="amt">Rs {c["amount"]:,}.00</div>
    <div class="row">{L("to", "To")}<span>{SHOP[0]}<br>{SHOP[1]}</span></div>
    <div class="row">{L("from", "From")}<span>{sender}</span></div>
    <div class="row">{L("ref", "Ref / TID")}<span class="ref">{c["txn_id"]}</span></div>
    <div class="row">{L("date", "Date & time")}<span>{when}</span></div>
    <div class="row">{L("fee", "Fee")}<span>Rs 0.00</span></div>
    <div class="stamp">SAMPLE</div></div>"""


def cases(now: datetime, live: bool):
    """Each case: render params + expected extraction. Live mode keeps the same cases, times relative to now."""
    t = (lambda minutes: now - timedelta(minutes=minutes)) if live else (lambda m: datetime(2026, 12, 11, 14, 5, tzinfo=PKT) - timedelta(minutes=m))
    base = dict(kind="receipt", cls="", sender_name="Imran Saleem", sender_number="0301-5550101")
    return [
        dict(base, name="r01_clear", amount=2500, txn_id="770012345671", time_dt=t(2)),
        dict(base, name="r02_dark", cls="dark", amount=1200, txn_id="770012345672", time_dt=t(3),
             sender_name="Sana Javed", sender_number="0345-7778881"),
        dict(base, name="r03_big_amount", amount=18750, txn_id="770012345673", time_dt=t(4),
             sender_name="Muhammad Usman Tariq", sender_number="0333-2224446"),
        dict(base, name="r04_small_font", cls="small", amount=640, txn_id="770012345674", time_dt=t(5),
             sender_name="Hira Baig", sender_number="0321-6665554", jpeg_quality=45),
        dict(base, name="r05_blurred_ref", cls="blur-ref", amount=3000, txn_id="770012345675", time_dt=t(1),
             expect_txn=None),
        dict(base, name="r06_not_payment", kind="promo", amount=None, txn_id=None, time_dt=t(0)),
        dict(base, name="r07_photo_of_screen", cls="photo", amount=950, txn_id="770012345677", time_dt=t(6),
             sender_name="Kamran Ali", sender_number="0300-4443332", jpeg_quality=55),
        dict(base, name="r08_urdu_labels", cls="ur", amount=5000, txn_id="770012345678", time_dt=t(7),
             sender_name="Nadia Hussain", sender_number="0312-9990007",
             labels={"ok": "رقم بھیج دی گئی", "to": "وصول کنندہ", "from": "بھیجنے والا", "ref": "حوالہ نمبر",
                     "date": "تاریخ و وقت", "fee": "فیس"}),
        # Edited-amount case: same Ref as r02 but the screenshot claims Rs 12,000 (real payment is Rs 1,200).
        dict(base, name="r09_edited_amount", amount=12000, txn_id="770012345672", time_dt=t(3),
             sender_name="Sana Javed", sender_number="0345-7778881"),
        # Reference that will never be in the payments table (NOT_YET / NOT_FOUND).
        dict(base, name="r10_unknown_ref", amount=1500, txn_id="770098765432", time_dt=t(2)),
        dict(base, name="r11_old_unknown_ref", amount=1500, txn_id="770087654321", time_dt=t(180)),
    ]


def main():
    out = Path(sys.argv[1])
    live = "--live" in sys.argv
    out.mkdir(parents=True, exist_ok=True)
    now = datetime.now(PKT).replace(second=0, microsecond=0)
    truth = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 400, "height": 600}, device_scale_factor=2)
        run_prefix = f"{random.randint(1000, 9999)}" if live else None  # unique refs per live run
        for c in cases(now, live):
            if run_prefix:
                for k in ("txn_id", "expect_txn"):
                    if c.get(k):
                        c[k] = run_prefix + c[k][4:]
            page.set_content(f'<html class="{c["cls"]}"><head><meta charset="utf-8"><style>{CSS}</style></head>'
                             f'<body>{receipt(c)}</body></html>')
            q = c.get("jpeg_quality") or (90 if live else None)  # live uploads must be JPEG
            path = out / f'{c["name"]}.{"jpg" if q else "png"}'
            page.locator(".phone").screenshot(path=str(path), **({"type": "jpeg", "quality": q} if q else {}))
            is_pay = c["kind"] == "receipt"
            truth[path.name] = {
                "is_payment_screenshot": is_pay,
                "amount": c["amount"] if is_pay else None,
                "txn_id": c.get("expect_txn", c["txn_id"]) if is_pay else None,
                "time": c["time_dt"].isoformat() if is_pay else None,
                "sender_number": c["sender_number"].replace("-", "") if is_pay else None,
                "sender_name": c["sender_name"] if is_pay else None,
                "SAMPLE": "fictional DemoPay wallet, made-up data",
            }
        browser.close()
    (out / "truth.json").write_text(json.dumps(truth, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {len(truth)} receipts to {out}")


if __name__ == "__main__":
    main()
