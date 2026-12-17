"""Refine anger on CEDR; tune blending and threshold only on validation."""
import argparse
import random
import torch
from torch.nn import functional as F
from ml.train_emotion_adapter import prepare
from ml.review_fragments import FragmentClassifier
from ml.review_network import ReviewNetwork
from ml.train_neural import HOME, OUT, atomic_save
from ml.spectrum_data import cedr


def metric(pred, y):
    tp = int((pred*y).sum())
    return dict(f1=2*tp/max(1,int(pred.sum()+y.sum())), correct=tp, predicted=int(pred.sum()), actual=int(y.sum()))


def run(context):
    torch.set_num_threads(3)
    torch.manual_seed(445)
    rng = random.Random(445)
    net = ReviewNetwork(HOME/"models/review-neural.pt")
    rows = list(cedr())

    @torch.no_grad()
    def features(name):
        subset = [(t,l) for s,t,l in rows if s==name]
        x,z,y,probs = prepare(net,subset)
        baseline = net.adapter.apply_scores(x,z,probs)[:,8]
        if context=="original":
            from ml.review_network import encode, pad_sequence
            features = []
            for start in range(0,len(subset),48):
                tokens=[encode(t,net.vocab) for t,_ in subset[start:start+48]]
                features.append(net.text(pad_sequence(tokens,batch_first=True)))
            z = torch.cat(features)
        return x,z,y[:,2],baseline

    x,z,y,_ = features("train")
    vx,vz,vy,old = features("validation")
    print("train",len(x),int(y.sum()),"validation",metric(old>=.65,vy),flush=True)
    model = FragmentClassifier()
    opts = [torch.optim.SparseAdam(model.lookup.parameters(),lr=.004),
            torch.optim.AdamW(model.context.parameters(),lr=.004)]
    best = -1
    for epoch in range(1,13):
        model.train()
        order = list(range(len(x)))
        rng.shuffle(order)
        for start in range(0,len(order),96):
            ids = order[start:start+96]
            out = model([x[i] for i in ids],z[ids])
            loss = F.binary_cross_entropy_with_logits(out,y[ids],pos_weight=torch.tensor(7.))
            for opt in opts:
                opt.zero_grad(set_to_none=True)
            loss.backward()
            for opt in opts:
                opt.step()
        model.eval()
        with torch.no_grad():
            pred = model(vx,vz).sigmoid()
            for blend in (.25,.5,.75,1.):
                raw = old.lerp(pred,blend)
                for threshold in (.35,.4,.45,.5,.55,.6,.65,.7,.75):
                    result=metric(raw>=threshold,vy)
                    if result['f1']>best:
                        best=result['f1']
                        selected=dict(context=context,epoch=epoch, blend=blend, threshold=threshold, validation=result)
                        atomic_save(OUT/"anger.pt",dict(weights=model.state_dict(),**selected))
        if epoch-selected["epoch"]>=4:
            break
    model.load_state_dict(torch.load(OUT/"anger.pt",weights_only=True)["weights"])
    tx,tz,ty,old = features("test")
    with torch.no_grad():
        raw=old.lerp(model(tx,tz).sigmoid(),selected["blend"])
    report=dict(parent=net.version,before=metric(old>=.65,ty),after=metric(raw>=selected["threshold"],ty),**selected)
    atomic_save(OUT/"anger.json",report)
    print(report)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--context",choices=["original","spectrum"],default="original")
    run(parser.parse_args().context)
