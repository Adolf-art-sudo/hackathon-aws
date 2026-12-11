# Paisa Pakka

**A shop helper checks a customer's payment screenshot against the owner's real payment SMS and e-mail, and gets a clear answer in seconds: PAKKA (money is in) or not.**

Built for the AWSome hackathon. Tracks: *Orders & Operations*, *People & Teams*.

## The problem
In Pakistani shops and small businesses, customers show a JazzCash, Easypaisa or bank-app screenshot as proof of payment. Screenshots can be edited (Rs 1,200 becomes Rs 12,000), reused for a second purchase, or simply not real yet. A message saying money "will be received within 30 minutes" is not money received either. The owner's phone holds the truth (the bank SMS or e-mail), but the helper at the counter cannot see it. So the shop either trusts screenshots and loses money, or phones the owner for every sale.

## The idea
We never try to judge whether an image "looks fake". We check it against the owner's **real** payment messages. The screenshot only tells us which payment to look for.

## How it works
```mermaid
flowchart LR
  SMS[Owner's payment SMS / NayaPay e-mail] --> ING[Ingest + parse]
  ING --> DB[(Payments)]
  H[Helper: photo of customer screenshot] --> AI[Bedrock Nova Lite reads amount, ID, time]
  AI --> M{Match against Payments}
  DB --> M
  M --> V[Verdict to helper]
  M --> OW[Owner: Hisaab, alerts, reminders]
```
Full flow: [docs/architecture.md](docs/architecture.md).

### The five verdicts
| Verdict | Meaning |
|---|---|
| **PAKKA** | The payment is in, unused, and the amount is the same. It is claimed so it cannot be used twice. |
| **AMOUNT_MISMATCH** | The payment exists but for a different amount. Shows both amounts. |
| **ALREADY_USED** | The payment was already claimed by an earlier check. Shows when. |
| **NOT_YET** | Not found yet, and the screenshot is fresh. The app re-checks for a few minutes. "Will be received" payments also land here and never become PAKKA on their own. |
| **NOT_FOUND** | Still not found. Escalate to the owner. |

Weak matches (the reference number is unreadable) become **PROBABLE**: the owner confirms or rejects. A non-payment image is **NOT_PAYMENT**. The app never calls anyone a thief and never uses the words "fake" or "fraud".

## Features
- Payment inbox: SMS via iPhone Shortcut or forwarder, pasted text, one wallet-history screenshot, and NayaPay e-mail through a Gmail forwarder.
- Pakka Check for helpers: upload a screenshot, get a verdict in Roman Urdu, Urdu or English.
- Roles enforced on the server: the owner sees everything; helpers see verdicts only.
- "Released without confirmation": a helper may let a customer go with a reason; it is logged and alerts the owner.
- Daily reconciliation per helper, and a tamper-evident audit log.
- **Hisaab** dashboard: Pakka vs Kacha money and a chase list ranked by amount.
- Approved reminders: the AI drafts a polite message, the owner edits and approves, then presses Send in WhatsApp. Nothing is sent automatically.
- Mobile-first (360 px), three languages, Urdu in Nastaliq.

## AWS architecture and why
| Service | Why |
|---|---|
| Amplify Hosting | Static React app with HTTPS, deployed by the script. |
| API Gateway (HTTP API) | Cheap, simple front door for the Lambda. |
| Lambda (Python 3.12) | One function, no servers; scales to zero. |
| DynamoDB (on-demand) | Conditional writes make "claim a payment exactly once" safe; pay per request. |
| S3 | Screenshots, uploaded straight from the phone with a short-lived presigned URL. |
| Bedrock (Nova Lite) | Reads the screenshot; chosen by measurement (table below). |
| EventBridge Scheduler | Closes each business day and prepares the daily hisaab. |
| SSM Parameter Store | Secrets and PINs, generated at deploy, never in the repo. |
| CDK (Python) | The whole stack is code. |

## Model comparison
Tested on 11 SAMPLE receipts of a fictional wallet; "dangerous" means a wrong amount or an invented transaction ID.

| Model | Accuracy | Dangerous errors | Median time |
|---|---|---|---|
| **Nova Lite** (used) | **98.2%** | **0** | **1.2 s** |
| Nova Pro | 98.2% | 0 | 1.5 s (about 13x the price) |
| Claude Haiku 4.5 | 85.5% | 8 | 1.4 s |

Details and fixes found along the way: [docs/MODEL_CHOICE.md](docs/MODEL_CHOICE.md). This is a small test set, not a benchmark. Our own reminder drafts use Nova Lite too; we did not compare other models for them.

