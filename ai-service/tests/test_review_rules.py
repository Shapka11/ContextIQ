import unittest

from app.services.reviews import classify_review


class ReviewRulesTests(unittest.TestCase):
    def test_priority_uses_issue_even_when_tone_is_calm(self):
        review = classify_review("Деньги списали дважды.", model_sentiment="neutral")
        self.assertEqual((review["sentiment"], review["priority"]), ("negative", "high"))
        self.assertEqual(review["priority_reason"], "Повторное списание денег")

    def test_praise_and_suggestion_can_coexist(self):
        review = classify_review("Спасибо, добавьте экспорт в PDF.")
        self.assertEqual(set(review["kinds"]), {"thanks", "suggestion"})
        self.assertEqual(review["sentiment"], "positive")

    def test_negative_emotion_alone_does_not_escalate(self):
        self.assertEqual(classify_review("Это ужасно!")["priority"], "normal")

    def test_mixed_and_negated_praise(self):
        self.assertEqual(classify_review("Всё отлично, но доставка опоздала.")["sentiment"], "mixed")
        self.assertEqual(classify_review("Мне не очень понравилось.")["sentiment"], "negative")

    def test_unknown_text_preserves_model_uncertainty(self):
        self.assertEqual(classify_review("Когда откроетесь?")["sentiment"], "undetermined")
        self.assertEqual(classify_review("Когда откроетесь?", "neutral")["sentiment"], "neutral")
        self.assertEqual(classify_review("Когда откроетесь?")["kinds"], ["question"])

    def test_comparison_preserves_both_sides(self):
        review = classify_review("Всё понравилось, но у конкурентов лучше", "positive")
        self.assertEqual(review["sentiment"], "mixed")
        self.assertEqual(review["kinds"], ["comparison"])
        self.assertEqual(review["evidence"], [
            {"category": "praise", "quote": "Всё понравилось"},
            {"category": "disadvantage", "quote": "у конкурентов лучше"},
        ])

    def test_context_overrides_isolated_words(self):
        for text, tone, category in [
            ("Не всё так плохо", "positive", "qualifiedPraise"),
            ("Не всё так хорошо", "negative", "reservation"),
            ("У конкурентов хуже", "positive", "advantage"),
            ("Здесь дешевле, чем у конкурентов", "positive", "advantage"),
            ("Быстрее, чем у конкурентов", "positive", "advantage"),
            ("Всё хорошо, но дороговато", "mixed", "reservation"),
            ("Сначала не работало, зато теперь всё в порядке", "mixed", "resolution"),
        ]:
            with self.subTest(text=text):
                result = classify_review(text)
                self.assertEqual(result["sentiment"], tone)
                self.assertIn(category, [item["category"] for item in result["evidence"]])

    def test_praise_does_not_hide_urgent_problem(self):
        result = classify_review("Сервис отличный, но не могу войти")
        self.assertEqual((result["sentiment"], result["priority"]), ("mixed", "high"))

    def test_six_label_model_keeps_nuances_and_priority(self):
        for tone in ("mostly_positive", "mostly_negative", "mixed"):
            self.assertEqual(classify_review("Качество ткани", tone, nuanced=True)["sentiment"], tone)
        self.assertEqual(classify_review("Не всё так плохо", "negative", nuanced=True)["sentiment"], "mostly_positive")
        self.assertEqual(classify_review("Не всё так хорошо", "positive", nuanced=True)["sentiment"], "mostly_negative")
        self.assertEqual(classify_review("Не могу войти", "positive", nuanced=True)["priority"], "high")
