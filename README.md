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
| `scripts/` | `deploy.sh` (full deploy), `shot.py` (360px screenshots) |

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

## API (Step 2)
| Method | Path | Notes |
|---|---|---|
| POST | `/sms/ingest?token=…` | Phone forwarder, JSON `{"from","text"}` |
| POST | `/sms/paste` | `{"text"}` one or many SMS (blank-line separated) |
| POST | `/payments/import-history` | `{"image_base64","media_type"}` one wallet-history screenshot |
| GET | `/payments` | Masked list, newest first; never returns raw SMS |
| GET | `/feed/health` | `live` (<2h) / `quiet` (<24h) / `stale` / `never` |
