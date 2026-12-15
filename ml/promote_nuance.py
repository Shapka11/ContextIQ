"""Evaluate and optionally install the selected model while retaining original weights."""
import argparse
from pathlib import Path
import hashlib
import json
import sys
import tempfile

import numpy as np
import torch

from ml.train_neural import ROOT, HOME, OUT, atomic_save, metrics
from ml.review_network import ReviewNetwork, SENTIMENTS, encode
from ml.review_nuances import LABELS

sys.path.insert(0, str(ROOT / "ai-service"))
from app.services.reviews import classify_review


def evaluate(model, filename="review-nuance-test.tsv"):
    matrices = {key: np.zeros((6, 6), dtype=int) for key in ("base", "neural", "application")}
    predictions = []
    for line in (ROOT / "ml" / filename).read_text().splitlines():
        label, text = line.split("\t")
        pred, _ = model.predict(text)
        with torch.inference_mode():
            base = SENTIMENTS[model.text.sentiment(model.text(encode(text, model.vocab)[None])).argmax().item()]
        final = classify_review(text, pred, nuanced=True)["sentiment"]
        row = dict(base=base, neural=pred, application=final)
        for key, matrix in matrices.items():
            matrix[LABELS.index(label), LABELS.index(row[key])] += 1
        predictions.append(dict(text=text, expected=label, **row))
    return dict(labels=LABELS, scores={k: metrics(m) for k, m in matrices.items()}, examples=predictions)


def promote(install, contrast=False):
    torch.set_num_threads(2)
    path = HOME / "models/review-neural.pt"
    backup = OUT / "review-original.pt"
    candidate = OUT / ("contrast.pt" if contrast else "nuance.short.pt")
    payload = torch.load(path, weights_only=True, map_location="cpu")
    if contrast:
        training = json.loads((OUT / "contrast.json").read_text())
        if training["parent"] != payload["version"] or not training["selected"]:
            raise ValueError("No compatible improvement over current model")
        backup = OUT / (payload["version"] + ".pt")
        previous = evaluate(ReviewNetwork(path))
    extra = torch.load(candidate, weights_only=True, map_location="cpu")
    if extra["base"] != payload.get("base_version", payload["version"]) or extra["labels"] != LABELS:
        raise ValueError("Incompatible checkpoint")
    payload.update(base_version=extra["base"], nuance=extra,
                   version="reviews-six-" + hashlib.sha256(candidate.read_bytes()).hexdigest()[:12])
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        bundle = Path(directory) / path.name
        atomic_save(bundle, payload)
        model = ReviewNetwork(bundle)
        report = evaluate(model)
        report["version"] = model.version
        for key, score in report["scores"].items():
            print(key, score["accuracy"], score["macroF1"], score["f1"])
        for text in ["все понравилось, но у конкурентов лучше", "не всё так плохо", "не всё так хорошо"]:
            pred, _ = model.predict(text)
            print(text, pred, classify_review(text, pred, nuanced=True)["sentiment"])
        if contrast:
            report["previous"] = previous["scores"]
            atomic_save(OUT / "contrast-test.json", report)
            for key in ("neural", "application"):
                if report["scores"][key]["macroF1"] < previous["scores"][key]["macroF1"]:
                    raise ValueError(f"Regression against installed encoder ({key})")
        if install:
            if report["scores"]["neural"]["macroF1"] <= report["scores"]["base"]["macroF1"]:
                raise ValueError("No improvement over three-class baseline")
            if not backup.exists():
                backup.write_bytes(path.read_bytes())
            bundle.replace(path)
            atomic_save(OUT / "nuance-test.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--contrast", action="store_true")
    args = parser.parse_args()
    promote(args.install, args.contrast)
