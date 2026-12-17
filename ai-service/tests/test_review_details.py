from app.services.review_details import details


def test_separate_aspects():
    result = details("Звук отличный, батарея держит долго, но микрофон ужасный", "positive")
    assert result["sentiment"] == "mixed"
    assert [(a["name"], a["sentiment"]) for a in result["aspects"]] == [
        ("Звук", "positive"), ("Автономность", "positive"), ("Микрофон", "negative")]


def test_strength_and_words():
    assert details("Я в восторге!", "positive")["sentiment"] == "very_positive"
    assert details("Крайне недоволен", "negative")["sentiment"] == "very_negative"
    assert details("Не в восторге", "negative")["cues"] == []
    assert details("Спасибо, но я разочарован", "mixed")["cues"] == ["Благодарность", "Разочарование"]
