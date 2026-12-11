"""Single Lambda behind the HTTP API (payload format 2.0).

Every route declares who may call it, and that is enforced HERE, server-side, before the route runs:
  PUBLIC  - /auth/users, /auth/login, /sms/ingest (which checks its own ingest token)
  HELPER  - upload/create/get/list/release checks (ownership checked in checks_api)
  OWNER   - everything else
"""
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

from . import ai, auth, checks_api, owner_api, reminders_api, service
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
    source = "email" if data.get("source") == "email" else "forwarder"  # whitelist: anything else = SMS forwarder
    s.append_audit("EMAIL_INGEST" if source == "email" else "SMS_INGEST", "forwarder",
                   {"from": str(data.get("from") or "")[:40], "source": source})
    result = service.ingest_sms_text(s, text, source, "forwarder", ai.parse_sms)
    _after_new_payments(result)
    return reply(200, result)


def _after_new_payments(result: dict) -> None:
    """New or newly credited payments may settle checks a helper already released ("baad mein aa gaye")."""
    if result.get("added") or result.get("credited"):
        try:
            checks_api.refresh_released(store())
        except Exception:  # never fail the ingest because of this; alerts re-check on view anyway
            log.exception("refresh_released failed")


def sms_paste(event: dict, session: dict) -> dict:
    text = str(read_json(event).get("text") or "")
    if not text.strip():
        return reply(400, {"error": "text required"})
    if len(text) > MAX_TEXT_CHARS:
        return reply(413, {"error": "text too long"})
    result = service.ingest_sms_text(store(), text, "paste", session["sub"], ai.parse_sms)
    _after_new_payments(result)
    return reply(200, result)


def import_history(event: dict, session: dict) -> dict:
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
    result = service.import_history(store(), rows, session["sub"])
    _after_new_payments(result)
    return reply(200, {"rows_found": len(rows), **result})


def list_payments(event: dict, session: dict) -> dict:
    return reply(200, {"payments": [public_payment(i) for i in store().list_payments()]})


def health(event: dict, session: dict) -> dict:
    return reply(200, service.feed_health(store(), datetime.now(timezone.utc)))


# ---- auth -------------------------------------------------------------------
def list_users(event: dict) -> dict:
    """Names for the login picker (no PIN data)."""
    users = sorted(store().list_users(), key=lambda u: (u["role"] != "owner", u["name"]))
    return reply(200, {"users": [auth.public_user(u) for u in users]})


def login(event: dict) -> dict:
    data = read_json(event)
    try:
        result = auth.login(store(), str(data.get("user_id") or ""), str(data.get("pin") or ""))
    except auth.Locked as e:
        return reply(423, {"error": "locked", "locked_until": e.until})
    if result is None:
        return reply(401, {"error": "wrong name or PIN"})
    return reply(200, result)


def me(event: dict, session: dict) -> dict:
    return reply(200, {"user_id": session["sub"], "name": session["name"], "role": session["role"],
                       "exp": session["exp"]})


PUBLIC, HELPER, OWNER = "public", "helper", "owner"
ALLOWED = {PUBLIC: None, HELPER: {"helper", "owner"}, OWNER: {"owner"}}

