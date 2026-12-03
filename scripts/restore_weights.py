"""Restore an explicitly allowed weight bundle. Runs inside the AI Docker image."""
import argparse
import hashlib
import json
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FILES = {".local/ml/models/text.pt", ".local/ml/models/audio.pt", ".local/ml/models/tokenizer.json",
         ".local/ml/models/manifest.json", ".local/asr/ggml-base.bin"}
ASR_SHA256 = "60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe"


def sha256(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def validate(root):
    from ml.artifacts import load_bundle
    manifest, _, _, _ = load_bundle(root / ".local/ml/models")
    if sha256(root / ".local/asr/ggml-base.bin") != ASR_SHA256:
        raise ValueError("Неверная контрольная сумма Whisper base")
    return manifest["version"]


def write_version(version):
    (ROOT / ".local/ml/models/version.txt").write_text(version + "\n")


def restore(archive_path=None, force=False):
    if not force:
        try:
            version = validate(ROOT)
            write_version(version)
            print("Готовые веса уже проверены:", version)
            return version
        except (OSError, ValueError, KeyError, RuntimeError, json.JSONDecodeError):
            pass
    if not archive_path or not Path(archive_path).is_file():
        raise ValueError("Нет готовых весов. Положите contextiq-weights-*.tar.gz рядом со start.sh или передайте путь к архиву.")
    (ROOT / ".local").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="restore-", dir=ROOT / ".local") as staging:
        temporary = Path(staging)
        with tarfile.open(archive_path, "r:gz") as archive:
            members = {m.name: m for m in archive.getmembers()}
            checksums_member = members.get("WEIGHTS-SHA256.json")
            if checksums_member is None or not checksums_member.isfile() or checksums_member.size > 65536:
                raise ValueError("В архиве нет корректного манифеста контрольных сумм")
            checksums = json.load(archive.extractfile(checksums_member))
            if set(checksums) != FILES:
                raise ValueError("Неожиданный состав архива весов")
            for name in sorted(FILES):
                member = members.get(name)
                if member is None or not member.isfile() or member.size > 300 * 1024 * 1024:
                    raise ValueError("Недопустимый файл весов: " + name)
                target = temporary / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as source, target.open("wb") as destination:
                    shutil.copyfileobj(source, destination)
                if sha256(target) != checksums[name]:
                    raise ValueError("Повреждён файл: " + name)
        version = validate(temporary)
        # Validate everything before changing installed weights; promote manifest last.
        for name in sorted(FILES - {".local/ml/models/manifest.json"}) + [".local/ml/models/manifest.json"]:
            target = ROOT / name
            target.parent.mkdir(parents=True, exist_ok=True)
            (temporary / name).replace(target)
        write_version(version)
        print("Веса восстановлены и проверены:", version)
        return version


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    try:
        restore(args.archive, args.force)
    except (OSError, ValueError, KeyError, RuntimeError, tarfile.TarError) as error:
        print("Восстановление не выполнено:", error, file=sys.stderr)
        sys.exit(1)
