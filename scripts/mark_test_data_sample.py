"""One-time cleanup: mark TEST data that was created before it was consistently labelled as sample=true, so the
owner's "Reset SAMPLE demo data" (and demo_reset.py) can clear it. It only ADDS the sample flag; it deletes nothing.

Never touched, whatever the date:
  * payments whose source is "email" (the owner's real NayaPay e-mails)
  * anything created at or after REAL_FROM (default 2026-12-12T03:00+05:00, when real payments started arriving)
  * alerts that are not tied to a check (the daily "hisaab ready" alert)
Marked: payments (any other source) and checks created before REAL_FROM that are not yet sample=true. That covers
the old Step 1-3 test pastes/imports, `sample_seed` rows saved without the flag, and the Step 3 placeholder
"helper" checks.

Usage: AWS_PROFILE=haffi-dev python scripts/mark_test_data_sample.py [--apply] [REAL_FROM_ISO]
Without --apply it only lists what it would mark.
"""
import json
import sys
from pathlib import Path

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import ClientError

OUT = json.loads((Path(__file__).resolve().parents[1] / "infra/cdk.out/outputs.json").read_text())["PaisaPakka"]
args = [a for a in sys.argv[1:] if not a.startswith("--")]
APPLY = "--apply" in sys.argv
REAL_FROM = args[0] if args else "2026-12-12T03:00:00+05:00"
ddb = boto3.Session(region_name="ap-southeast-2").resource("dynamodb")


def scan(table, **kw):
    items = []
    while True:
        page = table.scan(**kw)
        items += page["Items"]
        if "LastEvaluatedKey" not in page:
            return items
        kw["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def mark(table, key_name, item):
    try:
        table.update_item(Key={key_name: item[key_name]}, UpdateExpression="SET #smp = :t",
                          ConditionExpression="attribute_exists(" + key_name + ") AND (attribute_not_exists(#smp) OR #smp = :f)",
                          ExpressionAttributeNames={"#smp": "sample"}, ExpressionAttributeValues={":t": True, ":f": False})
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def old(item):  # created before the real data started (both are PKT ISO strings of the same shape)
    return str(item.get("created_at") or "") < REAL_FROM[:19]


print(f"{'APPLYING' if APPLY else 'DRY RUN'}: marking unmarked test data created before {REAL_FROM}")
for label, table_key, key, skip in (("payments", "PaymentsTable", "txn_id", lambda i: i.get("source") == "email"),
                                    ("checks", "ChecksTable", "check_id", lambda i: False)):
    table = ddb.Table(OUT[table_key])
    items = scan(table, FilterExpression=Attr("sample").not_exists() | Attr("sample").eq(False))
    todo = [i for i in items if old(i) and not skip(i)]
    kept = [i for i in items if i not in todo]
    print(f"  {label}: {len(items)} unmarked -> {len(todo)} to mark, {len(kept)} left alone "
          f"({sum(1 for i in kept if i.get('source') == 'email')} real e-mail payments)")
    for i in todo[:0]:
        pass
    if APPLY:
        print(f"    marked {sum(mark(table, key, i) for i in todo)}")
