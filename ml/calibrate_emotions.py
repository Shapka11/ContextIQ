"""Choose class decision offsets on validation, without keyword rules."""
import copy
import json
import shutil

import numpy as np
import torch
from scipy.special import softmax
from sklearn.metrics import f1_score

from ml.artifacts import TEXT_EMOTION_FILES, load_bundle, tokens_for
from ml.data import HOME
from ml.refine import calibrated_temperature, uncertainty_threshold
from ml.text_emotion import TextEmotionEnsemble
from ml.train import metrics, read_rows


def calibrate():
    manifest, tokenizer, _, _=load_bundle(HOME/"models")
    reports=[]
    for path in (HOME/"runs").glob("emotion-refinement*/report.json"):
        report=json.loads(path.read_text())
        if "classBias" not in report["selected"]:
            reports.append((report["selected"]["validationMacroF1"],path.parent,report))
    _,source,report=max(reports,key=lambda item:item[0])
    manifest["textEmotion"]=copy.deepcopy(report["selected"])
    ensemble=TextEmotionEnsemble(source,manifest,tokenizer.get_vocab_size())
    torch.set_num_threads(4)
    rows=read_rows("text")
    validation=[r for r in rows if r["source"]=="cedr" and r["split"]=="validation"]
    labels=np.array([r["emotion"] for r in validation])
    with torch.inference_mode():
        probabilities=np.array([ensemble.predict(r["text"],torch.tensor([tokens_for(tokenizer,r["text"])])) for r in validation])
    logits=np.log(probabilities.clip(1e-12))
    bias=np.zeros(4)
    def score(offsets):
        return f1_score(labels,(logits+offsets).argmax(1),labels=[0,1,2,3],average="macro",zero_division=0)
    original=score(bias)
    for _ in range(2):
        for category in (2,0,1):
            candidates=[]
            for value in (-.5,0.,.5,1.):
                proposal=bias.copy();proposal[category]=value
                candidates.append((score(proposal),-float(np.abs(proposal).sum()),proposal))
            bias=max(candidates,key=lambda item:(item[0],item[1]))[2]
    if score(bias) <= original:
        print("Class offsets did not improve validation; kept existing model")
        return
    temperature=calibrated_temperature(logits+bias,labels)
    settings=report["selected"]
    settings.update(classBias=bias.tolist(),finalTemperature=temperature,validationMacroF1=score(bias),
                    uncertaintyThreshold=uncertainty_threshold(softmax((logits+bias)/temperature,axis=1),labels))
    report["classCalibration"]={"split":"validation","beforeMacroF1":original,"offsets":bias.tolist(),"temperature":temperature}
    manifest["textEmotion"]=settings
    ensemble.settings=settings
    test=[r for r in rows if r["source"]=="cedr" and r["split"]=="test"]
    with torch.inference_mode():
        probabilities=np.array([ensemble.predict(r["text"],torch.tensor([tokens_for(tokenizer,r["text"])])) for r in test])
    report["test"]=metrics(np.log(probabilities.clip(1e-12)),np.array([r["emotion"] for r in test]))
    target=HOME/"runs/emotion-refinement-calibrated"
    target.mkdir(parents=True,exist_ok=True)
    for name in (*TEXT_EMOTION_FILES,"training-labels.jsonl"):
        if (source/name).exists():
            shutil.copy2(source/name,target/name)
    (target/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps({"settings":settings,"testMacroF1":report["test"]["macroF1"],"testAngry":report["test"]["classes"]["angry"]}),flush=True)


if __name__=="__main__":
    calibrate()
