"""Fine tune an isolated copy of the text transformer with partially observed labels."""
import random
import time
from collections import Counter

import torch
from torch import nn
from torch.nn import functional as F
from torch.nn.utils.rnn import pad_sequence

from ml.train_neural import HOME, OUT, ROOT, atomic_save, batches, key, metrics, text_data
from ml.review_network import TextEncoder, encode, words
from ml.review_nuances import LABELS, materialize
from ml.refine_contrast import contrasts
from ml.refine_short_reviews import examples
from ml.spectrum_data import ASPECTS, EMOTIONS, cedr, synthetic

LABELS8 = LABELS + ["very_negative", "very_positive"]


def init(parent, vocab):
    model = TextEncoder(len(vocab)+2)
    old = parent["weights"]
    with torch.no_grad():
        embedding = model.tokens.weight
        embedding[:len(old["tokens.weight"])].copy_(old["tokens.weight"])
        model.sentiment = nn.Linear(128, 6)
        model.load_state_dict({**old, "tokens.weight": embedding})
        model.sentiment = nn.Linear(128, 8)
        for k, param in model.sentiment.named_parameters():
            param[:6].copy_(old["sentiment."+k])
            param[6:].copy_(old["sentiment."+k][[0,2]])
        model.sentiment.bias[6:] -= 1.5
        model.emotion = nn.Linear(128, 12)
        model.topic = nn.Linear(128, 12)
    return model


def forward(model, batch):
    x, y, labels, topics = zip(*batch)
    z = model(pad_sequence(x, batch_first=True))
    return model.sentiment(z), model.emotion(z), model.topic(z), torch.tensor(y), torch.tensor(labels), torch.tensor(topics)


@torch.no_grad()
def validate(model, rows):
    model.eval()
    matrix = torch.zeros(8,8, dtype=torch.long)
    stats = torch.zeros(3,24)
    for batch in batches(rows, 96):
        s,e,t,y,l,a = forward(model,batch)
        mask = y>=0
        matrix += (8*y[mask]+s.argmax(1)[mask]).bincount(minlength=64).view(8,8)
        truth = torch.cat([l,a],1)
        pred = torch.cat([e,t],1)>0
        stats[0] += (pred & (truth==1)).sum(0)
        stats[1] += (pred & (truth==0)).sum(0)
        stats[2] += (~pred & (truth==1)).sum(0)
    tp,fp,fn = stats
    f1 = 2*tp/(2*tp+fp+fn).clamp(min=1)
    return dict(count=len(rows),tone=metrics(matrix.numpy()), f1=f1.tolist(), support=(tp+fn).tolist())


