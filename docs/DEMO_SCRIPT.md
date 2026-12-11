# Demo script (about 80 seconds live)

All data is made up and labelled SAMPLE. The demo wallet is the fictional "DemoPay".

## Before you go on stage (10 minutes)
1. `python scripts/demo_reset.py` deletes only SAMPLE items, seeds a clean demo day and renders `samples/demo/` with the time set to now.
2. `python scripts/set_demo_pin.py` and note the PIN it prints (Usman, default 1234).
3. Put the five files from `samples/demo/` on the phone (or the laptop that will upload).
4. Owner on the laptop: open the site, log in as **Maalik** (read the PIN with the SSM command in README.md). Helper on the phone: `/helper`, log in as **Usman** with the demo PIN.
5. **The NOT_YET step needs a fresh screenshot (under 10 minutes old).** If more than ~8 minutes pass, run `python scripts/make_demo_images.py` (changes no data) and copy `d_not_yet.jpg` again.
6. Afterwards: `python scripts/restore_pins.py`.

## Click by click
| # | Who | Do | Image | Should appear |
|---|---|---|---|---|
| 1 | Owner | Open **Hisaab** (numbers are exact right after a fresh `demo_reset.py`) | none | Pakka about Rs 20,440 (green), Kacha Rs 23,500 (blue). Chase list: Rs 20,000 "will be received" payment first, then a Rs 3,500 unpaid release with a masked number `0300****001`. |
| 2 | Helper | Take/upload the screenshot | `a_genuine_pakka.jpg` | **PAKKA**, Rs 2,500, green stamp. |
| 3 | Helper | Upload the same image again | `b_same_again.jpg` | **ALREADY_USED**, with the time it was used. |
| 4 | Helper | Upload | `c_edited_amount.jpg` | **AMOUNT_MISMATCH**: screenshot Rs 7,500, real payment Rs 750. |
| 5 | Helper | Upload | `d_not_yet.jpg` | **NOT_YET** with the countdown. Press release, reason "rush", customer number `03000000001` (SAMPLE). |
| 6 | Owner | Hisaab (refreshes every 30 s) or bell | none | New Rs 1,500 line in the chase list, helper alert. |
| 7 | Owner | On that line: **Yaad dilayein** → choose tone and language → draft → edit → **Approve** → **WhatsApp kholein** | none | A polite draft with the exact amount; a WhatsApp link opens with the text ready. **Do not press Send** (SAMPLE number). |
| 8 | Helper | Upload | `e_not_a_payment.jpg` | **NOT_PAYMENT**. |
| 9 | Owner | **Staff** tab | none | Per-helper hisaab, the PROBABLE awaiting confirmation (Rs 4,000: press **Yes, confirm** if time allows), "payments with no check" (Rs 1,200), and the audit view. Say: "the audit chain verifies OK." |

Optional live payment: send yourself Rs 1 from another wallet. The owner's SMS or NayaPay e-mail arrives; open **Paisay** to see it appear (e-mail may take a minute or two). If it doesn't, paste the SMS text into Paisay.

## If something fails
- **Wi-Fi down:** switch both devices to a phone hotspot. If the site still won't load, play the recorded video and show the images in `samples/demo/` with the verdict list from this page.
- **Live payment doesn't arrive:** skip it, or paste a sample SMS from `samples/sms_samples.txt` into Paisay. The demo above does not depend on it.
- **A verdict is different from this table:** run `python scripts/live_test_demo.py` after a fresh `demo_reset.py` to see which step differs. Say plainly that matching depends on reading the image; then move on to the next step.
- **503 / "Dobara koshish ho rahi hai…":** the app is retrying; wait a few seconds. Don't tap repeatedly.
- **Login locked:** five wrong PINs lock for 5 minutes. Use the other helper (Bilal) or wait.
