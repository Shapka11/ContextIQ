import io
import wave
import json
import re
from pathlib import Path
from threading import Lock

import httpx
import numpy as np
import torch

from app.schemas import AnalyzeRequest, MoodAnalysis
from ml.artifacts import load_bundle, tokens_for, digest
from ml.features import logmel, resample, windows, RATE
from ml.models import EMOTIONS, CATEGORIES, RankMLP
from ml.rank_features import features as ranking_features
from app.services.constraints import explicit_categories, REQUEST

STATE_EMOTION = {"happy": "happy", "sad": "sad", "angry": "angry", "confident": "happy",
                 "excited": "happy", "calm": "neutral"}
EMOJI_STATE = {"😊": "happy", "😔": "sad", "😴": "tired", "😤": "angry", "😎": "confident",
               "🥳": "excited", "😌": "calm", "🤯": "overloaded"}
ENERGY = np.array([.65, .3, .8, .5])
VALENCE = np.array([.7, -.65, -.6, 0.])


class LocalModels:
    def __init__(self, settings):
        self.manifest, self.tokenizer, self.text, self.audio = load_bundle(settings.models_dir)
        self.settings = settings
        self.ranker = None
        if settings.ranking_mode not in {"formula", "neural"}:
            raise ValueError("RANKING_MODE must be formula or neural")
        if settings.ranking_mode == "neural":
            root = Path(settings.models_dir)
            report = json.loads((root / "rank-report.json").read_text())
            if not report["enabled"] or digest(root / "rank.pt") != report["sha256"]:
                raise ValueError("Ranker has not passed its independent evaluation gate")
            self.ranker = RankMLP()
            self.ranker.load_state_dict(torch.load(root / "rank.pt", map_location="cpu", weights_only=True))
            self.ranker.eval()
        self.lock = Lock()
        torch.set_num_threads(4)

    def rank(self, request):
        from app.services.recommender import rank_candidates
        if self.ranker is None:
            return rank_candidates(request)
        ranked = rank_candidates(request, limit=None)
        candidates = {i.id: i for i in request.candidates}
        with self.lock, torch.inference_mode():
            for row in ranked:
                snapshot = {"analysis": request.analysis.model_dump(by_alias=True), "goal": request.goal,
                            "item": candidates[row.id].model_dump(by_alias=True),
                            "components": row.components.model_dump(by_alias=True)}
                row.baseline_score = row.score
                row.score = float(torch.sigmoid(self.ranker(torch.tensor([ranking_features(snapshot)], dtype=torch.float32)))[0])
                row.ranking_version = "rank-mlp-v1"
                row.explanation = "Обученная оценка соответствия контекста и контента; это не причинное объяснение."
        return sorted(ranked, key=lambda r: (-r.score, r.id))[:5]

    def analyze(self, request: AnalyzeRequest):
        distributions = {}
        wanted, excluded, themes = [], [], []
        with self.lock, torch.inference_mode():
            if request.text.strip():
                out = self.text(torch.tensor([tokens_for(self.tokenizer, request.text)]))
                temp = self.manifest["tasks"]["text"]["temperature"]
                distributions["text"] = torch.softmax(out["emotion"][0] / temp, 0).tolist()
                for name, vocab, destination in (("wanted", CATEGORIES, wanted), ("excluded", CATEGORIES, excluded),
                                                  ("themes", self.manifest["themes"], themes)):
                    thresholds = self.manifest["tasks"]["text"].get("thresholds", {}).get(name, [.5] * len(vocab))
                    destination.extend(v for v, score, threshold in zip(vocab, torch.sigmoid(out[name][0]).tolist(), thresholds) if score >= threshold)
        if request.voice_probabilities is not None:
            distributions["voice"] = request.voice_probabilities
        explicit_wanted, explicit_excluded, recognized = explicit_categories(request.text)
        intent_source = "neural"
        if recognized:
            wanted, excluded = explicit_wanted, explicit_excluded
            intent_source = "explicit_text"
        else:
            # An emotion-only statement is not a content request; no negative cue means no hard exclusion.
            if not re.search(REQUEST, request.text.casefold()):
                wanted = []
            if not re.search(r"\b(?:не|без)\b", request.text.casefold()):
                excluded = []
        from app.services.emotion import THEMES
        stated_themes = [name for name, pattern in THEMES.items() if re.search(r"\b(?:" + pattern + r")\b", request.text.casefold().replace("ё", "е"))]
        if stated_themes:
            themes = stated_themes
        state = request.state or EMOJI_STATE.get(request.emoji)
        probabilities = np.mean(list(distributions.values()), axis=0) if distributions else np.array([0., 0., 0., 1.])
        emotion = STATE_EMOTION.get(state)
        if emotion:
            probabilities = np.eye(4)[EMOTIONS.index(emotion)]
            distributions["selection"] = probabilities.tolist()
        confidence = float(max(probabilities)) if distributions else 0.
        uncertain = not emotion and (not distributions or confidence < .5)
        energy = .2 if state == "tired" else (.9 if state == "excited" else float(probabilities @ ENERGY))
        return MoodAnalysis(mood=EMOTIONS[int(np.argmax(probabilities))], energy=energy,
                            valence=float(probabilities @ VALENCE), confidence=confidence, themes=themes,
                            wanted_categories=[v for v in wanted if v not in excluded], excluded_categories=excluded,
                            distributions=distributions, uncertain=uncertain,
                            model_version=self.manifest["version"], heuristic_metrics=True, intent_source=intent_source)

    async def voice(self, samples, rate, features):
        normalized = resample(samples, rate)
        parts = [x for x in windows(normalized) if float(np.sqrt(np.mean(x * x))) > .003]
        result = {"transcript": "", "probabilities": None, "features": features.model_dump(by_alias=True),
                  "modelVersion": self.manifest["version"], "asrVersion": "whisper-base", "status": "insufficient_data"}
        if not parts:
            return result
        raw = io.BytesIO()
        with wave.open(raw, "wb") as stream:
            stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            stream.writeframes((np.clip(normalized, -1, 1) * 32767).astype("<i2").tobytes())
        async with httpx.AsyncClient(timeout=180) as client:
            response = await client.post(self.settings.asr_base_url.rstrip("/") + "/inference",
                                         files={"file": ("voice.wav", raw.getvalue(), "audio/wav")},
                                         data={"language": "ru", "response_format": "json", "temperature": "0"})
            response.raise_for_status()
            transcript = response.json().get("text", "").strip()
        if not transcript:
            return result
        norm = self.manifest["audioNormalization"]
        with self.lock, torch.inference_mode():
            probabilities = []
            for part in parts:
                x = torch.tensor((logmel(part) - norm["mean"]) / norm["std"])[None, None]
                probabilities.append(torch.softmax(self.audio(x)[0] / self.manifest["tasks"]["audio"]["temperature"], 0).numpy())
        result.update(transcript=transcript, probabilities=np.mean(probabilities, axis=0).tolist(), status="ok")
        return result
