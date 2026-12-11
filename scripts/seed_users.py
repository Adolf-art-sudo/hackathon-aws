"""Seed the users table from PINs stored in SSM (/paisa-pakka/pins/<user_id>). Run by scripts/deploy.sh.

Stores only salted PBKDF2 hashes. Idempotent: an existing user keeps its hash (and lockout state) unless the
PIN in SSM changed, in which case the hash is replaced and the lockout cleared.
Usage: python scripts/seed_users.py USERS_TABLE
"""
import sys
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from paisa.auth import hash_pin, verify_pin  # noqa: E402

USERS = [  # Bilal and Usman are SAMPLE helpers for the demo
    {"user_id": "owner", "name": "Maalik", "role": "owner", "sample_user": False},
    {"user_id": "bilal", "name": "Bilal", "role": "helper", "sample_user": True},
    {"user_id": "usman", "name": "Usman", "role": "helper", "sample_user": True},
]


def main(table_name: str) -> None:
    ssm = boto3.client("ssm")
    table = boto3.resource("dynamodb").Table(table_name)
    for user in USERS:
        pin = ssm.get_parameter(Name=f"/paisa-pakka/pins/{user['user_id']}", WithDecryption=True)["Parameter"]["Value"]
        current = table.get_item(Key={"user_id": user["user_id"]}, ConsistentRead=True).get("Item")
        if current and verify_pin(pin, current) and current.get("name") == user["name"]:
            print(f"    user {user['user_id']}: unchanged")
            continue
        table.put_item(Item={**user, **hash_pin(pin), "failed": 0})
        print(f"    user {user['user_id']}: {'updated' if current else 'created'}")
        del pin


if __name__ == "__main__":
    main(sys.argv[1])
