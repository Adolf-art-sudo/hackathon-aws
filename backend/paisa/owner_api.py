"""Feature 5 HTTP handlers (owner only; role checked in handler.py) + the daily scheduled task."""
from __future__ import annotations

import json
import logging
from datetime import timedelta

from botocore.exceptions import ClientError

from . import audit_chain, businessday, checks, recon, reminders

log = logging.getLogger(__name__)


def _day(event):
    q = event.get("queryStringParameters") or {}
    return businessday.parse(q["date"]) if q.get("date") else businessday.today()


def reconciliation(event, reply, store, session) -> dict:
    try:
        day = _day(event)
    except ValueError:
        return reply(400, {"error": "date must be YYYY-MM-DD"})
    report = recon.compute(store, day)
    snap = store.get_recon_snapshot(day.isoformat())
    report["snapshot_saved_at"] = snap.get("generated_at") if snap else None
    report["business_day_start_hour"] = businessday.start_hour()
    return reply(200, report)


OLDER_LOOKBACK_DAYS = 7


def dashboard(event, reply, store, session, now=None) -> dict:
    """Owner home: today's Pakka / Kacha and the chase list. One call, no AI, no math of its own:
    everything comes from recon.compute() (the same numbers GET /reconciliation shows for today)."""
    now = now or checks.now_pkt()
    report = recon.compute(store, businessday.business_date(now), now, lookback_days=OLDER_LOOKBACK_DAYS)
    today = report["date"]
    for item in report["kacha_items"] + report["older_unpaid"]:
        if item["kind"] == "released_unpaid":  # reminder state + history on the chase line (Feature 8)
            item["reminder"] = reminders.public_history(store.list_reminders(item["ref"]["check_id"]), today)
    return reply(200, {
        "date": report["date"],
        "generated_at": report["generated_at"],
        "totals": {"pakka": report["totals"]["pakka"], "kacha": report["totals"]["kacha"],
                   "kacha_by_kind": report["totals"]["kacha_by_kind"]},
        "chase": report["kacha_items"],
        "older": report["older_unpaid"],
        "alerts_unseen": sum(1 for a in store.list_alerts() if not a.get("seen")),
    })


def audit_verify(event, reply, store, session) -> dict:
    return reply(200, audit_chain.verify(store.audit_entries(), store.audit_head()))


def audit_timeline(event, reply, store, session) -> dict:
    """Entries of one business day, optionally only one person's (helper id or "owner"), oldest first."""
    try:
        day = _day(event)
    except ValueError:
        return reply(400, {"error": "date must be YYYY-MM-DD"})
    who = (event.get("queryStringParameters") or {}).get("helper")
    entries = [e for e in store.audit_for_days(businessday.calendar_days(day)) if businessday.contains(day, e["ts"])]
    if who:
        entries = [e for e in entries if e.get("actor") == who]
    entries.sort(key=lambda e: (e["ts"], int(e.get("seq") or 0)))
    return reply(200, {"date": day.isoformat(), "entries": [
        {"ts": e["ts"], "event": e["event"], "actor": e.get("actor"), "details": e.get("details") or {},
         "seq": int(e["seq"]) if e.get("seq") is not None else None} for e in entries]})


def daily_task(store, now=None, day=None) -> dict:
    """EventBridge Scheduler, at the day cutoff: snapshot the business day that just ended + alert the owner.
    Idempotent: a retry overwrites the snapshot and finds the alert already there.
    `day` (YYYY-MM-DD) lets an operator re-run a past day by hand; only past days are accepted."""
    now = now or checks.now_pkt()
    just_ended = businessday.business_date(now - timedelta(minutes=5))
    if day is not None:
        day = businessday.parse(day)
        if day >= businessday.business_date(now):
            raise ValueError("only finished business days can be snapshotted")
    else:
        day = just_ended
    report = recon.compute(store, day, now)
    store.put_recon_snapshot({"date": day.isoformat(), "generated_at": report["generated_at"],
                              "report": json.dumps(report, ensure_ascii=False, default=str)})
    try:
        store.put_alert({"alert_id": f"daily-{day.isoformat()}", "kind": "daily", "date": day.isoformat(),
                         "created_at": now.isoformat(timespec="seconds"), "seen": False, "sample": False})
        store.append_audit("RECONCILIATION_READY", "scheduler", {"date": day.isoformat(),
                                                                 "pakka": report["totals"]["pakka"],
                                                                 "kacha": report["totals"]["kacha"]})
    except (ClientError, AssertionError) as e:
        if isinstance(e, ClientError) and e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        log.info("daily alert for %s already exists", day)
    return {"date": day.isoformat(), "totals": report["totals"]}
