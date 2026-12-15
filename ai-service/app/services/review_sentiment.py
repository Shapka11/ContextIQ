"""Portable inference for the Russian review TF-IDF classifier."""
import json
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

MODEL_PATH = Path(__file__).resolve().parents[2] / "data/review-sentiment.json"


def features(text):
    words = re.findall(r"[а-яa-z]+", text.casefold().replace("ё", "е"))
    counts = Counter()
    for word in words:
        padded = " " + word + " "
        counts.update(padded[i:i + 3] for i in range(len(padded) - 2))
        counts["=" + word] += 1
    counts.update(":" + a + "/" + b for a, b in zip(words, words[1:]))
    return counts


@lru_cache(maxsize=1)
def load_model():
    return json.loads(MODEL_PATH.read_text(encoding="utf-8"))


def predict_sentiment(text, model=None):
    if model is None:
        model = load_model()
    scores = list(model["intercept"])
    norm2 = 0.0
    contributions = [0.0] * len(scores)
    for term, count in features(text).items():
        row = model["terms"].get(term)
        if row is None:
            continue
        weight = (1 + math.log(count)) * row[0]
        norm2 += weight * weight
        for i, coefficient in enumerate(row[1:]):
            contributions[i] += weight * coefficient
    if not norm2:
        return None
    scores = [bias + value / math.sqrt(norm2) for bias, value in zip(scores, contributions)]
    return model["classes"][max(range(len(scores)), key=scores.__getitem__)]
