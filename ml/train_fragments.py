import random
import re
import sys
import csv
import torch
from torch.nn import functional as F
from ml.review_fragments import FragmentHead, fragments
from ml.spectrum_data import synthetic, cedr
from ml.train_neural import HOME, OUT, ROOT, atomic_save, key
from ml.data import group_split
from ml.refine_contrast import neutral_examples
sys.path.insert(0,str(ROOT/"ai-service"))
from app.services.review_details import CUES, TOPICS


def run():
    torch.set_num_threads(2)
    torch.manual_seed(55)
    rng = random.Random(55)
    data = {"train":[], "validation":[]}
    held = {key(line.split("\t")[-1]) for name in ("review-nuance-test.tsv","review-transfer.tsv","spectrum-test.tsv")
            for line in (ROOT/"ml"/name).read_text().splitlines()}
    for part,text,labels in cedr():
        if part=="train" and key(text) not in held:
            data[part].append((fragments(text),labels+[-1.]*12))
        else:
            held.add(key(text))
    for part,size in [("validation",2000),("train",18000)]:
        for text,_,labels,topic in synthetic(part=="train",22,size):
            if key(text) in held:
                continue
            held.add(key(text))
            target = [float(j in labels) for j in range(12)]+[float(j==topic) for j in range(12)]
            data[part].append((fragments(text),target))
    # Add ordinary reviews and context-free messages as background.
    # These weak labels teach the model to abstain when no cues appear.
    background = []
    with (HOME/"raw/reviews.tsv").open(encoding="utf-8-sig") as source:
        for row in csv.DictReader(source,delimiter="\t"):
            text = row["review"]
            group = key(text)
            if group not in held and group_split(group)=="train" and len(text)<170:
                background.append(text)
    rng.shuffle(background)
    phrases = [text for text in background[:9000]]
    phrases.extend("".join(parts) for parts,_ in neutral_examples(rng))
    phrases.extend(["не все так хорошо","не все так плохо","дважды списали оплату","где мой заказ","вчера получил заказ",
                    "не так уж плохо","не так хорошо","это плохо","это хорошо","когда привезут","заказ получил вчера"]*12)
    weak = []
    for text in phrases:
        norm=text.lower().replace("ё","е")
        if key(text) in held:
            continue
        target=[float(bool(re.search(r"(?<!не )(?<!не очень )\b(?:"+p+")",norm))) for p in CUES.values()]
        target.extend(float(bool(re.search(r"\b(?:"+p+")",norm))) for p in TOPICS.values())
        weak.append((fragments(text),target))
    model = FragmentHead()
    opts = [torch.optim.SparseAdam(model.lookup.parameters(),lr=.004),torch.optim.AdamW(model.head.parameters(),lr=.004)]
    best = -1
    for epoch in range(12):
        if not epoch:
            data["train"].extend(weak)
        rng.shuffle(data["train"])
        for part,rows in data.items():
            train = part=="train"
            model.train(train)
            tp,fp,fn = torch.zeros(3,24)
            for i in range(0,len(rows),128):
                ids,target = zip(*rows[i:i+128])
                y = torch.tensor(target)
                with torch.set_grad_enabled(train):
                    out = model(ids)
                    if train:
                        valid = y>=0
                        loss = F.binary_cross_entropy_with_logits(out[valid],y[valid],pos_weight=torch.tensor(2.))
                        for opt in opts:
                            opt.zero_grad(set_to_none=True)
                        loss.backward()
                        for opt in opts:
                            opt.step()
                    else:
                        tp += ((out>0)&(y==1)).sum(0)
                        fp += ((out>0)&(y==0)).sum(0)
                        fn += ((out<=0)&(y==1)).sum(0)
        f1 = 2*tp/(2*tp+fp+fn).clamp(min=1)
        print(epoch, f1[:12].mean().item(), f1[12:].mean().item(),flush=True)
        if f1.mean().item()>best:
            best=f1.mean().item()
            atomic_save(OUT/"fragments.pt",model.state_dict())


if __name__=="__main__":
    run()
