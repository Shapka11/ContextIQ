"""Measure multi-label routing and urgent complaint recall on annotated JSONL."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ai-service"))
from app.services.reviews import classify_review


def evaluate(path):
    counts = dict(total=0, urgent=0, missedUrgent=0, falseHigh=0, exactKinds=0)
    errors = []
    for line, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        row = json.loads(raw)
        prediction = classify_review(row["text"])
        high = row["priority"] == "high"
        predicted_high = prediction["priority"] == "high"
        kinds_match = set(row["kinds"]) == set(prediction["kinds"])
        counts["total"] += 1
        counts["urgent"] += high
        counts["missedUrgent"] += high and not predicted_high
        counts["falseHigh"] += predicted_high and not high
        counts["exactKinds"] += kinds_match
        if not kinds_match or predicted_high != high:
            errors.append(dict(line=line, kinds=prediction["kinds"], priority=prediction["priority"]))
    return dict(**counts, errors=errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, nargs="?", default=ROOT / "ml/review-triage-cases.jsonl")
    print(json.dumps(evaluate(parser.parse_args().data), indent=2))
