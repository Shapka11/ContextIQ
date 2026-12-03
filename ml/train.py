import copy
import json
import random
import time
import os
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from tokenizers import Tokenizer, models, normalizers, pre_tokenizers, trainers
from torch.nn import functional as F
from torch.utils.data import DataLoader, Dataset

from ml.artifacts import digest, tokens_for
from ml.data import HOME, ROOT
from ml.features import logmel, resample, WINDOW
from ml.models import AudioCNN, TextCNN, EMOTIONS, CATEGORIES, SCHEMA_VERSION


def read_rows(name):
    return [json.loads(line) for line in (HOME / f"processed/{name}.jsonl").read_text().splitlines()]


def seed_all(seed=42, threads=6):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.set_num_threads(threads)


class TextData(Dataset):
    def __init__(self, rows, tokenizer, themes):
        self.rows = rows
        self.tokens = torch.tensor([tokens_for(tokenizer, r["text"]) for r in rows], dtype=torch.long)
        self.themes = themes

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        row = self.rows[i]
        labels = {"emotion": torch.tensor(row.get("emotion", -1), dtype=torch.long)}
        for name, vocabulary in (("wanted", CATEGORIES), ("excluded", CATEGORIES), ("themes", self.themes)):
            labels[name] = torch.tensor([float(v in row[name]) if name in row else -1. for v in vocabulary])
        return self.tokens[i], labels


class AudioData(Dataset):
    def __init__(self, rows, mean=0., std=1.):
        self.rows, self.mean, self.std = rows, mean, std

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        row = self.rows[i]
        cache = HOME / "features" / (row["id"] + ".npy")
        if cache.exists():
            mel = np.load(cache)
        else:
            samples, rate = sf.read(ROOT / row["path"], dtype="float32")
            samples = resample(samples, rate)
            # Fixed central crop keeps training/evaluation reproducible; serving uses all windows.
            start = max(0, (len(samples) - WINDOW) // 2)
            mel = logmel(samples[start:start + WINDOW])
            cache.parent.mkdir(parents=True, exist_ok=True)
            temporary = cache.with_suffix(f".{os.getpid()}.tmp")
            with temporary.open("wb") as stream:
                np.save(stream, mel)
            temporary.replace(cache)
        return torch.tensor((mel - self.mean) / self.std).unsqueeze(0), torch.tensor(row["emotion"])


def loss_for(outputs, labels, weights, positive_weights=None):
    if not isinstance(outputs, dict):
        return F.cross_entropy(outputs, labels, weight=weights)
    loss = sum(value.sum() * 0 for value in outputs.values())
    mask = labels["emotion"] >= 0
    if mask.any():
        loss = loss + F.cross_entropy(outputs["emotion"][mask], labels["emotion"][mask], weight=weights)
    for name in ("wanted", "excluded", "themes"):
        mask = labels[name] >= 0
        if mask.any():
            losses = F.binary_cross_entropy_with_logits(outputs[name], labels[name].clamp_min(0), reduction="none",
                pos_weight=positive_weights[name] if positive_weights else None)
            loss = loss + losses[mask].mean()
    return loss


def predict(model, dataset, device, batch=32):
    model.eval()
    predictions, labels = [], []
    with torch.inference_mode():
        for x, y in DataLoader(dataset, batch_size=batch):
            out = model(x.to(device))
            if isinstance(out, dict):
                out, y = out["emotion"], y["emotion"]
            predictions.extend(out.cpu().tolist())
            labels.extend(y.tolist())
    return np.asarray(predictions), np.asarray(labels)


def metrics(logits, labels, temperature=1.):
    mask = labels >= 0
    labels = labels[mask]
    if not len(labels):
        return {"count": 0}
    result = np.argmax(logits[mask] / temperature, axis=1)
    return {"count": len(labels), "macroF1": f1_score(labels, result, labels=list(range(4)), average="macro", zero_division=0),
            "confusionMatrix": confusion_matrix(labels, result, labels=list(range(4))).tolist(),
            "classes": classification_report(labels, result, labels=list(range(4)), target_names=EMOTIONS,
                                             output_dict=True, zero_division=0)}


def selection_score(model, dataset, device, batch):
    if not isinstance(dataset, TextData):
        return metrics(*predict(model, dataset, device, batch))["macroF1"]
    model.eval()
    predictions, labels = {}, {}
    with torch.inference_mode():
        for x, y in DataLoader(dataset, batch_size=batch):
            out = model(x.to(device))
            for name in out:
                predictions.setdefault(name, []).append(out[name].cpu().numpy())
                labels.setdefault(name, []).append(y[name].numpy())
    scores = {}
    for name in predictions:
        logits, truth = np.concatenate(predictions[name]), np.concatenate(labels[name])
        if name == "emotion":
            scores[name] = metrics(logits, truth)["macroF1"]
        else:
            mask = np.all(truth >= 0, axis=1)
            scores[name] = f1_score(truth[mask], logits[mask] >= 0, average="macro", zero_division=0)
    return sum(scores[k] * w for k, w in {"emotion": .5, "wanted": .2, "excluded": .15, "themes": .15}.items())


def fit(model, train, validation, device, epochs, batch, weights, seconds=None, learning_rate=.001, patience=5, checkpoint=None):
    best_score, best, stale = -1., None, 0
    optimizer = torch.optim.AdamW(model.parameters(), lr=learning_rate)
    model.to(device)
    started = time.monotonic()
    positive_weights = None
    if isinstance(train, TextData):
        positive_weights = {}
        for name, vocabulary in (("wanted", CATEGORIES), ("excluded", CATEGORIES), ("themes", train.themes)):
            rows = [r for r in train.rows if name in r]
            counts = np.array([sum(v in r[name] for r in rows) for v in vocabulary])
            positive_weights[name] = torch.tensor(np.clip((len(rows) - counts) / np.maximum(counts, 1), 1, 15), dtype=torch.float32, device=device)
    for epoch in range(epochs):
        model.train()
        total = 0.
        for x, y in DataLoader(train, batch_size=batch, shuffle=True):
            y = {k: v.to(device) for k, v in y.items()} if isinstance(y, dict) else y.to(device)
            optimizer.zero_grad(set_to_none=True)
            loss = loss_for(model(x.to(device)), y, weights.to(device), positive_weights)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5.)
            optimizer.step()
            total += loss.item()
            if seconds and time.monotonic() - started >= seconds:
                break
        score = selection_score(model, validation, device, batch)
        print(f"epoch={epoch + 1} loss={total:.3f} validation_selection_score={score:.4f}", flush=True)
        if score > best_score:
            best_score, stale = score, 0
            best = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            if checkpoint:
                torch.save(best, checkpoint)
        else:
            stale += 1
        if stale >= patience or (seconds and time.monotonic() - started >= seconds):
            break
    model.load_state_dict(best)
    return model


