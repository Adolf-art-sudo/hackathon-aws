# Pitch: 3 minutes

Speak slowly. The demo is the middle of the talk, so keep the live part moving. Times add up to 3:00.

## 0:00 – 0:30 · The problem
"In a Pakistani shop, a customer shows a payment screenshot and the helper has to decide: is this money really in? Screenshots can be edited, reused, or sent before the money arrives. The owner's phone knows the truth, but the owner isn't at the counter. So shops either lose money or call the owner on every sale. We built Paisa Pakka so the helper gets an answer in seconds."

## 0:30 – 1:50 · Live demo (see docs/DEMO_SCRIPT.md)
1. Owner's Hisaab page: "Pakka is money that has really arrived. Kacha is money we are still waiting for."
2. Helper uploads the genuine screenshot → **PAKKA**.
3. Same image again → **ALREADY_USED**.
4. Edited amount → **AMOUNT_MISMATCH** (screenshot says Rs 7,500, the real payment is Rs 750).
5. Payment not arrived → **NOT_YET**; the helper lets the customer go with a reason; the owner is alerted and it appears as Kacha.
6. Owner drafts a polite reminder, approves it, WhatsApp opens. "The owner presses Send. We never send anything ourselves."
7. A non-payment image → **NOT_PAYMENT**.

## 1:50 – 2:20 · Why it's different
"We never ask 'does this image look fake?' because a good fake always looks real. We check the image against the owner's real SMS and e-mail. 'Will be received' is not 'received'. The AI reads text; plain code decides. The app shows facts and never accuses anyone."

## 2:20 – 2:45 · AWS
"Amplify hosts the app, API Gateway and one Lambda run the logic, DynamoDB's conditional writes make sure a payment is claimed once, S3 holds screenshots, Bedrock Nova Lite reads them (98% on our test set, zero dangerous errors, 1.2 s), EventBridge closes each day, SSM keeps secrets, and it is all CDK code."

## 2:45 – 3:00 · Impact
"For a small shop, one bad Rs 20,000 screenshot is a day's profit. Paisa Pakka gives helpers certainty, gives owners a clear Pakka-vs-Kacha view, and keeps a tamper-evident record. Next: cheques, an Android SMS app and bank APIs. Thank you."

---

# The 10 most likely judge questions

**1. What if the helper steals or colludes?**
We can't stop collusion, but we make it visible. Every release without a confirmed payment needs a reason, is logged under the helper's name, alerts the owner, and counts as Kacha until paid. The audit log is hash-chained so entries can't be quietly changed. We show facts and never label anyone a thief.

**2. SMS or e-mail can be delayed. What then?**
The helper sees NOT_YET and the app re-checks for a few minutes. If the payment arrives, it turns PAKKA by itself. If not, the helper can release with a reason and the owner follows up.

**3. What if the AI reads the screenshot wrong?**
The AI only extracts text. A wrong amount gives AMOUNT_MISMATCH, an unknown or misread reference gives NOT_YET/NOT_FOUND, and a weak match becomes PROBABLE, which the owner must confirm. On our 11-receipt test the chosen model made no dangerous errors, but the set is small and we say so.

**4. Privacy?**
Names, handles and phone numbers are masked in API responses; the audit log keeps only masked numbers; PINs are hashed; the demo uses only made-up data. Only the owner sees payment details; helpers see verdicts.

**5. Does it work with iPhone, Android and e-mail?**
Payments arrive by an iPhone Shortcut, a forwarder, pasted text, a wallet-history screenshot, or NayaPay e-mail through a Gmail script that checks DMARC and DKIM. A native Android SMS app is on the roadmap.

**6. What does it cost?**
It runs serverless and pay-per-use. The demo runs on the AWS free plan. Each check is one Lambda call and one small Bedrock call. We have not measured cost at scale.

**7. Why not use bank or Raast APIs?**
Small shops can't easily get business API access, and wallets differ. The owner's own SMS and e-mail work today for any wallet that sends them. Bank APIs would be a better source later; the same matching code would use them.

**8. What if my wallet sends no SMS or e-mail?**
Then the owner can paste messages or upload a history screenshot, and the helper still gets verdicts. Without any record of the payment the app cannot confirm it, and says NOT_FOUND.

**9. Does it scale?**
One shop, yes. DynamoDB and Lambda scale, but this free-plan project is capped at 10 concurrent Lambda requests; the web app retries with backoff. Many shops would need a plan upgrade, per-shop data separation, and a cost review.

**10. What's next?**
A cheque calendar (photo reading, figures-versus-words check, reminders, bounce history), an Android SMS app, bank and Raast APIs, stock reconciliation, and multi-shop support.
