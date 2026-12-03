"""Build a verified, portable weight bundle without user data."""
import hashlib
import io
import json
import tarfile

from restore_weights import FILES, ROOT, sha256, validate


def package():
    version = validate(ROOT)
    checksums = {name: sha256(ROOT / name) for name in sorted(FILES) if (ROOT / name).is_file()}
    target = ROOT / "contextiq-weights-2026-12-03.tar.gz"
    temporary = target.with_suffix(".gz.part")
    with tarfile.open(temporary, "w:gz", compresslevel=1) as archive:
        for name in checksums:
            archive.add(ROOT / name, arcname=name, recursive=False)
        raw = json.dumps(checksums, indent=2).encode()
        member = tarfile.TarInfo("WEIGHTS-SHA256.json")
        member.size = len(raw)
        archive.addfile(member, io.BytesIO(raw))
    temporary.replace(target)
    with target.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    target.with_suffix(".gz.sha256").write_text(checksum + "  " + target.name + "\n")
    print(target, version, target.stat().st_size, "bytes")


if __name__ == "__main__":
    package()
