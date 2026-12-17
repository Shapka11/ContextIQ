"""Evaluate candidates independently of the serving process. Retain the previous bundle."""
import argparse
import hashlib
import json
import shutil
import tempfile
import sys
from pathlib import Path

import numpy as np
import torch

from ml.review_network import ReviewNetwork
from ml.train_neural import ROOT, OUT, HOME, atomic_save, metrics


sys.path.insert(0,str(ROOT/"ai-service"))
from app.services.neural_analysis import analyze_network
from ml.spectrum_data import cedr


def multilabel(rows, labels, threshold=.65):
    tp, fp, fn = np.zeros((3,len(labels)))
    for expected, probs in rows:
        for i,k in enumerate(labels):
            if k in expected:
                if probs[k]>=threshold:
                    tp[i]+=1
                else:
                    fn[i]+=1
            elif probs[k]>=threshold:
                fp[i]+=1
    f1 = 2*tp / np.maximum(1,2*tp+fp+fn)
    return dict(macroF1=float(f1.mean()),microF1=float(2*tp.sum()/max(1,(2*tp+fp+fn).sum())),
                perClass=dict(zip(labels, f1.tolist())),support=(tp+fn).tolist())


def evaluate(network, baseline, filename):
    rows = [line.split("\t") for line in (ROOT/"ml"/filename).read_text().splitlines()]
    output = network.predict_spectrum([r[-1] for r in rows])
    matrix = np.zeros((8,8),dtype=int)
    previous = np.zeros_like(matrix)
    before = np.zeros_like(matrix)
    after = np.zeros_like(matrix)
    emotion, aspect = [], []
    for row,(tones,feelings,topics) in zip(rows,output):
        old = network.predict(row[-1])[0]
        truth = network.tones.index(row[0])
        matrix[truth,network.tones.index(max(tones,key=tones.get))]+=1
        previous[truth,network.tones.index(old)]+=1
        for net,table in [(baseline,before),(network,after)]:
            label = analyze_network(net,row[-1])["sentiment"]
            table[truth,network.tones.index(label)]+=1
        if len(row)==4:
            emotion.append((row[1].split(","),feelings))
            aspect.append((row[2].split(","),topics))
    report = dict(previous=metrics(previous),new=metrics(matrix),appBefore=metrics(before),appAfter=metrics(after))
    if emotion:
        report.update(emotion=multilabel(emotion,network.feelings),aspect=multilabel(aspect,network.topics,.85))
    print(filename,report["previous"]["accuracy"],report["new"]["accuracy"])
    print("app",report["appBefore"]["accuracy"],report["appAfter"]["accuracy"])
    return report


def run(install):
    torch.set_num_threads(3)
    path = HOME/"models/review-neural.pt"
    base = torch.load(path,weights_only=True,map_location="cpu")
    candidate = OUT/"spectrum.pt"
    state = torch.load(candidate,weights_only=True,map_location="cpu")
    if state["parent"]!=base["version"]:
        raise ValueError("Wrong baseline")
    fragments = OUT/"fragments.pt"
    base["fragments"] = torch.load(fragments,weights_only=True,map_location="cpu")
    version = "reviews-spectrum-"+hashlib.sha256(candidate.read_bytes()+fragments.read_bytes()).hexdigest()[:12]
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        bundle = Path(folder)/path.name
        atomic_save(bundle,{**base,"spectrum":state,"version":version})
        model = ReviewNetwork(bundle)
        baseline = ReviewNetwork(path)
        report = {name:evaluate(model,baseline,name) for name in
                  ["review-nuance-test.tsv","review-transfer.tsv","spectrum-test.tsv"]}
        human = [(text,labels) for part,text,labels in cedr() if part=="test"]
        annotated = [model.feelings[j] for j in (0,5,8,10)]
        output = model.predict_spectrum([t for t,_ in human])
        pairs = [([model.feelings[i] for i,v in enumerate(y) if v==1],pred[1])
                 for (_,y),pred in zip(human,output)]
        report["cedr"] = dict(n=len(human),**multilabel(pairs,annotated))
        print(report["cedr"])
        print(report["spectrum-test.tsv"]["emotion"])
        print(report["spectrum-test.tsv"]["aspect"])
        report.update(version=version, parent=base["version"])
        atomic_save(OUT/"spectrum-test.json",report)
        if install:
            backup = OUT/(base["version"]+".pt")
            if not backup.exists():
                shutil.copyfile(path,backup)
            shutil.copyfile(bundle, OUT/(version+".pt"))
            bundle.replace(path)
            print("Installed",version)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--install",action="store_true")
    run(parser.parse_args().install)
