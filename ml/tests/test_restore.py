import io
import json
import tarfile

import pytest

from scripts.restore_weights import MODEL_FILES, archive_checksums


def manifest_archive(files):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        raw = json.dumps({name: "0" * 64 for name in files}).encode()
        info = tarfile.TarInfo("WEIGHTS-SHA256.json")
        info.size = len(raw)
        archive.addfile(info, io.BytesIO(raw))
    stream.seek(0)
    return tarfile.open(fileobj=stream, mode="r")


@pytest.mark.parametrize("models", [
    {".local/asr/ggml-base.bin"},
    {".local/asr/ggml-small-q5_1.bin"},
    {".local/asr/ggml-base.bin", ".local/asr/ggml-small-q5_1.bin"},
])
def test_weight_manifest_supports_legacy_and_new_asr_bundles(models):
    with manifest_archive(MODEL_FILES | models) as archive:
        checksums, _ = archive_checksums(archive)
    assert set(checksums) == MODEL_FILES | models


@pytest.mark.parametrize("files", [MODEL_FILES, MODEL_FILES | {"../../outside"},
    MODEL_FILES | {".local/asr/ggml-base.bin", "personal.db"},
    {".local/asr/ggml-small-q5_1.bin"}])
def test_weight_manifest_rejects_missing_models_and_unexpected_files(files):
    with manifest_archive(files) as archive, pytest.raises(ValueError):
        archive_checksums(archive)
