"""Render every Urdu string from docs/DESIGN.md and frontend/src/i18n.jsx right-to-left in Edge, and flag
strings stored back-to-front (a word starting with ں or ے almost always means reversed storage).
Usage: python scripts/check_urdu.py OUT.png
"""
import html
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT / "frontend/node_modules/@fontsource/noto-nastaliq-urdu/files/noto-nastaliq-urdu-arabic-400-normal.woff2"
URDU = r"[\u0600-\u06FF]"


def strings():
    out = []
    i18n = (ROOT / "frontend/src/i18n.jsx").read_text(encoding="utf-8")
    out += [("i18n " + k, v) for k, v in re.findall(r'(\w+): \{[^}]*?ur: "([^"]+)"', i18n, re.S)]
    design = (ROOT / "docs/DESIGN.md").read_text(encoding="utf-8")
    for line in design.splitlines():
        for cell in re.findall(r'"([^"]*' + URDU + r'[^"]*)"', line):
            out.append(("DESIGN", cell))
    return out


def main():
    items = strings()
    bad = [(src, s) for src, s in items if any(w[0] in "\u06BA\u06D2" for w in re.findall(URDU + "+", s))]
    rows = "".join(f'<tr><td class="src">{html.escape(src)}</td><td dir="rtl" lang="ur">{html.escape(s)}</td></tr>'
                   for src, s in items)
    page = f"""<html><head><meta charset="utf-8"><style>
    @font-face{{font-family:N;src:url('{FONT.as_uri()}')}}
    body{{font:14px Arial;margin:8px;width:720px}} td{{border-bottom:1px solid #ddd;padding:2px 6px}}
    td[dir=rtl]{{font-family:N;font-size:22px;line-height:2.1;text-align:right}} .src{{color:#777;width:170px}}
    </style></head><body><table>{rows}</table></body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")
        pg = b.new_page(viewport={"width": 740, "height": 800})
        pg.set_content(page)
        pg.evaluate("document.fonts.ready")
        pg.screenshot(path=sys.argv[1], full_page=True)
        b.close()
    print(f"{len(items)} Urdu strings rendered; reversed-looking: {len(bad)}")
    for src, s in bad:
        print("  REVERSED?", src, s.encode("unicode_escape").decode())
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
