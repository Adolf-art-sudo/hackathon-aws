"""HTTP handlers for Feature 2 (Pakka Check). Routed from handler.py."""
from __future__ import annotations

import logging
import os
import re
import time
import uuid
from datetime import datetime

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from . import ai, checks
from .checks import Extracted, Result
from .parser import PKT

log = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 3 * 1024 * 1024
KEY_RE = re.compile(r"^checks/\d{4}-\d{2}-\d{2}/[0-9a-f]{32}\.jpg$")
CHECK_ID_RE = re.compile(r"^[0-9a-f]{32}$")
DEFAULT_HELPER = "helper"  # Step 4 replaces this with the logged-in helper

_s3 = None


def s3():
    global _s3
    if _s3 is None:
        region = os.environ.get("AWS_REGION", "ap-southeast-2")
        # Regional virtual-host endpoint: avoids the global-endpoint redirect that breaks browser CORS.
        _s3 = boto3.client("s3", region_name=region,
                           config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
    return _s3


def bucket() -> str:
    return os.environ["SCREENSHOTS_BUCKET"]


# ---- response shaping -------------------------------------------------------
def public_check(item: dict, now: datetime) -> dict:
    ex = item.get("extracted") or {}
    detail = item.get("detail") or {}
    return {
        "check_id": item["check_id"],
        "created_at": item["created_at"],
        "verdict": item["verdict"],
        "extracted": {
            "amount": int(ex["amount"]) if ex.get("amount") is not None else None,
            "txn_id": ex.get("txn_id"),
            "time": ex.get("time"),
            "wallet": ex.get("wallet"),
        },
        "detail": {
            "actual_amount": int(detail["actual_amount"]) if detail.get("actual_amount") is not None else None,
            "used_at": detail.get("used_at"),
        },
        "recheck_until": item.get("recheck_until"),
        "released": bool(item.get("released")),
        "server_now": now.isoformat(timespec="seconds"),
    }


def _apply_rematch(store, item: dict, now: datetime) -> dict:
    """Re-run matching for a NOT_YET check; persist + audit if the verdict changed."""
    result = checks.rematch(store, item, now)
    if result is None:
        return item
    try:
        store.update_check_verdict(item["check_id"], result.verdict, result.matched_txn_id, result.detail,
                                   now.isoformat(timespec="seconds"))
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        return store.get_check(item["check_id"]) or item  # another poll already updated it
    store.append_audit("CHECK_UPDATED", item.get("helper_id", DEFAULT_HELPER), {
        "check_id": item["check_id"], "from": item["verdict"], "to": result.verdict,
        "matched_txn_id": result.matched_txn_id,
    })
    return {**item, "verdict": result.verdict, "matched_txn_id": result.matched_txn_id, "detail": result.detail}


# ---- handlers ---------------------------------------------------------------
def upload_url(event, reply, read_json) -> dict:
    now = checks.now_pkt()
    key = f"checks/{now.date().isoformat()}/{uuid.uuid4().hex}.jpg"
    post = s3().generate_presigned_post(
        Bucket=bucket(),
        Key=key,
        Fields={"Content-Type": "image/jpeg"},
        Conditions=[{"Content-Type": "image/jpeg"}, ["content-length-range", 1, MAX_UPLOAD_BYTES]],
        ExpiresIn=300,
    )
    return reply(200, {"s3_key": key, "url": post["url"], "fields": post["fields"]})


def create_check(event, reply, read_json, store) -> dict:
    data = read_json(event)
    key = str(data.get("s3_key") or "")
    if not KEY_RE.match(key):
        return reply(400, {"error": "invalid s3_key"})
    try:
        obj = s3().get_object(Bucket=bucket(), Key=key)
    except ClientError as e:
        if e.response["Error"]["Code"] in ("NoSuchKey", "404", "AccessDenied"):
            return reply(404, {"error": "screenshot not uploaded"})
        raise
    if obj["ContentLength"] > MAX_UPLOAD_BYTES:
        return reply(413, {"error": "screenshot too large"})
    image = obj["Body"].read()

    created_at = checks.now_pkt()
    t0 = time.monotonic()
    try:
        raw = ai.extract_receipt(image, "jpeg", created_at.year)
    except Exception:
        log.exception("receipt extraction failed")
        return reply(502, {"error": "could not read the screenshot, try again"})
    ai_ms = int((time.monotonic() - t0) * 1000)

    ex: Extracted = checks.validate_extraction(raw)
    check_id = uuid.uuid4().hex
    helper_id = DEFAULT_HELPER
    result: Result = checks.match(store, ex, check_id, created_at, checks.now_pkt())

    item = {
        "check_id": check_id,
        "helper_id": helper_id,
        "created_at": created_at.isoformat(),
        "day": created_at.date().isoformat(),
        "screenshot_s3_key": key,
        "extracted": ex.to_dict(),
        "verdict": result.verdict,
        "matched_txn_id": result.matched_txn_id,
        "detail": result.detail,
        "recheck_until": checks.recheck_until(result, created_at),
        "released": False,
        "release_reason": None,
        "model_id": ai.MODEL_ID,
        "ai_ms": ai_ms,
    }
    store.put_check(item)
    store.append_audit("CHECK_CREATED", helper_id, {
        "check_id": check_id, "verdict": result.verdict, "matched_txn_id": result.matched_txn_id,
        "amount": ex.amount, "txn_id": ex.txn_id,
    })
    if result.verdict == checks.PAKKA:
        store.append_audit("PAYMENT_CLAIMED", helper_id, {"txn_id": result.matched_txn_id, "check_id": check_id})
    return reply(200, public_check(item, checks.now_pkt()))


def get_check(event, reply, store, check_id: str) -> dict:
    if not CHECK_ID_RE.match(check_id):
        return reply(404, {"error": "not found"})
    item = store.get_check(check_id)
    if item is None:
        return reply(404, {"error": "not found"})
    now = checks.now_pkt()
    item = _apply_rematch(store, item, now)
    return reply(200, public_check(item, now))


def list_checks(event, reply, store) -> dict:
    now = checks.now_pkt()
    day = (event.get("queryStringParameters") or {}).get("day") or now.date().isoformat()
    try:
        datetime.strptime(day, "%Y-%m-%d")
    except ValueError:
        return reply(400, {"error": "day must be YYYY-MM-DD"})
    items = [_apply_rematch(store, i, now) if i.get("verdict") == checks.NOT_YET else i
             for i in store.list_checks(day)]
    return reply(200, {"day": day, "checks": [public_check(i, now) for i in items]})
