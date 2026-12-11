"""Phone-size screenshots of the web app via installed Edge (Playwright, no browser download).
Usage: python scripts/shot.py URL OUT_PREFIX [langs...]   e.g. ... out/inbox ur roman en
"""
import sys
from playwright.sync_api import sync_playwright

url, out = sys.argv[1], sys.argv[2]
langs = sys.argv[3:] or ["ur"]
with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge")
    for lang in langs:
        ctx = b.new_context(viewport={"width": 360, "height": 780}, device_scale_factor=2, is_mobile=True, has_touch=True)
        page = ctx.new_page()
        page.add_init_script(f"localStorage.setItem('pp.lang', '{lang}')")
        page.goto(url, wait_until="networkidle")
        page.evaluate("document.fonts.ready")
        sw = page.evaluate("document.documentElement.scrollWidth")
        page.screenshot(path=f"{out}-{lang}.png", full_page=True)
        print(lang, "scrollWidth", sw)
        ctx.close()
    b.close()
