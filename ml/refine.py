"""Refine emotion branches using validation only; keep existing intent models."""
import copy
import json
import re
import time

import numpy as np
import torch
from scipy.optimize import minimize_scalar
from scipy.special import softmax
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, log_loss
from torch.utils.data import TensorDataset

from ml.artifacts import digest, load_bundle, tokens_for
from ml.data import HOME
from ml.domain_emotions import contrastive_rows
from ml.text_emotion import mixed_ngrams
from ml.models import TextEmotionCNN
from ml.train import fit, metrics, predict, read_rows, seed_all


def calibrated_temperature(logits, labels):
    return float(minimize_scalar(lambda value: log_loss(labels, softmax(logits / value, axis=1), labels=[0,1,2,3]),
                                 bounds=(.1, 30), method="bounded").x)


def uncertainty_threshold(probabilities, labels, target_accuracy=.8):
    confidence = probabilities.max(1)
    correct = probabilities.argmax(1) == labels
    for threshold in np.arange(.5, .96, .05):
        keep = confidence >= threshold
        if keep.sum() >= 20 and correct[keep].mean() >= target_accuracy:
            return round(float(threshold), 2)
    return .95


def weak_context_labels(rows):
    """Labels derived only from agent-authored train text; never human truth."""
    cues = [r"\b(?:радуюсь|радостно|хорошее настроение)\b", r"\bгрустно\b", r"\b(?:злюсь|раздражён)\b"]
    for row in rows:
        if row["source"] != "contextiq" or row["split"] != "train":
            continue
        text = row["text"].lower()
        emotions = [i for i, pattern in enumerate(cues) if re.search(pattern, text)]
        if len(emotions) > 1 or re.search(r"устал|нет сил|отдохнуть|сменить настроение", text):
            continue
        yield {**row, "emotion": emotions[0] if emotions else 3, "labelProvenance": "agent-derived"}


def refine_text(minutes=6, linear_analyzer="char_wb", contrastive_weight=1., output_name="emotion-refinement"):
    root = HOME / "models"
    manifest, tokenizer, original, _ = load_bundle(root)
    rows = read_rows("text")
    public = {p: [r for r in rows if r["source"] == "cedr" and r["split"] == p] for p in ("train", "validation", "test")}
    training = public["train"] + list(weak_context_labels(rows)) + list(contrastive_rows())
    validation = public["validation"]
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    output = HOME / "runs" / output_name
    output.mkdir(parents=True, exist_ok=True)
    (output / "training-labels.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in training))
    def dataset(rs):
        return TensorDataset(torch.tensor([tokens_for(tokenizer, r["text"]) for r in rs]),
                             torch.tensor([r["emotion"] for r in rs]))
    train, valid = dataset(training), dataset(validation)
    vectorizer = (TfidfVectorizer(analyzer=mixed_ngrams,max_features=40000) if linear_analyzer=="mixed" else
                  TfidfVectorizer(analyzer="char_wb",ngram_range=(3,5),max_features=30000))
    linear = LogisticRegression(max_iter=500, class_weight="balanced")
    linear.fit(vectorizer.fit_transform([r["text"] for r in training]), [r["emotion"] for r in training],
               sample_weight=np.array([contrastive_weight if r["source"]=="contextiq_contrastive" else 1. for r in training]))
    labels = np.array([r["emotion"] for r in validation])
    linear_logits = linear.decision_function(vectorizer.transform([r["text"] for r in validation]))
    lt = calibrated_temperature(linear_logits, labels)
    lp = softmax(linear_logits / lt, axis=1)
    counts = np.bincount([r["emotion"] for r in training], minlength=4)
    weights = torch.tensor(counts.sum() / (4 * counts), dtype=torch.float32)
    started = time.monotonic()
    candidates = []
    # Existing encoder is a reference, not silently selected by a user example.
    reference = TextEmotionCNN(tokenizer.get_vocab_size(), manifest["themes"])
    reference.load_state_dict(original.state_dict())
    reference_logits, _ = predict(reference, valid, "cpu", 64)
    reference_temp = calibrated_temperature(reference_logits, labels)
    original_reference = metrics(reference_logits, labels)
    for seed, lr in ((17,.001), (71,.0003)):
        seed_all(seed)
        model = TextEmotionCNN(tokenizer.get_vocab_size(), manifest["themes"])
        model = fit(model, train, valid, device, 30, 64, weights,
                    seconds=max(1, minutes*60/2), learning_rate=lr, patience=5,
                    checkpoint=output / f"emotion-{seed}.pt")
        logits, _ = predict(model, valid, device, 64)
        temp = calibrated_temperature(logits, labels)
        cp = softmax(logits / temp, axis=1)
        for weight in (0., .25, .5, .75, 1.):
            probabilities = weight * cp + (1-weight) * lp
            score = f1_score(labels, probabilities.argmax(1), labels=[0,1,2,3], average="macro", zero_division=0)
            candidates.append((score, seed, weight, temp, copy.deepcopy(model.cpu().state_dict()), probabilities))
        print("completed", seed, "validation", metrics(logits, labels)["macroF1"], "temperature", temp, flush=True)
    score, seed, weight, temp, state, vp = max(candidates, key=lambda c: (c[0], -c[2]))
    if score <= original_reference["macroF1"]:
        raise ValueError("No validation improvement; installed models were not changed")
    report = {"selectionSplit":"validation", "publicTrain":len(public["train"]), "agentDerivedTrain":len(training)-len(public["train"]),
              "originalValidation":original_reference, "originalCalibratedTemperature":reference_temp,
              "selected":{"seed":seed,"cnnWeight":weight,"cnnTemperature":temp,"linearTemperature":lt,"validationMacroF1":score},
              "candidates":[{"macroF1":c[0],"seed":c[1],"cnnWeight":c[2]} for c in candidates],
              "trainingSeconds":time.monotonic()-started,"linearAnalyzer":linear_analyzer,"contrastiveLinearSampleWeight":contrastive_weight}
    model = TextEmotionCNN(tokenizer.get_vocab_size(), manifest["themes"])
    model.load_state_dict(state); model.eval()
    test = public["test"]
    test_logits, truth = predict(model, dataset(test), "cpu", 64)
    linear_test = linear.decision_function(vectorizer.transform([r["text"] for r in test]))
    combined = weight*softmax(test_logits/temp,axis=1)+(1-weight)*softmax(linear_test/lt,axis=1)
    report["test"] = metrics(np.log(combined.clip(1e-12)), truth)
    report["test"]["nll"] = log_loss(truth, combined, labels=[0,1,2,3])
    report["selected"]["uncertaintyThreshold"] = uncertainty_threshold(vp, labels)
    torch.save(state, output / "text-emotion.pt")
    np.savez_compressed(output / "text-linear.npz", idf=vectorizer.idf_, coef=linear.coef_, intercept=linear.intercept_)
    (output / "text-linear.json").write_text(json.dumps({"analyzer":linear_analyzer,"vocabulary":{k:int(v) for k,v in vectorizer.vocabulary_.items()}}, ensure_ascii=False))
    (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({k:v for k,v in report.items() if k not in ("candidates",)},ensure_ascii=False,indent=2),flush=True)
    return report


if __name__ == "__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--minutes",type=float,default=6)
    parser.add_argument("--linear-analyzer",choices=["char_wb","mixed"],default="char_wb")
    parser.add_argument("--contrastive-weight",type=float,default=1.)
    parser.add_argument("--output-name",default="emotion-refinement")
    args=parser.parse_args()
    refine_text(args.minutes,args.linear_analyzer,args.contrastive_weight,args.output_name)
