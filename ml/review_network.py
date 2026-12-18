"""Neural review encoders shared between training and local inference."""
import re
from collections import Counter

import numpy as np
import torch
from scipy.fft import dct
from torch import nn
from torch.nn.utils.rnn import pack_padded_sequence, pad_packed_sequence, pad_sequence

from ml.features import RATE, WINDOW, logmel

SENTIMENTS = ["negative", "neutral", "positive"]
EMOTIONS = ["happy", "sad", "angry", "neutral"]
LIMIT = 256


def words(text):
    return re.findall(r"[а-яa-z]+|\d+|[^\s\w]", text.casefold().replace("ё", "е"))


def vocabulary(texts):
    counts = Counter(token for text in texts for token in words(text))
    return {token: i for i, (token, _) in enumerate(counts.most_common(15998), start=2)}


def encode(text, vocab):
    ids = [vocab.get(word, 1) for word in words(text)]
    if len(ids) > LIMIT:
        ids = ids[:LIMIT // 2] + ids[-LIMIT // 2:]
    return torch.tensor(ids or [1], dtype=torch.long)


def acoustic_frames(samples):
    """32 features per 10 ms: cepstra, dynamics, energy, ZCR, centroid and voicing."""
    x = np.asarray(samples[:WINDOW], dtype=np.float32)
    if len(x) < 400:
        raise ValueError("Speech segment too short")
    frames = np.lib.stride_tricks.sliding_window_view(x, 400)[::160]
    cepstra = dct(logmel(x)[:, :len(frames)], axis=0, norm="ortho")[:13].T
    delta = np.diff(cepstra, axis=0, prepend=cepstra[:1])
    rms = np.sqrt((frames ** 2).mean(axis=1))
    zcr = (np.signbit(frames[:, 1:]) != np.signbit(frames[:, :-1])).mean(axis=1)
    spectrum = np.fft.rfft(frames * np.hanning(400), n=1024)
    magnitude = np.abs(spectrum)
    centroid = (magnitude * np.linspace(0, 1, magnitude.shape[1])).sum(1) / (magnitude.sum(1) + 1e-8)
    corr = np.fft.irfft(magnitude ** 2)
    lag = corr[:, 40:267].argmax(1) + 40
    periodicity = corr[np.arange(len(frames)), lag] / (corr[:, 0] + 1e-8)
    pitch = np.where(periodicity > .3, RATE / lag, 0)
    pause = rms < max(.0003, .05 * rms.max())
    values = np.column_stack((cepstra, delta, np.log(rms + 1e-6), zcr, centroid, pitch, periodicity, pause))
    # Aggregate four adjacent frames before the recurrent layers.
    if len(values) >= 4:
        values = values[:len(values) // 4 * 4].reshape(-1, 4, 32).mean(1)
    return torch.from_numpy(values.astype(np.float32))


class Pool(nn.Module):
    def __init__(self, width):
        super().__init__()
        self.score = nn.Linear(width, 1)

    def forward(self, sequence, padding):
        scores = self.score(sequence).squeeze(-1).masked_fill(padding, -torch.inf)
        return (sequence * scores.softmax(1).unsqueeze(-1)).sum(1)


class TextEncoder(nn.Module):
    def __init__(self, size):
        super().__init__()
        self.tokens = nn.Embedding(size, 128, padding_idx=0)
        self.position = nn.Embedding(LIMIT, 128)
        self.encoder = nn.TransformerEncoder(
            nn.TransformerEncoderLayer(128, 4, 512, .2, batch_first=True), 3, enable_nested_tensor=False)
        self.pool = Pool(128)
        self.sentiment = nn.Linear(128, 3)
        self.emotion = nn.Linear(128, 4)

    def forward(self, tokens):
        padding = tokens.eq(0)
        positions = torch.arange(tokens.shape[1], device=tokens.device)
        x = self.tokens(tokens) + self.position(positions)
        return self.pool(self.encoder(x, src_key_padding_mask=padding), padding)


class VoiceEncoder(nn.Module):
    def __init__(self):
        super().__init__()
        self.register_buffer("mean", torch.zeros(32))
        self.register_buffer("std", torch.ones(32))
        self.gru = nn.GRU(32, 128, 2, dropout=.3, bidirectional=True, batch_first=True)
        self.pool = Pool(256)
        self.project = nn.Sequential(nn.Linear(256, 128), nn.LayerNorm(128), nn.GELU())
        self.emotion = nn.Linear(128, 4)

    def forward(self, frames, lengths):
        values = (frames - self.mean) / self.std
        packed = pack_padded_sequence(values, lengths.cpu(), batch_first=True, enforce_sorted=False)
        sequence, _ = pad_packed_sequence(self.gru(packed)[0], batch_first=True)
        mask = torch.arange(sequence.shape[1], device=sequence.device)[None, :] >= lengths.to(sequence.device)[:, None]
        return self.project(self.pool(sequence, mask))


class GatedFusion(nn.Module):
    def __init__(self):
        super().__init__()
        self.gate = nn.Sequential(nn.Linear(256, 128), nn.Sigmoid())
        self.classifier = nn.Sequential(nn.LayerNorm(128), nn.Linear(128, 64), nn.GELU(),
                                        nn.Dropout(.2), nn.Linear(64, 4))

    def forward(self, text, voice):
        gate = self.gate(torch.cat([text, voice], dim=-1))
        return self.classifier(gate * text + (1 - gate) * voice)


# The specialist was trained on malfunction reports only. Keep the general
# classifier for other domains and explicit reports of a resolved problem.
FAILURE = re.compile(r"\b(?:зависает|зависло|виснет|вылетает|тормозит|глючит|не (?:работает|запускается|открывается|загружается)|выдает ошибку|(?:пользоваться|работать) (?:нельзя|невозможно)|невозможно (?:пользоваться|работать|войти))\b")
RESOLVED = re.compile(r"\b(?:не|перестал[аои]?) (?:зависа|висн|вылета|тормоз|глюч)")


class ReviewNetwork:
    def __init__(self, path):
        from threading import Lock

        state = torch.load(path, weights_only=True, map_location="cpu")
        self.version = state["version"]
        self.vocab = state["vocab"]
        self.text = TextEncoder(len(self.vocab) + 2)
        self.audio = VoiceEncoder()
        self.fusion = GatedFusion()
        for name in ("text", "audio", "fusion"):
            module = getattr(self, name)
            module.load_state_dict(state[name])
            module.eval()
        # Keep the original text embedding for the pretrained voice fusion.
        self.nuance = None
        if "nuance" in state:
            extra = state["nuance"]
            self.labels = extra["labels"]
            self.nuance_vocab = extra["vocab"]
            self.nuance = TextEncoder(len(self.nuance_vocab) + 2)
            self.nuance.sentiment = nn.Linear(128, len(self.labels))
            self.nuance.load_state_dict(extra["weights"])
            self.nuance.eval()
        self.fragments = None
        if "fragments" in state:
            from ml.review_fragments import FragmentHead
            self.fragments = FragmentHead()
            self.fragments.load_state_dict(state["fragments"])
            self.fragments.eval()
        self.failure_head = None
        if self.fragments is not None and "failure_embeddings" in state:
            from copy import deepcopy
            self.failure_head = deepcopy(self.fragments)
            indices, weights = state["failure_embeddings"]
            with torch.no_grad():
                self.failure_head.lookup.weight[indices] = weights
        self.spectrum = None
        if "spectrum" in state:
            extra = state["spectrum"]
            self.spectrum_vocab = extra["vocab"]
            self.tones = extra["labels"]
            self.feelings = extra["emotions"]
            self.topics = extra["topics"]
            self.spectrum = TextEncoder(len(self.spectrum_vocab) + 2)
            self.spectrum.sentiment = nn.Linear(128, len(self.tones))
            self.spectrum.emotion = nn.Linear(128, len(self.feelings))
            self.spectrum.topic = nn.Linear(128, len(self.topics))
            self.spectrum.load_state_dict(extra["weights"])
            self.spectrum.eval()
        self.adapter = None
        if "adapter" in state:
            from ml.review_fragments import EmotionAdapter
            self.adapter = EmotionAdapter()
            self.adapter.load_state_dict(state["adapter"])
            self.adapter.eval()
        self.irony = None
        if "irony" in state:
            from ml.review_fragments import FragmentClassifier
            self.irony = FragmentClassifier()
            self.irony.load_state_dict(state["irony"])
            self.irony.eval()
        self.lock = Lock()

    @torch.inference_mode()
    def possible_irony(self, text):
        if self.irony is None or self.spectrum is None:
            return False
        from ml.review_fragments import fragments, praise_tail
        tail = praise_tail(text)
        if not tail or re.search(r"\b(?:вернули|исправили|решили|заменили|смогла?|больше не|не пришлось)\b", tail, re.I):
            return False
        with self.lock:
            z = self.spectrum(encode(tail,self.spectrum_vocab)[None])
            return self.irony([fragments(tail)],z).sigmoid().item() >= .80

    @torch.inference_mode()
    def predict_spectrum(self, texts, *, use_adapter=True):
        if self.spectrum is None or not texts:
            return []
        with self.lock:
            tokens = [encode(t, self.spectrum_vocab) for t in texts]
            result = []
            for start in range(0, len(tokens), 16):
                z = self.spectrum(pad_sequence(tokens[start:start+16], batch_first=True))
                tone = self.spectrum.sentiment(z).softmax(-1).tolist()
                emotion = self.spectrum.emotion(z).sigmoid()
                topic = self.spectrum.topic(z).sigmoid()
                if self.fragments is not None:
                    from ml.review_fragments import fragments
                    pieces = [fragments(v) for v in texts[start:start+16]]
                    lexical = self.fragments(pieces).sigmoid()
                    if self.failure_head is not None:
                        for i, raw in enumerate(texts[start:start+16]):
                            normalized = " ".join(raw.casefold().replace("ё", "е").split())
                            if FAILURE.search(normalized) and not RESOLVED.search(normalized):
                                # Preserve the original topic scores.
                                lexical[i,:12] = self.failure_head([pieces[i]]).sigmoid()[0,:12]
                    emotion = .35*emotion + .65*lexical[:,:12]
                    topic = .25*topic + .75*lexical[:,12:]
                    if use_adapter and self.adapter is not None:
                        emotion = self.adapter.apply_scores(pieces,z,emotion)
                emotion, topic = emotion.tolist(), topic.tolist()
                for s,e,t in zip(tone, emotion, topic):
                    result.append((dict(zip(self.tones,s)), dict(zip(self.feelings,e)), dict(zip(self.topics,t))))
            return result

    @torch.inference_mode()
    def predict_scores(self, transcript, parts=None):
        with self.lock:
            text = self.text(encode(transcript, self.vocab)[None])
            if self.nuance is None:
                sentiment = SENTIMENTS[self.text.sentiment(text).argmax().item()]
            else:
                features = self.nuance(encode(transcript, self.nuance_vocab)[None])
                sentiment = self.labels[self.nuance.sentiment(features).argmax().item()]
            if parts:
                frames = [acoustic_frames(part) for part in parts]
                voice = self.audio(pad_sequence(frames, batch_first=True), torch.tensor(list(map(len, frames))))
                scores = self.fusion(text.expand(len(parts), -1), voice).softmax(-1).mean(0)
            else:
                scores = self.text.emotion(text)[0].softmax(-1)
            return sentiment, dict(zip(EMOTIONS, scores.tolist()))

    def predict(self, transcript, parts=None):
        sentiment, scores = self.predict_scores(transcript, parts)
        return sentiment, max(scores, key=scores.get)
