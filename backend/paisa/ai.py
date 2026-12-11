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
    "wallet": {"type": "string", "enum": ["jazzcash", "easypaisa", "unknown"]},
}

SMS_TOOL = {
    "name": "record_sms",
    "description": "Record what one wallet SMS says.",
    "inputSchema": {"json": {
        "type": "object",
        "properties": {
            "is_payment_received": {"type": "boolean",
                                    "description": "True only if money was RECEIVED into this wallet."},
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
    "Read this Pakistani mobile-wallet SMS and call record_sms. Set is_payment_received=false for "
    "sent money, OTPs, promotions or bills. Copy numbers exactly; never guess or invent values.\n\nSMS:\n"
)

HISTORY_PROMPT = (
    "Call record_history for this image. If it is not a mobile-wallet transaction history (e.g. JazzCash, Easypaisa or another wallet), set "
    "is_wallet_history=false and rows=[]. Otherwise list ONLY rows where money was RECEIVED (incoming); "
    "skip sent/paid rows and balances. Copy digits exactly as printed; omit any field you cannot read. "
    "Never invent rows. If the year is not shown, assume {year}."
)


def _call_tool(content: list, tool: dict, max_tokens: int) -> dict:
    resp = _bedrock().converse(
        modelId=MODEL_ID,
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
