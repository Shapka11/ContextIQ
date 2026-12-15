"""Refine the installed six-class text encoder. Never overwrite the serving bundle."""
import random
from collections import Counter

import torch
from torch.nn import functional as F
from ml.finetune_reviews import HOME, OUT, atomic_save, batches, evaluate, pack, text_data
from ml.review_network import TextEncoder, encode
from ml.review_nuances import LABELS, materialize
from ml.refine_short_reviews import examples

GOOD = "товар качественный|сервис отличный|мне нравится|сделано хорошо|всё понравилось|работает отлично|качество меня устроило|я осталась довольна|приятная ткань|цвет красивый|привезли быстро|доставка вовремя|поддержка помогла|вещь отличная|удобно пользоваться|цена радует|выглядит красиво|всё подошло|материал хороший|приложение удобное|сидит прекрасно|отличная работа|всё супер|быстро ответили|заказом доволен|я доволен|покупка удачная|всё устроило|мне понравился товар|хорошая цена".split("|")
BAD = "качество ужасное|доставка подвела|товар сломался|сервис ужасный|не работает|поддержка не отвечает|не подошло|размер не соответствует|цвет совсем другой|ужасная доставка|обслуживание плохое|очень дорого|пришёл брак|ждал целый месяц|ткань плохая|всё развалилось|деньги не вернули|курьер опоздал|приложение зависает|материал отвратительный|не рекомендую|пошито плохо|пришлось вернуть|сотрудники хамят|цена завышена|пришло с дыркой|вещь плохая|я разочарован|больше не куплю|не понравилось".split("|")
MINOR = "немного дорого|чуть великовато|есть небольшие минусы|есть пара мелочей|мелкие недостатки|доставка чуть задержалась|есть недочеты|маленький минус|есть нюансы|коробка немного помята|цена немного выше|цвет немного другой|чуть маловато|пришлось немного подождать|есть к чему придраться|можно было и лучше|не идеально|немного смущает запах|немного длиннее чем надо".split("|")
OK = "терпимо|вроде нормально|в принципе нормально|можно носить|пользоваться можно|вроде ничего|в целом нормально|не ужасно|выглядит нормально|не самый плохой вариант|жить можно|есть пара плюсов|есть свои плюсы|вроде работает".split("|")
RESERVE = "ожидал большего|ожидала лучшего|второй раз не закажу|дороговато|качество так себе|мне не очень|могло быть лучше|что-то не то|не совсем доволен|есть минусы|брать снова не буду|остался не очень доволен|не очень понравилось|хотелось большего|есть недостатки|не устраивает цена|впечатление не очень|не то что ожидала|не хватает качества|своих денег не стоит|качество оставляет желать лучшего|я ожидал лучше".split("|")
PREFIX = ["", "по мне ", "в итоге ", "честно говоря ", "если честно ", "лично я считаю ", "вот ", "в общем-то "]

# Independent development phrases, separate from the final TSV.
DEV = [
    "полный провал|покупать больше не стану|все порвалось за неделю|не берите это|испортили мне настроение|продавец обманул",
    "доставили днем|заказал на прошлой неделе|подскажите время работы|когда отправка|взяла черный цвет|забрал в магазине",
    "шикарная покупка|я очень рада|быстро и качественно|однозначно стоит брать|все сделано прекрасно|рекомендую магазин",
    "думал будет получше|слегка разочарована|скорее неудачная покупка|не слишком удачно|пойдет но не советую|не очень порадовало",
    "для своей цены вполне хорошо|весьма неплохая покупка|немного узко но в целом отлично|не идеально но понравилось|по большей части доволен|хорошо хотя есть мелочи",
    "обувь красивая но натирает|размер подошел а качество подкачало|персонал вежливый но заказ перепутали|внешне отлично внутри ужасно|все пришло быстро но вещь испорчена|и радует и огорчает",
]


def neutral_examples(rng):
    for subject in ("заказ", "товар", "пакет", "чек", "подарок", "ответ", "возврат", "кабель", "телефон", "размер"):
        for verb in ("получил", "получила", "забрал", "забрала", "оформил", "жду", "выбрал", "заказал"):
            for when in rng.sample(["сегодня", "вчера", "уже", "недавно", "утром", "в понедельник", "вечером", "на почте", "в магазине"], 4):
                yield (f"{when} {verb} {subject}",), "neutral"
                yield (f"{subject} {verb} {when}",), "neutral"
        for question in ("где забрать", "когда будет", "как получить", "когда отправите", "как поменять", "есть ли", "можно ли вернуть", "когда ждать", "сколько стоит"):
            for prefix in ("", "подскажите ", "скажите пожалуйста "):
                yield (f"{prefix}{question} {subject}", rng.choice(["?", ""])), "neutral"
    for item in ("комплекте", "наборе", "коробке", "посылке", "заказе", "упаковке"):
        for qty in ("два", "три", "четыре", "2", "3"):
            for name in ("предмета", "кабеля", "пакета", "товара", "цвета", "размера"):
                yield (f"в {item} {qty} {name}",), "neutral"


