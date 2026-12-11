"""Quality-floor audit of every screen at 360px in all three languages (docs/DESIGN.md "Quality floor"):
no sideways scroll, tap targets >= 56px, visible keyboard focus, contrast AA, no purple. Also checks the retry
behaviour (503/500 -> "Dobara koshish ho rahi hai...", never a blank/failed screen).
Read-only against the DEPLOYED site. Usage: AWS_PROFILE=haffi-dev python scripts/ui_audit.py OUT_DIR"""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_test_checks import OUT, login  # noqa: E402

AUDIT_JS = r"""
() => {
  const issues = [];
  const vis = (e) => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const name = (e) => (e.tagName.toLowerCase() + (e.className && typeof e.className === 'string' ? '.' + e.className.trim().split(/\s+/).join('.') : '')
      + ' "' + (e.innerText || e.value || e.getAttribute('aria-label') || '').trim().slice(0, 24) + '"');
  // 1. sideways scroll
  if (document.documentElement.scrollWidth > 360) issues.push('SCROLL scrollWidth=' + document.documentElement.scrollWidth);
  // 2. tap targets
  document.querySelectorAll('button, a[href], input:not([type=hidden]):not([type=file]):not(.sr-only), select, textarea, summary').forEach((e) => {
    if (!vis(e)) return;
    const r = e.getBoundingClientRect();
    if (r.height < 55.5 && !(e.tagName === 'TEXTAREA')) issues.push('TAP ' + Math.round(r.width) + 'x' + Math.round(r.height) + ' ' + name(e));
  });
  // 3. contrast + purple
  const parse = (c) => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(',').map(Number); return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 }; };
  const lum = ({ r, g, b }) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const bgOf = (e) => { for (let n = e; n; n = n.parentElement) { const c = parse(getComputedStyle(n).backgroundColor); if (c && c.a > 0.9) return c; } return { r: 252, g: 253, b: 254, a: 1 }; };
  const seen = new Set();
  const hue = ({ r, g, b }) => { r /= 255; g /= 255; b /= 255; const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
    if (d < 0.08) return null; let h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; h = (h * 60 + 360) % 360;
    const l = (mx + mn) / 2, s = d / (1 - Math.abs(2 * l - 1)); return { h, s, l }; };
  document.querySelectorAll('body *').forEach((e) => {
    if (!vis(e)) return;
    const cs = getComputedStyle(e);
    [['color', cs.color], ['background', cs.backgroundColor], ['border', cs.borderTopColor]].forEach(([k, v]) => {
      const c = parse(v); if (!c || c.a < 0.2) return; if (k === 'border' && cs.borderTopWidth === '0px') return;
      const hh = hue(c); if (hh && hh.h >= 255 && hh.h <= 310 && hh.s > 0.18) issues.push('PURPLE ' + k + ' ' + v + ' ' + name(e));
    });
    const hasText = [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
    if (!hasText) return;
    const fg = parse(cs.color), bg = bgOf(e); if (!fg) return;
    const mix = (a, b) => ({ r: a.r * a.a + b.r * (1 - a.a), g: a.g * a.a + b.g * (1 - a.a), b: a.b * a.a + b.b * (1 - a.a) });
    const f = fg.a < 1 ? mix(fg, bg) : fg;
    const L1 = lum(f), L2 = lum(bg), ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
    const size = parseFloat(cs.fontSize), bold = parseInt(cs.fontWeight, 10) >= 700;
    const need = size >= 24 || (size >= 18.66 && bold) ? 3 : 4.5;
    const key = cs.color + '|' + bgOf(e).r + bgOf(e).g + bgOf(e).b + '|' + need;
    if (ratio < need && !seen.has(key)) { seen.add(key); issues.push('CONTRAST ' + ratio.toFixed(2) + ' < ' + need + ' ' + name(e)); }
  });
  return issues;
}
"""

FOCUS_JS = r"""
() => { const e = document.activeElement; if (!e || e === document.body) return null;
  const s = getComputedStyle(e); const out = s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0;
  const shadow = s.boxShadow && s.boxShadow !== 'none';
  return { ok: out || shadow, name: e.tagName.toLowerCase() + '.' + (e.className || '') + ' ' + (e.innerText || '').trim().slice(0, 20) }; }
"""

ok_all = True


def report(passed, label):
    global ok_all
    ok_all &= bool(passed)
    print(f"{'PASS' if passed else 'FAIL'}  {label}")


def audit(pg, label, shots, shot=True):
    pg.evaluate("document.fonts.ready")
    issues = pg.evaluate(AUDIT_JS)
    # keyboard focus: tab through the first controls
    pg.evaluate("document.activeElement && document.activeElement.blur()")
    bad_focus = []
    for _ in range(14):
        pg.keyboard.press("Tab")
        f = pg.evaluate(FOCUS_JS)
        if f and not f["ok"]:
            bad_focus.append(f["name"])
    issues += ["FOCUS no visible focus on " + n for n in sorted(set(bad_focus))]
    report(not issues, f"{label}" + ("" if not issues else f": {len(issues)} issue(s)"))
    for i in issues[:12]:
        print("        -", i)
    if shot:
        pg.screenshot(path=str(shots / (label.replace(" ", "_").replace("/", "-") + ".png")))


