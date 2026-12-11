"""HTTP handlers for Feature 2 (Pakka Check), Feature 4 (release + owner alerts) and owner decisions.
Routed from handler.py, which has already checked the caller's role; ownership is checked here."""
from __future__ import annotations

import logging
import os
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from . import ai, businessday, checks, phone as phones
from .checks import Extracted, Result
from .parser import PKT

log = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 3 * 1024 * 1024
KEY_RE = re.compile(r"^checks/\d{4}-\d{2}-\d{2}/(?P<user>[a-z][a-z0-9_-]{1,30})/[0-9a-f]{32}\.jpg$")
CHECK_ID_RE = re.compile(r"^[0-9a-f]{32}$")
TXN_RE = re.compile(r"^[A-Za-z0-9]{6,24}$")
REASONS = ("rush", "regular", "owner_ok", "other")  # Roman Urdu labels live in the frontend
MAX_REASON_TEXT = 140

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


# ---- helpers ----------------------------------------------------------------
def is_owner(session: dict) -> bool:
    return session["role"] == "owner"


def can_see(session: dict, item: dict) -> bool:
    return is_owner(session) or item.get("helper_id") == session["sub"]


def is_demo_wallet(wallet) -> bool:
    return "demopay" in re.sub(r"[^a-z]", "", str(wallet or "").lower())


def _sample_user(store, user_id) -> bool:
    """Checks made by the SAMPLE helpers (Bilal, Usman) are demo data, whatever the screenshot shows
    (e.g. a promo screen with no wallet name), so the owner's Reset clears them."""
    u = store.get_user(user_id)
    return bool(u and u.get("sample_user"))


def _sample_payment(store, txn_id) -> bool:
    p = store.get_payment(txn_id) if txn_id else None
    return bool(p and p.get("sample"))


# ---- response shaping -------------------------------------------------------
def _int(v):
    return int(v) if v is not None else None


def public_check(item: dict, now: datetime, owner: bool = False) -> dict:
    ex = item.get("extracted") or {}
    detail = item.get("detail") or {}
    out = {
        "check_id": item["check_id"],
        "created_at": item["created_at"],
        "verdict": item["verdict"],
        "extracted": {
            "amount": _int(ex.get("amount")),
            "txn_id": ex.get("txn_id"),
            "time": ex.get("time"),
            "wallet": ex.get("wallet"),
        },
        "detail": {
            "actual_amount": _int(detail.get("actual_amount")),
            "used_at": detail.get("used_at"),
            "pending": bool(detail.get("pending")),
            "decided_by_owner": detail.get("decided_by_owner"),
        },
        "recheck_until": item.get("recheck_until"),
        "released": bool(item.get("released")),
        "released_at": item.get("released_at"),
        "release_reason": item.get("release_reason"),
        "customer_phone": phones.mask(item.get("customer_phone")),  # never the full number
        "server_now": now.isoformat(timespec="seconds"),
    }
    if owner:
        out["helper_id"] = item.get("helper_id")
        out["helper_name"] = item.get("helper_name") or item.get("helper_id")
        out["matched_txn_id"] = item.get("matched_txn_id")
        out["sample"] = bool(item.get("sample"))
    return out


def _apply_rematch(store, item: dict, now: datetime) -> dict:
    """Re-run matching (NOT_YET, or released NOT_FOUND); persist + audit if the verdict changed."""
    result = checks.rematch(store, item, now)
    if result is None:
        return item
    sample = not item.get("sample") and _sample_payment(store, result.matched_txn_id)
    try:
        store.update_check_verdict(item["check_id"], result.verdict, result.matched_txn_id, result.detail,
                                   now.isoformat(timespec="seconds"), prev=item["verdict"], sample=sample)
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        return store.get_check(item["check_id"]) or item  # another poll already updated it
    actor = item.get("helper_id", "system")
    store.append_audit("CHECK_UPDATED", actor, {
        "check_id": item["check_id"], "from": item["verdict"], "to": result.verdict,
        "matched_txn_id": result.matched_txn_id, "released": bool(item.get("released")),
    })
    if result.verdict == checks.PAKKA:
        store.append_audit("PAYMENT_CLAIMED", actor, {"txn_id": result.matched_txn_id, "check_id": item["check_id"],
                                                      "late": bool(item.get("released"))})
    return {**item, "verdict": result.verdict, "matched_txn_id": result.matched_txn_id, "detail": result.detail,
            "sample": bool(item.get("sample")) or sample}