def contrasts(rng):
    yield from neutral_examples(rng)
    pick = rng.choice
    for _ in range(1200):
        pos, neg, mild, ok, caveat = map(pick, [GOOD, BAD, MINOR, OK, RESERVE])
        join = pick([", но ", " но ", ", а ", ". ", " хотя ", ", правда ", " только "])
        yield pick([(pos, join, neg), (neg, ", зато ", pos), (neg, join, pos),
                    (pos, join, pick(["у других лучше", "у конкурентов дешевле", "раньше было лучше"])),
                    (neg, ", но ", pick(["потом всё исправили", "теперь все хорошо", "вопрос решили"]))]), "mixed"
        yield pick([(pos, join, mild), (mild, ", зато ", pos), ("в целом ", pos),
                    (pick(["в общем ", "вполне ", "скорее ", "в целом ", "за эти деньги "]), pick(["неплохо", "хорошо", "нормально", "доволен", "понравилось"])),
                    (mild, ", но ", pos), ("в целом ", pos, join, mild)]), "mostly_positive"
        yield pick([(ok, ", но ", caveat), (ok, ", но ", neg), (pick(PREFIX), caveat),
                    (pick(["немного ", "слегка ", "скорее ", "немного ", "слегка "]), pick(["разочарован", "недоволен", "расстроен"]) if _ % 2 else "не понравилось"),
                    (pick(["не очень ", "не особо ", "не слишком ", "не совсем "]), pick(["удобно", "доволен", "приятно", "хорошо", "понравилось"]))]), "mostly_negative"
        yield (pos, pick([", ", " и ", ". "]), pick(GOOD)), "positive"
        yield (neg, pick([", ", " и ", ". "]), pick(BAD)), "negative"
    for label, group in [("negative", BAD), ("positive", GOOD), ("mostly_negative", RESERVE)]:
        for text in group:
            for prefix in PREFIX:
                yield (prefix, text), label


def run():
    torch.set_num_threads(5)
    torch.manual_seed(428)
    rng = random.Random(428)
    random.seed(428)
    bundle = torch.load(HOME / "models/review-neural.pt", weights_only=True, map_location="cpu")
    state = bundle["nuance"]
    vocab = state["vocab"]
    model = TextEncoder(len(vocab) + 2)
    model.sentiment = torch.nn.Linear(128, 6)
    model.load_state_dict(state["weights"])
    data, _ = text_data(HOME / "raw")
    dev = [(encode(t, vocab), i, -1) for i, group in enumerate(DEV) for t in group.split("|")]
    dev += materialize(examples("validation"), vocab)
    valid = [r for r in data["validation"] if r[1] >= 0]
    held = {tuple(x.tolist()) for x, _, _ in dev + valid + data["test"]}
    short = materialize(examples("train"), vocab)
    original = [r for r in data["train"] if r[1] >= 0 and tuple(r[0].tolist()) not in held]
    optimizer = torch.optim.AdamW(model.parameters(), lr=3e-5)
    report = dict(parent=bundle["version"], history=[])
    best = -1
    for epoch in range(7):
        if epoch:
            extra = materialize(contrasts(rng), vocab)
            rows = rng.sample(original, 10000) + [r for r in extra + rng.sample(short, 2600) if tuple(r[0].tolist()) not in held]
            model.train()
            for batch in batches(rows, 96, True):
                x, y = pack(batch)
                optimizer.zero_grad(set_to_none=True)
                loss = F.cross_entropy(model.sentiment(model(x)), y, label_smoothing=.03)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.)
                optimizer.step()
        brief, ordinary = evaluate(model, dev), evaluate(model, valid)
        score = .65 * brief["macroF1"] + .35 * sum(ordinary["f1"][:3])/3
        if not epoch:
            floor = ordinary["accuracy"] - .015
        print(epoch, round(score, 4), brief["macroF1"], ordinary["accuracy"], flush=True)
        report["history"].append(dict(brief=brief, ordinary=ordinary, score=score,
                                      counts=dict(Counter(r[1] for r in rows)) if epoch else {}))
        if score > best and ordinary["accuracy"] >= floor:
            best = score
            report["selected"] = epoch
            atomic_save(OUT / "contrast.pt", {**state, "weights": model.state_dict()})
        atomic_save(OUT / "contrast.json", report)
        if epoch - report["selected"] >= 4:
            break


if __name__ == "__main__":
    run()
