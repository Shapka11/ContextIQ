"""Final short-text adaptation with replay of ordinary reviews."""
import argparse
import json
import random
import time

import torch
from torch.nn import functional as F

from ml.finetune_reviews import HOME, OUT, atomic_save, batches, evaluate, pack, text_data
from ml.review_network import TextEncoder
from ml.review_nuances import EXAMPLES, LABELS, generate, materialize

# Minimal pairs and short paraphrases from the application domain.
SHORT = {
    "positive": "доволен|очень понравилось|остался доволен|я доволен|понравилось|проблем не было|мне понравилось|хорошо|все устроило|сервис понравился|лучше всех|здорово|хорошая доставка|с вами приятно работать|все нравится|не пожалел|быстро и удобно|не разочаровали",
    "negative": "не доволен|ужас|всё ужасно|очень плохо|не устроило|не нравится|не помогли|не советую|отвратительно|всё сломалось|ужасное качество|постоянные ошибки|неудобно|я недоволен|не рекомендую|стало только хуже|это провал|просто ужас|так и не решили проблему|проблему не решили",
    "neutral": "где забрать|отправили вчера|как вернуть товар|товар получил|можно заказать|это мой заказ|как связаться с поддержкой|заказ пришел|когда привезут|подскажите пожалуйста|когда будет в наличии|нужна информация|посылку забрал|привезли сегодня",
    "mostly_negative": "не особо понравилось|далеко не идеально|не так хорошо|это не очень|мне не очень|есть минусы|скорее плохо|не все так уж хорошо|не так уж и хорошо|не так все хорошо|качество могло быть лучше|в целом не очень|чуть хуже чем я думал|немного не понравилось|не совсем то что ожидал|не очень удобно|не вполне доволен|вроде бы ничего но хотелось лучше",
    "mostly_positive": "нормально|не так уж плохо|очень даже неплохо|есть небольшие минусы но в целом неплохо|не так все плохо|не все так уж плохо|в целом понравилось|не без недостатков но неплохо|можно лучше но и так хорошо|мне скорее нравится|немного дороговато но хорошо|в принципе неплохо|в целом неплохой сервис|есть недостатки но доволен|не так плохо как думал",
    "mixed": "есть плюсы и минусы|впечатление двоякое|есть хорошее и плохое|качество хорошее но доставка плохая|мне понравилось но раньше было лучше|сам товар хороший а сервис ужасный|сначала не работало потом исправили|хорошо но раньше было лучше|одновременно нравится и нет|с одной стороны хорошо с другой плохо|сервис отличный но цена ужасная|сначала проблема потом все исправили",
}


def examples(split):
    for label, pair in EXAMPLES.items():
        phrases = pair[int(split == "validation")]
        prefixes = ["", "мне кажется ", "по итогу "]
        if split == "train":
            phrases += "|" + SHORT[label]
            prefixes = ["", "я считаю ", "в общем ", "честно ", "вот ", "в итоге ", "по мне ", "как по мне "]
        for phrase in phrases.split("|"):
            for prefix in prefixes:
                for suffix in ("", "!", ".") if split == "train" else ("",):
                    yield (prefix, phrase, suffix), label


def run(resume=False):
    start = time.monotonic()
    torch.set_num_threads(5)
    random.seed(905)
    torch.manual_seed(905)
    state = torch.load(OUT / "nuance.best.pt", weights_only=True, map_location="cpu")
    vocab = state["vocab"]
    model = TextEncoder(len(vocab) + 2)
    model.sentiment = torch.nn.Linear(128, 6)
    model.load_state_dict(state["weights"])
    data, _ = text_data(HOME / "raw")
    for key in data:
        data[key] = [r for r in data[key] if r[1] >= 0]
    short = materialize(examples("train"), vocab)
    check = materialize(examples("validation"), vocab)
    valid = materialize(generate("validation", data["validation"], 1, 2000), vocab)
    held = {tuple(x.tolist()) for x, _, _ in check + valid + data["validation"] + data["test"]}
    short = [r for r in short if tuple(r[0].tolist()) not in held]
    report = dict(short=len(short), history=[])
    optimizer = torch.optim.AdamW(model.parameters(), lr=5e-5)
    best = -1
    first = 0
    if resume:
        report = json.loads((OUT / "nuance-short.json").read_text())
        model.load_state_dict(torch.load(OUT / "nuance.short.pt", weights_only=True)["weights"])
        best = report["history"][report["selected"]]["score"]
        first = len(report["history"])
        for epoch in range(1, first):
            random.sample(data["train"], 9000)
    for epoch in range(first, 9):
        if epoch:
            replay = random.sample(data["train"], 9000)
            extra = materialize(generate("train", data["train"], 404 + epoch, 2600), vocab)
            rows = short + [r for r in replay + extra if tuple(r[0].tolist()) not in held]
            model.train()
            for batch in batches(rows, 96, True):
                x, y = pack(batch)
                optimizer.zero_grad(set_to_none=True)
                loss = F.cross_entropy(model.sentiment(model(x)), y, label_smoothing=.04)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.)
                optimizer.step()
        brief = evaluate(model, check)
        general = evaluate(model, data["validation"])
        semantic = evaluate(model, valid)
        score = .4 * brief["macroF1"] + .3 * general["macroF1"] * 2 + .3 * semantic["macroF1"]
        report["history"].append(dict(brief=brief, general=general, semantic=semantic, score=score))
        print(epoch, round(time.monotonic()-start), score, brief["macroF1"], general["macroF1"]*2, flush=True)
        if score > best:
            best = score
            report["selected"] = epoch
            atomic_save(OUT / "nuance.short.pt", {**state, "weights": model.state_dict()})
        atomic_save(OUT / "nuance-short.json", report)
    model.load_state_dict(torch.load(OUT / "nuance.short.pt", weights_only=True)["weights"])
    report["test"] = evaluate(model, data["test"])
    report["seconds"] = round(time.monotonic() - start)
    atomic_save(OUT / "nuance-short.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--resume", action="store_true")
    run(parser.parse_args().resume)