def main():
    start = time.monotonic()
    torch.manual_seed(127)
    torch.set_num_threads(4)
    random.seed(127)
    parent = torch.load(HOME/"models/review-neural.pt", weights_only=True,map_location="cpu")
    base = parent["nuance"]
    assert base["labels"] == LABELS
    vocab = base["vocab"].copy()
    raw,_ = text_data(HOME/"raw")
    human = list(cedr())
    for text, *_ in synthetic(True, 7, 4000):
        for word in words(text):
            vocab.setdefault(word, len(vocab)+2)
    model = init(base, vocab)
    unknown = [-1.] * 12
    official = {k:[] for k in raw}
    for split,text,labels in human:
        official[split].append((encode(text,vocab),-1,labels,unknown))
    def make(seed, size, train):
        unique = {}
        for text,tone,labels,topic in synthetic(train,seed,size):
            target = [float(j in labels) for j in range(12)]
            aspects = [float(j==topic) for j in range(12)]
            unique[key(text)] = (encode(text,vocab),tone,target,aspects)
        return list(unique.values())
    dev = make(9,2400,False)
    def plain(rows):
        return [(x,y,unknown,unknown) for x,y,_ in rows if y>=0]
    normal = {k:plain(v) for k,v in raw.items()}
    olddev = plain(materialize(examples("validation"),vocab))
    excluded = {tuple(r[0].tolist()) for r in dev+olddev+normal["test"]+normal["validation"]+official["test"]+official["validation"]}
    for name in ("review-nuance-test.tsv","review-transfer.tsv","spectrum-test.tsv"):
        path = ROOT/"ml"/name
        if path.exists():
            excluded.update(tuple(encode(line.split("\t")[-1],vocab).tolist()) for line in path.read_text().splitlines())
    train = [r for r in normal["train"] if tuple(r[0].tolist()) not in excluded]
    optimizer = torch.optim.AdamW([
        dict(params=model.encoder.parameters(),lr=7e-5),dict(params=model.tokens.parameters(),lr=.0005),
        dict(params=model.pool.parameters(),lr=.0002),dict(params=model.position.parameters(),lr=3e-5),
        dict(params=model.emotion.parameters(),lr=.002),dict(params=model.topic.parameters(),lr=.002),
        dict(params=model.sentiment.parameters(),lr=.0003)])
    report = dict(parent=parent["version"],labels=LABELS8,emotions=EMOTIONS,topics=ASPECTS,history=[])
    best = -1
    short = plain(materialize(examples("train"),vocab))
    for epoch in range(1,17):
        synthetic_rows = make(100+epoch,12000,True)
        replay = plain(materialize(contrasts(random.Random(700+epoch)),vocab))
        extra = synthetic_rows + replay + short + official["train"]
        rows = random.sample(train,14500) + [r for r in extra if tuple(r[0].tolist()) not in excluded]
        print("epoch",epoch,len(rows),Counter(r[1] for r in rows),flush=True)
        model.train()
        for batch in batches(rows,96,True):
            s,e,t,y,l,a = forward(model,batch)
            loss = s.sum()*0
            if (y>=0).any():
                loss = loss + F.cross_entropy(s,y,ignore_index=-1,label_smoothing=.02,
                          weight=torch.tensor([1.,1.,1.,1.,1.,1.,2.,2.]))
            for logits,target,scale in [(e,l,1.3),(t,a,.7)]:
                valid = target>=0
                if valid.any():
                    loss = loss + scale*F.binary_cross_entropy_with_logits(
                        logits[valid],target[valid],pos_weight=torch.tensor(3.))
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(),1.)
            optimizer.step()
        sim = validate(model,dev)
        natural = validate(model,official["validation"])
        mainset = validate(model,normal["validation"])
        brief = validate(model,olddev)
        score = (.25*sum(sim["f1"][:12])/12 + .15*sum(sim["f1"][12:])/12 +
                 .2*sum(natural["f1"][j] for j in (0,5,8,10))/4 +
                 .2*mainset["tone"]["accuracy"] + .1*sum(brief["tone"]["f1"][:6])/6 + .1*sim["tone"]["macroF1"])
        report["history"].append(dict(epoch=epoch,synthetic=sim,cedr=natural,ordinary=mainset,short=brief,score=score))
        print("validation",round(time.monotonic()-start),score,mainset["tone"]["accuracy"],sum(sim["f1"][:12])/12,flush=True)
        if score>best:
            best=score
            report["selected"]=epoch
            atomic_save(OUT/"spectrum.pt", dict(weights=model.state_dict(),vocab=vocab,labels=LABELS8,
                        emotions=EMOTIONS,topics=ASPECTS,parent=parent["version"]))
        atomic_save(OUT/"spectrum.json",report)
        if epoch-report["selected"]>=4 or time.monotonic()-start>5400:
            break
    model.load_state_dict(torch.load(OUT/"spectrum.pt",weights_only=True)["weights"])
    report["cedrTest"]=validate(model,official["test"])
    report["ordinaryTest"]=validate(model,normal["test"])
    report["seconds"]=round(time.monotonic()-start)
    atomic_save(OUT/"spectrum.json",report)
    print("complete",report["seconds"],flush=True)


if __name__=="__main__":
    main()
