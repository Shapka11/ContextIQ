import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.schemas import MoodAnalysis
from app.services.emotion import EmotionUnavailable


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Settings(emotion_mode="demo", models_dir=str(tmp_path)))) as connection:
        yield connection


def test_health_and_openapi(client):
    assert client.get("/health").json()["textAnalysisMode"] == "demo"
    schema = client.get("/openapi.json").json()
    assert set(schema["components"]["schemas"]["AudioFeatures"]["properties"]) == {
        "durationSeconds", "sampleRate", "rms", "peakAmplitude", "dominantFrequencyHz", "spectralCentroidHz"}


def test_analyze_endpoint_and_stability(client):
    payload = {"text":"Я устал, хочу отдохнуть под Человека-паука", "emoji":"😴"}
    response = client.post("/internal/analyze", json=payload)
    assert response.status_code == 200
    assert response.headers["X-Analysis-Mode"] == "demo"
    assert MoodAnalysis.model_validate(response.json()).mood == "stressed"
    assert response.json() == client.post("/internal/analyze", json=payload).json()


@pytest.mark.parametrize("body", [{}, {"text":""}, {"text":"a"*8001}, {"text":"hello", "unknown":1}])
def test_analyze_invalid_json(client, body):
    assert client.post("/internal/analyze", json=body).status_code == 422


def test_audio_endpoint(client, sine, make_wav):
    pcm = np.rint(sine(440, amplitude=0.5) * 32767).astype(np.int16)
    response = client.post("/internal/audio-features", files={"file": ("tone.wav", make_wav(pcm), "audio/wav")})
    assert response.status_code == 200
    assert response.json()["dominantFrequencyHz"] == 440
    assert response.json()["rms"] == pytest.approx(0.5 / np.sqrt(2), abs=5e-5)


def test_silence_endpoint(client, make_wav):
    response = client.post("/internal/audio-features", files={"file": ("silence.wav", make_wav(np.zeros(10, dtype=np.int16)), "audio/wav")})
    assert response.status_code == 200
    assert response.json()["rms"] == response.json()["spectralCentroidHz"] == 0


def test_invalid_audio_endpoint(client):
    assert client.post("/internal/audio-features", files={"file": ("bad.wav", b"broken", "audio/wav")}).status_code == 422
    assert client.post("/internal/audio-features").status_code == 422


def test_upload_size_limit():
    with TestClient(create_app(Settings(emotion_mode="demo", max_audio_bytes=16))) as connection:
        assert connection.post("/internal/audio-features", files={"file": ("big.wav", b"a" * 17)}).status_code == 413


def test_rank_endpoint(client, catalog):
    analysis = client.post("/internal/analyze", json={"text":"Я устал, хочу отдохнуть"}).json()
    body = {"analysis":analysis, "preferences":{"categories":["music"], "tags":["relax"]}, "candidates":catalog}
    response = client.post("/internal/rank", json=body)
    assert response.status_code == 200
    assert len(response.json()) == len(catalog)
    assert "moodMatch" in response.json()[0]["components"]
    assert response.json() == client.post("/internal/rank", json=body).json()
    body["analysis"]["energy"] = 10
    assert client.post("/internal/rank", json=body).status_code == 422


def test_provider_error_is_502_and_safe(client, monkeypatch):
    async def fail(request):
        raise EmotionUnavailable("Sensitive provider details")
    monkeypatch.setattr(client.app.state.analyzer, "analyze", fail)
    response = client.post("/internal/analyze", json={"text":"test"})
    assert response.status_code == 502
    assert "Sensitive" not in response.text


def test_review_text_and_invalid_inputs(client):
    response = client.post("/internal/reviews/text", json={"text": " Дважды списали оплату "})
    assert response.status_code == 200
    assert response.json() == {
        "evidence": [{"category": "problem", "quote": "Дважды списали оплату"}],
        "text": "Дважды списали оплату", "sentiment": "negative", "kinds": ["complaint"],
        "priority": "high", "priorityReason": "Повторное списание денег", "emotion": None,
        "modelVersion": response.json()["modelVersion"],
    }
    assert response.json()["modelVersion"].startswith("review-tfidf-")
    for invalid in (" ", "x" * 8001):
        assert client.post("/internal/reviews/text", json={"text": invalid}).status_code == 422


def test_voice_review_passes_transcript_and_acoustic_probabilities_to_model(client, make_wav, monkeypatch):
    class StubModels:
        async def voice(self, samples, rate, features):
            return {"status": "ok", "transcript": "Добавьте поиск", "probabilities": [0.1, 0.1, 0.7, 0.1]}

        def analyze(self, request):
            assert request.text == "Добавьте поиск"
            assert request.voice_probabilities == [0.1, 0.1, 0.7, 0.1]
            return MoodAnalysis(mood="angry", energy=.8, valence=-.6, themes=[], confidence=.7)

    monkeypatch.setattr(client.app.state.analyzer, "local", StubModels())
    response = client.post("/internal/reviews/voice", files={
        "file": ("sample.wav", make_wav(np.ones(1600, dtype=np.int16)), "audio/wav")})
    assert response.status_code == 200
    result = response.json()
    assert result["text"] == "Добавьте поиск" and result["emotion"] == "angry"
    assert result["priority"] == "normal" and result["kinds"] == ["suggestion"]


def test_neural_review_routes(tmp_path, make_wav, monkeypatch):
    import torch
    from app.services import neural_reviews
    from ml.review_network import TextEncoder, VoiceEncoder, GatedFusion

    async def transcript(samples, base_url, version):
        return "Добавьте поиск"

    monkeypatch.setattr(neural_reviews, "transcribe", transcript)
    torch.save(dict(version="reviews-neural-test", vocab={}, text=TextEncoder(2).state_dict(),
                    audio=VoiceEncoder().state_dict(), fusion=GatedFusion().state_dict()),
               tmp_path / "review-neural.pt")
    (tmp_path / "ggml-base.bin").touch()
    settings = Settings(emotion_mode="demo", models_dir=str(tmp_path), asr_models_dir=str(tmp_path))
    with TestClient(create_app(settings)) as connection:
        response = connection.post("/internal/reviews/text", json={"text": "Дважды списали оплату"})
        assert response.json()["priority"] == "high"
        assert response.json()["modelVersion"] == "reviews-neural-test"
        wav = make_wav((1000 * np.sin(.1 * np.arange(16000))).astype(np.int16))
        voice = connection.post("/internal/reviews/voice", files={"file": ("sample.wav", wav, "audio/wav")})
        assert voice.json()["kinds"] == ["suggestion"]
        assert voice.json()["modelVersion"] == "reviews-neural-test"
        assert voice.json()["emotion"] in ("happy", "angry", "neutral", "sad")
