"""Runs the five samples/demo/ screenshots through the DEPLOYED helper API, right after demo_reset.py, and checks
the verdicts the live demo promises. Also times POST /checks. Everything it creates is sample=true.
Usage: AWS_PROFILE=haffi-dev python scripts/live_test_demo.py"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import live_test_checks as lt  # noqa: E402

DEMO = Path(__file__).resolve().parents[1] / "samples" / "demo"
EXPECT = [("a_genuine_pakka.jpg", "PAKKA"), ("b_same_again.jpg", "ALREADY_USED"), ("c_edited_amount.jpg", "AMOUNT_MISMATCH"),
          ("d_not_yet.jpg", "NOT_YET"), ("e_not_a_payment.jpg", "NOT_PAYMENT")]
ok = True
for name, want in EXPECT:
    t0 = time.monotonic()
    code, body, secs = lt.check(lt.upload(DEMO / name))
    got = body.get("verdict")
    good = code == 200 and got == want
    ok &= good
    print(f"{'PASS' if good else 'FAIL'}  {name:22} -> {got} (wanted {want}) HTTP {code}, POST /checks {secs:.2f}s")
sys.exit(0 if ok else 1)
