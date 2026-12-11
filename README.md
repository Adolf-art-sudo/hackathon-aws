# Paisa Pakka

Verifies customer payment screenshots (JazzCash/Easypaisa) against the shop owner's real payment SMS.
Spec: [docs/SPEC.md](docs/SPEC.md) · Design: [docs/DESIGN.md](docs/DESIGN.md)

## Layout
| Folder | What |
|---|---|
| `backend/` | Python 3.12 Lambda (`paisa/`) + pytest (`tests/`) |
| `infra/` | AWS CDK (Python): DynamoDB, Lambda, HTTP API, Amplify app |
| `frontend/` | React (Vite) mobile-first web app |
| `samples/` | Made-up SAMPLE SMS and wallet-history screenshot |
| `scripts/` | `deploy.sh` (full deploy), `seed_users.py`, live/browser test scripts, `check_urdu.py`, `make_receipts.py` |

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
