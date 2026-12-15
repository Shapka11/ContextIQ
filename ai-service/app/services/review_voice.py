"""Russian speech emotion recognition with publicly distributable local weights."""
from threading import Lock

import numpy as np
import torch
from starlette.concurrency import run_in_threadpool
from transformers import AutoFeatureExtractor, AutoModelForAudioClassification

from app.services.speech import transcribe
from ml.asr import select_model
from ml.features import RATE, resample, windows

MODEL_VERSION = "dusha-wav2vec2-52586b0"
EMOTIONS = {"positive": "happy", "angry": "angry", "neutral": "neutral", "sad": "sad", "other": None}


class ReviewVoice:
    def __init__(self, path, settings):
        self.extract = AutoFeatureExtractor.from_pretrained(path, local_files_only=True)
        self.model = AutoModelForAudioClassification.from_pretrained(
            path, local_files_only=True, use_safetensors=True).eval()
        self.labels = self.model.config.id2label
        if set(self.labels.values()) != EMOTIONS.keys() or self.extract.sampling_rate != RATE:
            raise ValueError("Incompatible voice emotion checkpoint")
        self.asr_version = "whisper-" + select_model(settings.asr_models_dir, settings.asr_model)
        self.base_url = settings.asr_base_url
        self.lock = Lock()
        torch.set_num_threads(4)

    def emotion(self, parts):
        with self.lock, torch.inference_mode():
            scores = []
            for part in parts:
                inputs = self.extract(part, sampling_rate=RATE, return_tensors="pt")
                scores.append(self.model(**inputs).logits[0].softmax(dim=-1))
            mean = torch.stack(scores).mean(dim=0)
            score, index = mean.max(dim=0)
        return EMOTIONS[self.labels[index.item()]] if score.item() >= .5 else None

    async def voice(self, samples, rate, features):
        normalized = resample(samples, rate)
        parts = [part for part in windows(normalized) if np.std(part) > .0003]
        transcript = await transcribe(normalized, self.base_url, self.asr_version) if parts else ""
        if not transcript:
            return {"status": "insufficient_data"}
        emotion = await run_in_threadpool(self.emotion, parts)
        return {"status": "ok", "transcript": transcript, "probabilities": None, "emotion": emotion, "modelVersion": MODEL_VERSION}
