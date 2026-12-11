# Decisions made during the final step (autonomous, recorded as they were made)

- Shop name set to "Haffi General Store (SAMPLE)" via CDK context `shop_name` (infra/cdk.json). Needs a redeploy to take effect.
- Haiku comparison skipped; Nova Lite stays everywhere.
- Cheque calendar cut. The Cheque tab is gone (tabs: Hisaab, Paisay, Staff) and Feature 6 moved to the Roadmap in docs/SPEC.md.
- Lambda concurrency quota: NOT requested. The applied limit of 10 is a free-plan cap (account default is 1000, and the API only accepts values above the default). Raising it means upgrading the plan, which is forbidden. Mitigation: the client retries 429/503 with backoff and shows "Dobara koshish ho rahi hai...".
- Retry rules (frontend/src/api.js): GET retries on 5xx or network error; POST retries only on 429/503 (the request was not run), so a retry can never duplicate a check, release or approval.
- Cold start measured from 35 Lambda cold starts: Init Duration median 281 ms, max 376 ms. Under the 3 s target, so no packaging change.
- Security scan of tree and all history: no secrets, tokens, PINs, IBANs or real phone numbers. One finding that cannot be fixed without rewriting history: the git author e-mail on every commit is a personal Gmail address. Reported to the owner.
