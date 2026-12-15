"""Time-limited training on RuReviews, CEDR and paired Dusha recordings."""
import argparse
import csv
import hashlib
import json
import random
import re
import tempfile
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from torch.nn import functional as F
from torch.nn.utils.rnn import pad_sequence

from ml.data import HOME, ROOT, cedr_rows, group_split
from ml.features import resample, WINDOW
from ml.review_network import TextEncoder, VoiceEncoder, GatedFusion, acoustic_frames, encode, vocabulary, SENTIMENTS, EMOTIONS

OUT = ROOT / ".local/neural"
SPLITS = ("train", "validation", "test")


def atomic_save(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        if path.suffix == ".json":
            stream.write(json.dumps(value, ensure_ascii=False, indent=2).encode())
        else:
            torch.save(value, stream)
    if path.name == "review-neural.pt":
        Path(stream.name).chmod(0o644)
    Path(stream.name).replace(path)


def key(text):
    return re.sub(r"\W+", " ", text.casefold().replace("ё", "е")).strip()


def text_data(raw):
    reviews = {}
    with (raw / "reviews.tsv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            text = row["review"]
            group = key(text)
            label = "neutral" if row["sentiment"] == "neautral" else row["sentiment"]
            if group and label in SENTIMENTS:
                reviews.setdefault(group, (text, SENTIMENTS.index(label)))
    if len(reviews) < 80000:
        raise ValueError(f"RuReviews appears incomplete ({len(reviews)} unique texts)")
    emotions = list(cedr_rows(raw / "cedr.zip"))
    # Assign identical normalized strings to the same split, preserving the CEDR test.
    fixed = {key(r["text"]): r["split"] for r in emotions}
    fixed.update({key(r["text"]): "test" for r in emotions if r["split"] == "test"})
    rows = {p: [] for p in SPLITS}
    for group, (text, label) in reviews.items():
        rows[fixed.get(group, group_split(group))].append((text, label, -1))
    for row in emotions:
        rows[fixed[key(row["text"])]].append((row["text"], -1, row["emotion"]))
    vocab = vocabulary(t for t, _, _ in rows["train"])
    data = {part: [(encode(t, vocab), s, e) for t, s, e in values] for part, values in rows.items()}
    return data, vocab


def batches(rows, size, shuffle=False):
    indices = sorted(range(len(rows)), key=lambda i: len(rows[i][0]))
    if shuffle:
        # Shuffle nearby lengths while limiting the cost of padded batches.
        for start in range(0, len(indices), size * 6):
            block = indices[start:start + size * 6]
            random.shuffle(block)
            indices[start:start + len(block)] = block
    chunks = [indices[i:i + size] for i in range(0, len(indices), size)]
    if shuffle:
        random.shuffle(chunks)
    for indices in chunks:
        yield [rows[i] for i in indices]


def step(task, model, batch, device):
    x, first, second = zip(*batch)
    if task == "text":
        z = model(pad_sequence(x, batch_first=True).to(device))
        return [(model.sentiment(z), torch.tensor(first, device=device)),
                (model.emotion(z), torch.tensor(second, device=device))]
    if task == "audio":
        lengths = torch.tensor([len(row) for row in x])
        z = model(pad_sequence(x, batch_first=True).to(device), lengths)
        logits = model.emotion(z)
    else:
        logits = model(torch.stack(x).to(device), torch.stack(second).to(device))
    return [(logits, torch.tensor(first, device=device))]


def metrics(matrix):
    diagonal = matrix.diagonal()
    precision = diagonal / matrix.sum(0).clip(min=1)
    recall = diagonal / matrix.sum(1).clip(min=1)
    f1 = 2 * diagonal / (matrix.sum(0) + matrix.sum(1)).clip(min=1)
    return dict(count=int(matrix.sum()), accuracy=float(diagonal.sum() / matrix.sum().clip(min=1)),
                macroF1=float(f1.mean()), precision=precision.tolist(), recall=recall.tolist(),
                f1=f1.tolist(), confusion=matrix.tolist())


@torch.inference_mode()
def evaluate(task, model, rows, batch_size, device, deadline):
    model.eval()
    matrices = [np.zeros((n, n), dtype=int) for n in ([3, 4] if task == "text" else [4])]
    for batch in batches(rows, batch_size):
        check_time(deadline)
        for matrix, (logits, truth) in zip(matrices, step(task, model, batch, device)):
            valid = truth >= 0
            np.add.at(matrix, (truth[valid].cpu().numpy(), logits[valid].argmax(1).cpu().numpy()), 1)
    return [metrics(m) for m in matrices]


def check_time(deadline):
    if time.monotonic() >= deadline:
        raise TimeoutError("Stage time budget exhausted")


def train(task, model, data, device, deadline, epochs, batch_size, patience, metadata, resume):
    path = OUT / (task + ".best.pt")
    latest = OUT / (task + ".last.pt")
    check_time(deadline)
    model.to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=.0003 if task == "text" else .001)
    history, best, stale = [], -1., 0
    if resume and latest.is_file():
        if not path.is_file():
            raise ValueError(f"Missing best checkpoint for {task}")
        state = torch.load(latest, map_location="cpu", weights_only=True)
        if state["meta"] != metadata:
            raise ValueError("Training data changed. Start a fresh run.")
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        history, best, stale = state["history"], state["best"], state["stale"]
        random.setstate(state["random"])
        torch.set_rng_state(state["rng"])
    if any(not data.get(part) for part in SPLITS):
        raise ValueError(f"{task}: empty training, validation or test split")
    report = {"task": task, "size": {k: len(v) for k, v in data.items()}, "history": history,
              "epochsLimit": epochs, "patience": patience, "device": device}
    start = time.monotonic()
    stop = deadline - min(600, max(0, deadline - start) * .1)
    weights = []
    for index, n in enumerate([3, 4] if task == "text" else [4], start=1):
        counts = torch.bincount(torch.tensor([r[index] for r in data["train"] if r[index] >= 0]), minlength=n)
        if counts.min() == 0:
            raise ValueError(f"Missing labels in {task}: {counts}")
        weights.append((counts.sum() / (n * counts)).sqrt().to(device))
    print(task, report["size"], "max epochs", epochs, flush=True)
    try:
        for epoch in range(len(history) + 1, epochs + 1):
            if stale >= patience:
                break
            model.train()
            total, count = 0., 0
            epoch_start = time.monotonic()
            for batch in batches(data["train"], batch_size, True):
                check_time(stop)
                optimizer.zero_grad(set_to_none=True)
                output = step(task, model, batch, device)
                loss = sum(F.cross_entropy(logits, y, weight=w, ignore_index=-1)
                           for (logits, y), w in zip(output, weights) if (y >= 0).any())
                if not torch.isfinite(loss):
                    raise ValueError("Non-finite training loss")
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.)
                optimizer.step()
                total += loss.item()
                count += 1
            scores = evaluate(task, model, data["validation"], batch_size, device, stop)
            score = sum(s["macroF1"] for s in scores) / len(scores)
            record = dict(epoch=epoch, loss=total / count, validation=scores, score=score,
                          seconds=round(time.monotonic() - epoch_start, 2))
            history.append(record)
            print(task, epoch, round(total / count, 4), [round(s["macroF1"], 4) for s in scores],
                  record["seconds"], "seconds", flush=True)
            if score > best:
                best, stale = score, 0
                atomic_save(path, dict(model=model.state_dict(), meta=metadata, epoch=epoch))
            else:
                stale += 1
            atomic_save(latest, dict(model=model.state_dict(), meta=metadata, optimizer=optimizer.state_dict(),
                                     history=history, best=best, stale=stale, random=random.getstate(),
                                     rng=torch.get_rng_state()))
            atomic_save(OUT / (task + ".json"), report)
        report["stop"] = "early_stopping" if stale >= patience else "epochs"
    except TimeoutError:
        report["stop"] = "time"
    if not history:
        raise TimeoutError(f"{task}: no validated epoch within the budget")
    state = torch.load(path, map_location=device, weights_only=True)
    if state["meta"] != metadata:
        raise ValueError(f"Incompatible best checkpoint for {task}")
    model.load_state_dict(state["model"])
    report["bestEpoch"] = state["epoch"]
    report["test"] = evaluate(task, model, data["test"], batch_size, device, deadline)
    report["seconds"] = round(time.monotonic() - start, 2)
    atomic_save(OUT / (task + ".json"), report)
    print(task, "best epoch", state["epoch"], "test F1", [s["macroF1"] for s in report["test"]], flush=True)
    return model.eval()


