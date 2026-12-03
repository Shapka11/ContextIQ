import json
import threading
import zipfile

import numpy as np
import pytest
import torch

from ml.data import cedr_rows, context_rows
from ml.features import logmel, resample
from ml.models import TextCNN
from ml.train import loss_for


def test_cedr_keeps_only_unambiguous_four_classes(tmp_path):
    path = tmp_path / "cedr.zip"
    examples = [{"text": str(i), "labels": value} for i, value in enumerate([[], [0], [1], [4], [2], [3], [0, 1]])]
    with zipfile.ZipFile(path, "w") as archive:
        for part in ("train", "test"):
            archive.writestr(f"main/{part}.jsonl", "\n".join(json.dumps(r) for r in examples))
    rows = list(cedr_rows(path))
    assert {r["emotion"] for r in rows} == {0, 1, 2, 3}
    assert len(rows) == 8
    assert all(r["split"] == "test" for r in rows[4:])


def test_agent_data_has_2000_unique_rows_and_no_family_leakage():
    rows = list(context_rows())
    assert len(rows) == len({r["text"] for r in rows}) == 2000
    groups = {}
    for row in rows:
        assert not set(row["wanted"]) & set(row["excluded"])
        assert row["provenance"] == "agent_template"
        groups.setdefault(row["group"], set()).add(row["split"])
    assert all(len(splits) == 1 for splits in groups.values())


def test_padding_does_not_change_text_prediction():
    torch.manual_seed(42)
    model = TextCNN(30, ["relax"]).eval()
    with torch.inference_mode():
        a = model(torch.tensor([[2, 3, 4] + [0] * 13]))
        b = model(torch.tensor([[2, 3, 4] + [0] * 29]))
    for name in a:
        torch.testing.assert_close(a[name], b[name])


def test_absent_labels_do_not_train_intent_heads():
    model = TextCNN(10, ["relax"])
    labels = {"emotion": torch.tensor([0]), "wanted": torch.full((1, 4), -1.),
              "excluded": torch.full((1, 4), -1.), "themes": torch.full((1, 1), -1.)}
    loss_for(model(torch.tensor([[2, 3, 0]])), labels, torch.ones(4)).backward()
    assert model.heads["emotion"].weight.grad.abs().sum() > 0
    assert model.heads["wanted"].weight.grad.abs().sum() == 0


def test_logmel_is_finite_for_silence_and_rate_conversion():
    values = resample(np.zeros((8000, 2)), 8000)
    assert len(values) == 16000
    features = logmel(values)
    assert features.shape[0] == 64
    assert np.isfinite(features).all()


def test_local_mode_never_falls_back_when_artifacts_are_missing(tmp_path):
    from app.config import Settings
    from app.main import create_app
    with pytest.raises(FileNotFoundError):
        create_app(Settings(emotion_mode="local", models_dir=str(tmp_path)))


def test_explicit_state_overrides_voice_and_fatigue_only_changes_energy():
    from app.schemas import AnalyzeRequest
    from app.services.local import LocalModels
    local = object.__new__(LocalModels)
    local.lock = threading.Lock()
    local.manifest = {"version": "test-fixture"}
    result = local.analyze(AnalyzeRequest(state="happy", voice_probabilities=[0., 1., 0., 0.]))
    assert result.mood == "happy" and result.distributions["voice"] == [0., 1., 0., 0.]
    result = local.analyze(AnalyzeRequest(state="tired", voice_probabilities=[0., 0., 1., 0.]))
    assert result.mood == "angry" and result.energy == .2


def test_wanted_and_excluded_categories_filter_candidates():
    from app.schemas import MoodAnalysis, RankRequest, CatalogItem
    from app.services.recommender import rank_candidates
    analysis = MoodAnalysis(mood="sad", energy=.3, valence=-.5, themes=[], confidence=.8,
                            wanted_categories=["movie", "music"], excluded_categories=["music"])
    candidates = [CatalogItem(id=c, title=c, category=c, tags=[], moods=["happy"], energy=.5)
                  for c in ("movie", "music", "book", "activity")]
    result = rank_candidates(RankRequest(analysis=analysis, candidates=candidates, goal="change"))
    assert [r.id for r in result] == ["movie"]
    assert result[0].components.mood_match == 1


@pytest.mark.parametrize("text,wanted,excluded", [
    ("Грустно, хочу комедию", ["movie"], []),
    ("Не хочу фильмы, хочу музыку", ["music"], ["movie"]),
    ("Не хочу фильмы хочу музыку", ["music"], ["movie"]),
    ("Книги не предлагай. Хочу погулять", ["activity"], ["book"]),
    ("Я устал", [], []),
    ("Я смотрел фильм", [], []),
    ("Посоветуй романтическое кино", ["movie"], []),
])
def test_explicit_constraints_preserve_request(text, wanted, excluded):
    from app.services.constraints import explicit_categories
    actual_wanted, actual_excluded, _ = explicit_categories(text)
    assert actual_wanted == wanted
    assert actual_excluded == excluded


def test_silent_voice_does_not_call_asr_or_invent_emotion():
    import asyncio
    from app.schemas import AudioFeatures
    from app.services.local import LocalModels
    local = object.__new__(LocalModels)
    local.manifest = {"version": "test-fixture"}
    features = AudioFeatures(duration_seconds=1, sample_rate=16000, rms=0, peak_amplitude=0,
                             dominant_frequency_hz=0, spectral_centroid_hz=0)
    local.asr_version = "whisper-base"
    result = asyncio.run(local.voice(np.zeros(16000), 16000, features))
    assert result["status"] == "insufficient_data"
    assert result["transcript"] == "" and result["probabilities"] is None
