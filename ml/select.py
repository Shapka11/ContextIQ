"""Promote by validation only; never select using test scores."""
import json
import shutil

from ml.artifacts import digest
from ml.data import HOME


def select_text():
    current_sha = digest(HOME / "processed/text.jsonl")
    candidates = []
    for path in sorted((HOME / "runs").glob("text-*/manifest.json")):
        manifest = json.loads(path.read_text())
        report = manifest["tasks"].get("text", {})
        if report.get("datasetSha256") == current_sha:
            candidates.append((report["validationScore"], path, manifest))
    if not candidates:
        raise ValueError("No completed text experiments for the current dataset")
    score, source, winner = max(candidates, key=lambda candidate: candidate[0])
    target = HOME / "models"
    target.mkdir(parents=True, exist_ok=True)
    path = target / "manifest.json"
    manifest = json.loads(path.read_text()) if path.exists() else winner
    if "audio" in manifest.get("tasks", {}) and manifest["themes"] != winner["themes"]:
        raise ValueError("Incompatible label vocabulary")
    for filename in ("text.pt", "tokenizer.json"):
        if digest(source.parent / filename) != winner["sha256"][filename]:
            raise ValueError("Candidate checksum mismatch")
        shutil.copy2(source.parent / filename, target / filename)
        manifest["sha256"][filename] = winner["sha256"][filename]
    manifest["tasks"]["text"] = winner["tasks"]["text"]
    manifest["trained"] = "audio" in manifest["tasks"]
    manifest["version"] = "local-" + manifest["sha256"]["text.pt"][:12]
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    result = {"selected": str(source.parent), "validationScore": score,
              "candidates": {str(p.parent): s for s, p, _ in candidates}}
    (target / "text-selection.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


def select_audio():
    current_sha = digest(HOME / "processed/audio.jsonl")
    candidates = []
    for path in sorted((HOME / "runs").glob("audio-*/manifest.json")):
        manifest = json.loads(path.read_text())
        report = manifest["tasks"].get("audio", {})
        if report.get("datasetSha256") == current_sha:
            candidates.append((report["validationScore"], path, manifest))
    if not candidates:
        raise ValueError("No completed audio experiments for the current dataset")
    score, source, winner = max(candidates, key=lambda candidate: candidate[0])
    target = HOME / "models"
    path = target / "manifest.json"
    manifest = json.loads(path.read_text())
    if digest(source.parent / "audio.pt") != winner["sha256"]["audio.pt"]:
        raise ValueError("Audio checkpoint checksum mismatch")
    shutil.copy2(source.parent / "audio.pt", target / "audio.pt")
    manifest["sha256"]["audio.pt"] = winner["sha256"]["audio.pt"]
    manifest["tasks"]["audio"] = winner["tasks"]["audio"]
    manifest["audioNormalization"] = winner["audioNormalization"]
    manifest["trained"] = "text" in manifest["tasks"]
    manifest["version"] = "local-" + manifest["sha256"]["text.pt"][:8] + "-" + manifest["sha256"]["audio.pt"][:8]
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    result = {"selected": str(source.parent), "validationScore": score,
              "candidates": {str(p.parent): s for s, p, _ in candidates}}
    (target / "audio-selection.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
