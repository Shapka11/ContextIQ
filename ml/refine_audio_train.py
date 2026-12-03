"""Train-only gain/SpecAugment, promote only if validation improves."""
import json
import time

import numpy as np
import torch

from ml.artifacts import load_bundle
from ml.data import HOME
from ml.features import logmel_gain
from ml.train import AudioData, fit, predict, metrics, read_rows, seed_all


class AugmentedAudio(AudioData):
    def __getitem__(self, index):
        x, label = super().__getitem__(index)
        mel = x.numpy() * self.std + self.mean
        gain = float(np.exp(np.random.uniform(np.log(.5), np.log(2.))))
        x = torch.from_numpy((logmel_gain(mel, gain)-self.mean)/self.std)
        if np.random.random() < .5:
            start = np.random.randint(0, x.shape[1]-4)
            x[:, start:start+4, :] = (np.log(1e-8)-self.mean)/self.std
        if np.random.random() < .5:
            start = np.random.randint(0, x.shape[2]-12)
            x[:, :, start:start+12] = (np.log(1e-8)-self.mean)/self.std
        return x, label


def train_audio_refinement(minutes=3):
    seed_all(29, 4)
    manifest, _, _, model = load_bundle(HOME/"models")
    rows = read_rows("audio")
    training = [r for r in rows if r["split"]=="train"]
    validation = [r for r in rows if r["split"]=="validation"]
    norm = manifest["audioNormalization"]
    valid = AudioData(validation, **norm)
    original = metrics(*predict(model, valid, "cpu", 64))["macroF1"]
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    out = HOME/"runs/audio-refinement"
    out.mkdir(parents=True, exist_ok=True)
    started=time.monotonic()
    model=fit(model,AugmentedAudio(training,**norm),valid,device,10,64,torch.ones(4),
              seconds=minutes*60,learning_rate=.0001,patience=4,checkpoint=out/"audio.pt")
    final=metrics(*predict(model,valid,device,64))
    report={"originalValidationMacroF1":original,"validation":final,"seconds":time.monotonic()-started,
            "augmentation":"train-only gain 0.5..2, frequency/time masking", "seed":29,"learningRate":.0001}
    (out/"report.json").write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2),flush=True)


if __name__=="__main__":
    train_audio_refinement()
