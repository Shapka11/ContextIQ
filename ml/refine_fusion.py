"""Refine the four-way acoustic/text fusion on speaker-disjoint Dusha data."""
import random
import time

import torch
from torch.nn import functional as F
from ml.train_neural import HOME, OUT, atomic_save, batches, evaluate, paired_data, step, voice_data
from ml.review_network import ReviewNetwork


def run():
    torch.set_num_threads(3)
    random.seed(52)
    torch.manual_seed(52)
    deadline = time.monotonic() + 3600
    net = ReviewNetwork(HOME / "models/review-neural.pt")
    rows = voice_data(HOME / "processed/audio.jsonl", deadline)
    pairs = paired_data(rows, net.text, net.audio, net.vocab, "cpu", deadline)
    del rows
    model = net.fusion
    opt = torch.optim.AdamW(model.parameters(), lr=5e-5)
    counts = torch.bincount(torch.tensor([r[1] for r in pairs["train"]]))
    weights = (counts.sum()/counts.float()).sqrt()
    report = dict(parent=net.version, counts=counts.tolist(), history=[])
    best = -1
    for epoch in range(13):
        if epoch:
            model.train()
            for batch in batches(pairs["train"], 128, True):
                scores, target = step("fusion", model, batch, "cpu")[0]
                opt.zero_grad(set_to_none=True)
                F.cross_entropy(scores, target, weight=weights, label_smoothing=.02).backward()
                opt.step()
        metric = evaluate("fusion", model, pairs["validation"], 128, "cpu", deadline)[0]
        report["history"].append(metric)
        print(epoch, metric["macroF1"], metric["accuracy"], flush=True)
        if metric["macroF1"] > best:
            report["selected"] = epoch
            best = metric["macroF1"]
            atomic_save(OUT/"fusion-v2.pt", model.state_dict())
        if epoch - report["selected"] >= 4:
            break
    model.load_state_dict(torch.load(OUT/"fusion-v2.pt", weights_only=True))
    report["test"] = evaluate("fusion", model, pairs["test"], 128, "cpu", deadline)[0]
    atomic_save(OUT/"fusion-v2.json", report)


if __name__ == "__main__":
    run()