S = store  # late-bound so tests can swap the store
ROUTES = {
    ("GET", "/auth/users"): (PUBLIC, list_users),
    ("POST", "/auth/login"): (PUBLIC, login),
    ("POST", "/sms/ingest"): (PUBLIC, sms_ingest),  # own ingest token, no login
    ("GET", "/auth/me"): (HELPER, me),
    ("POST", "/checks/upload-url"): (HELPER, lambda e, s: checks_api.upload_url(e, reply, read_json, s)),
    ("POST", "/checks"): (HELPER, lambda e, s: checks_api.create_check(e, reply, read_json, S(), s)),
    ("GET", "/checks"): (HELPER, lambda e, s: checks_api.list_checks(e, reply, S(), s)),
    ("POST", "/sms/paste"): (OWNER, sms_paste),
    ("POST", "/payments/import-history"): (OWNER, import_history),
    ("GET", "/payments"): (OWNER, list_payments),
    ("GET", "/feed/health"): (OWNER, health),
    ("GET", "/alerts"): (OWNER, lambda e, s: checks_api.list_alerts(e, reply, S(), s)),
    ("POST", "/alerts/seen"): (OWNER, lambda e, s: checks_api.mark_alerts_seen(e, reply, read_json, S(), s)),
    ("GET", "/admin/sample-data"): (OWNER, lambda e, s: checks_api.sample_summary(e, reply, S(), s)),
    ("POST", "/admin/sample-data/reset"): (OWNER, lambda e, s: checks_api.reset_sample(e, reply, read_json, S(), s)),
    ("POST", "/reminders/draft"): (OWNER, lambda e, s: reminders_api.draft(e, reply, read_json, S(), s)),
    ("GET", "/dashboard"): (OWNER, lambda e, s: owner_api.dashboard(e, reply, S(), s)),
    ("GET", "/reconciliation"): (OWNER, lambda e, s: owner_api.reconciliation(e, reply, S(), s)),
    ("GET", "/audit"): (OWNER, lambda e, s: owner_api.audit_timeline(e, reply, S(), s)),
    ("GET", "/audit/verify"): (OWNER, lambda e, s: owner_api.audit_verify(e, reply, S(), s)),
}
# Parameterised routes: (method, regex) -> (access, fn(event, session, id))
PATTERNS = [
    ("POST", re.compile(r"^/reminders/([^/]+)/approve$"), OWNER,
     lambda e, s, i: reminders_api.approve(e, reply, read_json, S(), i, s)),
    ("POST", re.compile(r"^/reminders/([^/]+)/opened$"), OWNER,
     lambda e, s, i: reminders_api.opened(e, reply, read_json, S(), i, s)),
    ("GET", re.compile(r"^/checks/([^/]+)$"), HELPER,
     lambda e, s, i: checks_api.get_check(e, reply, S(), i, s)),
    ("POST", re.compile(r"^/checks/([^/]+)/release$"), HELPER,
     lambda e, s, i: checks_api.release_check(e, reply, read_json, S(), i, s)),
    ("POST", re.compile(r"^/checks/([^/]+)/decision$"), OWNER,
     lambda e, s, i: checks_api.decide_probable(e, reply, read_json, S(), i, s)),
    ("POST", re.compile(r"^/payments/([^/]+)/confirm$"), OWNER,
     lambda e, s, i: checks_api.confirm_pending(e, reply, S(), i, s)),
]


def resolve(method: str, path: str):
    """Returns (access, handler(event, session)) or None."""
    if (method, path) in ROUTES:
        access, fn = ROUTES[(method, path)]
        return access, fn
    for m, rx, access, fn in PATTERNS:
        match = rx.match(path or "") if m == method else None
        if match:
            return access, (lambda e, s, _fn=fn, _id=match.group(1): _fn(e, s, _id))
    return None


def main(event: dict, context=None) -> dict:
    # Direct invocation by EventBridge Scheduler (API Gateway events always carry requestContext).
    if "requestContext" not in event and event.get("task") == "daily_reconciliation":
        return owner_api.daily_task(store(), day=event.get("date"))
    http = event.get("requestContext", {}).get("http", {})
    found = resolve(http.get("method"), event.get("rawPath"))
    if found is None:
        return reply(404, {"error": "not found"})
    access, route = found
    try:
        if access == PUBLIC:
            return route(event)
        session = auth.session_from_event(event)
        if session is None:
            return reply(401, {"error": "login required"})
        if session["role"] not in ALLOWED[access]:
            store().append_audit("ACCESS_DENIED", session["sub"], {"path": event.get("rawPath"),
                                                                   "method": http.get("method")})
            return reply(403, {"error": "forbidden"})
        return route(event, session)
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as e:
        log.info("bad request: %s", e)
        return reply(400, {"error": "invalid request body"})
    except Exception:
        log.exception("unhandled error on %s %s", http.get("method"), event.get("rawPath"))
        return reply(500, {"error": "internal error"})
