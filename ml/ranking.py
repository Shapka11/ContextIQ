"""Snapshot-only learning to rank. Unrated impressions are never negative examples."""
import hashlib
import json
import sqlite3
import subprocess
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from torch.nn import functional as F

from ml.artifacts import digest
from ml.data import HOME, group_split, write_rows
from ml.models import CATEGORIES, EMOTIONS, RankMLP
from ml.train import seed_all
from ml.rank_features import features


def export_feedback(connection=None):
    if connection is None:
        query = '''SELECT json_build_object('user', r."UserId"::text, 'group', r."MoodEntryId"::text,
            'snapshot', r."SnapshotJson"::json, 'rating', f."Rating", 'ratedAt', f."CreatedAt"::text,
            'createdAt', r."SnapshotJson"::json ->> 'createdAt')
            FROM "Recommendations" r JOIN "Feedbacks" f ON f."RecommendationId" = r."Id"
            AND f."UserId" = r."UserId" WHERE r."DisplayedAt" IS NOT NULL AND r."SnapshotJson" NOT IN ('', '{}')'''
        result = subprocess.run(["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "contextiq", "-d", "contextiq", "-At", "-c", query],
                                capture_output=True, text=True, encoding="utf-8", check=True)
        rows = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
        for row in rows:
            row["user"] = hashlib.sha256(row["user"].encode()).hexdigest()
        write_rows(HOME / "processed/feedback.jsonl", rows)
        print("Exported explicitly rated Docker snapshots:", len(rows))
        return
    query = '''SELECT r."UserId", r."MoodEntryId", r."SnapshotJson", f."Rating", f."CreatedAt"
               FROM "Recommendations" r JOIN "Feedbacks" f ON f."RecommendationId" = r."Id"
               AND f."UserId" = r."UserId" WHERE r."DisplayedAt" IS NOT NULL AND r."SnapshotJson" NOT IN ('', '{}') '''
    if connection.startswith("postgresql://"):
        import psycopg
        db = psycopg.connect(connection, options="-c default_transaction_read_only=on")
    else:
        db = sqlite3.connect(f"file:{Path(connection).resolve()}?mode=ro", uri=True)
    rows = []
    with db:
        for user, group, snapshot, rating, rated_at in db.execute(query):
            data = json.loads(snapshot)
            rows.append(dict(user=hashlib.sha256(str(user).encode()).hexdigest(), group=str(group),
                             snapshot=data, rating=int(rating), ratedAt=str(rated_at), createdAt=data["createdAt"]))
    db.close()
    path = HOME / "processed/feedback.jsonl"
    write_rows(path, rows)
    print("Exported explicitly rated snapshots:", len(rows), flush=True)


def ndcg(rows, scores):
    groups = defaultdict(list)
    for row, score in zip(rows, scores):
        groups[row["group"]].append((float(score), int(row["rating"] == 1)))
    values = []
    for group in groups.values():
        if len(group) < 2 or len({r for _, r in group}) < 2:
            continue
        relevance = np.array([r for _, r in sorted(group, reverse=True)[:5]])
        ideal = np.array(sorted([r for _, r in group], reverse=True)[:5])
        discounts = np.log2(np.arange(2, 2 + len(relevance)))
        values.append(float((relevance / discounts).sum() / (ideal / discounts).sum()))
    return (float(np.mean(values)) if values else None), len(values)


def train_ranker():
    seed_all()
    path = HOME / "processed/feedback.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    report = {"enabled": False, "count": len(rows), "users": len({r["user"] for r in rows}),
              "notice": "Offline evaluation covers explicitly rated impressions only; presentation bias remains."}
    if len(rows) < 1000 or report["users"] < 50 or {r["rating"] for r in rows} != {-1, 1}:
        report["reason"] = "Need >=1000 explicit ratings from >=50 users and both rating classes"
    else:
        times = sorted(r["ratedAt"] for r in rows)
        cutoff = times[int(.8 * len(times))]
        partitions = {
            "train": [r for r in rows if group_split(r["user"]) == "train" and r["ratedAt"] < cutoff],
            "validation": [r for r in rows if group_split(r["user"]) == "validation" and r["ratedAt"] < cutoff],
            "test": [r for r in rows if group_split(r["user"]) == "test" and r["createdAt"] >= cutoff]}
        if any(len(part) < 20 or len({r["rating"] for r in part}) < 2 for part in partitions.values()):
            report["reason"] = "Insufficient independent user/time holdout; formula stays active"
        else:
            tensors = {p: (torch.tensor([features(r["snapshot"]) for r in rs], dtype=torch.float32),
                            torch.tensor([float(r["rating"] == 1) for r in rs])) for p, rs in partitions.items()}
            model, best, best_loss, stale = RankMLP(), None, float("inf"), 0
            optimizer = torch.optim.AdamW(model.parameters(), lr=.001)
            for _ in range(100):
                model.train()
                x, y = tensors["train"]
                for indices in torch.randperm(len(x)).split(32):
                    optimizer.zero_grad()
                    loss = F.binary_cross_entropy_with_logits(model(x[indices]), y[indices])
                    loss.backward()
                    optimizer.step()
                model.eval()
                with torch.inference_mode():
                    value = F.binary_cross_entropy_with_logits(model(tensors["validation"][0]), tensors["validation"][1]).item()
                if value < best_loss:
                    best_loss, stale = value, 0
                    best = {k: v.clone() for k, v in model.state_dict().items()}
                else:
                    stale += 1
                if stale == 5:
                    break
            model.load_state_dict(best)
            with torch.inference_mode():
                scores = torch.sigmoid(model(tensors["test"][0])).tolist()
            learned, groups = ndcg(partitions["test"], scores)
            baseline, _ = ndcg(partitions["test"], [r["snapshot"]["baselineScore"] for r in partitions["test"]])
            report.update(ndcg5=learned, baselineNdcg5=baseline, evaluableQueries=groups,
                          enabled=groups >= 20 and learned is not None and learned > baseline + .01,
                          datasetSha256=digest(path))
            model_path = HOME / "models/rank.pt"
            model_path.parent.mkdir(parents=True, exist_ok=True)
            torch.save(model.state_dict(), model_path)
            report["sha256"] = digest(model_path)
    report_path = HOME / "models/rank-report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


def load_ranker(directory):
    path = Path(directory)
    report = json.loads((path / "rank-report.json").read_text())
    if not report["enabled"] or digest(path / "rank.pt") != report.get("sha256"):
        raise ValueError("Ranker did not pass independent NDCG@5 gate or checksum validation")
    model = RankMLP()
    model.load_state_dict(torch.load(path / "rank.pt", map_location="cpu", weights_only=True))
    return model.eval()
