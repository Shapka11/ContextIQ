import json
import time

import numpy as np
import pytest
import torch

from ml import train_neural as trainer
from ml.review_network import (EMOTIONS, SENTIMENTS, TextEncoder, VoiceEncoder,
                               GatedFusion, ReviewNetwork, acoustic_frames, encode)


def test_padding_and_windows():
    torch.set_num_threads(2)
    x = encode("тест " * 300, {"тест": 2})
    assert len(x) == 256
    frames = acoustic_frames(np.zeros(16000))
    assert frames.shape == (24, 32) and frames.isfinite().all()
    with torch.inference_mode():
        audio = VoiceEncoder().eval()
        text = TextEncoder(3).eval()
        torch.testing.assert_close(text(torch.tensor([[2]])), text(torch.tensor([[2, 0, 0]])))
        first = audio(frames[None], torch.tensor([24]))
        padded = torch.randn(2, 33, 32)
        padded[0, :24] = frames
        both = audio(padded, torch.tensor([24, 33]))
        torch.testing.assert_close(first[0], both[0], atol=1e-5, rtol=1e-4)


def test_deadline_and_resume(tmp_path, monkeypatch):
    monkeypatch.setattr(trainer, "OUT", tmp_path)
    rows = [(torch.rand(128), i, torch.rand(128)) for i in range(4)]
    data = {part: rows for part in trainer.SPLITS}

    def run(limit, epochs, resume):
        trainer.train("fusion", GatedFusion(), data, "cpu", limit, epochs, 4, 4, {}, resume)

    with pytest.raises(TimeoutError):
        run(time.monotonic() - 1, 1, False)
    assert not list(tmp_path.iterdir())
    run(time.monotonic() + 60, 1, False)
    run(time.monotonic() + 60, 2, True)
    report = json.loads((tmp_path / "fusion.json").read_text())
    assert [r["epoch"] for r in report["history"]] == [1, 2]
    assert report["stop"] == "epochs"
    assert report["test"][0]["count"] == 4


def test_bundle(tmp_path):
    path = tmp_path / "model.pt"
    trainer.atomic_save(path, dict(version="test", vocab={"тест": 2}, text=TextEncoder(3).state_dict(),
                                  audio=VoiceEncoder().state_dict(), fusion=GatedFusion().state_dict()))
    model = ReviewNetwork(path)
    for parts in (None, [np.ones(16000), np.ones(8000)]):
        tone, emotion = model.predict("тест", parts)
        assert tone in SENTIMENTS and emotion in EMOTIONS


def test_six_class_model_keeps_original_emotion(tmp_path):
    from ml.review_nuances import LABELS
    path = tmp_path / "model.pt"
    base = dict(version="test", vocab={"тест": 2}, text=TextEncoder(3).state_dict(),
                audio=VoiceEncoder().state_dict(), fusion=GatedFusion().state_dict())
    trainer.atomic_save(path, base)
    old = ReviewNetwork(path)
    model = TextEncoder(3)
    model.sentiment = torch.nn.Linear(128, 6)
    with torch.no_grad():
        model.sentiment.weight.zero_()
        model.sentiment.bias.zero_()
        model.sentiment.bias[4] = 10
    base["nuance"] = dict(weights=model.state_dict(), labels=LABELS, vocab=base["vocab"])
    trainer.atomic_save(path, base)
    new = ReviewNetwork(path)
    for parts in (None, [np.ones(16000)]):
        assert new.predict("тест", parts) == ("mostly_positive", old.predict("тест", parts)[1])
