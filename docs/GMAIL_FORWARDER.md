# Gmail forwarder (NayaPay e-mail -> Paisa Pakka)

NayaPay confirms payments by e-mail ("You got Rs. X from NAME"). A small Google Apps Script in the
**owner's Gmail** checks for those e-mails every minute and sends them to Paisa Pakka, so the payment appears
in the Payments Inbox without anyone typing anything.

Cost: free (Google Apps Script + Gmail). No new AWS resources.

## What it does, and what it refuses to do

- Looks for `from:service@nayapay.com subject:"You got Rs."` that is not yet labelled **and was received after
  the start moment** (`START_AFTER`, set to "now" by `setup()`). Older payment e-mails (with real payers' names)
  are never looked at, so installing the script cannot flood Paisa Pakka with history. Without `START_AFTER` the
  script refuses to run.
- **Forwards only genuine NayaPay mail.** It reads the `Authentication-Results` header that Gmail itself added
  and requires **all** of: `dmarc=pass`, `header.from=nayapay.com`, `dkim=pass` with `header.i=@nayapay.com`,
  and a `From:` of exactly `service@nayapay.com`. A forged e-mail fails this and **never creates a payment**.
- Labels forwarded mail `PaisaPakka/sent`, refused mail `PaisaPakka/rejected` (and writes the reason to the log,
  never the e-mail content).
- If Paisa Pakka cannot be reached the e-mail stays unlabelled and is retried next minute (the backend ignores duplicates).

## Setup (about 10 minutes)

1. **Get the ingest URL and token** (on the computer where you deploy):
   ```bash
   MSYS_NO_PATHCONV=1 aws ssm get-parameter --profile haffi-dev --region ap-southeast-2 \
     --name /paisa-pakka/ingest-token --with-decryption --query Parameter.Value --output text
   ```
   The URL is the API address printed at the end of `bash scripts/deploy.sh`, plus `/sms/ingest`
   (for example `https://<id>.execute-api.ap-southeast-2.amazonaws.com/sms/ingest`).
   Treat the token like a password: do not paste it into chat, the repo or screenshots.
2. Open <https://script.google.com> signed in to the **Gmail account that receives the NayaPay e-mails** and
   click **New project**. Name it `Paisa Pakka Gmail forwarder`.
3. Delete the sample code, paste the whole of `forwarders/gmail-forwarder.gs`, press **Save** (Ctrl+S).
4. **Project Settings** (gear icon, left) -> **Script properties** -> **Add script property**, twice:

   | Property | Value |
   |---|---|
   | `INGEST_URL` | the URL from step 1 |
   | `INGEST_TOKEN` | the token from step 1 |

   Save. (They live only inside Google's script settings, not in the code.)
   Do **not** add `START_AFTER` yourself: `setup()` (step 6) creates it.
5. Back in **Editor**, choose the function **`dryRun`** in the drop-down and press **Run**.
   - Google asks for permission: **Review permissions** -> choose your account -> if you see "Google hasn't
     verified this app", click **Advanced** -> **Go to Paisa Pakka Gmail forwarder (unsafe)** -> **Allow**.
     (It is your own script; it needs to read Gmail, edit labels and call the internet.)
   - Open **Execution log**. Before `setup()` it says START_AFTER is not set (nothing would be sent). After
     `setup()` each new NayaPay e-mail shows `WOULD SEND` (genuine) or `WOULD REJECT` with a reason.
     Nothing is sent or labelled by a dry run.
6. Choose **`setup`** and press **Run**. It sets `START_AFTER` to the current moment (check: Project Settings ->
   Script properties now shows `START_AFTER`, a 10-digit number) and creates the every-minute trigger.
   Running `setup` again keeps the existing `START_AFTER` (it never moves forward by accident).
   (Check: the clock icon **Triggers** on the left lists `run - Time-driven - Every minute`.)
7. **First real test:** receive (or ask a friend to send) a small NayaPay payment such as Rs. 1. Within about
   two minutes the e-mail gets the label `PaisaPakka/sent` and the payment appears in Paisa Pakka ->
   **Paisay** with wallet NayaPay and the payer's name masked.

## Day to day

- **Executions** (left menu) shows every run. Red = an error (see the message). Quota: one run a minute is far
  below Google's free limits.
- **A payment is missing:** look in Gmail for the label `PaisaPakka/rejected`. If a genuine NayaPay e-mail is
  there, open **Executions** -> the run's log: the reason says which check failed (for example the DKIM result).
  Genuine mail should never be rejected; if it is, do not weaken the check: tell the developer.
- **Move the cutoff:** only e-mails received after `START_AFTER` are used. To ignore everything up to now (for
  example after a long pause) run `resetCutoffToNow`. To go back in time on purpose, edit `START_AFTER` in Script
  properties (epoch **seconds**, 10 digits; milliseconds are refused).
- **Stop forwarding:** in **Triggers**, delete the `run` trigger. To remove all access: <https://myaccount.google.com/permissions>
  -> the script -> **Remove access**.
- **Rotate the token:** change it in SSM (`/paisa-pakka/ingest-token`), redeploy, then update `INGEST_TOKEN` in Script properties.

## Notes

- The script labels whole Gmail *threads*. NayaPay sends each payment as its own e-mail, so this is one e-mail per thread.
- The backend stores only a short summary of each e-mail (amount, payer, time, transaction ID), never the full
  body, and the app shows the payer's name and `@nayapay` handle masked.
- Tests for the security gate: `node --test forwarders/gmail-forwarder.test.js` (no installation needed).
