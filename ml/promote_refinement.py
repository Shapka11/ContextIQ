"""Promote the best completed refinements by validation, preserving a rollback."""
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

import numpy as np
import torch
from scipy.special import softmax

from ml.artifacts import TEXT_EMOTION_FILES, digest, load_bundle
from ml.data import HOME
from ml.text_emotion import TextEmotionEnsemble
from ml.refine import uncertainty_threshold
from ml.train import AudioData, read_rows
from ml.features import logmel_gain
from ml.artifacts import tokens_for


def promote():
    root=HOME/"models"
    manifest=json.loads((root/"manifest.json").read_text())
    before=HOME/"runs/before-final-refinement"
    if not before.exists():
        shutil.copytree(root,before)
    text_candidates=[]
    for path in (HOME/"runs").glob("emotion-refinement*/report.json"):
        report=json.loads(path.read_text())
        if all((path.parent/name).exists() for name in TEXT_EMOTION_FILES):
            text_candidates.append((report["selected"]["validationMacroF1"],path.parent,report))
    _,text_dir,text_report=max(text_candidates,key=lambda item:item[0])
    if text_report["selected"]["validationMacroF1"] <= text_report["originalValidation"]["macroF1"]:
        raise ValueError("Text refinement did not improve validation")
    audio_candidates=[]
    for name in ("audio-refinement","audio-refined-candidate"):
        path=HOME/("reports/"+name+".json")
        if path.exists():
            report=json.loads(path.read_text())
            audio_candidates.append((report["selected"]["validationMacroF1"],report))
    _,audio_report=max(audio_candidates,key=lambda item:item[0])
    with tempfile.TemporaryDirectory(prefix="promotion-",dir=HOME) as directory:
        staging=Path(directory)
        for name in ("text.pt","audio.pt","tokenizer.json"):
            shutil.copy2(root/name,staging/name)
        for name in TEXT_EMOTION_FILES:
            shutil.copy2(text_dir/name,staging/name)
            manifest["sha256"][name]=digest(staging/name)
        audio_source=audio_report.get("checkpoint","installed")
        if audio_source != "installed":
            shutil.copy2(audio_source,staging/"audio.pt")
            manifest["sha256"]["audio.pt"]=digest(staging/"audio.pt")
        manifest["textEmotion"]=text_report["selected"]
        manifest["audioInference"]=audio_report["selected"]
        manifest["tasks"]["textEmotion"]={"test":text_report["test"],"validationScore":text_report["selected"]["validationMacroF1"],
                                           "publicTrain":text_report["publicTrain"],"agentDerivedTrain":text_report["agentDerivedTrain"]}
        manifest["tasks"]["audioRefined"]={"test":audio_report["test"],"validationScore":audio_report["selected"]["validationMacroF1"]}
        (staging/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
        loaded,tokenizer,_,audio_model=load_bundle(staging)
        ensemble=TextEmotionEnsemble(staging,loaded,tokenizer.get_vocab_size())
        torch.set_num_threads(4)
        text_validation=[r for r in read_rows("text") if r["source"]=="cedr" and r["split"]=="validation"]
        with torch.inference_mode():
            probabilities=np.array([ensemble.predict(r["text"],torch.tensor([tokens_for(tokenizer,r["text"])])) for r in text_validation])
        manifest["textEmotion"]["uncertaintyThreshold"]=uncertainty_threshold(probabilities,np.array([r["emotion"] for r in text_validation]))
        audio_validation=[r for r in read_rows("audio") if r["split"]=="validation"]
        norm=manifest["audioNormalization"]
        probabilities=[]
        with torch.inference_mode():
            for x,_ in torch.utils.data.DataLoader(AudioData(audio_validation,**norm),batch_size=32):
                mel=x.numpy()*norm["std"]+norm["mean"]
                branches=[]
                for gain in manifest["audioInference"]["gains"]:
                    features=torch.from_numpy((logmel_gain(mel,gain)-norm["mean"])/norm["std"])
                    branches.append(softmax(audio_model(features).numpy()/manifest["audioInference"]["temperature"],axis=1))
                probabilities.extend(np.mean(branches,axis=0))
        manifest["audioInference"]["uncertaintyThreshold"]=uncertainty_threshold(np.array(probabilities),np.array([r["emotion"] for r in audio_validation]))
        policy=json.dumps({"textEmotion":manifest["textEmotion"],"audioInference":manifest["audioInference"],
                           "files":manifest["sha256"]},sort_keys=True).encode()
        manifest["version"]="local-refined-"+hashlib.sha256(policy).hexdigest()[:16]
        (staging/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
        for name in (*TEXT_EMOTION_FILES,"audio.pt","manifest.json"):
            shutil.copy2(staging/name,root/name)
    (root/"version.txt").write_text(manifest["version"]+"\n")
    report={"version":manifest["version"],"textSource":str(text_dir),"selection":"validation only",
            "text":text_report,"audio":audio_report,"rollback":str(before)}
    (HOME/"reports/final-refinement.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps({"version":report["version"],"text":text_report["test"]["macroF1"],"audio":audio_report["test"]["macroF1"]}),flush=True)


if __name__=="__main__":
    promote()
