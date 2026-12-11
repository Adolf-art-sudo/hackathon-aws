"""DynamoDB access. audit_log is append-only: this module has no update/delete for it."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from .parser import PKT


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone(PKT).isoformat(timespec="seconds")


class Store:
    def __init__(self, payments_table: str | None = None, audit_table: str | None = None,
                 checks_table: str | None = None, ddb=None):
        ddb = ddb or boto3.resource("dynamodb")
        self.payments = ddb.Table(payments_table or os.environ["PAYMENTS_TABLE"])
        self.audit = ddb.Table(audit_table or os.environ["AUDIT_TABLE"])
        self.checks = ddb.Table(checks_table or os.environ.get("CHECKS_TABLE", "unset"))
        self.users = ddb.Table(os.environ.get("USERS_TABLE", "unset"))
        self.alerts = ddb.Table(os.environ.get("ALERTS_TABLE", "unset"))

    @staticmethod
    def _scan(table, **kwargs) -> list[dict]:
        items = []
        while True:
            page = table.scan(**kwargs)
            items.extend(page.get("Items", []))
            if "LastEvaluatedKey" not in page:
                return items
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    # ---- payments -------------------------------------------------------
    def add_payment(self, item: dict) -> bool:
        """Insert a payment; False if txn_id already exists (dedupe)."""
        try:
            self.payments.put_item(Item=item, ConditionExpression="attribute_not_exists(txn_id)")
            return True
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    def list_payments(self, limit: int = 200) -> list[dict]:
        items, kwargs = [], {}
        while True:
            page = self.payments.scan(**kwargs)
            items.extend(page.get("Items", []))
            if "LastEvaluatedKey" not in page:
                break
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
        items.sort(key=lambda i: i.get("received_at", ""), reverse=True)
        return items[:limit]

    def promote_pending(self, txn_id: str, amount: int, at: str, source: str) -> str:
        """incoming_pending -> unused when the credited SMS arrives. Returns promoted | amount_conflict | no_pending."""
        try:
            self.payments.update_item(
                Key={"txn_id": txn_id},
                UpdateExpression="SET #s = :unused, credited_at = :at, credited_source = :src",
                ConditionExpression="#s = :pending AND amount = :amt",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":unused": "unused", ":pending": "incoming_pending", ":amt": amount,
                                           ":at": at, ":src": source},
            )
            return "promoted"
        except ClientError as e:
            if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
        p = self.get_payment(txn_id) or {}
        return "amount_conflict" if p.get("status") == "incoming_pending" else "no_pending"

    def get_payment(self, txn_id: str) -> dict | None:
        return self.payments.get_item(Key={"txn_id": txn_id}, ConsistentRead=True).get("Item")

    def claim_payment(self, txn_id: str, check_id: str, claimed_at: str) -> bool:
        """Atomically mark a payment used. False if it was already used (someone else claimed it first)."""
        try:
            self.payments.update_item(
                Key={"txn_id": txn_id},
                UpdateExpression="SET #s = :used, claimed_by_check_id = :cid, claimed_at = :at",
                ConditionExpression="attribute_exists(txn_id) AND #s = :unused",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":used": "used", ":unused": "unused", ":cid": check_id, ":at": claimed_at},
            )
            return True
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    def find_unused_by_amount(self, amount: int) -> list[dict]:
        items, kwargs = [], {"FilterExpression": Attr("amount").eq(amount) & Attr("status").eq("unused")}
        while True:
            page = self.payments.scan(**kwargs)
            items.extend(page.get("Items", []))
            if "LastEvaluatedKey" not in page:
                return items
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    # ---- checks ---------------------------------------------------------
    def put_check(self, item: dict) -> None:
        self.checks.put_item(Item=item, ConditionExpression="attribute_not_exists(check_id)")

    def get_check(self, check_id: str) -> dict | None:
        return self.checks.get_item(Key={"check_id": check_id}, ConsistentRead=True).get("Item")

    def update_check_verdict(self, check_id: str, verdict: str, matched_txn_id, detail: dict, updated_at: str,
                             prev: str = "NOT_YET", sample: bool = False) -> None:
        """Conditional on the verdict still being `prev` (raises ConditionalCheckFailedException otherwise)."""
        expr = "SET verdict = :v, matched_txn_id = :m, detail = :d, updated_at = :u"
        values = {":v": verdict, ":m": matched_txn_id, ":d": detail, ":u": updated_at, ":prev": prev}
        if sample:
            expr += ", sample = :t"
            values[":t"] = True
        self.checks.update_item(Key={"check_id": check_id}, UpdateExpression=expr,
                                ConditionExpression="verdict = :prev", ExpressionAttributeValues=values)

    def release_check(self, check_id: str, reason: str, released_by: str, at: str, helper_id: str | None) -> bool:
        """One-way: released false -> true, only for waiting verdicts (and only the helper's own check)."""
        cond = "released = :f AND verdict IN (:a, :b, :c)"
        values = {":t": True, ":f": False, ":a": "NOT_YET", ":b": "NOT_FOUND", ":c": "PROBABLE",
                  ":r": reason, ":by": released_by, ":at": at}
        if helper_id is not None:
            cond += " AND helper_id = :h"
            values[":h"] = helper_id
        try:
            self.checks.update_item(
                Key={"check_id": check_id},
                UpdateExpression="SET released = :t, release_reason = :r, released_by = :by, released_at = :at",
                ConditionExpression=cond, ExpressionAttributeValues=values)
            return True
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    def confirm_pending_payment(self, txn_id: str, by: str, at: str) -> bool:
        """Owner confirms a "will be received" payment by hand: incoming_pending -> unused."""
        try:
            self.payments.update_item(
                Key={"txn_id": txn_id},
                UpdateExpression="SET #s = :unused, credited_at = :at, credited_source = :src",
                ConditionExpression="#s = :pending",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":unused": "unused", ":pending": "incoming_pending", ":at": at,
                                           ":src": f"owner:{by}"})
            return True
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    # ---- users (PIN login) ------------------------------------------------
    def get_user(self, user_id: str) -> dict | None:
        return self.users.get_item(Key={"user_id": user_id}, ConsistentRead=True).get("Item")

    def list_users(self) -> list[dict]:
        return self._scan(self.users, ProjectionExpression="user_id, #n, #r",
                          ExpressionAttributeNames={"#n": "name", "#r": "role"})

    def reserve_login_attempt(self, user_id: str, now: int, max_failed: int) -> int | None:
        """Atomically count an attempt. None if the user is locked or already has max_failed attempts."""
        try:
            resp = self.users.update_item(
                Key={"user_id": user_id},
                UpdateExpression="ADD failed :one",
                ConditionExpression="attribute_exists(user_id) AND "
                                    "(attribute_not_exists(locked_until) OR locked_until <= :now) AND "
                                    "(attribute_not_exists(failed) OR failed < :max)",
                ExpressionAttributeValues={":one": 1, ":now": now, ":max": max_failed},
                ReturnValues="UPDATED_NEW")
            return int(resp["Attributes"]["failed"])
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return None
            raise

    def reset_login_attempts(self, user_id: str) -> None:
        self.users.update_item(Key={"user_id": user_id}, UpdateExpression="SET failed = :z REMOVE locked_until",
                               ExpressionAttributeValues={":z": 0})

    def lock_user(self, user_id: str, until: int) -> None:
        self.users.update_item(Key={"user_id": user_id}, UpdateExpression="SET failed = :z, locked_until = :u",
                               ExpressionAttributeValues={":z": 0, ":u": until})

    # ---- alerts (owner) ---------------------------------------------------
    def put_alert(self, item: dict) -> None:
        self.alerts.put_item(Item=item, ConditionExpression="attribute_not_exists(alert_id)")

    def list_alerts(self) -> list[dict]:
        return sorted(self._scan(self.alerts), key=lambda a: a["created_at"], reverse=True)

    def mark_alert_seen(self, alert_id: str) -> None:
        self.alerts.update_item(Key={"alert_id": alert_id}, UpdateExpression="SET seen = :t",
                                ConditionExpression="attribute_exists(alert_id)",
                                ExpressionAttributeValues={":t": True})

    # ---- SAMPLE demo data (owner reset) -------------------------------------
    SAMPLE_TABLES = {"payments": "txn_id", "checks": "check_id", "alerts": "alert_id"}

    def list_sample(self, kind: str) -> list[dict]:
        return self._scan(getattr(self, kind), FilterExpression=Attr("sample").eq(True))

    def delete_sample(self, kind: str, key: str) -> bool:
        """Delete one item, only if it is still marked SAMPLE."""
        try:
            getattr(self, kind).delete_item(Key={self.SAMPLE_TABLES[kind]: key},
                                            ConditionExpression="sample = :t", ExpressionAttributeValues={":t": True})
            return True
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    def list_checks(self, day: str, limit: int = 200) -> list[dict]:
        page = self.checks.query(
            IndexName="by_day", KeyConditionExpression=Key("day").eq(day), ScanIndexForward=False, Limit=limit)
        return page.get("Items", [])

    # ---- audit_log (append-only) ---------------------------------------
    def append_audit(self, event: str, actor: str, details: dict | None = None) -> None:
        ts = now_iso()
        self.audit.put_item(
            Item={
                "day": ts[:10],
                "sk": f"{ts}#{uuid.uuid4().hex[:8]}",
                "ts": ts,
                "event": event,
                "actor": actor,
                "details": details or {},
            },
            ConditionExpression="attribute_not_exists(sk)",
        )

    def last_event_time(self, event: str) -> str | None:
        page = self.audit.query(
            IndexName="by_event",
            KeyConditionExpression=Key("event").eq(event),
            ScanIndexForward=False,
            Limit=1,
        )
        items = page.get("Items", [])
        return items[0]["ts"] if items else None
