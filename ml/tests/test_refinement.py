import numpy as np
import pytest
from sklearn.feature_extraction.text import TfidfVectorizer

from ml.features import logmel, logmel_gain
from ml.text_emotion import char_wb_features, mixed_ngrams
from ml.domain_emotions import contrastive_rows


@pytest.mark.parametrize("text", ["Я злюсь!", "a Я x", "Мне   грустно\nсегодня", "Незнакомые слова xyz", "", "Ёж, jazz!"])
def test_portable_character_features_match_training_transform(text):
    training = ["Я злюсь! Мне грустно сегодня", "a Я x", "Ёж, jazz!", "Хороший день"]
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3,5)).fit(training)
    expected = vectorizer.transform([text]).toarray()[0]
    indices, values = char_wb_features(text, vectorizer.vocabulary_, vectorizer.idf_)
    actual = np.zeros_like(expected)
    actual[indices] = values
    np.testing.assert_allclose(actual, expected, atol=1e-12)


def test_logmel_gain_keeps_padded_silence_and_matches_signal_gain():
    x = .1 * np.sin(2*np.pi*440*np.arange(16000)/16000)
    original = logmel(x)
    transformed = logmel_gain(original, .70710678)
    expected = logmel(x*.70710678)
    np.testing.assert_allclose(transformed, expected, atol=1e-5)
    silence = logmel(np.zeros(16000))
    np.testing.assert_array_equal(logmel_gain(silence, 2), silence)


def test_mixed_word_and_character_features_match_training_and_keep_negation():
    vectorizer = TfidfVectorizer(analyzer=mixed_ngrams).fit(["Я злюсь", "Я не злюсь, всё нормально"])
    indices, values = char_wb_features("Я не злюсь, всё нормально", vectorizer.vocabulary_, vectorizer.idf_, mixed=True)
    actual = np.zeros(len(vectorizer.vocabulary_))
    actual[indices] = values
    np.testing.assert_allclose(actual, vectorizer.transform(["Я не злюсь, всё нормально"]).toarray()[0],atol=1e-12)
    assert "w:не злюсь" in vectorizer.vocabulary_


def test_contrastive_training_data_is_marked_and_never_claims_human_test_labels():
    rows = list(contrastive_rows())
    assert {r["split"] for r in rows} == {"train"}
    assert {r["provenance"] for r in rows} == {"agent_authored"}
    assert len({r["text"] for r in rows}) == len(rows)
    assert {r["emotion"] for r in rows} == {0,1,2,3}
