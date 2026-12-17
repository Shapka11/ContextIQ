"""Experimental detector for praise followed by an adverse outcome."""
import random
import torch
from torch.nn import functional as F
from ml.review_fragments import FragmentClassifier, fragments, praise_tail
from ml.review_network import ReviewNetwork, encode, pad_sequence
from ml.train_neural import ROOT, OUT, HOME, key, atomic_save
from ml.train_anger import metric

# Split by outcome, not by punctuation or word order.
PRAISE = "браво|спасибо|отлично|просто супер|как здорово|прекрасно|замечательно|вот это сервис|обожаю|класс|великолепно|какая забота".split("|")
FAIL = "опять не работает|снова сломалось|потеряли заказ|пришёл брак|опять ошибка|три часа ожидания|ждал целую вечность|жду уже неделю|списали дважды|деньги сняли два раза|опять не могу зайти|снова не открывается|курьер не пришел|доставка задержалась на неделю|никто не отвечает|не вернули деньги|опять все зависло|прислали другой товар|положили пустую коробку|не привезли ничего|испортил настроение|за испорченный вечер|за сломанный товар|за час ожидания|прислали не тот цвет|когда приходится ждать|опять вылетает|за сорванный заказ|ждал до ночи|привезли сломанный телефон|снова сняли оплату|опять все пропало".split("|")
GOOD = "все нравится|спасибо за доставку|за помощь|быстро ответили|быстро вернули деньги|вовремя привезли|проблему решили|теперь работает|все исправили|курьер приехал|мне очень понравилось|быстро починили|все в порядке|не пришлось ждать|больше не вылетает|помогли вернуть деньги|решили вопрос|за хорошую работу|за качественный товар|за отличную упаковку|не списали лишнего|теперь могу войти|все пришло|за быстрый ответ|доставили раньше срока|сразу заменили брак|больше не зависает|заработало".split("|")


def rows(dev):
    rng = random.Random(51+dev)
    bad = FAIL[-6:] if dev else FAIL[:-6]
    good = GOOD[-5:] if dev else GOOD[:-5]
    sample = {}
    held = {key(l.split("\t")[-1]) for l in (ROOT/"ml/irony-test.tsv").read_text().splitlines()}
    for intro in PRAISE:
        for i,clause in enumerate(bad):
            filler = rng.choice(["в очередной раз ", "у меня ", "у нас ", "на этот раз ", "в итоге ", "вчера ", "сегодня ", "опять "])
            positive = rng.choice(good)
            for text,label in [
                (intro+rng.choice([", ","! ",". "," "])+clause,1),
                (intro+", "+rng.choice(good),0),
                (intro+", но "+clause,0),
                (rng.choice(["товар отличный","мне понравилось","звук хороший","все хорошо"])+", но "+clause,0),
                (clause+", "+intro+" за помощь",0),
                (intro+", "+filler+clause,1),
                (intro+"! "+filler+positive,0),
                (intro+" за "+rng.choice(["внимание","ответ","скидку","совет","оперативность","консультацию","подарок","бонус"]),0),
                (intro+", "+rng.choice(["что решили проблему","деньги пришли","что помогли","всё исправно","всё отлично","мне нравится","заказ получил","так держать"]),0),
                (filler+clause,0),
                (clause,0),
            ]:
                tail=praise_tail(text)
                if tail and key(text) not in held:
                    sample[key(tail)]=(tail,label)
    return list(sample.values())


@torch.no_grad()
def features(net,data):
    texts,y=zip(*data)
    z=[]
    for i in range(0,len(data),48):
        x=[encode(t,net.spectrum_vocab) for t in texts[i:i+48]]
        z.append(net.spectrum(pad_sequence(x,batch_first=True)))
    return [fragments(t) for t in texts],torch.cat(z),torch.tensor(y,dtype=torch.float)


def run():
    torch.set_num_threads(3)
    torch.manual_seed(55)
    net=ReviewNetwork(HOME/"models/review-neural.pt")
    model=FragmentClassifier()
    x,z,y=features(net,rows(False))
    training={key(t) for t,_ in rows(False)}
    vx,vz,vy=features(net,[(t,y) for t,y in rows(True) if key(t) not in training])
    opts=[torch.optim.SparseAdam(model.lookup.parameters(),lr=.004),
          torch.optim.AdamW(model.context.parameters(),lr=.005)]
    best=-1
    for epoch in range(24):
        model.train()
        for ids in torch.randperm(len(x)).split(64):
            out=model([x[j] for j in ids],z[ids])
            loss=F.binary_cross_entropy_with_logits(out,y[ids],pos_weight=torch.tensor(2.))
            for opt in opts:
                opt.zero_grad(set_to_none=True)
            loss.backward()
            for opt in opts:
                opt.step()
        model.eval()
        with torch.no_grad():
            validation=metric(model(vx,vz).sigmoid()>=.65,vy)
            if validation["f1"]>best:
                best=validation["f1"]
                selected=epoch+1
                atomic_save(OUT/"irony.pt",model.state_dict())
    model.load_state_dict(torch.load(OUT/"irony.pt",weights_only=True))
    test=[(line[2:],int(line[0])) for line in (ROOT/"ml/irony-test.tsv").read_text().splitlines()]
    tx,tz,ty=features(net,[(praise_tail(t),y) for t,y in test])
    pred=model(tx,tz).detach().sigmoid()*torch.tensor([bool(praise_tail(t)) for t,y in test])
    print(len(x),len(vx),selected,best,metric(pred>=.65,ty))
    for (text,label),p in zip(test,pred):
        print(label,round(p.item(),2),text)


if __name__=="__main__":
    run()
