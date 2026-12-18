"""Russian review triage. Business rules describe the issue independently of vocal affect."""
import re

POSITIVE = re.compile(
    r"\b(?:спасибо|благодар\w*|отличн\w*|прекрасн\w*|понравил\w*|нравится|довол\w*|"
    r"удобн\w*|замечательн\w*|супер|хорош\w*)\b"
)
NEGATIVE = re.compile(
    r"\b(?:ужас\w*|отврат\w*|разочар\w*|недовол\w*|плох\w*|неудоб\w*|сломал\w*|"
    r"привезли (?:товар )?другого цвета|ошибк\w*|зависа\w*|вылета\w*|жалоб\w*|брак\w*|опоздал\w*|грубо|хамят|"
    r"не (?:работа\w*|открыва\w*|приш\w*|достав\w*|получ\w*|помог\w*|могу|удается))\b"
)
NEGATED_POSITIVE = re.compile(r"\bне\s+(?:очень\s+)?(?:" + POSITIVE.pattern + r")")
SUGGESTION = re.compile(r"\b(?:предлагаю|предложение|добавьте|добавить бы|улучшите|сделайте|хотелось бы|было бы (?:удобно|хорошо|здорово))\b")
QUESTION = re.compile(r"(?:\?|(?:^|[.!]\s*)\s*(?:как|когда|где|почему|можно ли|подскажите)\b)")
THANKS = re.compile(r"\b(?:спасибо|благодарю|благодарим|благодарен|благодарна)\b")
URGENT = (
    (re.compile(
        r"\b(?:списали(?:сь)?|списалось|сняли|списание|платеж прошел)\b"
        r"[^.!?\n]{0,40}\b(?:дважды|повторно|два раза|трижды|три раза)\b|"
        r"\b(?:двойное списание|дважды списали|два раза списали)\b"
    ), "Повторное списание денег"),
    (re.compile(
        r"\b(?:касса не (?:принимает оплату|работает)|продажи остановлены|сервис недоступен|"
        r"не могу (?:войти|оплатить)|потерян доступ|потерял[аи]? доступ|нет доступа к (?:кабинету|аккаунту)|"
        r"(?:страниц\w* оплаты|при оплате) (?:не загружается|пустой экран)|перестала (?:открываться|работать) касса)\b"
    ), "Заблокирован доступ или оплата"),
    (re.compile(
        r"\b(?:аккаунт|учетную запись) взломали\b|\bвзломали (?:мой |мою )?(?:аккаунт|учетную запись)\b"
    ), "Возможный захват аккаунта"),
)


CLAUSES = re.compile(r",(?!\s*чем\b)|[;.!?\n]+|\b(?:но|однако|зато|хотя|а|при этом|тем не менее)\b", re.I)
RIVAL = r"(?:у (?:конкурентов|других|них)|в других магазинах|там|раньше)"
BETTER = r"(?:лучше|быстрее|дешевле|удобнее|выгоднее)"
WORSE = r"(?:хуже|медленнее|дороже)"
LINK = r"\s+(?:(?:было|все же|намного|гораздо|заметно|чуть|все равно)\s+){0,2}"


def comparison(direction, reverse):
    return re.compile(
        rf"\b(?:{RIVAL}{LINK}{reverse}|{reverse}\s+{RIVAL}|"
        rf"(?:здесь|тут|у вас){LINK}{direction}|{direction},?\s+чем\s+{RIVAL})\b"
    )


# Consume specific constructions before looking for isolated sentiment words.
STABLE = re.compile(r"\b(?:(?:больше |уже )?не (?:зависает|вылетает|тормозит|глючит|виснет)|перестал[аои]? (?:зависать|вылетать|тормозить|глючить))\b")

CLEAR_COMPLAINT = re.compile(
    r"\b(?:не (?:очень )?рад[аы]?|(?:постоянно|регулярно|снова|опять) (?:вылетает|зависает)|"
    r"(?:вылетает|зависает) (?:каждую|каждые|каждый|при каждом))\b"
)

