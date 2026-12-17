import argparse
import hashlib
import shutil
import torch

from ml.train_anger import metric
from ml.train_neural import ROOT, HOME, OUT, atomic_save
from ml.review_network import ReviewNetwork


def run(install):
    torch.set_num_threads(2)
    path=HOME/"models/review-neural.pt"
    base=torch.load(path,weights_only=True,map_location="cpu")
    weights=OUT/"irony.pt"
    version="reviews-spectrum-"+hashlib.sha256(weights.read_bytes()+base["version"].encode()).hexdigest()[:12]
    candidate=OUT/(version+".pt")
    atomic_save(candidate,{**base,"version":version,"irony":torch.load(weights,weights_only=True)})
    net=ReviewNetwork(candidate)
    report=dict(parent=base["version"],version=version)
    for name in ("irony-test.tsv","irony-holdout.tsv","review-nuance-test.tsv","review-transfer.tsv","spectrum-test.tsv"):
        rows=[line.split("\t") for line in (ROOT/"ml"/name).read_text().splitlines()]
        pred=torch.tensor([net.possible_irony(r[-1]) for r in rows])
        result=metric(pred,torch.tensor([int(r[0]) for r in rows])) if name.startswith("irony") else {}
        result["flagged"]=[r[-1] for r,p in zip(rows,pred) if p]
        report[name]=result
        print(name,result)
    atomic_save(OUT/"irony-report.json",report)
    if install:
        backup=OUT/(base["version"]+".pt")
        if not backup.exists():
            shutil.copyfile(path,backup)
        tmp=path.with_suffix(".next")
        shutil.copyfile(candidate,tmp)
        tmp.replace(path)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--install",action="store_true")
    run(parser.parse_args().install)
