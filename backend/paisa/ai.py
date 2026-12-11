"""Bedrock (Converse API) calls. Model comes from the single MODEL_ID env var.

Structured output is forced through a tool schema (toolChoice) so replies are always
parseable JSON, never free text that can be cut off mid-object.
"""
from __future__ import annotations

import os

import boto3
from botocore.config import Config

MODEL_ID = os.environ.get("MODEL_ID", "apac.amazon.nova-lite-v1:0")
_client = None


class AIError(RuntimeError):
    pass


def _bedrock():
    global _client
    if _client is None:
        _client = boto3.client(
            "bedrock-runtime",
            config=Config(retries={"max_attempts": 4, "mode": "adaptive"}, read_timeout=25),
        )
    return _client


PAYMENT_PROPS = {
    "txn_id": {"type": "string", "description": "Transaction / TID / Trx ID exactly as printed. Omit if not visible."},
    "amount": {"type": "number", "description": "Amount in rupees."},
    "received_at": {"type": "string", "description": "ISO 8601 date-time, Pakistan time (+05:00)."},
    "sender_name": {"type": "string"},
    "sender_number": {"type": "string"},
    "wallet": {"type": "string", "description": "Wallet or bank the money arrives in (e.g. NayaPay, SadaPay, JazzCash, Easypaisa, a bank via RAAST)."},
}

SMS_TOOL = {
    "name": "record_sms",
    "description": "Record what one wallet SMS says.",
    "inputSchema": {"json": {
        "type": "object",
        "properties": {
            "is_payment_received": {"type": "boolean",
                                    "description": "True if money is coming INTO this account (received, credited, or announced as incoming). False for money sent/debited, OTPs, promotions, bills."},
            "is_pending": {"type": "boolean",
                           "description": "True if the SMS says the money WILL be received / is on its way / pending, i.e. not credited yet."},
            **PAYMENT_PROPS,
        },
        "required": ["is_payment_received"],
    }},
}

HISTORY_TOOL = {
    "name": "record_history",
    "description": "Record incoming payments visible in a mobile-wallet transaction-history screenshot.",
    "inputSchema": {"json": {
        "type": "object",
        "properties": {
            "is_wallet_history": {"type": "boolean",
                                  "description": "True only if the image really is a mobile-wallet transaction list."},
            "rows": {"type": "array", "maxItems": 60,
                     "items": {"type": "object", "properties": PAYMENT_PROPS}},
        },
        "required": ["is_wallet_history", "rows"],
    }},
}

SMS_PROMPT = (
    "Read this Pakistani bank/wallet SMS and call record_sms. Set is_payment_received=false for "
    "sent money, OTPs, promotions or bills. 'Will be received' is NOT received: set is_pending=true. "
    "Copy numbers exactly; never guess or invent values. Omit received_at if the SMS shows no time.\n\nSMS:\n"
)

HISTORY_PROMPT = (
    "Call record_history for this image. If it is not a mobile-wallet transaction history (e.g. JazzCash, Easypaisa or another wallet), set "
    "is_wallet_history=false and rows=[]. Otherwise list ONLY rows where money was RECEIVED (incoming); "
    "skip sent/paid rows and balances. Copy digits exactly as printed; omit any field you cannot read. "
    "Never invent rows. If the year is not shown, assume {year}."
)


def _call_tool(content: list, tool: dict, max_tokens: int, model_id: str | None = None) -> dict:
    resp = _bedrock().converse(
        modelId=model_id or MODEL_ID,
        messages=[{"role": "user", "content": content}],
        inferenceConfig={"maxTokens": max_tokens, "temperature": 0},
        toolConfig={"tools": [{"toolSpec": tool}], "toolChoice": {"tool": {"name": tool["name"]}}},
    )
    if resp.get("stopReason") == "max_tokens":
        raise AIError("model output truncated")
    for block in resp["output"]["message"]["content"]:
        if "toolUse" in block and block["toolUse"]["name"] == tool["name"]:
            return block["toolUse"]["input"]
    raise AIError("model did not return structured output")


def parse_sms(text: str) -> dict | None:
    """Return raw AI fields for a received-payment SMS, or None if not a payment."""
    data = _call_tool([{"text": SMS_PROMPT + text[:1500]}], SMS_TOOL, max_tokens=400)
    return data if data.get("is_payment_received") else None


def extract_history_rows(image: bytes, image_format: str, year: int) -> list[dict]:
    data = _call_tool(
        [
            {"image": {"format": image_format, "source": {"bytes": image}}},
            {"text": HISTORY_PROMPT.replace("{year}", str(year))},
        ],
        HISTORY_TOOL,
        max_tokens=4000,
    )
    if not data.get("is_wallet_history"):
        return []
    rows = data.get("rows")
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


