from app.services.neural_analysis import analyze_network
from pathlib import Path

import numpy as np

from app.services.speech import transcribe
from ml.asr import select_model
from ml.features import resample, windows
from ml.review_network import ReviewNetwork


class NeuralReviews:
    def __init__(self, settings):
        self.settings = settings
        self.network = ReviewNetwork(Path(settings.models_dir) / "review-neural.pt")

    def analyze(self, text, parts=None):
        return analyze_network(self.network, text, parts)

    async def voice(self, samples, rate, features):
        audio = resample(samples, rate)
        parts = [part for part in windows(audio) if np.std(part) > .0003]
        if not parts:
            return {"status": "insufficient_data"}
        try:
            asr = select_model(self.settings.asr_models_dir, self.settings.asr_model)
        except FileNotFoundError as exc:
            raise ValueError("Missing Whisper weights") from exc
        transcript = await transcribe(audio, self.settings.asr_base_url, "whisper-" + asr)
        if not transcript:
            return {"status": "insufficient_data"}
        return {"status": "ok", "transcript": transcript, "parts": parts, "signal": features}
