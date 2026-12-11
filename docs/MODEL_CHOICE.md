# Model choice for receipt reading (Step 3)

Test set: 11 SAMPLE receipts of the fictional wallet **DemoPay** (`samples/receipts/`, ground truth in
`truth.json`): clear, dark mode, large amount, small font + heavy JPEG, blurred reference, not-a-payment
(promo screen), photo of a screen, Urdu labels, edited amount, unknown reference, old unknown reference.
Same prompt and tool schema as production (`backend/paisa/ai.py`), Region ap-southeast-2, 2026-12-11.
Re-run: `AWS_PROFILE=haffi-dev python scripts/compare_models.py samples/receipts`.

Fields scored per receipt: is-payment, amount, transaction ID (must be *absent* when blurred), time (±2 min),
sender. A "dangerous" error is a wrong amount or a wrong/invented transaction ID: those can produce a
wrong verdict, whereas a missing field only makes the check fall back to PROBABLE / NOT_YET.

| Model | Accuracy | Dangerous errors | Median time | Notes |
|---|---|---|---|---|
| **`apac.amazon.nova-lite-v1:0`** ✅ | **98.2%** | **0** | **1.2 s** | Only miss: time on the photographed screen |
| `apac.amazon.nova-pro-v1:0` | 98.2% | 0 | 1.5 s | Same single miss; slower and ~13× the price |
| `au.anthropic.claude-haiku-4-5-20251001-v1:0` | 85.5% | 8 | 1.4 s | Dropped one digit from 12-digit references every time |
| `au.anthropic.claude-haiku-5-5` | — | — | — | "Not available for this account" (free plan) |

**Decision:** keep `MODEL_ID = apac.amazon.nova-lite-v1:0` (set in `infra/cdk.json`).

Fixes found during the comparison (now in code, with unit tests):
- Models often copy the on-screen time ("11 Dec 2026, 02:03 PM") instead of converting it, and converting
  it themselves broke AM/PM. The tool now asks for the time *exactly as printed*; `parser.parse_any_time`
  converts it deterministically.
- Nova once read the word "SAMPLE" from the stamp as the transaction ID. IDs must now contain ≥ 6 digits.
- Long runs of one digit (e.g. `99999999`) get miscounted by OCR. This fails safe (NOT_YET → NOT_FOUND, never a
  false PAKKA); the samples now use realistic, varied references.

To do when the owner's real (blurred) screenshots arrive: add them with a `truth.json` in a git-ignored
folder and re-run the comparison across both sets before the demo.