RECEIPT_TOOL = {
    "name": "record_receipt",
    "description": "Record what a customer's mobile-wallet payment confirmation screenshot shows.",
    "inputSchema": {"json": {
        "type": "object",
        "properties": {
            "is_payment_screenshot": {
                "type": "boolean",
                "description": "True only if the image is a confirmation/receipt of a money transfer that was sent.",
            },
            "amount": {"type": "number", "description": "Amount transferred, in rupees. Omit if unreadable."},
            "txn_id": {"type": "string",
                       "description": "Transaction / TID / Trx / Ref ID exactly as printed. Omit if any digit is unreadable or hidden."},
            "time": {"type": "string", "description": "Transfer date and time copied EXACTLY as printed (e.g. '11 Dec 2026, 02:03 PM'). Do not convert. Omit if not shown."},
            "sender_name": {"type": "string", "description": "Name of the person who SENT the money, if shown."},
            "sender_number": {"type": "string", "description": "Mobile/account number of the sender, if shown."},
            "wallet": {"type": "string", "description": "Wallet/app name shown on the screenshot, if any."},
        },
        "required": ["is_payment_screenshot"],
    }},
}

RECEIPT_PROMPT = (
    "A shop helper received this image from a customer as proof of payment. Call record_receipt. "
    "If it is not a money-transfer confirmation (e.g. a chat, balance screen, advert, random photo), set "
    "is_payment_screenshot=false. Copy the amount and transaction ID exactly as printed; if any digit of the "
    "transaction ID is blurred, covered or cut off, omit txn_id instead of guessing. Never invent values. "
    "If the year is not shown, assume {year}."
)


def extract_receipt(image: bytes, image_format: str, year: int, model_id: str | None = None) -> dict:
    """Raw structured fields from a customer's payment screenshot (validate before use)."""
    return _call_tool(
        [
            {"image": {"format": image_format, "source": {"bytes": image}}},
            {"text": RECEIPT_PROMPT.replace("{year}", str(year))},
        ],
        RECEIPT_TOOL,
        max_tokens=500,
        model_id=model_id,
    )


DRAFT_MODEL_ID = os.environ.get("DRAFT_MODEL_ID") or MODEL_ID  # reminder drafts; defaults to the main model
_LANG_NAMES = {"roman": "Roman Urdu (Urdu written in English letters, natural spoken Pakistani style)",
               "urdu": "Urdu in Urdu script", "english": "simple, polite English"}


def draft_reminder(lang: str, tone: str, shop: str, amount: int, when: str, rejected: list[str]) -> str:
    """Short WhatsApp payment reminder from facts only. The caller validates the result in code."""
    style = ("warm and gentle" if tone == "polite"
             else "clear and direct, but always respectful (never harsh)")
    prompt = (
        f"Write ONE short WhatsApp message (at most 280 characters) from a shop to a customer who has not yet "
        f"paid. Language: {_LANG_NAMES.get(lang, _LANG_NAMES['roman'])}. Tone: {style}.\n"
        f"Use ONLY these facts: shop name: {shop}; amount: Rs {amount:,}; date/time: {when}.\n"
        f"Write the amount exactly as Rs {amount:,} using English digits. Do not use any other number, name, link, "
        f"deadline or consequence. Never threaten, shame or accuse; do not mention police, court, legal action or "
        f"cheating. Greet with Assalam o Alaikum, politely ask them to pay (or tell you if already paid), say thanks. "
        f"Output only the message text, no quotes, no explanation."
    )
    from . import reminders  # lazy: reminders has no AI dependency, keep the import graph acyclic
    prompt += (f"\nThe SHOP is writing to the CUSTOMER, so say 'aap' / 'you' for the customer and speak as the shop "
               f"('hum' / 'we'); never ask the customer to remind you. Example of the wanted style and length "
               f"(rephrase naturally, keep the facts):\n{reminders.template(lang, tone, shop, amount, when)}")
    if rejected:
        prompt += f"\nYour previous attempt was rejected ({', '.join(rejected)}). Fix that."
    resp = _bedrock().converse(
        modelId=DRAFT_MODEL_ID,
        messages=[{"role": "user", "content": [{"text": prompt}]}],
        inferenceConfig={"maxTokens": 300, "temperature": 0.4},
    )
    return "".join(b.get("text", "") for b in resp["output"]["message"]["content"]).strip().strip('"“”')
