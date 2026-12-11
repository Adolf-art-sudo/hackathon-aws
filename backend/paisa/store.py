"""DynamoDB access. audit_log is append-only: this module has no update/delete for it."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from .parser import PKT


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone(PKT).isoformat(timespec="seconds")


class Store:
    def __init__(self, payments_table: str | None = None, audit_table: str | None = None, ddb=None):
        ddb = ddb or boto3.resource("dynamodb")
        self.payments = ddb.Table(payments_table or os.environ["PAYMENTS_TABLE"])
        self.audit = ddb.Table(audit_table or os.environ["AUDIT_TABLE"])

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
