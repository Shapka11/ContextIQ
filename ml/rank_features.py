from ml.models import CATEGORIES, EMOTIONS


def features(snapshot):
    a, item, c = snapshot["analysis"], snapshot["item"], snapshot["components"]
    return [c[k] for k in ("moodMatch", "preferenceMatch", "contextMatch", "novelty")] + [
        a["energy"], a["valence"], *[float(a["mood"] == e) for e in EMOTIONS],
        float(snapshot["goal"] == "change"), *[float(item["category"] == v) for v in CATEGORIES],
        float(item["category"] in (a.get("wantedCategories") or [])),
        float(item["category"] in (a.get("excludedCategories") or [])), a["confidence"]]
