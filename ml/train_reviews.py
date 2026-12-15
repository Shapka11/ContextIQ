"""Fit review sentiment on labelled JSONL. Train and evaluation files must be disjoint."""
import argparse
import hashlib
import json
import statistics
import sys
import time
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ai-service"))
from app.services.review_sentiment import MODEL_PATH, features, predict_sentiment
from app.services.reviews import classify_review

LABELS = ["negative", "neutral", "positive"]


def read_examples(path):
    examples = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        key = " ".join(row["text"].lower().replace("ё", "е").split())
        if not key or row["label"] not in LABELS:
            raise ValueError(f"Invalid review in {path}")
        examples.setdefault(key, row["label"])
    return examples


def fit(train):
    from sklearn.feature_extraction import DictVectorizer
    from sklearn.feature_extraction.text import TfidfTransformer
    from sklearn.linear_model import LogisticRegression

    vectorizer = DictVectorizer()
    counts = vectorizer.fit_transform(features(text) for text in train)
    tfidf = TfidfTransformer(sublinear_tf=True)
    classifier = LogisticRegression(C=4, max_iter=500, class_weight="balanced")
    classifier.fit(tfidf.fit_transform(counts), list(train.values()))
    if list(classifier.classes_) != LABELS:
        raise ValueError("Training data must include all three sentiment labels")
    terms = {term: [round(float(tfidf.idf_[i]), 7),
                    *(round(float(v), 7) for v in classifier.coef_[:, i])]
             for term, i in vectorizer.vocabulary_.items()}
    training_hash = hashlib.sha256(json.dumps(sorted(train.items()), ensure_ascii=False).encode()).hexdigest()
    return dict(version="review-tfidf-" + training_hash[:12], classes=LABELS,
                intercept=classifier.intercept_.tolist(), terms=terms)


def evaluate(test, model):
    from sklearn.metrics import accuracy_score, confusion_matrix, f1_score

    outputs = {"rules": [], "classifier": [], "service": []}
    durations = []
    for text in test:
        outputs["rules"].append(classify_review(text)["sentiment"])
        start = time.perf_counter_ns()
        label = predict_sentiment(text, model)
        outputs["service"].append(classify_review(text, label)["sentiment"])
        durations.append((time.perf_counter_ns() - start) / 1e6)
        outputs["classifier"].append(label or "undetermined")
    actual = list(test.values())
    result = {}
    labels = LABELS + ["mixed", "undetermined"]
    for name, predicted in outputs.items():
        result[name] = dict(accuracy=round(accuracy_score(actual, predicted), 4),
                            macroF1=round(f1_score(actual, predicted, labels=LABELS, average="macro", zero_division=0), 4),
                            confusion=confusion_matrix(actual, predicted, labels=labels).tolist()[:3])
    return dict(labels=labels, methods=result, classifierAndRulesMedianMs=round(statistics.median(durations), 4))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=Path, required=True)
    parser.add_argument("--test", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=MODEL_PATH)
    args = parser.parse_args()
    train, test = read_examples(args.train), read_examples(args.test)
    if train.keys() & test.keys() or not test:
        parser.error("Provide a nonempty independent evaluation set")
    model = fit(train)
    report = evaluate(test, model)
    content = json.dumps(model, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=args.output.parent, delete=False) as out:
        out.write(content)
    temporary = Path(out.name)
    temporary.chmod(0o644)
    temporary.replace(args.output)
    print(json.dumps(dict(train=len(train), test=len(test), version=model["version"], **report), indent=2))
