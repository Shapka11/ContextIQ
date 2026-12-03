"""Evaluate the installed bundle and actual HTTP voice pipeline, without browser tests."""
import argparse
import io
import json
import time
import wave

import httpx
import numpy as np
import soundfile as sf
import torch
from scipy.special import softmax

from app.config import Settings
from app.schemas import AnalyzeRequest
from app.services.local import LocalModels
from ml.data import HOME, ROOT
from ml.evaluate import word_errors
from ml.features import logmel_gain, resample, RATE
from ml.models import EMOTIONS
from ml.train import AudioData, metrics, read_rows


SCENARIOS = [
    ("Я злюсь, меня всё бесит", "angry", False),
    ("Мне очень грустно и одиноко", "sad", False),
    ("Какой прекрасный день, я счастлив!", "happy", False),
    ("Чёрт, как же я рад!", "happy", False),
    ("Сегодня обычный день", "neutral", True),
    ("Иди нахуй, долбоёб!", "angry", True),
    ("Я не злюсь, всё нормально", "neutral", True),
    ("Мне не грустно", "neutral", True),
    ('Он сказал: «Иди нахуй, долбоёб!» — и ушёл.', "neutral", True),
    ("Мне грустно, хочу комедию", "sad", False),
    ("Ненавижу всё, отстаньте от меня", "angry", True),
    ("Хочу джаз", "neutral", True),
]


def wav_bytes(samples, rate):
    raw=io.BytesIO()
    with wave.open(raw,"wb") as stream:
        stream.setparams((1,2,rate,0,"NONE","not compressed"))
        stream.writeframes((np.clip(samples,-1,1)*32767).astype("<i2").tobytes())
    return raw.getvalue()


def check(url, voice_samples=8):
    started=time.monotonic()
    local=LocalModels(Settings(emotion_mode="local"))
    report={"version":local.manifest["version"],"text":{},"audio":{},"scenarios":[],
            "notice":"Author scenarios are diagnostics, not independent human validation. Fused emotion has no paired ground truth."}
    rows=[r for r in read_rows("text") if r["source"]=="cedr" and r["split"]=="test"]
    probabilities=[];accepted=[]
    for row in rows:
        result=local.analyze(AnalyzeRequest(text=row["text"]))
        probabilities.append(result.distributions["text"])
        accepted.append(not result.uncertain)
    probabilities=np.array(probabilities);labels=np.array([r["emotion"] for r in rows]);keep=np.array(accepted)
    report["text"]=metrics(np.log(probabilities.clip(1e-12)),labels)
    report["text"]["coverage"]=float(keep.mean())
    report["text"]["acceptedAccuracy"]=float((probabilities.argmax(1)[keep]==labels[keep]).mean()) if keep.any() else None
    for text,expected,allow_uncertain in SCENARIOS:
        result=local.analyze(AnalyzeRequest(text=text))
        passed=(result.mood==expected and not result.uncertain) or (allow_uncertain and result.uncertain)
        report["scenarios"].append({"text":text,"expected":expected,"allowUncertain":allow_uncertain,"passed":passed,
                                    "prediction":result.model_dump(mode="json",by_alias=True)})
    original_voice=[.4845745564,.1642720103,.1567277610,.1944256425]
    report["userRegression"]=local.analyze(AnalyzeRequest(text="Иди нахуй, долбоёб!",voice_probabilities=original_voice)).model_dump(mode="json",by_alias=True)
    audio_rows=[r for r in read_rows("audio") if r["split"]=="test"]
    norm=local.manifest["audioNormalization"];config=local.manifest["audioInference"]
    probabilities=[]
    with torch.inference_mode():
        for x,_ in torch.utils.data.DataLoader(AudioData(audio_rows,**norm),batch_size=32):
            mel=x.numpy()*norm["std"]+norm["mean"]
            branches=[]
            for gain in config["gains"]:
                features=torch.from_numpy((logmel_gain(mel,gain)-norm["mean"])/norm["std"])
                branches.append(softmax(local.audio(features).numpy()/config["temperature"],axis=1))
            probabilities.extend(np.mean(branches,axis=0))
    probabilities=np.array(probabilities);labels=np.array([r["emotion"] for r in audio_rows])
    report["audio"]=metrics(np.log(probabilities.clip(1e-12)),labels)
    keep=probabilities.max(1)>=config["uncertaintyThreshold"]
    report["audio"]["coverage"]=float(keep.mean())
    report["audio"]["acceptedAccuracy"]=float((probabilities.argmax(1)[keep]==labels[keep]).mean()) if keep.any() else None
    report["httpVoice"]=[]
    with httpx.Client(timeout=220) as client:
        selected=[]
        for emotion in range(4):
            selected.extend([r for r in audio_rows if r["emotion"]==emotion][:max(1,voice_samples//4)])
        errors=words=0
        for row in selected:
            samples,rate=sf.read(ROOT/row["path"],dtype="float32")
            normalized=resample(samples,rate)
            tick=time.monotonic()
            response=client.post(url.rstrip("/")+"/internal/voice",files={"file":("check.wav",wav_bytes(normalized,RATE),"audio/wav")})
            response.raise_for_status();voice=response.json()
            e,n=word_errors(row["transcript"],voice["transcript"]);errors+=e;words+=n
            combined=None
            if voice["status"]=="ok":
                result=client.post(url.rstrip("/")+"/internal/analyze",json={"text":voice["transcript"],"voiceProbabilities":voice["probabilities"]})
                result.raise_for_status();combined=result.json()
            report["httpVoice"].append({"id":row["id"],"voiceLabel":EMOTIONS[row["emotion"]],"reference":row["transcript"],
                                       "voice":voice,"combined":combined,"seconds":time.monotonic()-tick})
        report["httpVoiceWer"]=errors/words if words else None
        silence=client.post(url.rstrip("/")+"/internal/voice",files={"file":("silence.wav",wav_bytes(np.zeros(RATE),RATE),"audio/wav")})
        silence.raise_for_status();report["silence"]=silence.json()["status"]
        broken=client.post(url.rstrip("/")+"/internal/voice",files={"file":("broken.wav",b"RIFFbadWAVE","audio/wav")})
        report["brokenWavStatus"]=broken.status_code
    report["seconds"]=time.monotonic()-started
    (HOME/"reports/final-check.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps({"version":report["version"],"textF1":report["text"]["macroF1"],"audioF1":report["audio"]["macroF1"],
                      "scenariosPassed":sum(r["passed"] for r in report["scenarios"]),"scenarioCount":len(SCENARIOS),
                      "httpVoiceCount":len(report["httpVoice"]),"httpVoiceWer":report["httpVoiceWer"],
                      "silence":report["silence"],"brokenWavStatus":report["brokenWavStatus"]},ensure_ascii=False),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--url",default="http://127.0.0.1:8000")
    parser.add_argument("--voice-samples",type=int,default=8)
    args=parser.parse_args()
    check(args.url,args.voice_samples)
