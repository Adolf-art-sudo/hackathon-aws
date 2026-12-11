"""Feature 8 HTTP handlers (owner only; role enforced in handler.py). Nothing here sends anything:
approve returns a WhatsApp click-to-chat link for the OWNER to open and press Send."""
from __future__ import annotations

import secrets
from datetime import datetime

from . import ai, businessday, checks, checks_api, phone as phones, recon, reminders

MAX_EDIT_CHARS = 1000


def _item_id_of(reminder_id: str) -> str | None:
    item_id, sep, rnd = reminder_id.rpartition("~")
    return item_id if sep and item_id and rnd else None


def _unpaid_release(store, item_id: str, now: datetime):
    """The released check behind a chase item, current verdict applied. (None, status, error) when not chaseable."""
    c = store.get_check(item_id) if checks_api.CHECK_ID_RE.match(item_id) else None
    if not c:
        return None, 404, "not found"
    c = checks_api._apply_rematch(store, c, now)
    if not c.get("released"):
        return None, 409, "not released"
    if c["verdict"] == checks.PAKKA:
        return None, 409, "already paid"
    return c, 200, None


def _when(c: dict) -> str:
    t = datetime.fromisoformat(c.get("released_at") or c["created_at"])
    return t.strftime("%d %b, %I:%M %p").lstrip("0")


def draft(event, reply, read_json, store, session, ai_draft=None, now=None) -> dict:
    data = read_json(event)
    tone, lang, item_id = str(data.get("tone") or ""), str(data.get("lang") or ""), str(data.get("item_id") or "")
    if tone not in reminders.TONES or lang not in reminders.LANGS:
        return reply(400, {"error": "tone must be polite|firm and lang roman|urdu|english"})
    now = now or checks.now_pkt()
    c, status, err = _unpaid_release(store, item_id, now)
    if err:
        return reply(status, {"error": err})
    today = businessday.business_date(now).isoformat()
    if reminders.public_history(store.list_reminders(item_id), today)["reminded_today"]:
        return reply(409, {"error": "already reminded today"})
    amount, when, shop = recon._check_amount(c), _when(c), reminders.shop_name()
    text, source, attempts = reminders.generate(ai_draft or ai.draft_reminder, lang, tone, shop, amount, when)
    reminder_id = f"{item_id}~{secrets.token_hex(4)}"
    store.put_reminder({
        "item_id": item_id, "reminder_id": reminder_id, "status": "draft", "day": today, "tone": tone, "lang": lang,
        "draft_text": text, "source": source, "amount": amount, "when": when,
        "created_at": now.isoformat(timespec="seconds"), "created_by": session["sub"]})
    store.append_audit("REMINDER_DRAFTED", session["sub"], {
        "reminder_id": reminder_id, "item_id": item_id, "tone": tone, "lang": lang, "source": source,
        "attempts": attempts, "model": ai.DRAFT_MODEL_ID if source == "ai" else None})
    return reply(200, {"reminder_id": reminder_id, "text": text, "source": source, "amount": amount,
                       "has_phone": bool(c.get("customer_phone")), "phone_masked": phones.mask(c.get("customer_phone"))})


def approve(event, reply, read_json, store, reminder_id: str, session, now=None) -> dict:
    item_id = _item_id_of(reminder_id)
    rem = store.get_reminder(item_id, reminder_id) if item_id else None
    if not rem:
        return reply(404, {"error": "not found"})
    if rem["status"] != "draft":
        return reply(409, {"error": "already approved"})
    text = " ".join(str(read_json(event).get("text") or "").split())[:MAX_EDIT_CHARS]
    ok, why = reminders.check_draft(text, int(rem["amount"]), reminders.numbers_in(rem["when"]))
    if not ok:  # the owner's edit is checked by the same rules as the AI draft
        return reply(422, {"error": "guardrail", "reason": why})
    now = now or checks.now_pkt()
    today = businessday.business_date(now).isoformat()
    at = now.isoformat(timespec="seconds")
    edited = text != rem["draft_text"]
    outcome = store.approve_reminder(item_id, reminder_id, today, text, edited, at, session["sub"])
    if outcome == "already_today":
        return reply(409, {"error": "already reminded today"})
    if outcome != "ok":
        return reply(409, {"error": "already approved"})
    if edited:
        store.append_audit("REMINDER_EDITED", session["sub"], {
            "reminder_id": reminder_id, "item_id": item_id, "draft_text": rem["draft_text"], "final_text": text})
    store.append_audit("REMINDER_APPROVED", session["sub"], {
        "reminder_id": reminder_id, "item_id": item_id, "amount": int(rem["amount"]), "edited": edited, "text": text})
    c = store.get_check(item_id) if checks_api.CHECK_ID_RE.match(item_id) else None
    phone = (c or {}).get("customer_phone")
    return reply(200, {"reminder_id": reminder_id, "text": text, "link": reminders.whatsapp_link(phone, text),
                       "phone_masked": phones.mask(phone)})


def opened(event, reply, read_json, store, reminder_id: str, session) -> dict:
    """The owner tapped the WhatsApp link (or Copy). Logged; the send itself happens in WhatsApp, by the owner."""
    item_id = _item_id_of(reminder_id)
    rem = store.get_reminder(item_id, reminder_id) if item_id else None
    if not rem or rem["status"] != "approved":
        return reply(404, {"error": "not found"})
    via = "copy" if read_json(event).get("via") == "copy" else "whatsapp"
    store.append_audit("REMINDER_LINK_OPENED", session["sub"], {
        "reminder_id": reminder_id, "item_id": item_id, "via": via})
    return reply(200, {"ok": True})
