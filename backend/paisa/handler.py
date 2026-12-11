"""Single Lambda behind the HTTP API (payload format 2.0). Routes Feature 1 + 2 endpoints."""
from __future__ import annotations

import base64
import binascii
import hmac
import json
import logging
import os
import re
from datetime import datetime, timezone

import boto3

from . import ai, checks_api, service
from .masking import public_payment
from .parser import PKT
from .store import Store

log = logging.getLogger()
log.setLevel(logging.INFO)

MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_TEXT_CHARS = 20_000
IMAGE_FORMATS = {"image/jpeg": "jpeg", "image/png": "png", "image/webp": "webp"}

_store: Store | None = None
_token: str | None = None


def store() -> Store:
    global _store
    if _store is None:
        _store = Store()
    return _store


def ingest_token() -> str:
    global _token
    if _token is None:
        resp = boto3.client("ssm").get_parameter(Name=os.environ["INGEST_TOKEN_PARAM"], WithDecryption=True)
        _token = resp["Parameter"]["Value"]
    return _token


def reply(status: int, body: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json", "cache-control": "no-store"},
        "body": json.dumps(body, ensure_ascii=False, default=str),
    }


def read_json(event: dict) -> dict:
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode("utf-8")
    data = json.loads(body or "{}")
    if not isinstance(data, dict):
        raise ValueError("JSON object expected")
    return data


def sms_ingest(event: dict) -> dict:
    token = (event.get("queryStringParameters") or {}).get("token", "")
    if not token or not hmac.compare_digest(token.encode(), ingest_token().encode()):
        return reply(401, {"error": "unauthorized"})
    data = read_json(event)
    text = str(data.get("text") or "")[:MAX_TEXT_CHARS]
    if not text.strip():
        return reply(400, {"error": "text required"})
    s = store()
    s.append_audit("SMS_INGEST", "forwarder", {"from": str(data.get("from") or "")[:40]})
    return reply(200, service.ingest_sms_text(s, text, "forwarder", "forwarder", ai.parse_sms))


def sms_paste(event: dict) -> dict:
    text = str(read_json(event).get("text") or "")
    if not text.strip():
        return reply(400, {"error": "text required"})
    if len(text) > MAX_TEXT_CHARS:
        return reply(413, {"error": "text too long"})
    return reply(200, service.ingest_sms_text(store(), text, "paste", "owner", ai.parse_sms))


def import_history(event: dict) -> dict:
    data = read_json(event)
    fmt = IMAGE_FORMATS.get(str(data.get("media_type") or ""))
    if not fmt:
        return reply(400, {"error": "media_type must be image/jpeg, image/png or image/webp"})
    try:
        image = base64.b64decode(str(data.get("image_base64") or ""), validate=True)
    except (binascii.Error, ValueError):
        return reply(400, {"error": "image_base64 invalid"})
    if not image or len(image) > MAX_IMAGE_BYTES:
        return reply(413, {"error": "image missing or larger than 4 MB"})
    try:
        rows = ai.extract_history_rows(image, fmt, datetime.now(PKT).year)
    except Exception:
        log.exception("history extraction failed")
        return reply(502, {"error": "could not read the screenshot, try a clearer one"})
    return reply(200, {"rows_found": len(rows), **service.import_history(store(), rows, "owner")})


def list_payments(event: dict) -> dict:
    return reply(200, {"payments": [public_payment(i) for i in store().list_payments()]})


def health(event: dict) -> dict:
    return reply(200, service.feed_health(store(), datetime.now(timezone.utc)))


ROUTES = {
    ("POST", "/sms/ingest"): sms_ingest,
    ("POST", "/sms/paste"): sms_paste,
    ("POST", "/payments/import-history"): import_history,
    ("GET", "/payments"): list_payments,
    ("GET", "/feed/health"): health,
    ("POST", "/checks/upload-url"): lambda e: checks_api.upload_url(e, reply, read_json),
    ("POST", "/checks"): lambda e: checks_api.create_check(e, reply, read_json, store()),
    ("GET", "/checks"): lambda e: checks_api.list_checks(e, reply, store()),
}
CHECK_PATH = re.compile(r"^/checks/([^/]+)$")


def resolve(method: str, path: str):
    route = ROUTES.get((method, path))
    if route is None and method == "GET":
        m = CHECK_PATH.match(path or "")
        if m and m.group(1) != "upload-url":
            return lambda e: checks_api.get_check(e, reply, store(), m.group(1))
    return route


def main(event: dict, context=None) -> dict:
    http = event.get("requestContext", {}).get("http", {})
    route = resolve(http.get("method"), event.get("rawPath"))
    if route is None:
        return reply(404, {"error": "not found"})
    try:
        return route(event)
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as e:
        log.info("bad request: %s", e)
        return reply(400, {"error": "invalid request body"})
    except Exception:
        log.exception("unhandled error on %s %s", http.get("method"), event.get("rawPath"))
        return reply(500, {"error": "internal error"})
