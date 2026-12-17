"""Fine tune a private copy of the spectrum transformer for anger."""
import random
import torch
from torch.nn import functional as F
from ml.train_anger import metric
from ml.review_network import ReviewNetwork, encode, pad_sequence
from ml.train_neural import HOME, OUT, batches, atomic_save
from ml.spectrum_data import cedr, synthetic


def run():
    torch.set_num_threads(4)
    torch.manual_seed(343)
    random.seed(343)
    net=ReviewNetwork(HOME/"models/review-neural.pt")
    rows=list(cedr())
    data={s:[(encode(t,net.spectrum_vocab),float(l[8]),t) for p,t,l in rows if p==s]
          for s in ("train","validation","test")}
    for t,_,labels,_ in synthetic(True,150,900):
        data["train"].append((encode(t,net.spectrum_vocab),float(8 in labels),t))
    baseline={}
    for s in ("validation","test"):
        baseline[s]=torch.tensor([p[1]["Гнев"] for p in net.predict_spectrum([r[2] for r in data[s]])])
    model=net.spectrum
    model.emotion=torch.nn.Linear(128,1)
    opt=torch.optim.AdamW([dict(params=model.encoder.parameters(),lr=.00008),
                           dict(params=model.tokens.parameters(),lr=.0002),
                           dict(params=model.emotion.parameters(),lr=.002)])
    @torch.no_grad()
    def evaluate(split):
        model.eval()
        prob=[]
        for i in range(0,len(data[split]),64):
            batch=data[split][i:i+64]
            prob.extend(model.emotion(model(pad_sequence([r[0] for r in batch],batch_first=True))).flatten().sigmoid().tolist())
        return torch.tensor(prob),torch.tensor([r[1] for r in data[split]])
    best=-1
    for epoch in range(1,11):
        model.train()
        for batch in batches(data["train"],64,True):
            x,y,_=zip(*batch)
            out=model.emotion(model(pad_sequence(x,batch_first=True))).flatten()
            loss=F.binary_cross_entropy_with_logits(out,torch.tensor(y),pos_weight=torch.tensor(6.))
            model.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(),1.)
            opt.step()
        prob,y=evaluate("validation")
        for alpha in (.25,.5,.75,1.):
            for threshold in (.4,.45,.5,.55,.6,.65,.7):
                m=metric(baseline["validation"].lerp(prob,alpha)>=threshold,y)
                if m["f1"]>best:
                    best=m["f1"]
                    params=dict(epoch=epoch,alpha=alpha,threshold=threshold,validation=m)
                    atomic_save(OUT/"anger-encoder.pt",dict(weights=model.state_dict(),**params))
        print(epoch,params,flush=True)
        if epoch-params["epoch"]>=3:
            break
    model.load_state_dict(torch.load(OUT/"anger-encoder.pt",weights_only=True)["weights"])
    prob,y=evaluate("test")
    params["test"]=metric(baseline["test"].lerp(prob,params["alpha"])>=params["threshold"],y)
    print(params)
    atomic_save(OUT/"anger-encoder.json",params)


if __name__=="__main__":
    run()