# ---- helper endpoints ---------------------------------------------------------
def upload_url(event, reply, read_json, session) -> dict:
    now = checks.now_pkt()
    key = f"checks/{now.date().isoformat()}/{session['sub']}/{uuid.uuid4().hex}.jpg"
    post = s3().generate_presigned_post(
        Bucket=bucket(),
        Key=key,
        Fields={"Content-Type": "image/jpeg"},
        Conditions=[{"Content-Type": "image/jpeg"}, ["content-length-range", 1, MAX_UPLOAD_BYTES]],
        ExpiresIn=300,
    )
    return reply(200, {"s3_key": key, "url": post["url"], "fields": post["fields"]})


def create_check(event, reply, read_json, store, session) -> dict:
    data = read_json(event)
    key = str(data.get("s3_key") or "")
    m = KEY_RE.match(key)
    if not m:
        return reply(400, {"error": "invalid s3_key"})
    if m["user"] != session["sub"]:
        return reply(403, {"error": "forbidden"})  # someone else's upload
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
    helper_id = session["sub"]
    result: Result = checks.match(store, ex, check_id, created_at, checks.now_pkt())
    sample = is_demo_wallet(ex.wallet) or is_demo_wallet((raw or {}).get("wallet")) or \
        _sample_payment(store, result.matched_txn_id) or _sample_user(store, helper_id)

    item = {
        "check_id": check_id,
        "helper_id": helper_id,
        "helper_name": session.get("name"),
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
        "sample": sample,
    }
    store.put_check(item)
    store.append_audit("CHECK_CREATED", helper_id, {
        "check_id": check_id, "verdict": result.verdict, "matched_txn_id": result.matched_txn_id,
        "amount": ex.amount, "txn_id": ex.txn_id,
    })
    if result.verdict == checks.PAKKA:
        store.append_audit("PAYMENT_CLAIMED", helper_id, {"txn_id": result.matched_txn_id, "check_id": check_id})
    return reply(200, public_check(item, checks.now_pkt(), is_owner(session)))


def _load_visible(store, session, check_id):
    """(item, error_status). Helpers may only see their own checks."""
    if not CHECK_ID_RE.match(check_id):
        return None, 404
    item = store.get_check(check_id)
    if item is None:
        return None, 404
    if not can_see(session, item):
        return None, 403
    return item, None


def get_check(event, reply, store, check_id: str, session) -> dict:
    item, err = _load_visible(store, session, check_id)
    if err:
        return reply(err, {"error": "not found" if err == 404 else "forbidden"})
    now = checks.now_pkt()
    item = _apply_rematch(store, item, now)
    return reply(200, public_check(item, now, is_owner(session)))


def list_checks(event, reply, store, session) -> dict:
    """Checks of one BUSINESS day (default: the current one, so 01:30 still lists the evening's checks)."""
    now = checks.now_pkt()
    q = event.get("queryStringParameters") or {}
    try:
        day = businessday.parse(q["day"]) if q.get("day") else businessday.today(now)
    except ValueError:
        return reply(400, {"error": "day must be YYYY-MM-DD"})
    items = store.checks_between(*businessday.window(day))
    day = day.isoformat()
    if is_owner(session):
        if q.get("helper"):
            items = [i for i in items if i.get("helper_id") == q["helper"]]
    else:
        items = [i for i in items if i.get("helper_id") == session["sub"]]  # own checks only
    items = [_apply_rematch(store, i, now) for i in items]
    return reply(200, {"day": day, "checks": [public_check(i, now, is_owner(session)) for i in items]})