PHRASES = (
    ("problem", re.compile(r"\bне вернули\b")),
    ("resolution", STABLE),
    ("problem", CLEAR_COMPLAINT),
    ("resolution", re.compile(r"\bвернули (?:мне )?деньги\b")),
    ("problem", re.compile(r"\b(?:зависл[аои]?|заказ так и не пришел)\b")),
    ("reservation", re.compile(r"\b(?:не (?:все )?(?:так уж |так |очень |настолько )?(?:хорош\w*|отличн\w*|идеальн\w*|все понравил\w*|очень понравил\w*)|"
                               r"могл\w* бы быть лучше|есть (?:и )?(?:минусы|недостатки|нюансы)|не без недостатков)\b")),
    ("qualifiedPraise", re.compile(r"\b(?:не (?:все )?(?:так уж |так |очень |настолько )?(?:плох\w*|ужасн\w*)|неплох\w*|"
                                   r"не хуже|без (?:проблем|нареканий|ошибок)|(?:проблем|нареканий|ошибок) нет)\b")),
    ("resolution", re.compile(r"\b(?:(?:все|проблему|вопрос|ошибку) (?:решили|исправили|устранили)|(?:решили|исправили|устранили) (?:проблему|ошибку)|"
                              r"(?:теперь|сейчас|снова) (?:все )?(?:работает|в порядке|исправно)|деньги вернули)\b")),
    ("reservation", re.compile(r"\bне лучше\b")),
    ("disadvantage", comparison(WORSE, BETTER)),
    ("advantage", comparison(BETTER, WORSE)),
    ("reservation", re.compile(r"\b(?:дороговато|долговато|есть куда расти|не хватает|ожидал[аи]? большего)\b")),
    ("problem", NEGATED_POSITIVE),
    ("problem", NEGATIVE),
    ("problem", re.compile(r"\b(?:дорого|медленно|долго|задержал\w*|грубы[ей]|подвел\w*)\b")),
    ("praise", POSITIVE),
    ("praise", re.compile(r"\b(?:быстро|вовремя|качественн\w*|вежлив\w*|идеальн\w*)\b")),
)


def review_evidence(text):
    evidence = []
    for clause in CLAUSES.split(text):
        quote = clause.strip()
        remaining = " ".join(quote.lower().replace("ё", "е").split())
        if not remaining:
            continue
        categories = set()
        if any(pattern.search(remaining) for pattern, _ in URGENT):
            categories.add("problem")
        for category, pattern in PHRASES:
            if pattern.search(remaining):
                categories.add(category)
                remaining = pattern.sub(" # ", remaining)
        evidence.extend(dict(category=c, quote=quote) for c in sorted(categories))
    return evidence


def classify_review(text, model_sentiment=None, *, nuanced=False):
    normalized = text.casefold().replace("ё", "е")
    priority_reason = next((reason for pattern, reason in URGENT if pattern.search(normalized)), None)
    evidence = review_evidence(text)
    labels = {item["category"] for item in evidence}
    positive = bool(labels & {"praise", "qualifiedPraise", "advantage", "resolution"})
    negative = bool(labels & {"problem", "reservation", "disadvantage"} or priority_reason)
    if nuanced and not priority_reason:
        # The six-class encoder decides ambiguous cases. Explicit comparisons
        # and negations retain their direction even for unknown vocabulary.
        sentiment = model_sentiment
        if "disadvantage" in labels:
            sentiment = "mixed" if positive else "negative"
        elif "advantage" in labels:
            sentiment = "mixed" if negative else "positive"
        elif "resolution" in labels and negative:
            sentiment = "mixed"
        elif ("resolution" in labels and labels <= {"resolution", "praise"}
              and not QUESTION.search(normalized) and not SUGGESTION.search(normalized)
              and not re.search(r"\b(?:если|чтобы|надеюсь|хочу)\b", normalized)):
            sentiment = "positive"
        elif (labels == {"problem"} and CLEAR_COMPLAINT.search(normalized)
              and not QUESTION.search(normalized) and not (sentiment or "").endswith("negative")):
            sentiment = "negative"
        elif labels == {"qualifiedPraise"}:
            sentiment = "mostly_positive"
        elif labels == {"reservation"}:
            sentiment = "mostly_negative"
        elif labels == {"praise", "reservation"}:
            sentiment = "mostly_positive"
    elif positive and negative:
        sentiment = "mixed"
    elif negative:
        sentiment = "negative"
    elif positive:
        sentiment = "positive"
    else:
        sentiment = model_sentiment or "undetermined"

    kinds = []
    # A past failure followed by explicit recovery is still part of the story.
    recovered = (
        evidence and evidence[-1]["category"] == "resolution"
        and all(re.match(r"раньше|прежде|вчера|сначала", item["quote"], re.I)
                for item in evidence if item["category"] == "problem")
    )
    if priority_reason or ("problem" in labels and not recovered):
        kinds.append("complaint")
    if SUGGESTION.search(normalized):
        kinds.append("suggestion")
    if QUESTION.search(normalized):
        kinds.append("question")
    if labels & {"advantage", "disadvantage"}:
        kinds.append("comparison")
    if THANKS.search(NEGATED_POSITIVE.sub(" ", normalized)):
        kinds.append("thanks")
    return dict(evidence=evidence, sentiment=sentiment, kinds=kinds or ["other"],
                priority="high" if priority_reason else "normal", priority_reason=priority_reason)

def analyze_review_text(text):
    """Use the same packaged classifier and business rules for every review input."""
    from app.services.review_sentiment import load_model, predict_sentiment

    model = load_model()
    result = classify_review(text, predict_sentiment(text, model))
    return dict(text=text, model_version=model["version"], **result)
