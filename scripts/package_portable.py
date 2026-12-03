"""Package source + a recoverable weight archive, excluding secrets and training data."""
import hashlib
import os
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SKIP = {"node_modules", "bin", "obj", "dist", "__pycache__", ".pytest_cache", "test-results",
        "playwright-report", ".git", ".idea", ".venv", ".local", ".npm-cache"}


def allowed(path):
    if path.is_symlink() or not path.is_file():
        return False
    relative = path.relative_to(ROOT)
    if any(part in SKIP or part.startswith("bin\\") for part in relative.parts):
        return False
    if path.name.startswith(".env") and path.name != ".env.example":
        return False
    return not path.name.endswith((".pyc", ".db", ".db-shm", ".db-wal", ".sqlite", ".sqlite-shm", ".sqlite-wal",
                                   ".sqlite3", ".sqlite3-shm", ".sqlite3-wal", ".log", ".tmp"))


def package():
    weights = sorted(ROOT.glob("contextiq-weights-*.tar.gz"))
    if not weights:
        raise SystemExit("Сначала создайте архив contextiq-weights-*.tar.gz")
    target = ROOT / "contextiq-portable-2026-12-03.zip"
    paths = [ROOT / name for name in ("README.md", "Makefile", "docker-compose.yml", ".dockerignore", ".gitignore",
                                     ".env.example", "start.sh", "start.ps1", "start.cmd")]
    for folder in ("ai-service", "backend", "frontend", "ml", "asr", "scripts"):
        for directory, subdirectories, filenames in os.walk(ROOT / folder, followlinks=False):
            subdirectories[:] = [name for name in subdirectories if name not in SKIP and not name.startswith("bin\\")]
            paths.extend(Path(directory) / filename for filename in filenames if allowed(Path(directory) / filename))
    paths.append(weights[-1])
    temporary = target.with_suffix(".zip.part")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=4) as archive:
        for path in sorted(set(paths)):
            if allowed(path):
                archive.write(path, arcname="ContextIQ/" + path.relative_to(ROOT).as_posix(),
                              compress_type=zipfile.ZIP_STORED if path == weights[-1] else zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(temporary) as archive:
        assert archive.testzip() is None
        assert not any("/.local/" in name or "/node_modules/" in name or name.endswith("/.env") for name in archive.namelist())
    temporary.replace(target)
    with target.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    target.with_suffix(".zip.sha256").write_text(checksum + "  " + target.name + "\n")
    print(target, target.stat().st_size, "bytes", checksum)


if __name__ == "__main__":
    package()
