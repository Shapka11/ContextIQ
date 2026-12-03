"""Safe inference for the locally trained character TF-IDF + CNN ensemble."""
import json
import re
from collections import Counter
from pathlib import Path

import numpy as np
import torch
from scipy.special import softmax

from ml.models import TextEmotionCNN


def char_wb_ngrams(text):
    tokens = []
    text = re.sub(r"\s\s+", " ", text.lower())
    for word in text.split():
        word = " " + word + " "
        for n in range(3, 6):
            offset = 0
            tokens.append(word[:n])
            while offset + n < len(word):
                offset += 1
                tokens.append(word[offset:offset+n])
            if offset == 0:
                break
    return tokens


def mixed_ngrams(text):
    tokens = ["c:" + token for token in char_wb_ngrams(text)]
    words = re.findall(r"(?u)\b\w\w+\b", text.lower())
    for n in (1,2,3):
        for start in range(len(words)-n+1):
            tokens.extend(["w:" + " ".join(words[start:start+n])] * 2)
    return tokens


def char_wb_features(text, vocabulary, idf, mixed=False):
    counts = Counter(mixed_ngrams(text) if mixed else char_wb_ngrams(text))
    indices, values = [], []
    for token, count in counts.items():
        if token in vocabulary:
            index = vocabulary[token]
            indices.append(index)
            values.append(count * idf[index])
    values = np.asarray(values, dtype=np.float64)
    values /= max(float(np.linalg.norm(values)), 1e-12)
    return indices, values


class TextEmotionEnsemble:
    def __init__(self, root, manifest, vocab_size):
        root = Path(root)
        self.settings = manifest["textEmotion"]
        self.cnn = TextEmotionCNN(vocab_size, manifest["themes"])
        self.cnn.load_state_dict(torch.load(root / "text-emotion.pt", map_location="cpu", weights_only=True))
        self.cnn.eval()
        config = json.loads((root / "text-linear.json").read_text())
        self.vocabulary = config["vocabulary"]
        self.mixed = config.get("analyzer") == "mixed"
        with np.load(root / "text-linear.npz", allow_pickle=False) as weights:
            self.idf = weights["idf"].copy()
            self.coef = weights["coef"].copy()
            self.intercept = weights["intercept"].copy()

    def predict(self, text, tokens):
        indices, values = char_wb_features(text, self.vocabulary, self.idf, self.mixed)
        linear = softmax((self.coef[:, indices] @ values + self.intercept) / self.settings["linearTemperature"])
        cnn = torch.softmax(self.cnn(tokens)[0] / self.settings["cnnTemperature"], 0).numpy()
        weight = self.settings["cnnWeight"]
        combined = weight * cnn + (1 - weight) * linear
        return softmax((np.log(combined.clip(1e-12)) + np.array(self.settings.get("classBias", [0.,0.,0.,0.]))) /
                       self.settings.get("finalTemperature", 1.))
