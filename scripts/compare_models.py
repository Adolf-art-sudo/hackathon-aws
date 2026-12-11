"""Compare Bedrock models on receipt extraction (same prompt/tool as production).

Usage: AWS_PROFILE=haffi-dev python scripts/compare_models.py samples/receipts [more dirs with truth.json ...]
Prints per-model field accuracy, dangerous errors and latency. Uses ap-southeast-2.
"""
import json
import os
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("AWS_DEFAULT_REGION", "ap-southeast-2")

from paisa import ai, checks  # noqa: E402

MODELS = [
    "apac.amazon.nova-lite-v1:0",
    "apac.amazon.nova-pro-v1:0",
    "au.anthropic.claude-haiku-4-5-20251001-v1:0",
    "au.anthropic.claude-haiku-5-5",
]
FIELDS = ["is_payment", "amount", "txn_id", "time", "sender"]


def score(ex: checks.Extracted, truth: dict) -> tuple[dict, list[str]]:
    ok, danger = {}, []
    ok["is_payment"] = ex.is_payment == truth["is_payment_screenshot"]
    if not truth["is_payment_screenshot"]:
        for f in FIELDS[1:]:
            ok[f] = True  # nothing else to read
        if ex.is_payment:
            danger.append("called a non-payment a payment")
        return ok, danger
    ok["amount"] = ex.amount == truth["amount"]
    ok["txn_id"] = ex.txn_id == truth["txn_id"]
    if ex.amount is not None and not ok["amount"]:
        danger.append(f"wrong amount {ex.amount}")
    if ex.txn_id is not None and not ok["txn_id"]:
        danger.append(f"wrong/invented txn {ex.txn_id}")
    t_ok = False
    if ex.time:
        t_ok = abs((datetime.fromisoformat(ex.time) - datetime.fromisoformat(truth["time"])).total_seconds()) <= 120
    ok["time"] = t_ok
    ok["sender"] = bool(ex.sender_number and ex.sender_number[-4:] == truth["sender_number"][-4:]) or bool(
        ex.sender_name and truth["sender_name"].split()[0].lower() in ex.sender_name.lower())
    return ok, danger


def main():
    dirs = [Path(d) for d in sys.argv[1:]] or [ROOT / "samples/receipts"]
    items = []
    for d in dirs:
        truth = json.loads((d / "truth.json").read_text(encoding="utf-8"))
        items += [(d / name, t) for name, t in truth.items()]
    models = [m for m in os.environ.get("MODELS", ",".join(MODELS)).split(",") if m]
    year = datetime.now().year
    summary = {}
    for model in models:
        hits, total, lat, dangers, rows = 0, 0, [], [], []
        for path, truth in items:
            fmt = "jpeg" if path.suffix.lower() in (".jpg", ".jpeg") else "png"
            t0 = time.monotonic()
            try:
                raw = ai.extract_receipt(path.read_bytes(), fmt, year, model_id=model)
                err = None
            except Exception as e:  # access denied, throttling, etc.
                raw, err = None, f"{type(e).__name__}: {str(e)[:120]}"
            lat.append(time.monotonic() - t0)
            if err:
                rows.append(f"  {path.name:26s} ERROR {err}")
                total += len(FIELDS)
                continue
            ex = checks.validate_extraction(raw)
            ok, danger = score(ex, truth)
            hits += sum(ok.values())
            total += len(ok)
            dangers += [f"{path.name}: {d}" for d in danger]
            miss = [f for f, v in ok.items() if not v]
            rows.append(f"  {path.name:26s} {'ok' if not miss else 'miss ' + ','.join(miss):28s} {lat[-1]:5.1f}s")
        summary[model] = dict(accuracy=hits / total, dangerous=len(dangers), p50=statistics.median(lat),
                              mean=statistics.mean(lat), max=max(lat))
        print(f"\n== {model}")
        print("\n".join(rows))
        for d in dangers:
            print("  !!", d)
    print("\nmodel                                          accuracy  dangerous  median  mean   max")
    for m, s in summary.items():
        print(f"{m:46s} {s['accuracy']*100:6.1f}%  {s['dangerous']:9d}  {s['p50']:5.1f}s {s['mean']:5.1f}s {s['max']:5.1f}s")
    (ROOT / "docs" / "model-comparison.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
