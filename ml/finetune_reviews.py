"""Time-budgeted fine-tuning. Select weights on validation only."""
import argparse
import random
import time

import torch
from torch.nn import functional as F
from torch.nn.utils.rnn import pad_sequence

from ml.train_neural import HOME, OUT, atomic_save, batches, metrics, text_data
from ml.review_network import TextEncoder, words
from ml.review_nuances import LABELS, generate, materialize


def pack(batch):
    return pad_sequence([x for x, _, _ in batch], batch_first=True), torch.tensor([y for _, y, _ in batch])


@torch.inference_mode()
def evaluate(model, rows):
    model.eval()
    matrix = torch.zeros(6, 6, dtype=torch.long)
    for batch in batches(rows, 96):
        x, y = pack(batch)
        pred = model.sentiment(model(x)).argmax(1)
        matrix += (6 * y + pred).bincount(minlength=36).reshape(6, 6)
    return metrics(matrix.numpy())


def init(base, vocab):
    model = TextEncoder(len(vocab) + 2)
    weights = base["text"]
    with torch.no_grad():
        embedding = model.tokens.weight
        embedding[:len(weights["tokens.weight"])].copy_(weights["tokens.weight"])
        model.load_state_dict({**weights, "tokens.weight": embedding})
        old = model.sentiment
        model.sentiment = torch.nn.Linear(128, 6)
        for param, origin in zip(model.sentiment.parameters(), old.parameters()):
            param[:3].copy_(origin)
            param[3].copy_((origin[0] + origin[1]) / 2)
            param[4].copy_((origin[2] + origin[1]) / 2)
            param[5].copy_(origin.mean(0))
    return model


def run(minutes):
    OUT.mkdir(exist_ok=True, parents=True)
    start = time.monotonic()
    stop = start + minutes * 60
    torch.set_num_threads(5)
    torch.manual_seed(733)
    random.seed(733)
    path = HOME / "models/review-neural.pt"
    base = torch.load(path, weights_only=True, map_location="cpu")
    data, vocab = text_data(HOME / "raw")
    assert vocab == base["vocab"]
    for part in data:
        data[part] = [row for row in data[part] if row[1] >= 0]
    for parts, _ in generate("train", [], 17, 2000):
        for part in parts:
            for word in words(part):
                vocab.setdefault(word, len(vocab) + 2)
    valid = materialize(generate("validation", data["validation"], 1, 2000), vocab)
    held = {tuple(x.tolist()) for x, _, _ in valid + data["validation"] + data["test"]}
    original = [row for row in data["train"] if tuple(row[0].tolist()) not in held]
    report = dict(base=base["version"], labels=LABELS, original=len(original), validation=len(valid), history=[])
    best = -1
    trial = 0
    candidate = OUT / "nuance.best.pt"
    print("ready", len(original), len(valid), len(vocab), flush=True)
    while time.monotonic() < stop - 25:
        lr = [8e-5, 4e-5, 1.4e-4, 6e-5][trial % 4]
        model = init(base, vocab)
        optimizer = torch.optim.AdamW([
            dict(params=[v for k, v in model.named_parameters() if not k.startswith("sentiment.")]),
            dict(params=model.sentiment.parameters(), lr=5e-4)], lr=lr)
        stale = 0
        local = -1
        for epoch in range(7):
            seed = 7500 + trial * 100 + epoch
            extra = materialize(generate("train", original, seed, 16000), vocab)
            extra = [row for row in extra if tuple(row[0].tolist()) not in held]
            rows = original + extra
            model.train()
            print("trial", trial, "epoch", epoch, "extra", len(extra), flush=True)
            steps = 0
            for batch in batches(rows, 96, True):
                if time.monotonic() >= stop - 25:
                    break
                x, y = pack(batch)
                optimizer.zero_grad(set_to_none=True)
                loss = F.cross_entropy(model.sentiment(model(x)), y,
                                       weight=torch.tensor([1., 1., 1., 2., 2., 1.5]), label_smoothing=.03)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.)
                optimizer.step()
                steps += 1
                if steps % 250 == 0:
                    print("steps", steps, "elapsed", round(time.monotonic()-start), flush=True)
            if steps < 20:
                break
            result = evaluate(model, valid)
            general = evaluate(model, data["validation"])
            score = .6 * result["macroF1"] + .4 * general["macroF1"] * 2
            row = dict(trial=trial, lr=lr, epoch=epoch, extra=len(extra), steps=steps,
                       elapsed=round(time.monotonic()-start), semantic=result, original=general, score=score)
            report["history"].append(row)
            print("validation", row["elapsed"], score, result["f1"], general["f1"], flush=True)
            if score > best:
                best = score
                report["selected"] = len(report["history"]) - 1
                atomic_save(candidate, dict(weights=model.state_dict(), vocab=vocab, labels=LABELS, base=base["version"]))
            atomic_save(OUT / "nuance.json", report)
            stale = stale + 1 if score <= local else 0
            local = max(local, score)
            if stale >= 2 or time.monotonic() >= stop - 25:
                break
        trial += 1
    if best < 0:
        raise RuntimeError("Insufficient training time")
    model.load_state_dict(torch.load(candidate, weights_only=True)["weights"])
    report["originalTest"] = evaluate(model, data["test"])
    report["seconds"] = round(time.monotonic()-start)
    atomic_save(OUT / "nuance.json", report)
    print("complete", report["seconds"], best, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--minutes", type=float, default=55)
    run(parser.parse_args().minutes)
