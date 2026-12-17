"""Install public offline voice assets, or restore an existing ContextIQ bundle."""
import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ml.asr import DEFAULT_MODEL, MODELS

VOICE_REV = "52586b0c182322c67953e601e384a339c54afa3c"
VOICE_BASE = f"https://huggingface.co/rudger1234/Emotion-recognition-model/resolve/{VOICE_REV}/"
VOICE_SHA = "474d8fc45fa9e3c612b9ffffb28136d9d5f1bfb955711d4c8329b5105803d41c"
PUBLIC_VERSION = "reviews-public-" + VOICE_REV[:7]


def valid(path, expected):
    if not path.is_file():
        return False
    if expected:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest() == expected
    try:
        return isinstance(json.loads(path.read_text(encoding="utf-8")), dict)
    except (UnicodeError, ValueError):
        return False


def fetch(url, path, expected=None):
    if valid(path, expected):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
    try:
        print("Загрузка", path.name, flush=True)
        with urlopen(url, timeout=120) as response, temporary.open("wb") as out:
            shutil.copyfileobj(response, out, length=1024 * 1024)
        if not valid(temporary, expected):
            raise ValueError(f"Invalid download: {path.name}")
        temporary.chmod(0o644)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def prepare(archive=None, force=False):
    models = ROOT / ".local/ml/models"
    neural = models / "review-neural.pt"
    bundled = ROOT / "models/review-neural.pt"
    if archive or force or (not bundled.exists() and not neural.exists() and (models / "manifest.json").exists()):
        from scripts.restore_weights import restore
        return restore(archive, force)
    if bundled.is_file():
        models.mkdir(parents=True, exist_ok=True)
        with bundled.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if not valid(neural, digest):
            from ml.review_network import ReviewNetwork
            if ReviewNetwork(bundled).spectrum is None:
                raise ValueError("В модели отсутствует спектр эмоций")
            with tempfile.TemporaryDirectory(dir=models) as tmp:
                staged = Path(tmp) / neural.name
                shutil.copyfile(bundled, staged)
                if neural.exists():
                    with neural.open("rb") as stream:
                        old = hashlib.file_digest(stream, "sha256").hexdigest()
                    backup = models / f"review-neural-{old}.pt"
                    if not backup.exists():
                        shutil.copyfile(neural, backup)
                staged.replace(neural)
    asr = ROOT / ".local/asr"
    choice = os.environ.get("ASR_MODEL", "auto")
    if choice == "auto":
        choice = "base" if (asr / MODELS["base"]["file"]).exists() and not (asr / MODELS[DEFAULT_MODEL]["file"]).exists() else DEFAULT_MODEL
    weights = MODELS[choice]
    fetch("https://huggingface.co/ggerganov/whisper.cpp/resolve/main/" + weights["file"],
          asr / weights["file"], weights["sha256"])
    if neural.is_file():
        from ml.review_network import ReviewNetwork
        version = ReviewNetwork(neural).version
        (models / "version.txt").write_text(version + "\n")
        return
    voice = models / PUBLIC_VERSION
    for name in ("config.json", "preprocessor_config.json", "model.safetensors"):
        fetch(VOICE_BASE + name, voice / name, VOICE_SHA if name.endswith(".safetensors") else None)
    (models / "version.txt").write_text(PUBLIC_VERSION + "\n")
    print("Локальные модели голоса готовы:", PUBLIC_VERSION)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    try:
        prepare(args.archive, args.force)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"Не удалось подготовить модели: {exc}\n")
