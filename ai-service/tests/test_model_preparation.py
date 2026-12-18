"""Model preparation must preserve a locally trained checkpoint."""
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace


def load_preparation():
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("prepare_review_models_test", root / "scripts/prepare_review_models.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_existing_neural_checkpoint_takes_priority(tmp_path, monkeypatch):
    preparation = load_preparation()
    monkeypatch.setattr(preparation, "ROOT", tmp_path)
    monkeypatch.setattr(preparation, "fetch", lambda *args: None)
    monkeypatch.setenv("ASR_MODEL", "base")
    local = tmp_path / ".local/ml/models/review-neural.pt"
    local.parent.mkdir(parents=True)
    local.write_bytes(b"existing-user-trained-checkpoint")
    bundled = tmp_path / "models/review-neural.pt"
    bundled.parent.mkdir()
    bundled.write_bytes(b"different-bundled-checkpoint")
    monkeypatch.setitem(sys.modules, "ml.review_network", SimpleNamespace(
        ReviewNetwork=lambda path: SimpleNamespace(version="reviews-neural-test")))
    preparation.prepare()
    assert local.read_bytes() == b"existing-user-trained-checkpoint"
    assert bundled.read_bytes() == b"different-bundled-checkpoint"
    assert (local.parent / "version.txt").read_text().strip() == "reviews-neural-test"