## Security and responsible design
- A human approves every risky action: PROBABLE matches, releases, reminders. The owner presses Send in WhatsApp.
- Facts only: no accusations, and reminder drafts are checked in code against threats, legal or shaming words.
- Names, handles and phone numbers are masked in API responses; the audit log stores only masked numbers.
- PINs are stored as salted PBKDF2 hashes; roles are enforced on every endpoint; 5 wrong PINs lock the account for 5 minutes.
- The audit log is append-only and hash-chained (`/audit/verify` finds the first altered entry).
- E-mails are forwarded only if the Authentication-Results header shows DMARC and DKIM passing for the wallet's real domain, and only mail received after a start cutoff.
- All demo data is made up and labelled SAMPLE, and the demo wallet is the fictional "DemoPay".

## Honest limitations
- Accuracy depends on reading a screenshot; a blurry reference number gives PROBABLE, not PAKKA.
- Payments only arrive if the owner forwards them (iPhone Shortcut, forwarder, e-mail or paste). There is no direct bank or Raast connection, and no Android SMS app yet.
- SMS and e-mail can arrive late: the helper sees NOT_YET and the app keeps re-checking; the owner can release with a reason.
- Only NayaPay e-mail is supported; other wallets are parsed from SMS text and might need new patterns.
- The free AWS plan caps Lambda at 10 concurrent requests; fine for one shop, not for many. The web app retries with backoff.
- Tested with fictional wallets and the owner's own redacted messages; no real shop has used it yet. Urdu strings should get a native reader's review.

## Roadmap
Cheque calendar (photo reading, figures-vs-words check, reminders, bounce history), Android SMS app, bank and Raast APIs, stock reconciliation, multi-shop.

## Tests (final run)
- 284 backend unit tests, 19 forwarder tests (Node).
- 105 live checks against the deployed API: checks 13, e-mail 9, roles/reset/inbox 32, reconciliation and audit 20, dashboard 8, reminders 23.
- Browser audit at 360 px in all three languages: no sideways scroll, tap targets at least 56 px, visible focus, AA contrast, no purple, retry on 503 (`scripts/ui_audit.py`).
- Demo flow: the five demo screenshots give the five promised verdicts (`scripts/live_test_demo.py`).

## Built with
Built during the hackathon, with Claude Code as a coding assistant.

## Demo and pitch
[docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) · [docs/PITCH.md](docs/PITCH.md) · [docs/SUBMISSION.md](docs/SUBMISSION.md) · [docs/DECISIONS.md](docs/DECISIONS.md)

## Layout
| Folder | What |
|---|---|
| `backend/` | Python 3.12 Lambda (`paisa/`) + pytest (`tests/`) |
| `infra/` | AWS CDK (Python): DynamoDB, Lambda, HTTP API, Amplify app |
| `frontend/` | React (Vite) mobile-first web app |
| `samples/` | Made-up SAMPLE SMS, wallet-history screenshot, `receipts/` (model test set) and `demo/` (live-demo screenshots) |
| `forwarders/` | Google Apps Script that forwards verified NayaPay e-mails |
| `docs/` | SPEC, DESIGN, architecture, pitch, demo script, decisions |
| `scripts/` | `deploy.sh`, live/browser test scripts, `ui_audit.py`, `demo_reset.py`, `set_demo_pin.py`, `restore_pins.py`, `make_demo_images.py` |

## Setup
```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt   # Windows; use .venv/bin on mac/linux
(cd infra && npm ci) && (cd frontend && npm ci)
```

## Test & deploy
```bash
(cd backend && ../.venv/Scripts/python -m pytest -q)
bash scripts/deploy.sh          # profile haffi-dev, Region ap-southeast-2
```
`deploy.sh` creates the SMS ingest secret once in SSM Parameter Store (`/paisa-pakka/ingest-token`),
deploys the CDK stack, builds the frontend and uploads it to Amplify. The ingest URL (contains the
secret) is written to `.secrets/ingest-url.txt`, which is git-ignored. Never commit it.

