from app.services.neural_analysis import analyze_network
from app.schemas import ReviewResult


class ExampleNetwork:
    spectrum = object()
    nuance = object()
    version = "fixture"

    def predict_scores(self, text, parts):
        return "positive", {"happy": .9, "sad": .1}

    def predict_spectrum(self, texts):
        return [({"mixed": .94, "positive": .06},
                 {"Гнев": .2, "Благодарность": .85, "Разочарование": .71},
                 {"Цена": .01}) for _ in texts]


def test_simultaneous_emotions_and_separate_voice():
    result = ReviewResult(**analyze_network(ExampleNetwork(), "Спасибо, но я разочарован", [1]))
    assert result.sentiment == "mixed"
    assert result.text_emotions == ["Благодарность", "Разочарование"]
    assert result.emotion.value == "happy"
    assert result.model_dump(by_alias=True)["spectrum"]["Гнев"] == .2


def test_spectrum_cannot_lower_priority():
    result = analyze_network(ExampleNetwork(), "Деньги списали дважды")
    assert result["priority"] == "high"
    assert result["sentiment"] == "negative"


def test_restrained_praise_falls_back_without_suppressing_explicit_emotions():
    class Adapter(ExampleNetwork):
        adapter = object()

        def predict_spectrum(self, texts, *, use_adapter=True):
            return [({"mostly_positive": .95}, {"Грусть": .9 if use_adapter else .1}, {}) for _ in texts]

    assert analyze_network(Adapter(), "Не всё так плохо")["text_emotions"] == []
    assert analyze_network(Adapter(), "Мне грустно, но не всё так плохо")["text_emotions"] == ["Грусть"]


def test_irony_is_advisory_only():
    class Flagged(ExampleNetwork):
        irony = object()

        def possible_irony(self, text):
            return True

    text = "Браво, дважды списали деньги"
    before = analyze_network(ExampleNetwork(), text)
    after = analyze_network(Flagged(), text)
    assert after["evidence"].pop(0) == {"category": "possibleIrony", "quote": text}
    assert before == after
    assert after["priority"] == "high"