def fingerprint(paths):
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.read_bytes())
    return digest.hexdigest()


def train_text(args, deadline):
    raw = HOME / "raw"
    data, vocab = text_data(raw)
    metadata = dict(vocab=vocab, sha=fingerprint([raw / "reviews.tsv", raw / "cedr.zip"]))
    return train("text", TextEncoder(len(vocab) + 2), data, args.device, deadline,
                 args.text_epochs, 64, 5, metadata, args.resume), vocab


def voice_data(path, deadline):
    rows = {p: [] for p in SPLITS}
    speakers = {}
    seen = set()
    for index, line in enumerate(path.read_text().splitlines()):
        if index % 2000 == 0:
            print("Extracting features", index, flush=True)
        check_time(deadline)
        row = json.loads(line)
        split, speaker = row["split"], row["speaker"]
        if not speaker or speakers.setdefault(speaker, split) != split or row["id"] in seen:
            raise ValueError("Missing or overlapping speakers or duplicate recording")
        seen.add(row["id"])
        samples, rate = sf.read(ROOT / row["path"], dtype="float32")
        x = resample(samples, rate)
        start = max(0, (len(x) - WINDOW) // 2)
        frames = acoustic_frames(x[start:start + WINDOW])
        rows[split].append((frames, row["emotion"], row["transcript"].strip()))
    return rows


@torch.no_grad()
def paired_data(data, text, voice, vocab, device, deadline):
    pairs = {p: [] for p in SPLITS}
    for split, rows in data.items():
        for batch in batches([r for r in rows if r[2]], 64):
            check_time(deadline)
            x, labels, transcripts = zip(*batch)
            tokens = [encode(t, vocab) for t in transcripts]
            t = text(pad_sequence(tokens, batch_first=True).to(device))
            a = voice(pad_sequence(x, batch_first=True).to(device), torch.tensor(list(map(len, x))))
            pairs[split].extend(zip(t.cpu(), labels, a.cpu()))
        if not pairs[split]:
            raise ValueError(f"No paired examples for {split}")
    return pairs


def train_voice(args, deadline):
    source = HOME / "processed/audio.jsonl"
    device = args.device
    text_path = OUT / "text.best.pt"
    state = torch.load(text_path, map_location="cpu", weights_only=True)
    vocab = state["meta"]["vocab"]
    text = TextEncoder(len(vocab) + 2)
    text.load_state_dict(state["model"])
    text.to(device).eval()
    audio_stop = time.monotonic() + .85 * (deadline - time.monotonic())
    data = voice_data(source, audio_stop)
    check_time(audio_stop)
    voice = VoiceEncoder()
    frames = torch.cat([x for x, _, _ in data["train"]])
    voice.mean.copy_(frames.mean(0))
    voice.std.copy_(frames.std(0).clamp_min(1e-5))
    del frames
    meta = dict(sha=fingerprint([source]), features="mfcc32-40ms-v1")
    train("audio", voice, data, device, audio_stop, args.audio_epochs, 64, 5, meta, args.resume)
    pairs = paired_data(data, text, voice, vocab, device, deadline)
    dependencies = fingerprint([text_path, OUT / "audio.best.pt"])
    fusion = train("fusion", GatedFusion(), pairs, device, deadline, args.fusion_epochs,
                   128, 4, dict(encoders=dependencies), args.resume)
    check_time(deadline)
    target = HOME / "models/review-neural.pt"
    target.parent.mkdir(exist_ok=True, parents=True)
    version = "reviews-neural-" + fingerprint([text_path, OUT / "audio.best.pt", OUT / "fusion.best.pt"])[:12]
    atomic_save(target, dict(version=version, vocab=vocab, text=text.cpu().state_dict(),
                             audio=voice.cpu().state_dict(), fusion=fusion.cpu().state_dict()))
    print("Saved", version, target, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=["all", "text", "voice"], default="all")
    parser.add_argument("--minutes", type=float, default=480)
    parser.add_argument("--text-epochs", type=int, default=16)
    parser.add_argument("--audio-epochs", type=int, default=24)
    parser.add_argument("--fusion-epochs", type=int, default=15)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--device", choices=["cpu", "mps"], default="cpu")
    args = parser.parse_args()
    if not 0 < args.minutes <= 480 or min(args.text_epochs, args.audio_epochs, args.fusion_epochs) < 1:
        parser.error("Use positive limits and at most 480 minutes")
    start = time.monotonic()
    deadline = start + args.minutes * 60
    OUT.mkdir(exist_ok=True, parents=True)
    torch.manual_seed(42)
    random.seed(42)
    torch.set_num_threads(4)
    if args.task in ("all", "text"):
        train_text(args, start + args.minutes * 60 * (.45 if args.task == "all" else 1))
    if args.task in ("all", "voice"):
        train_voice(args, deadline)


if __name__ == "__main__":
    main()
