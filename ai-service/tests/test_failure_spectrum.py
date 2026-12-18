from pathlib import Path
import pytest
from app.services.neural_analysis import analyze_network


def test_failure_spectrum_and_explicit_emotions(network):
    result = analyze_network(network, "После обновления всё зависает, пользоваться невозможно.")
    assert result["sentiment"] == "negative"
    for name in ("Спокойствие", "Удовлетворение"):
        assert result["spectrum"][name] < .2
    for text, expected in [
        ("Я спокоен, хотя приложение зависает", "Спокойствие"),
        ("Всем доволен, но сайт зависает", "Удовлетворение"),
        ("Теперь больше не зависает, я доволен", "Удовлетворение"),
    ]:
        assert expected in analyze_network(network, text)["text_emotions"]


@pytest.fixture(scope="module")
def network():
    from ml.review_network import ReviewNetwork
    bundle = Path(__file__).resolve().parents[2] / "models/review-neural.pt"
    if not bundle.exists():
        pytest.skip("Bundled checkpoint unavailable")
    return ReviewNetwork(bundle)


@pytest.mark.parametrize("text", [
    "Сайт не работает",
    "Заказ не пришёл",
    "Деньги списали дважды, поддержка молчит",
    "Ужасный сервис, больше не вернусь",
    "Я не доволен покупкой",
    "Я не очень доволен",
    "Не могу сказать, что доволен",
    "Мне совершенно не понравилось",
    "Я совсем не спокоен",
    "Я совсем не рад",
    "Деньги не вернули",
    "Я не довольна качеством",
    "Я не спокоен за свои деньги",
    "Не рад, что купил",
    "Приложение вылетает каждые пять минут",
    "Невозможно войти в аккаунт",
])
def test_negative_context(network, text):
    result = analyze_network(network, text)
    assert result["sentiment"].endswith("negative")
    assert not {"Спокойствие", "Удовлетворение", "Радость"} & set(result["text_emotions"])
    assert result["text"] == text


@pytest.mark.parametrize("text,priority", [
    ("Просто супер, опять всё зависло!", "normal"),
    ("Спасибо, что списали деньги дважды!", "high"),
    ("Отлично, заказ так и не пришёл", "normal"),
])
def test_sarcastic_failure(network, text, priority):
    result = analyze_network(network, text)
    assert result["sentiment"] == "negative"
    assert result["priority"] == priority
    assert result["evidence"][0] == {"category": "possibleIrony", "quote": text}
    assert "complaint" in result["kinds"] and "thanks" not in result["kinds"]
    assert not {"Благодарность", "Радость", "Удовлетворение"} & set(result["text_emotions"])


@pytest.mark.parametrize("text,tone,expected", [
    ("Спасибо, что вернули деньги", "positive", {"Благодарность"}),
    ("Теперь приложение не зависает", "positive", set()),
    ("Теперь больше не зависает, я доволен", "positive", {"Удовлетворение"}),
    ("Не всё так плохо", "mostly_positive", set()),
    ("Не всё так хорошо", "mostly_negative", set()),
    ("Приложение не зависает, но постоянно вылетает", "mixed", set()),
    ("Товар отличный, но доставка ужасная", "mixed", set()),
    ("Всё понравилось, но у конкурентов лучше", "mixed", set()),
    ("Я не доволен доставкой, но доволен товаром", "mixed", {"Разочарование", "Удовлетворение"}),
])
def test_context_controls(network, text, tone, expected):
    result = analyze_network(network, text)
    assert result["sentiment"] == tone
    assert expected.issubset(result["text_emotions"])
    assert all(e["category"] != "possibleIrony" for e in result["evidence"])
    if tone == "positive":
        assert "complaint" not in result["kinds"]
