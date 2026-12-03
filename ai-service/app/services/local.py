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
from ml.features import logmel, logmel_gain, resample, windows, RATE
from ml.models import EMOTIONS, CATEGORIES, RankMLP
from ml.rank_features import features as ranking_features
from ml.asr import select_model
from ml.text_emotion import TextEmotionEnsemble
from app.services.constraints import explicit_categories, denies_emotion, REQUEST
from app.services.fusion import fuse, POLICY_VERSION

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
        self.asr_version = "whisper-" + select_model(settings.asr_models_dir, settings.asr_model)
        self.text_emotion = TextEmotionEnsemble(settings.models_dir, self.manifest, self.tokenizer.get_vocab_size()) if "textEmotion" in self.manifest else None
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
        return sorted(ranked, key=lambda r: (-r.score, r.id))

    def analyze(self, request: AnalyzeRequest):
        distributions = {}
        wanted, excluded, themes = [], [], []
        with self.lock, torch.inference_mode():
            if request.text.strip():
                tokens = torch.tensor([tokens_for(self.tokenizer, request.text)])
                out = self.text(tokens)
                temp = self.manifest["tasks"]["text"]["temperature"]
                distributions["text"] = torch.softmax(out["emotion"][0] / temp, 0).tolist()
                if self.text_emotion is not None:
                    distributions["text"] = self.text_emotion.predict(request.text, tokens).tolist()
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
        # A theme is a request constraint: do not turn an unsupported neural
        # association (e.g. an insult -> jazz) into a claimed user interest.
        themes = stated_themes
        state = request.state or EMOJI_STATE.get(request.emoji)
        fusion = fuse(distributions,
                      text_threshold=self.manifest.get("textEmotion", {}).get("uncertaintyThreshold", .5),
                      voice_threshold=self.manifest.get("audioInference", {}).get("uncertaintyThreshold", .65))
        probabilities = fusion.probabilities
        emotion = STATE_EMOTION.get(state)
        if emotion:
            probabilities = np.eye(4)[EMOTIONS.index(emotion)]
            distributions["selection"] = probabilities.tolist()
        confidence = float(max(probabilities)) if distributions else 0.
        denied = denies_emotion(request.text, EMOTIONS[int(np.argmax(probabilities))])
        uncertain = not emotion and (fusion.uncertain or denied)
        energy = .2 if state == "tired" else (.9 if state == "excited" else float(probabilities @ ENERGY))
        return MoodAnalysis(mood=EMOTIONS[int(np.argmax(probabilities))], energy=energy,
                            valence=float(probabilities @ VALENCE), confidence=confidence, themes=themes,
                            wanted_categories=[v for v in wanted if v not in excluded], excluded_categories=excluded,
                            distributions=distributions, uncertain=uncertain,
                            model_version=self.manifest["version"]+"-"+POLICY_VERSION, heuristic_metrics=True, intent_source=intent_source,
                            fusion_weights={} if emotion else fusion.weights)

    async def voice(self, samples, rate, features):
        normalized = resample(samples, rate)
        # This is a signal-level gate, not speech detection. The old .003 cutoff
        # rejected valid quiet speech before Whisper could hear it.
        parts = [x for x in windows(normalized) if float(np.sqrt(np.mean((x - x.mean()) ** 2))) > .0003]
        result = {"transcript": "", "probabilities": None, "features": features.model_dump(by_alias=True),
                  "modelVersion": self.manifest["version"], "asrVersion": self.asr_version, "status": "insufficient_data"}
        if not parts:
            return result
        # Gain applies only to ASR. Emotion features and reported levels retain
        # the original signal, matching the CNN training pipeline.
        speech = normalized - normalized.mean()
        rms = float(np.sqrt(np.mean(speech * speech)))
        peak = float(np.max(np.abs(speech)))
        gain = min(10., max(1., .08 / max(rms, 1e-8)), .95 / max(peak, 1e-8))
        raw = io.BytesIO()
        with wave.open(raw, "wb") as stream:
            stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            stream.writeframes((np.clip(speech * gain, -1, 1) * 32767).astype("<i2").tobytes())
        async with httpx.AsyncClient(timeout=180) as client:
            decoding = {"beam_size": "5", "best_of": "5", "temperature_inc": "0"} if self.asr_version == "whisper-small-q5_1" else {}
            response = await client.post(self.settings.asr_base_url.rstrip("/") + "/inference",
                                         files={"file": ("voice.wav", raw.getvalue(), "audio/wav")},
                                         data={"language": "ru", "response_format": "json", "temperature": "0",
                                               "no_context": "true", "suppress_nst": "true", **decoding})
            response.raise_for_status()
            transcript = response.json().get("text", "").strip()
        if not transcript:
            return result
        norm = self.manifest["audioNormalization"]
        with self.lock, torch.inference_mode():
            probabilities = []
            inference = self.manifest.get("audioInference", {})
            for part in parts:
                mel = logmel(part)
                for gain in inference.get("gains", [1.]):
                    x = torch.tensor((logmel_gain(mel, gain) - norm["mean"]) / norm["std"])[None, None]
                    probabilities.append(torch.softmax(self.audio(x)[0] / inference.get("temperature", self.manifest["tasks"]["audio"]["temperature"]), 0).numpy())
        result.update(transcript=transcript, probabilities=np.mean(probabilities, axis=0).tolist(), status="ok")
        return result
