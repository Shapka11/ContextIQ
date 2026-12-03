"""Choose audio inference averaging and calibration on validation, then test once."""
import json
import time

import numpy as np
import torch
from scipy.special import softmax
from sklearn.metrics import f1_score, log_loss

from ml.artifacts import load_bundle
from ml.data import HOME
from ml.features import logmel_gain
from ml.refine import calibrated_temperature, uncertainty_threshold
from ml.train import AudioData, metrics, read_rows


def refine_audio(checkpoint=None, output_name="audio-refinement"):
    manifest, _, _, model = load_bundle(HOME / "models")
    if checkpoint:
        model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True))
    torch.set_num_threads(4)
    norm = manifest["audioNormalization"]
    rows = read_rows("audio")
    started = time.monotonic()
    def predictions(split):
        subset = [r for r in rows if r["split"] == split]
        data = AudioData(subset, **norm)
        by_gain = {gain: [] for gain in (.5, .70710678, 1., 1.41421356, 2.)}
        labels = []
        with torch.inference_mode():
            for x, y in torch.utils.data.DataLoader(data, batch_size=32):
                mel = x.numpy() * norm["std"] + norm["mean"]
                for gain in by_gain:
                    transformed = torch.from_numpy((logmel_gain(mel, gain)-norm["mean"])/norm["std"])
                    by_gain[gain].extend(model(transformed).numpy())
                labels.extend(y.numpy())
        return {gain: np.array(value) for gain,value in by_gain.items()}, np.array(labels)
    logits, labels = predictions("validation")
    candidates = []
    for gains in ([1.], [.70710678,1.,1.41421356], [.5,1.,2.]):
        # Temperature fit uses validation labels; these gains do not change raw recordings.
        temp = calibrated_temperature(logits[1.], labels)
        probability = np.mean([softmax(logits[g]/temp,axis=1) for g in gains],axis=0)
        score = f1_score(labels, probability.argmax(1), average="macro")
        candidates.append({"gains":gains,"temperature":temp,"validationMacroF1":score,
                           "uncertaintyThreshold":uncertainty_threshold(probability,labels),
                           "validationNll":log_loss(labels,probability,labels=[0,1,2,3])})
    best = max(candidates,key=lambda c:(c["validationMacroF1"],-len(c["gains"])))
    test_logits, test_labels = predictions("test")
    probabilities = np.mean([softmax(test_logits[g]/best["temperature"],axis=1) for g in best["gains"]],axis=0)
    report = {"selectionSplit":"validation","candidates":candidates,"selected":best,
              "checkpoint":str(checkpoint) if checkpoint else "installed",
              "originalTest":metrics(test_logits[1.],test_labels),
              "test":metrics(np.log(probabilities.clip(1e-12)),test_labels),
              "testNll":log_loss(test_labels,probabilities,labels=[0,1,2,3]),"seconds":time.monotonic()-started}
    (HOME/("reports/"+output_name+".json")).write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2),flush=True)
    return report


if __name__ == "__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--checkpoint")
    parser.add_argument("--output-name",default="audio-refinement")
    args=parser.parse_args()
    refine_audio(args.checkpoint,args.output_name)
