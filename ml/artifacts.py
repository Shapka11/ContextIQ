import hashlib
import json
from pathlib import Path

import torch

from ml.models import AudioCNN, TextCNN, EMOTIONS, CATEGORIES, SCHEMA_VERSION

TEXT_EMOTION_FILES = ("text-emotion.pt", "text-linear.json", "text-linear.npz")


def tokens_for(tokenizer, text):
    ids = tokenizer.encode(text).ids[:256] or [1]
    return ids + [0] * (256 - len(ids))


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_bundle(directory):
    root = Path(directory)
    manifest = json.loads((root / "manifest.json").read_text())
    if manifest["schemaVersion"] != SCHEMA_VERSION or manifest["emotions"] != EMOTIONS or manifest["categories"] != CATEGORIES:
        raise ValueError("Incompatible ML artifact schema or labels")
    if not manifest.get("trained"):
        raise ValueError("Untrained artifacts cannot be served")
    for filename in ("text.pt", "audio.pt", "tokenizer.json") + (TEXT_EMOTION_FILES if "textEmotion" in manifest else ()):
        if digest(root / filename) != manifest["sha256"][filename]:
            raise ValueError(f"Artifact checksum mismatch: {filename}")
    from tokenizers import Tokenizer
    tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
    text = TextCNN(tokenizer.get_vocab_size(), manifest["themes"])
    audio = AudioCNN()
    text.load_state_dict(torch.load(root / "text.pt", map_location="cpu", weights_only=True))
    audio.load_state_dict(torch.load(root / "audio.pt", map_location="cpu", weights_only=True))
    return manifest, tokenizer, text.eval(), audio.eval()
