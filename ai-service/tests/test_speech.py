import asyncio
import io
import threading
import wave
from types import SimpleNamespace

import httpx
import numpy as np
import pytest
import torch

from app.schemas import AudioFeatures
from app.services.local import LocalModels
from ml.asr import select_model


def test_auto_asr_keeps_legacy_bundles_and_never_ignores_explicit_selection(tmp_path):
    (tmp_path / "ggml-base.bin").touch()
    assert select_model(tmp_path) == "base"
    with pytest.raises(FileNotFoundError):
        select_model(tmp_path, "small-q5_1")
    (tmp_path / "ggml-small-q5_1.bin").touch()
    assert select_model(tmp_path) == "small-q5_1"
    assert select_model(tmp_path, "base") == "base"
    with pytest.raises(ValueError):
        select_model(tmp_path, "invented")


@pytest.mark.parametrize("model", ["base", "small-q5_1"])
@pytest.mark.parametrize("amplitude", [.1, .001])
def test_voice_sends_correct_pcm_and_isolates_each_russian_transcription(monkeypatch, model, amplitude):
    captured = {}

    class Client:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, url, *, files, data):
            captured.update(url=url, files=files, data=data)
            return httpx.Response(200, json={"text": "Хочу посмотреть комедию."}, request=httpx.Request("POST", url))

    monkeypatch.setattr("app.services.speech.httpx.AsyncClient", Client)
    local = object.__new__(LocalModels)
    local.settings = SimpleNamespace(asr_base_url="http://asr:8080/")
    local.asr_version = "whisper-" + model
    local.manifest = {"version": "fixture", "audioNormalization": {"mean": 0, "std": 1},
                      "tasks": {"audio": {"temperature": 1}}}
    local.lock = threading.Lock()
    local.audio = lambda features: torch.zeros((1, 4))
    rate = 48000
    samples = amplitude * np.sin(2 * np.pi * 440 * np.arange(rate) / rate)
    features = AudioFeatures(duration_seconds=1, sample_rate=rate, rms=.07, peak_amplitude=.1,
                             dominant_frequency_hz=440, spectral_centroid_hz=440)
    result = asyncio.run(local.voice(samples, rate, features))
    assert result["status"] == "ok"
    assert result["transcript"] == "Хочу посмотреть комедию."
    assert result["asrVersion"] == "whisper-" + model
    assert sum(result["probabilities"]) == pytest.approx(1)
    assert captured["data"]["language"] == "ru"
    assert captured["data"]["no_context"] == "true"
    assert captured["url"] == "http://asr:8080/inference"
    if model == "small-q5_1":
        assert captured["data"]["beam_size"] == "5"
        assert captured["data"]["temperature_inc"] == "0"
    with wave.open(io.BytesIO(captured["files"]["file"][1])) as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes()) == (16000, 1, 2, 16000)
        values = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
        assert np.max(np.abs(values)) >= amplitude * 32767
        if amplitude == .001:
            assert np.max(np.abs(values)) > 300
    assert result["features"] == features.model_dump(by_alias=True)
