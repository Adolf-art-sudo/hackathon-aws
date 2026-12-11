"""Give the SAMPLE helper Usman an easy PIN you can say aloud on stage (default 1234), printed here, never saved.

Only the salted hash in the users table changes (and Usman's lockout is cleared). The real random PIN stays in
SSM untouched, so `python scripts/restore_pins.py` brings everything back. Do not commit the PIN anywhere.
Usage: AWS_PROFILE=haffi-dev python scripts/set_demo_pin.py [PIN] [user_id]
"""
import json
import re
import sys
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from paisa.auth import hash_pin  # noqa: E402

OUT = json.loads((Path(__file__).resolve().parents[1] / "infra/cdk.out/outputs.json").read_text())["PaisaPakka"]
pin = sys.argv[1] if len(sys.argv) > 1 else "1234"
user_id = sys.argv[2] if len(sys.argv) > 2 else "usman"
if not re.fullmatch(r"\d{4,6}", pin):
    sys.exit("PIN must be 4-6 digits")
if user_id == "owner":
    sys.exit("refusing to set an easy PIN for the owner")
table = boto3.Session(region_name="ap-southeast-2").resource("dynamodb").Table(OUT["UsersTable"])
user = table.get_item(Key={"user_id": user_id}, ConsistentRead=True).get("Item")
if not user or not user.get("sample_user"):
    sys.exit(f"{user_id} is not a SAMPLE helper: refusing")
table.put_item(Item={**user, **hash_pin(pin), "failed": 0})
print(f"{user['name']} ({user_id}) can now log in with PIN: {pin}")
print("Afterwards run: python scripts/restore_pins.py")
