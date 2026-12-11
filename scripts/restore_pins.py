"""Undo set_demo_pin.py: re-hash every user's real random PIN from SSM into the users table and clear lockouts.

Equivalent to the seeding step of scripts/deploy.sh (it is the same code: seed_users.py).
Usage: AWS_PROFILE=haffi-dev python scripts/restore_pins.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import seed_users  # noqa: E402

OUT = json.loads((Path(__file__).resolve().parents[1] / "infra/cdk.out/outputs.json").read_text())["PaisaPakka"]
seed_users.main(OUT["UsersTable"])
print("PINs restored to the random values stored in SSM (read them with the command in README.md).")
