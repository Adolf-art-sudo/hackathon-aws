# DESIGN: Paisa Pakka

> Follow this for ALL frontend work. Re-read it before each frontend change.

## Users
- **Owner**: 30+, moderately literate (numbers + Urdu, some English).
- **Helper**: 14-22, reads Roman Urdu best, one-handed in a busy shop.
- Mobile-first, low-end phones, slow data, bright light.

## Concept
Pakistani khata register + rubber stamp.
- Lists are ledger lines (light-blue rules, red margin line holding the time).
- Verdicts are rubber-stamp impressions.
- The stamp is the ONLY bold element; everything else quiet.
- No purple anywhere. No gradients, no shadowed rounded cards, no all-caps labels (except the stamp word).

## Colors
| Token | Hex | Use |
|---|---|---|
| paper | `#FCFDFE` | background |
| ledger rule | `#CFDDEE` | ledger lines |
| ballpoint blue | `#1C3F94` | kacha money, secondary text |
| ink | `#1A202B` | body text |
| pakka green | `#0F7B3F` | confirmed |
| ruko red | `#C8102E` | stop states; also the margin line |
| intezar amber | `#A86400` | status only |

## Type
- **Atkinson Hyperlegible** for Latin / Roman Urdu / all numbers (tabular figures for amounts).
- **Noto Nastaliq Urdu** ONLY for Urdu lines (verdicts, key labels), loaded with `font-display: swap`.
- Sizes: helper body >= 18px, amounts 44px, stamp word 64px.
- Sentence case.

## Language
- Toggle: Roman Urdu / اردو / English.
- Defaults: helper = Roman Urdu, owner = Urdu.
- Urdu text right-to-left.
- Never use the words fraud/fake.

### Verdict copy
> **Urdu column: draft – to be checked by native reader.**

| Verdict | Signal | Stamp word | Roman Urdu | Urdu (draft) | English |
|---|---|---|---|---|---|
| PAKKA | green ✓ | PAKKA / پکا | "Paisay aa gaye" | "پیسے آ گئے" | "Payment received" |
| AMOUNT_MISMATCH | red ⚠ | RUKO / رکیں | "Raqam ghalat hai — screenshot Rs X, asal Rs Y" | "رقم غلط ہے — اسکرین شاٹ میں Rs X، اصل میں Rs Y" | "Amount doesn't match — screenshot Rs X, received Rs Y" |
| ALREADY_USED | red ⚠ | RUKO / رکیں | "Yeh raseed pehle istemal ho chuki — &lt;date time&gt;" | "یہ رسید پہلے استعمال ہو چکی ہے — &lt;date time&gt;" | "This receipt was already used — &lt;date time&gt;" |
| NOT_YET | amber ⏳ | INTEZAR / انتظار | "Abhi paisay nahi aaye — thora intezar karein" + countdown ring (shows remaining time of the 5-minute recheck) | "ابھی پیسے نہیں آئے — تھوڑا انتظار کریں" | "Payment not received yet — please wait a little" |
| NOT_YET (money announced, not credited: "will be received" SMS) | amber ⏳ | INTEZAR / انتظار | "Paisay raste mein hain — abhi pakka nahi" (no countdown ring: no fixed deadline; keeps checking) | "پیسے راستے میں ہیں — ابھی پکے نہیں" | "Money is on the way — not confirmed yet" |
| NOT_FOUND | red ✕ | RUKO / رکیں | "Paisay nahi mile — maalik ko batayein" | "پیسے نہیں ملے — مالک کو بتائیں" | "Payment not found — tell the owner" |
| PROBABLE | amber ? | INTEZAR / انتظار | "Shayad sahi hai — maalik confirm karein" | "شاید درست ہے — مالک تصدیق کرے" | "Probably correct — owner must confirm" |
| NOT_PAYMENT (not a verdict) | amber ? line, **no stamp** | — | "Yeh payment ka screenshot nahi hai" | "یہ پیمنٹ کا اسکرین شاٹ نہیں ہے" | "This is not a payment screenshot" |

**Stamp words:** PAKKA = پکا, RUKO = رکیں, INTEZAR = انتظار.

**Storage rule:** Urdu strings are stored in normal logical order (first letter first) and must be checked rendered right-to-left in a browser, not in a terminal (terminals often show RTL text back-to-front).

**Bidi rule:** in Urdu lines, wrap amounts and dates in `<bdi dir="ltr">…</bdi>` so numbers don't flip in right-to-left text.
Example: `رقم غلط ہے — اسکرین شاٹ میں <bdi dir="ltr">Rs 2,500</bdi>، اصل میں <bdi dir="ltr">Rs 2,000</bdi>`

## Helper screen
One screen.
- **Top:** name + language toggle.
- **Middle:** last verdict as a large stamp (rotated ~-4deg, ink texture via SVG noise mask) + one line of copy.
- **Below:** today's checks as ledger lines (time in red margin | amount | mini stamp).
- **Bottom:** fixed full-width button "📷 Screenshot lagao", min height 64px.

## Verdict feedback
- Stamp press-down animation (scale 1.15 -> 1 with slight shake, ~250ms) + distinct Web Audio tone + `navigator.vibrate` pattern per verdict.
- This is the ONLY animation in the app.
- Respect `prefers-reduced-motion` (no animation, stamp just appears).
- Color is never the only signal: always icon + word.

## Owner screens
Ledger-page style.
- **Dashboard top:** "Pakka Rs X" (green) and "Kacha Rs Y" (blue) as huge numbers.
- **Below:** chase list as ledger lines with action buttons on rows.
- **Bottom tab bar** with icon + word: Hisaab, Paisay, Staff (the Cheque tab was cut with the cheque calendar; see SPEC roadmap).

## Quality floor
- Tap targets >= 56px.
- Visible focus states.
- Contrast AA.
- Works at 360px width.
- Rupee amounts formatted "Rs 2,500".
