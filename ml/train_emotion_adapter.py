"""Train a small residual classifier without changing sentiment or vocal affect."""
import argparse
import hashlib
import random

import torch
from torch.nn import functional as F
from torch.nn.utils.rnn import pad_sequence

from ml.review_fragments import EmotionAdapter, fragments
from ml.review_network import ReviewNetwork, encode
from ml.spectrum_data import cedr, synthetic, EMOTIONS
from ml.refine_short_reviews import examples
from ml.refine_contrast import neutral_examples
from ml.train_neural import HOME, OUT, atomic_save, key

IDX = list(EmotionAdapter.indices)


@torch.no_grad()
def prepare(net, rows):
    items = [fragments(t) for t,_ in rows]
    labels = torch.tensor([y for _,y in rows])[:,IDX]
    features, original = [], []
    for i in range(0,len(rows),48):
        tokens = [encode(t,net.spectrum_vocab) for t,_ in rows[i:i+48]]
        z = net.spectrum(pad_sequence(tokens,batch_first=True))
        features.append(z)
        lexical = net.fragments(items[i:i+48]).sigmoid()[:,:12]
        original.append(.35*net.spectrum.emotion(z).sigmoid()+.65*lexical)
    return items, torch.cat(features), labels, torch.cat(original)


def stats(scores, labels):
    pred = scores >= .65
    truth = labels.bool()
    tp = (pred & truth).sum(0).float()
    f1 = 2*tp/(pred.sum(0)+truth.sum(0)).clamp_min(1)
    return dict(macroF1=f1.mean().item(), perClass=dict(zip([EMOTIONS[i] for i in IDX],f1.tolist())),
                truePositive=tp.tolist(), predicted=pred.sum(0).tolist(), actual=truth.sum(0).tolist())


@torch.no_grad()
def calibrate(model, data):
    items,z,y,orig = data
    new = model(items,z).sigmoid()
    # Search only on validation labels. Include the unchanged model as an option.
    options = [(0.,.65)]+[(alpha,t/100) for alpha in (.25,.5,.75,1.) for t in range(35,81,5)]
    values = torch.tensor(options)
    combined = orig[None,:,IDX].lerp(new[None,:,:],values[:,0,None,None])
    predictions = combined >= values[:,1,None,None]
    tp = (predictions*y).sum(1)
    f = 2*tp/(predictions.sum(1)+y.sum(0)).clamp_min(1)
    alpha,threshold = values[f.argmax(0)].T
    model.blend.copy_(alpha)
    model.offset.copy_(torch.tensor(.65).logit()-threshold.logit())
    return stats(model.apply_scores(items,z,orig)[:,IDX],y)


def run(background_enabled=False):
    torch.set_num_threads(4)
    torch.manual_seed(713)
    rng = random.Random(713)
    path = HOME/"models/review-neural.pt"
    net = ReviewNetwork(path)
    assert net.feelings == EMOTIONS and net.adapter is None
    data = {"train":[], "validation":[], "test":[]}
    held = set()
    for part,t,y in cedr():
        data[part].append((t,y))
        held.add(key(t))
    counts = {p:len(rows) for p,rows in data.items()}
    for text,_,labels,_ in synthetic(True,713,1800):
        if key(text) not in held:
            data["train"].append((text,[float(i in labels) for i in range(12)]))
            held.add(key(text))
    # Weak negatives: reservations and factual messages often carry no explicit
    # joy, surprise, anger or sadness. Other emotion labels are not optimized.
    background = [p for p,label in examples("train") if label in ("mostly_positive","mostly_negative","neutral")]
    background += [p for p,_ in neutral_examples(random.Random(97))]
    for parts in (background if background_enabled else []):
        text = "".join(parts)
        if key(text) not in held and not any(w in text.lower() for w in ("рад", "груст", "расстро", "зол", "удив")):
            data["train"].append((text,[0.]*12))
            held.add(key(text))
    print(counts,len(data["train"]),flush=True)
    items,z,y,_ = prepare(net,data["train"])
    dev = prepare(net,data["validation"])
    model = EmotionAdapter()
    opts = [torch.optim.SparseAdam(model.lookup.parameters(),lr=.002),
            torch.optim.AdamW([*model.head.parameters(),*model.context.parameters()],lr=.003)]
    report = dict(parent=net.version,counts=counts,trainTotal=len(items),history=[],
                  baseline=stats(dev[3][:,IDX],dev[2]))
    best = -1
    checkpoint = OUT/"emotion-adapter.pt"
    for epoch in range(1,21):
        model.train()
        order = list(range(len(items)))
        rng.shuffle(order)
        for start in range(0,len(order),96):
            ids = order[start:start+96]
            out = model([items[j] for j in ids],z[ids])
            loss = F.binary_cross_entropy_with_logits(out,y[ids],pos_weight=torch.tensor([2.,4.,5.,2.]))
            for opt in opts:
                opt.zero_grad(set_to_none=True)
            loss.backward()
            for opt in opts:
                opt.step()
        model.eval()
        score = calibrate(model,dev)
        report["history"].append(score)
        print(epoch,score["macroF1"],score["perClass"],flush=True)
        if score["macroF1"]>best:
            best=score["macroF1"]
            report["selected"]=epoch
            atomic_save(checkpoint,model.state_dict())
        if epoch-report["selected"]>=5:
            break
    model.load_state_dict(torch.load(checkpoint,weights_only=True))
    items,z,y,base = prepare(net,data["test"])
    report["before"]=stats(base[:,IDX],y)
    report["after"]=stats(model.apply_scores(items,z,base)[:,IDX],y)
    report["blend"]=model.blend.tolist()
    report["offset"]=model.offset.tolist()
    state = torch.load(path,weights_only=True,map_location="cpu")
    version = "reviews-spectrum-"+hashlib.sha256(checkpoint.read_bytes()+net.version.encode()).hexdigest()[:12]
    report["version"]=version
    atomic_save(OUT/(version+".pt"),{**state,"version":version,"adapter":model.state_dict()})
    atomic_save(OUT/"emotion-adapter.json",report)
    print(report["before"],report["after"],flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--background",action="store_true")
    run(parser.parse_args().background)