def release_check(event, reply, read_json, store, check_id: str, session) -> dict:
    """Feature 4: the helper let the customer go without a confirmed payment. One-way, logged, alerts owner."""
    data = read_json(event)
    code = str(data.get("reason") or "")
    text = " ".join(str(data.get("text") or "").split())[:MAX_REASON_TEXT]
    if code not in REASONS or (code == "other" and not text):
        return reply(400, {"error": "reason required"})
    item, err = _load_visible(store, session, check_id)
    if err:
        return reply(err, {"error": "not found" if err == 404 else "forbidden"})
    now = checks.now_pkt()
    item = _apply_rematch(store, item, now)  # payment may have arrived meanwhile
    if item.get("released"):
        return reply(409, {"error": "already released"})
    if item["verdict"] not in checks.WAITING:
        return reply(409, {"error": "check is not waiting", "check": public_check(item, now, is_owner(session))})
    reason = {"code": code, "text": text if code == "other" else None}
    raw_phone = str(data.get("customer_phone") or "").strip()
    customer_phone = phones.normalise(raw_phone) if raw_phone else None
    if raw_phone and not customer_phone:
        return reply(400, {"error": "bad_phone"})  # optional, but when given it must be a Pakistani mobile
    at = now.isoformat(timespec="seconds")
    if not store.release_check(check_id, reason, session["sub"], at, None if is_owner(session) else session["sub"],
                               customer_phone):
        return reply(409, {"error": "already released"})
    amount = (item.get("extracted") or {}).get("amount")
    store.put_alert({
        "alert_id": uuid.uuid4().hex,
        "created_at": at,
        "check_id": check_id,
        "helper_id": item.get("helper_id"),
        "helper_name": item.get("helper_name") or item.get("helper_id"),
        "amount": amount,
        "verdict_at_release": item["verdict"],
        "reason": reason,
        "seen": False,
        "sample": bool(item.get("sample")),
    })
    store.append_audit("CHECK_RELEASED", session["sub"], {
        "check_id": check_id, "verdict": item["verdict"], "amount": amount, "reason": reason,
        "customer_phone": phones.mask(customer_phone)})  # masked even in the audit log
    item = {**item, "released": True, "release_reason": reason, "released_at": at, "released_by": session["sub"],
            **({"customer_phone": customer_phone} if customer_phone else {})}
    return reply(200, public_check(item, now, is_owner(session)))


# ---- owner endpoints ----------------------------------------------------------
def decide_probable(event, reply, read_json, store, check_id: str, session) -> dict:
    """Owner confirms (claims the payment with the same conditional update as PAKKA) or rejects a PROBABLE."""
    decision = str(read_json(event).get("decision") or "")
    if decision not in ("confirm", "reject"):
        return reply(400, {"error": "decision must be confirm or reject"})
    item = store.get_check(check_id) if CHECK_ID_RE.match(check_id) else None
    if item is None:
        return reply(404, {"error": "not found"})
    if item["verdict"] != checks.PROBABLE:
        return reply(409, {"error": "not probable", "verdict": item["verdict"]})
    now = checks.now_pkt()
    at = now.isoformat(timespec="seconds")
    txn = item.get("matched_txn_id")
    detail = dict(item.get("detail") or {})
    if decision == "reject":
        verdict, detail["decided_by_owner"] = checks.NOT_FOUND, "rejected"
    elif txn and store.claim_payment(txn, check_id, at):
        verdict, detail["decided_by_owner"] = checks.PAKKA, "confirmed"
    else:
        p = store.get_payment(txn) if txn else None
        if p and p.get("claimed_by_check_id") == check_id:
            verdict, detail["decided_by_owner"] = checks.PAKKA, "confirmed"
        else:
            verdict, detail["used_at"] = checks.ALREADY_USED, (p or {}).get("claimed_at")
    try:
        store.update_check_verdict(check_id, verdict, txn, detail, at, prev=checks.PROBABLE)
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        return reply(409, {"error": "already decided"})
    store.append_audit("PROBABLE_" + decision.upper(), session["sub"], {
        "check_id": check_id, "txn_id": txn, "result": verdict})
    item = {**item, "verdict": verdict, "detail": detail}
    return reply(200, public_check(item, now, True))


def refresh_released(store, now: datetime | None = None) -> list[tuple[dict, dict]]:
    """Re-match every released check still waiting (late payments). Returns [(alert, check)]."""
    now = now or checks.now_pkt()
    out = []
    for alert in store.list_alerts():
        if not alert.get("check_id"):
            continue  # daily "hisaab tayar" alerts have no check
        item = store.get_check(alert["check_id"])
        if item is None:
            continue
        out.append((alert, _apply_rematch(store, item, now)))
    return out


def public_alert(alert: dict, item: dict) -> dict:
    current = item.get("verdict")
    return {
        "alert_id": alert["alert_id"],
        "kind": "release",
        "created_at": alert["created_at"],
        "check_id": alert["check_id"],
        "helper_id": alert.get("helper_id"),
        "helper_name": alert.get("helper_name"),
        "amount": _int(alert.get("amount")),
        "reason": alert.get("reason"),
        "verdict_at_release": alert.get("verdict_at_release"),
        "current_verdict": current,
        "paid_later": current == checks.PAKKA,  # "baad mein aa gaye"
        "seen": bool(alert.get("seen")),
    }


def public_daily_alert(alert: dict) -> dict:
    return {"alert_id": alert["alert_id"], "kind": "daily", "created_at": alert["created_at"],
            "date": alert.get("date"), "seen": bool(alert.get("seen"))}


