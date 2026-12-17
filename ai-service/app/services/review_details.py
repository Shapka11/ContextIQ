"""Interpretable phrase signals, kept separate from neural emotion scores."""
import re
from app.services.reviews import CLAUSES, classify_review

TOPICS = {
    "Звук": r"звук|звуч|бас(?:ы|ов)?\b",
    "Автономность": r"батаре|заряд|автоном|аккумулятор",
    "Микрофон": r"микрофон",
    "Доставка": r"достав|курьер|привез|посылк",
    "Качество": r"качеств|сборк|материал|ткан|швы|брак",
    "Упаковка": r"упаков|коробк|упакован",
    "Цена": r"цен[аыуеой]|стоимост|дороговато|дорого\b|дешево",
    "Обслуживание": r"поддержк|обслужив|персонал|сервис|консультант",
    "Размер": r"размер|великова|маломер|посадк",
    "Оплата": r"оплат|списа|платеж|деньг|возврат",
    "Удобство": r"удоб|неудоб|интерфейс",
    "Внешний вид": r"дизайн|цвет|внешн|красив",
}
CUES = {
    "Радость": r"рад(?:а|ы|ость|уюсь)?\b|счастлив",
    "Восторг": r"в восторге|потрясающ|восхитительн",
    "Удовлетворение": r"довол|устраивает|понравил|нравится",
    "Благодарность": r"спасибо|благодар",
    "Спокойствие": r"спокойн|без волнени",
    "Удивление": r"удив|неожиданно",
    "Безразличие": r"безразлич|мне все равно",
    "Сомнение": r"сомнева|не уверен|под вопросом",
    "Гнев": r"в ярости|возмущ|в бешенстве|злюсь",
    "Разочарование": r"разочар|ожидал[аи]? большего|не оправдал",
    "Грусть": r"груст|печаль|расстро|обидно",
    "Раздражение": r"раздраж|бесит|надоело|достало",
}


def details(text, sentiment, predictions=None):
    normalized = text.casefold().replace("ё", "е")
    cues = [name for name, pattern in CUES.items()
            if re.search(r"(?<!не )(?<!не очень )\b(?:" + pattern + ")", normalized)]
    aspects = []
    for part in CLAUSES.split(text):
        phrase = part.strip().casefold().replace("ё", "е")
        if not phrase:
            continue
        topics = [name for name, pattern in TOPICS.items() if re.search(r"\b(?:" + pattern + ")", phrase)]
        prediction = (predictions or {}).get(part.strip())
        if prediction and not topics:
            topics = [name for name, value in prediction[2].items() if value>=.85]
        if not topics:
            continue
        tone = classify_review(phrase, "neutral")["sentiment"]
        if "Автономность" in topics and re.search(r"долго держит|держит долго|на весь день", phrase):
            tone = "positive"
        elif re.search(r"не держит|не отвечает|разряжается быстро|задержка|хамит|протекает|не подош", phrase):
            tone = "negative"
        elif tone == "neutral" and re.search(r"чистый|красив|вкусн|идеальн|выгодн|порадова", phrase):
            tone = "positive"
        elif tone == "neutral" and prediction:
            probabilities = prediction[0]
            best = max(probabilities, key=probabilities.get)
            if probabilities[best] >= .8:
                if best.endswith("positive"):
                    tone = "positive"
                elif best.endswith("negative"):
                    tone = "negative"
        aspects.extend(dict(name=name, sentiment=tone, quote=part.strip()) for name in topics)
    polarities = {a["sentiment"] for a in aspects}
    if {"negative", "positive"} <= polarities:
        sentiment = "mixed"
    if sentiment == "positive" and re.search(r"(?<!не )\b(в восторге|потрясающ|восхитительн|лучшее в жизни)", normalized):
        sentiment = "very_positive"
    if sentiment == "negative" and re.search(r"(?<!не )\b(в ярости|отвратительн|полный кошмар|хуже некуда|крайне недовол)", normalized):
        sentiment = "very_negative"
    return dict(sentiment=sentiment, cues=cues, aspects=aspects)