def main():
    shots = Path(sys.argv[1])
    shots.mkdir(parents=True, exist_ok=True)
    owner, bilal = login("owner"), login("bilal")
    sess = lambda a: json.dumps(json.dumps({"token": a["token"], "exp": a["exp"], **a["user"]}))
    web = OUT["WebUrl"]
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")
        for lang in ("roman", "ur", "en"):
            def new(auth=None, helper=False):
                ctx = b.new_context(viewport={"width": 360, "height": 780}, device_scale_factor=2, is_mobile=True, has_touch=True)
                keys = f"localStorage.setItem('pp.lang','{lang}');localStorage.setItem('pp.login.lang','{lang}');localStorage.setItem('pp.helper.lang','{lang}');"
                ctx.add_init_script(keys + (f"localStorage.setItem('pp.session',{sess(auth)});" if auth else ""))
                return ctx, ctx.new_page()

            # login + PIN pad
            ctx, pg = new()
            pg.goto(web + "/login", wait_until="networkidle")
            pg.wait_for_selector(".user-pick")
            audit(pg, f"[{lang}] login users", shots)
            pg.click(".user-pick >> nth=0")
            pg.wait_for_selector(".ok-key")
            audit(pg, f"[{lang}] login pin pad", shots)
            ctx.close()
            # helper
            ctx, pg = new(bilal)
            pg.goto(web + "/helper", wait_until="networkidle")
            pg.wait_for_selector(".shoot")
            audit(pg, f"[{lang}] helper home", shots)
            ctx.close()
            # owner screens
            ctx, pg = new(owner)
            pg.goto(web + "/", wait_until="networkidle")
            pg.wait_for_selector(".total-amount")
            audit(pg, f"[{lang}] owner hisaab", shots)
            tabs = pg.locator("nav.tabbar button")
            report(tabs.count() == 3, f"[{lang}] exactly 3 owner tabs (Hisaab, Paisay, Staff), no Cheque")
            tabs.nth(1).click()
            pg.wait_for_selector(".paste textarea, textarea")
            pg.wait_for_timeout(1500)
            audit(pg, f"[{lang}] owner paisay", shots)
            tabs.nth(2).click()
            pg.wait_for_selector(".total-amount")
            audit(pg, f"[{lang}] owner staff hisaab", shots)
            pg.click(".view-switch button >> nth=1")
            pg.wait_for_selector(".ledger-row, .empty", timeout=20_000)
            audit(pg, f"[{lang}] owner staff audit", shots)
            ctx.close()

        # ---- retry behaviour (one language is enough: the banner text is checked in all three) ----------
        for lang, text in (("roman", "Dobara koshish ho rahi hai"), ("ur", "دوبارہ کوشش ہو رہی ہے"), ("en", "Trying again")):
            ctx = b.new_context(viewport={"width": 360, "height": 780}, is_mobile=True)
            ctx.add_init_script(f"localStorage.setItem('pp.lang','{lang}');localStorage.setItem('pp.session',{sess(owner)});")
            pg = ctx.new_page()
            hits = {"n": 0}

            def flaky(route):
                hits["n"] += 1
                if hits["n"] <= 2:
                    route.fulfill(status=503, content_type="application/json", body='{"message":"Service Unavailable"}')
                else:
                    route.continue_()
            pg.route("**/dashboard", flaky)
            pg.goto(web + "/", wait_until="domcontentloaded")
            pg.wait_for_selector(".retry-banner", timeout=10_000)
            report(text in pg.inner_text(".retry-banner"), f"[{lang}] 503 shows the retry banner: {pg.inner_text('.retry-banner')}")
            pg.wait_for_selector(".total-amount", timeout=20_000)
            report(pg.locator(".retry-banner").count() == 0, f"[{lang}] after retries the data loads and the banner goes ({hits['n']} calls)")
            ctx.close()
        # persistent 500: an error line with a retry button, never an empty screen
        ctx = b.new_context(viewport={"width": 360, "height": 780}, is_mobile=True)
        ctx.add_init_script(f"localStorage.setItem('pp.lang','roman');localStorage.setItem('pp.session',{sess(owner)});")
        pg = ctx.new_page()
        pg.route("**/dashboard", lambda r: r.fulfill(status=500, content_type="application/json", body="{}"))
        pg.goto(web + "/", wait_until="domcontentloaded")
        pg.wait_for_selector(".error-line button", timeout=30_000)
        report(pg.locator(".error-line button").bounding_box()["height"] >= 56, "persistent 500: error line + Try again button (>= 56px)")
        pg.unroute("**/dashboard")
        pg.click(".error-line button")
        pg.wait_for_selector(".total-amount", timeout=20_000)
        report(True, "Try again button recovers once the API is back")
        pg.screenshot(path=str(shots / "error-state.png"))
        ctx.close()
        b.close()
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