def list_alerts(event, reply, store, session) -> dict:
    pairs = refresh_released(store)
    alerts = [public_alert(a, c) for a, c in pairs]
    alerts += [public_daily_alert(a) for a in store.list_alerts() if a.get("kind") == "daily"]
    alerts.sort(key=lambda a: a["created_at"], reverse=True)
    return reply(200, {"alerts": alerts, "unseen": sum(1 for a in alerts if not a["seen"])})


def mark_alerts_seen(event, reply, read_json, store, session) -> dict:
    ids = read_json(event).get("alert_ids")
    known = {a["alert_id"]: a for a in store.list_alerts()}
    targets = [i for i in (ids if isinstance(ids, list) else known) if i in known and not known[i].get("seen")]
    for alert_id in targets:
        store.mark_alert_seen(alert_id)
    return reply(200, {"marked": len(targets)})


def confirm_pending(event, reply, store, txn_id: str, session) -> dict:
    """Owner confirms a kacha ("will be received") payment by hand. Logged; waiting checks then go PAKKA."""
    if not TXN_RE.match(txn_id):
        return reply(404, {"error": "not found"})
    at = checks.now_pkt().isoformat(timespec="seconds")
    if not store.confirm_pending_payment(txn_id, session["sub"], at):
        p = store.get_payment(txn_id)
        return reply(404 if p is None else 409, {"error": "not found" if p is None else "not pending"})
    store.append_audit("PAYMENT_CONFIRMED_BY_OWNER", session["sub"], {"txn_id": txn_id})
    refresh_released(store)
    return reply(200, {"txn_id": txn_id, "status": "unused"})


# ---- SAMPLE demo data ---------------------------------------------------------
def sample_summary(event, reply, store, session) -> dict:
    return reply(200, {k: len(store.list_sample(k)) for k in store.SAMPLE_TABLES})


RESET_BUDGET_SECONDS = 20  # stay well under API Gateway's 30 s; the caller repeats while "remaining" is true
RESET_BATCH = 100
RESET_THREADS = 16


def reset_sample(event, reply, read_json, store, session, budget: float = RESET_BUDGET_SECONDS) -> dict:
    """Owner-only: delete items marked sample=true (payments, checks + their screenshots, alerts).
    Never touches real data (each delete is conditional on sample=true) and never touches audit_log.
    Deletes in parallel batches within a time budget; if there is more to do the answer has "remaining": true and
    the caller simply calls again (each call makes progress, so any amount of sample data can be cleared)."""
    if read_json(event).get("confirm") != "RESET":
        return reply(400, {"error": 'send {"confirm": "RESET"}'})
    deadline = time.monotonic() + budget
    deleted = {k: 0 for k in store.SAMPLE_TABLES}
    screenshots, failed, remaining, batches = [], 0, False, 0

    def delete_one(kind, key):
        try:
            return store.delete_sample(kind, key)
        except Exception:  # one bad item must not fail the whole reset
            log.exception("could not delete sample %s %s", kind, key)
            return None

    with ThreadPoolExecutor(RESET_THREADS) as pool:
        for kind, key in store.SAMPLE_TABLES.items():
            items = store.list_sample(kind)
            if items and batches and time.monotonic() > deadline:  # one batch per call at least: always progress
                remaining = True
                break
            for i in range(0, len(items), RESET_BATCH):
                if batches and time.monotonic() > deadline:
                    remaining = True
                    break
                batches += 1
                batch = items[i:i + RESET_BATCH]
                for item, ok in zip(batch, pool.map(lambda it: delete_one(kind, it[key]), batch)):
                    if ok is None:
                        failed += 1
                    elif ok:
                        deleted[kind] += 1
                        if kind == "checks" and item.get("screenshot_s3_key"):
                            screenshots.append(item["screenshot_s3_key"])
    for i in range(0, len(screenshots), 1000):
        try:
            s3().delete_objects(Bucket=bucket(), Delete={"Objects": [{"Key": k} for k in screenshots[i:i + 1000]],
                                                         "Quiet": True})
        except ClientError:  # the rows are already gone; an orphaned test screenshot is harmless
            log.exception("could not delete some sample screenshots")
    if sum(deleted.values()):
        store.append_audit("SAMPLE_RESET", session["sub"], {**deleted, "screenshots": len(screenshots)})
    return reply(200, {"deleted": deleted, "screenshots": len(screenshots), "remaining": remaining, "failed": failed})
