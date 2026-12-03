"""Conservative parsing of explicit requests; protects hard exclusions from model errors.

This is a transparent rule layer, not a learned component. Emotion remains predicted by CNNs.
"""
import re

CATEGORY_TERMS = {
    "movie": r"фильм\w*|кино|сериал\w*|комеди\w*|посмотреть",
    "music": r"музык\w*|песн\w*|альбом\w*|послушать",
    "book": r"книг\w*|роман(?:а|ы|ов|у|ом|е)?|рассказ(?:а|ы|ов|у|ом|е)?|почитать|читать",
    "activity": r"прогул\w*|погулять|гулять|активност\w*|заняти\w*|идти",
}
REQUEST = r"\b(?:хочу|хочется|посоветуй|предложи|подбери|ищу|посмотреть|послушать|почитать|погулять|давай|можно|нужно|нужен|нужна|интересует)\b"
NEGATIVE_BEFORE = r"(?:не\s+(?:хочу|нужно|нужны|предлагай|советуй|буду|хочется|надо)(?:\s+(?!хочу\b|хочется\b|предложи\b|посоветуй\b)\w+){0,2}|без)\s*$"
NEGATIVE_AFTER = r"^\s*(?:мне\s+)?не\s+(?:хочу|нужны|нужен|нужна|надо|предлагай|советуй)\b"


def explicit_categories(text):
    wanted, excluded = set(), set()
    recognized = False
    for clause in re.split(r"[.!?;,]|\b(?:но|зато|а)\b", text.casefold().replace("ё", "е")):
        request = bool(re.search(REQUEST, clause))
        short_request = len(re.findall(r"\w+", clause)) <= 3 and not re.search(r"\b(?:я|ты|он|она|мы|они|люблю|смотрел|читал)\b", clause)
        for category, pattern in CATEGORY_TERMS.items():
            for match in re.finditer(r"\b(?:" + pattern + r")\b", clause):
                negative = re.search(NEGATIVE_BEFORE, clause[:match.start()]) or re.search(NEGATIVE_AFTER, clause[match.end():])
                if negative:
                    excluded.add(category)
                    recognized = True
                elif request or short_request:
                    wanted.add(category)
                    recognized = True
    return sorted(wanted - excluded), sorted(excluded), recognized


def denies_emotion(text, emotion):
    """Abstain on an explicit denial; this does not assign another emotion."""
    forms = {"angry":r"злюсь|сержусь|сердит\w*|раздражен\w*|в ярости|испытываю злость",
             "sad":r"грустно|грущу|печально|печалюсь|расстроен\w*|огорчен\w*",
             "happy":r"радуюсь|радостно|счастлив\w*|испытываю радость"}
    pattern = forms.get(emotion)
    return bool(pattern and re.search(r"\bне\s+(?:"+pattern+r")\b",text.casefold().replace("ё","е")))
