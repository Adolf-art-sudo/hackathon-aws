# Architecture

```mermaid
flowchart TB
  subgraph Inputs["Owner's payment messages (the truth)"]
    SMS["SMS: iPhone Shortcut / forwarder / paste"]
    MAIL["NayaPay e-mail in Gmail"]
    HIST["Wallet-history screenshot"]
  end
  GAS["Google Apps Script forwarder<br/>forwards only if DMARC + DKIM pass<br/>and mail is newer than START_AFTER"]
  MAIL --> GAS

  subgraph AWS["AWS, one project, one Region (ap-southeast-2)"]
    AMP["Amplify Hosting<br/>React app (Hisaab, Paisay, Staff, helper screen)"]
    APIGW["API Gateway HTTP API"]
    LAM["Lambda, Python 3.12<br/>roles checked on every route"]
    DDB[("DynamoDB<br/>payments, checks, alerts, users,<br/>reconciliation, reminders,<br/>audit log + hash-chain head")]
    S3[("S3<br/>screenshots")]
    BR["Bedrock Converse<br/>Nova Lite"]
    EB["EventBridge Scheduler<br/>04:01 Asia/Karachi"]
    SSM["SSM Parameter Store<br/>ingest token, PINs, token key"]
  end

  SMS -->|"POST /sms/ingest?token="| APIGW
  GAS -->|"POST /sms/ingest (source: email)"| APIGW
  HIST -->|owner uploads| APIGW

  HELPER["Helper (phone)"] -->|"1. presigned upload"| S3
  HELPER -->|"2. POST /checks"| APIGW
  OWNER["Owner"] --> AMP
  HELPER --> AMP
  AMP --> APIGW
  APIGW --> LAM
  LAM --> DDB
  LAM -->|read screenshot| S3
  LAM -->|"extract amount, ID, time<br/>draft reminders"| BR
  LAM --> SSM
  EB -->|daily task| LAM
```

## Flow of one check
1. The helper photographs the customer's screenshot. The phone uploads the JPEG straight to S3 with a presigned URL.
2. `POST /checks` makes Lambda read the image and ask Bedrock (Nova Lite) for amount, reference, time and sender, as printed.
3. Code, not AI, decides the verdict by looking the reference up in the payments table. A conditional write claims the payment, so two checks can never both be PAKKA for one payment.
4. The helper sees the verdict. NOT_YET re-checks for a few minutes. If the helper lets the customer go anyway, the owner is alerted and the money appears as Kacha on the Hisaab page.
5. The owner may draft a polite reminder; code checks it (amount, banned words, language), the owner approves, and a WhatsApp link opens with the text ready. The owner presses Send.

## Where the AI is, and is not
The AI only reads text off an image and drafts a reminder. It never decides a verdict, never approves anything and never sends anything.

## Audit
Every important action is appended to an audit table. Each entry stores the hash of the previous one, and one transaction advances the chain head and writes the entry. `GET /audit/verify` recomputes the chain and reports the first broken entry.
