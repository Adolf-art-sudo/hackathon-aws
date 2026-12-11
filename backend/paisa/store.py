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

    def update_check_verdict(self, check_id: str, verdict: str, matched_txn_id, detail: dict, updated_at: str) -> None:
        self.checks.update_item(
            Key={"check_id": check_id},
            UpdateExpression="SET verdict = :v, matched_txn_id = :m, detail = :d, updated_at = :u",
            ConditionExpression="verdict = :prev",
            ExpressionAttributeValues={":v": verdict, ":m": matched_txn_id, ":d": detail, ":u": updated_at,
                                       ":prev": "NOT_YET"},
        )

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
