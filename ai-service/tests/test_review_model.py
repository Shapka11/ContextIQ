import unittest

from app.services.review_sentiment import predict_sentiment
from app.services.reviews import analyze_review_text


class PackagedReviewModelTests(unittest.TestCase):
    def test_domain_rules_override_sentiment_for_duplicate_charge(self):
        result = analyze_review_text("Деньги за заказ списали дважды")
        self.assertEqual((result["sentiment"], result["priority"]), ("negative", "high"))
        self.assertTrue(result["model_version"].startswith("review-tfidf-"))

    def test_no_model_vocabulary(self):
        self.assertIsNone(predict_sentiment("★☆"))
        self.assertEqual(analyze_review_text("★☆")["sentiment"], "undetermined")

    def test_unmatched_review_uses_trained_weights(self):
        text = "Ткань просвечивает, швы торчат"
        self.assertIn(predict_sentiment(text), {"negative", "neutral", "positive"})
        self.assertEqual(analyze_review_text(text)["sentiment"], predict_sentiment(text))