def train(task="all", epochs=40, batch=32, device=None, minutes=60, output=None, seed=42, learning_rate=.001, threads=6, patience=5):
    seed_all(seed, threads)
    device = device or ("mps" if torch.backends.mps.is_available() else "cpu")
    out = Path(output) if output else HOME / "models"
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = out / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {
        "schemaVersion": SCHEMA_VERSION, "emotions": EMOTIONS, "categories": CATEGORIES,
        "seed": seed, "trained": False, "sha256": {}, "tasks": {}}
    catalog = json.loads((ROOT / "ai-service/data/catalog.json").read_text(encoding="utf-8-sig"))
    themes = sorted({t for i in catalog for t in i["tags"]})
    manifest["themes"] = themes
    deadline = time.monotonic() + minutes * 60
    for current in (["text", "audio"] if task == "all" else [task]):
        started = time.monotonic()
        rows = read_rows(current)
        partitions = {p: [r for r in rows if r["split"] == p] for p in ("train", "validation", "test")}
        if not all(partitions.values()):
            raise ValueError("Each task needs train, validation and test data")
        if current == "text":
            tokenizer = Tokenizer(models.BPE(unk_token="[UNK]"))
            tokenizer.normalizer = normalizers.Sequence([normalizers.NFKC(), normalizers.Lowercase()])
            tokenizer.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
            tokenizer.train_from_iterator((r["text"] for r in partitions["train"]),
                                           trainers.BpeTrainer(vocab_size=8000, special_tokens=["[PAD]", "[UNK]"],
                                                               initial_alphabet=pre_tokenizers.ByteLevel.alphabet()))
            tokenizer.save(str(out / "tokenizer.json"))
            datasets = {p: TextData(rs, tokenizer, themes) for p, rs in partitions.items()}
            model = TextCNN(tokenizer.get_vocab_size(), themes)
        else:
            # Statistics from training examples only; equal contribution per sample.
            moments = []
            for x, _ in AudioData(partitions["train"]):
                moments.append((float(x.mean()), float((x * x).mean())))
            mean = float(np.mean([a for a, _ in moments]))
            std = max(.01, float(np.sqrt(max(0, np.mean([b for _, b in moments]) - mean ** 2))))
            manifest["audioNormalization"] = {"mean": mean, "std": std}
            datasets = {p: AudioData(rs, mean, std) for p, rs in partitions.items()}
            model = AudioCNN()
        counts = np.bincount([r["emotion"] for r in partitions["train"] if "emotion" in r], minlength=4)
        if np.any(counts == 0):
            raise ValueError(f"Missing training emotion classes: {counts}")
        weights = torch.tensor(counts.sum() / (4 * counts), dtype=torch.float32)
        initial = copy.deepcopy(model.state_dict())
        while True:
            try:
                model = fit(model, datasets["train"], datasets["validation"], device, epochs, batch, weights,
                            seconds=max(1, deadline - time.monotonic()), learning_rate=learning_rate, patience=patience,
                            checkpoint=out / f"{current}.best.pt")
                break
            except RuntimeError as exc:
                if "out of memory" not in str(exc).lower() or batch <= 1:
                    raise
                batch //= 2
                model.cpu().load_state_dict(initial)
                if device == "mps":
                    torch.mps.empty_cache()
                print("Retrying with batch size", batch, flush=True)
        validation_logits, validation_labels = predict(model, datasets["validation"], device, batch)
        valid = validation_labels >= 0
        temperature = min((.5, .75, 1., 1.5, 2., 3.), key=lambda t: F.cross_entropy(
            torch.tensor(validation_logits[valid] / t), torch.tensor(validation_labels[valid])).item())
        report = metrics(*predict(model, datasets["test"], device, batch), temperature)
        report.update(seconds=time.monotonic() - started, device=device,
                      datasetSha256=digest(HOME / f"processed/{current}.jsonl"), epochsLimit=epochs,
                      temperature=temperature, uncertaintyThreshold=.5, batchSize=batch)
        report["validationScore"] = selection_score(model, datasets["validation"], device, batch)
        report.update(seed=seed, learningRate=learning_rate)
        if current == "text":
            thresholds = {}
            head_logits, head_labels = {}, {}
            with torch.inference_mode():
                for x, y in DataLoader(datasets["validation"], batch_size=batch):
                    outputs = model(x.to(device))
                    for name in ("wanted", "excluded", "themes"):
                        head_logits.setdefault(name, []).append(torch.sigmoid(outputs[name]).cpu().numpy())
                        head_labels.setdefault(name, []).append(y[name].numpy())
            for name in head_logits:
                scores, truth = np.concatenate(head_logits[name]), np.concatenate(head_labels[name])
                mask = np.all(truth >= 0, axis=1)
                thresholds[name] = [max((.3, .4, .5, .6, .7, .8, .9), key=lambda t:
                    f1_score(truth[mask, i], scores[mask, i] >= t, zero_division=0)) if truth[mask, i].sum() else .9
                    for i in range(truth.shape[1])]
            report["thresholds"] = thresholds
        torch.save({k: v.cpu() for k, v in model.state_dict().items()}, out / f"{current}.pt")
        manifest["tasks"][current] = report
        manifest["sha256"][f"{current}.pt"] = digest(out / f"{current}.pt")
        if current == "text":
            manifest["sha256"]["tokenizer.json"] = digest(out / "tokenizer.json")
        manifest["trained"] = all(k in manifest["tasks"] for k in ("text", "audio"))
        manifest["version"] = "local-" + digest(out / f"{current}.pt")[:12]
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
        print(current, report, flush=True)
