# SPEC: Paisa Pakka

> Source of truth for every build step. Re-read at the start of each step.

## Problem
Pakistani shop helpers accept customer payment screenshots (JazzCash/Easypaisa) as proof; fake, edited, or reused screenshots cause losses. The receiving wallet is on the OWNER's phone, so the helper can't check.

## Core idea
Never judge whether an image "looks fake"; verify against the owner's REAL payment SMS records.

## Roles
- **OWNER**: sees everything, approves risky actions.
- **HELPER**: uploads screenshots, sees verdicts only, never balances.
- Simple PIN login for demo.

## Features

### 1. Payments Inbox
Payment SMS arrive via:
- `/sms/ingest` (iPhone Shortcut / Android forwarder, JSON `{"from","text"}`)
- pasted text (one or many SMS)
- ONE wallet-history screenshot (AI extracts all rows)

Parse amount, txn_id, time, sender. Dedupe by txn_id. Ignore non-payment SMS. Mask names/numbers in API responses.

**Wallet-agnostic:** any bank or wallet (banks via RAAST, NayaPay, SadaPay, JazzCash, Easypaisa, ...). The parser
keys on wording and direction, not on one wallet's format.

**Direction rules ("will be received" ≠ received):**
- Received / credited → payment `status = unused` (pakka, claimable by a check).
- "Will be received within N minutes" → payment `status = incoming_pending` (kacha). A check matching it is
  NOT_YET with "Paisay raste mein hain — abhi pakka nahi"; it NEVER becomes PAKKA on its own. It becomes
  `unused` only when a received/credited SMS with the same TID (and same amount) arrives, or the owner confirms
  it manually (logged).
- Sent / debited (e.g. "has been successfully sent to ... via RAAST") → ignored.

### 2. Pakka Check
Helper uploads customer screenshot -> AI extracts `{amount, txn_id, time, sender}` -> verdict:
- **PAKKA**: txn found, unused, same amount; claim it with a DynamoDB conditional write so it can't be claimed twice.
- **AMOUNT_MISMATCH**: txn found, amount differs.
- **ALREADY_USED**: txn found but already claimed; show when.
- **NOT_YET**: not found, screenshot recent; auto re-check for a few minutes.
- **NOT_FOUND**: still not found; escalate to owner.

Unreadable txn_id -> fallback match on amount + time window + sender = "PROBABLE, owner confirm"; never auto-approve weak matches. Never say "fraud".
Verdict text in Urdu + English.

### 3. Roles
(See above.)

### 4. Released without confirmation
Helper can let customer go on NOT_YET/NOT_FOUND only by pressing a button + reason; logged under helper; owner alerted in-app.

### 5. Daily reconciliation + audit log
Per day / per helper: checks vs payments, releases never matched, payments with no check.
`audit_log` is append-only (no update/delete code paths).

### 7. Pakka vs Kacha dashboard
Confirmed vs promised money + chase list. No AI.

### 8. Approved reminders
AI drafts polite Roman Urdu reminder (never threats/legal language) -> owner edits & approves -> opens WhatsApp click-to-chat link; owner presses send. Log it.

## Input sources (as built)
SMS forwarder / pasted text / wallet-history screenshot (above) and **NayaPay e-mail** via a Google Apps Script
forwarder (`forwarders/gmail-forwarder.gs`): forwarded only when DMARC and DKIM pass for the wallet's real domain
and only for mail received after a start cutoff (`START_AFTER`). Transaction IDs: alphanumeric, 6+ chars, at least
one digit.

## Roadmap (not built; cut at feature freeze)
- **Cheque Calendar (was Feature 6):** cheque photo -> AI extracts bank, number, payer, date, amount in figures AND
  words (flag mismatch) -> owner confirms fields -> statuses upcoming/due/deposited/cleared/bounced; reminders via
  EventBridge Scheduler; payer bounce history. Store account number last 4 digits only. Uncleared post-dated cheques
  would be one more entry in `recon.KACHA_SOURCES`.
- Android SMS-forwarding app (today: iPhone Shortcut / forwarder script / paste), bank and Raast APIs, stock
  reconciliation, multi-shop.

## Stack
- React (Vite), mobile-first, on Amplify Hosting
- Python 3.12 Lambdas
- API Gateway HTTP API
- DynamoDB on-demand
- S3
- Bedrock Converse API, model from ONE env var `MODEL_ID` (default `apac.amazon.nova-lite-v1:0`)
- EventBridge Scheduler
- Infra in AWS CDK (Python)
- Region `ap-southeast-2`, profile `haffi-dev`, free plan: ask before anything billable; never upgrade plan.

## Data
All demo data made-up and labelled SAMPLE, except the owner's own real transactions (masked).

## Build order
1 -> 2 -> 3+4 -> 5 -> 7 -> 8 -> 6 (dashboard). Cheque calendar cut: see Roadmap.
