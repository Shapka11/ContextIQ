import json
import time
import io
import re
import wave
import platform
import resource

import numpy as np
import psutil
import soundfile as sf
import torch
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ml.artifacts import load_bundle
from ml.data import HOME, ROOT
from ml.features import mfcc_summary, resample, logmel_gain, RATE
from ml.text_emotion import TextEmotionEnsemble
from ml.artifacts import tokens_for
from ml.train import AudioData, TextData, metrics, predict, read_rows, seed_all


def evaluate(asr_url=None):
    seed_all()
    manifest, tokenizer, text, audio = load_bundle(HOME / "models")
    report = {"version": manifest["version"], "device": "cpu", "annotationNotice":
              "Agent-template intent results are not an independent human benchmark.", "models": {}}
    started = time.monotonic()
    for name, model in (("text", text), ("audio", audio)):
        rows = read_rows(name)
        training = [r for r in rows if r["split"] == "train" and "emotion" in r]
        test = [r for r in rows if r["split"] == "test" and "emotion" in r]
        if name == "text":
            dataset = TextData(test, tokenizer, manifest["themes"])
            baseline = make_pipeline(TfidfVectorizer(analyzer="char", ngram_range=(3, 5), max_features=30000),
                                     LogisticRegression(max_iter=500, class_weight="balanced"))
            baseline.fit([r["text"] for r in training], [r["emotion"] for r in training])
            base_predictions = baseline.predict([r["text"] for r in test])
        else:
            norm = manifest["audioNormalization"]
            dataset = AudioData(test, **norm)
            def extract(rs):
                values = []
                for r in rs:
                    x, rate = sf.read(ROOT / r["path"], dtype="float32")
                    values.append(mfcc_summary(resample(x, rate)))
                return values
            baseline = make_pipeline(StandardScaler(), MLPClassifier(hidden_layer_sizes=(64, 32), max_iter=100,
                                                                      random_state=42, early_stopping=True))
            baseline.fit(extract(training), [r["emotion"] for r in training])
            base_predictions = baseline.predict(extract(test))
        tick = time.monotonic()
        if name == "text" and "textEmotion" in manifest:
            ensemble=TextEmotionEnsemble(HOME/"models",manifest,tokenizer.get_vocab_size())
            with torch.inference_mode():
                probabilities=np.array([ensemble.predict(r["text"],torch.tensor([tokens_for(tokenizer,r["text"])])) for r in test])
            values=metrics(np.log(probabilities.clip(1e-12)),np.array([r["emotion"] for r in test]))
        elif name == "audio" and "audioInference" in manifest:
            config=manifest["audioInference"]
            probabilities=[]
            norm=manifest["audioNormalization"]
            with torch.inference_mode():
                for x,_ in torch.utils.data.DataLoader(dataset,batch_size=32):
                    mel=x.numpy()*norm["std"]+norm["mean"]
                    branches=[]
                    for gain in config["gains"]:
                        features=torch.from_numpy((logmel_gain(mel,gain)-norm["mean"])/norm["std"])
                        branches.append(torch.softmax(model(features)/config["temperature"],1).numpy())
                    probabilities.extend(np.mean(branches,axis=0))
            values=metrics(np.log(np.array(probabilities).clip(1e-12)),np.array([r["emotion"] for r in test]))
        else:
            values = metrics(*predict(model, dataset, "cpu"))
        values["baselineMacroF1"] = f1_score([r["emotion"] for r in test], base_predictions, average="macro", zero_division=0)
        values["cpuSecondsPerExample"] = (time.monotonic() - tick) / len(test)
        report["models"][name] = values
    rows = [r for r in read_rows("text") if r["split"] == "test"]
    data = TextData(rows, tokenizer, manifest["themes"])
    with torch.inference_mode():
        outputs = []
        for x, _ in torch.utils.data.DataLoader(data, batch_size=32):
            outputs.append({k: torch.sigmoid(v).numpy() for k, v in text(x).items()})
    for task in ("wanted", "excluded", "themes"):
        vocabulary = manifest["themes"] if task == "themes" else ["movie", "music", "book", "activity"]
        thresholds = np.asarray(manifest["tasks"]["text"].get("thresholds", {}).get(task, [.5] * len(vocabulary)))
        scores = np.concatenate([o[task] for o in outputs]) >= thresholds
        for source in sorted({r["source"] for r in rows}):
            indices = [i for i, r in enumerate(rows) if r["source"] == source and task in r]
            if indices:
                truth = [[v in rows[i][task] for v in vocabulary] for i in indices]
                report[f"{source}/{task}"] = {"count": len(indices), "macroF1": f1_score(truth, scores[indices], average="macro", zero_division=0)}
    report["seconds"] = time.monotonic() - started
    report["rssBytesAtEnd"] = psutil.Process().memory_info().rss
    report["peakRssBytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if platform.system() == "Darwin" else 1024)
    report["training"] = manifest["tasks"]
    if asr_url:
        report["asr"] = evaluate_asr(asr_url)
    path = HOME / "reports/evaluation.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(report, ensure_ascii=False, indent=2))


def word_errors(reference, hypothesis):
    normalize = lambda text: re.findall(r"[\w]+", text.casefold().replace("ё", "е"))
    a, b = normalize(reference), normalize(hypothesis)
    previous = list(range(len(b) + 1))
    for i, token in enumerate(a, 1):
        current = [i]
        for j, other in enumerate(b, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (token != other)))
        previous = current
    return previous[-1], len(a)


def evaluate_asr(base_url, limit=20, split="test"):
    import httpx
    rows = [r for r in read_rows("audio") if r["split"] == split and r.get("transcript")][:limit]
    errors, words, examples, durations = 0, 0, [], []
    versions = set()
    for row in rows:
        samples, rate = sf.read(ROOT / row["path"], dtype="float32")
        normalized = resample(samples, rate)
        raw = io.BytesIO()
        with wave.open(raw, "wb") as stream:
            stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            stream.writeframes((np.clip(normalized, -1, 1) * 32767).astype("<i2").tobytes())
        started = time.monotonic()
        response = httpx.post(base_url.rstrip("/") + "/internal/voice", timeout=220,
                              files={"file": ("voice.wav", raw.getvalue(), "audio/wav")})
        response.raise_for_status()
        durations.append(time.monotonic() - started)
        voice = response.json()
        transcript = voice["transcript"]
        versions.add(voice["asrVersion"])
        e, n = word_errors(row["transcript"], transcript)
        errors += e
        words += n
        examples.append({"id": row["id"], "reference": row["transcript"], "hypothesis": transcript})
    return {"count": len(rows), "split": split, "asrVersions": sorted(versions), "wer": errors / words if words else None,
            "medianVoicePipelineSeconds": float(np.median(durations)) if durations else None,
            "examples": examples, "intentGroundTruthAvailable": False,
            "notice": "Dusha has speech transcripts and emotions, not ContextIQ intent labels; no intent accuracy is claimed."}