Change the AI model with one setting: `model_id` in `infra/cdk.json` (becomes the Lambda's `MODEL_ID`).

## Login

- Owner: `<WebUrl>/login`, helpers: `<WebUrl>/helper` (redirects to login). Seed users: owner "Maalik",
  SAMPLE helpers "Bilal" and "Usman".
- 6-digit PINs are generated at deploy into SSM SecureStrings `/paisa-pakka/pins/<user_id>`; the users table
  stores only salted PBKDF2-SHA256 hashes. Read a PIN:
  `aws ssm get-parameter --profile haffi-dev --region ap-southeast-2 --name /paisa-pakka/pins/owner --with-decryption --query Parameter.Value --output text`
- To change a PIN: overwrite the SSM parameter and re-run `scripts/deploy.sh` (the seed step re-hashes it).
- 5 wrong PINs lock a user for 5 minutes. Tokens are HMAC-signed (key in SSM `/paisa-pakka/token-secret`), 12 h.

## API

Roles are enforced server-side in `backend/paisa/handler.py` (`Authorization: Bearer <token>`).

| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/auth/users` | public | Names for the login picker |
| POST | `/auth/login` | public | `{"user_id","pin"}` → token; 401 wrong, 423 locked |
| POST | `/sms/ingest?token=…` | ingest token | Phone forwarder, JSON `{"from","text"}` |
| POST | `/checks/upload-url` | helper | Presigned POST for one JPEG (key includes the helper id) |
| POST | `/checks` | helper | `{"s3_key"}` → verdict |
| GET | `/checks`, `/checks/{id}` | helper | Own checks only (owner: all) |
| POST | `/checks/{id}/release` | helper | `{"reason": rush/regular/owner_ok/other, "text"}`; one-way, alerts owner |
| POST | `/checks/{id}/decision` | owner | PROBABLE: `{"decision": "confirm"/"reject"}` |
| POST | `/sms/paste` | owner | `{"text"}` one or many SMS |
| POST | `/payments/import-history` | owner | One wallet-history screenshot |
| GET | `/payments` | owner | Masked list; never returns raw SMS |
| POST | `/payments/{txn}/confirm` | owner | Kacha (`incoming_pending`) → received, by hand |
| GET | `/feed/health` | owner | `live` / `quiet` / `stale` / `never` |
| GET | `/alerts`, POST `/alerts/seen` | owner | Released-without-confirmation alerts + badge |
| GET | `/admin/sample-data`, POST `/admin/sample-data/reset` | owner | Counts / delete items marked `sample=true` (`{"confirm":"RESET"}`) |
| GET | `/reconciliation?date=YYYY-MM-DD` | owner | Business day's hisaab: per helper, releases + current status, payments with no check, PROBABLE awaiting, kacha; Pakka vs Kacha (each rupee in one bucket) |
| GET | `/audit?date=&helper=` | owner | Audit timeline of a business day |
| GET | `/audit/verify` | owner | Re-checks the audit hash chain: OK or the first broken entry |
| GET | `/dashboard` | owner | Hisaab home: Pakka, Kacha and the ranked chase list (reuses the reconciliation) |
| POST | `/reminders/draft`, `/reminders/{id}/approve`, `/reminders/{id}/opened` | owner | AI drafts a polite reminder; the owner edits and approves; returns a `wa.me` link. Nothing is sent automatically |

## Business day, daily hisaab, audit chain

- A business day runs 04:00 → 03:59 PKT (CDK context `business_day_start_hour`, env `BUSINESS_DAY_START_HOUR`).
- EventBridge Scheduler (`cron(1 4 * * ? *)`, Asia/Karachi) snapshots the day that just ended into the
  Reconciliation table and adds the owner alert "Aaj ka hisaab tayar hai". Re-run a finished day by hand:
  invoke the API Lambda with `{"task": "daily_reconciliation", "date": "YYYY-MM-DD"}`.
- `audit_log` is append-only (IAM: Put/Query/Scan only) and hash-chained: each entry has `seq`, `prev_hash`,
  `hash`; one transaction advances the AuditChain head and writes the entry, so concurrent writers cannot fork
  the chain. Entries from before Step 5 are reported as "unchained".
- Kacha is built from `recon.KACHA_SOURCES` (pending payments, unpaid releases, PROBABLE awaiting). Post-dated cheques
  would be one more entry there (roadmap).
- AWS quota note: this project's Lambda concurrency limit is 10 (a free-plan cap); an 11th simultaneous request gets HTTP 503, which the web app retries with backoff.

## Demo day scripts
```bash
python scripts/demo_reset.py       # deletes ONLY sample=true items, seeds a clean SAMPLE day, renders samples/demo/
python scripts/set_demo_pin.py     # Usman gets an easy PIN (printed, never saved)
python scripts/restore_pins.py     # back to the random PINs in SSM
python scripts/live_test_demo.py   # runs the 5 demo screenshots through the live API
```
Gmail forwarder setup: [docs/GMAIL_FORWARDER.md](docs/GMAIL_FORWARDER.md).
