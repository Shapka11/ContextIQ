import pytest
from pydantic import ValidationError

from app.schemas import RankRequest
from app.services.recommender import rank_candidates


def payload(candidates):
    return {"analysis": {"mood":"stressed", "energy":0.2, "valence":-0.3, "themes":["relax"], "confidence":0.7},
            "preferences":{"categories":["music"], "tags":["relax"], "seenIds":[]}, "candidates":candidates}


def test_catalog_and_complete_ranking(catalog):
    assert len(catalog) >= 30
    assert {item["category"] for item in catalog} == {"movie", "music", "book", "activity"}
    request = RankRequest.model_validate(payload(catalog))
    result = rank_candidates(request)
    assert len(result) == len(catalog)
    assert result[0].id == "music-01"
    assert [item.score for item in result] == sorted([item.score for item in result], reverse=True)
    for item in result:
        c = item.components
        assert item.score == pytest.approx(0.15*c.mood_match + 0.25*c.preference_match + 0.5*c.context_match + 0.1*c.novelty, abs=1e-8)


def test_reasons_are_structured_and_grounded():
    candidate = {"id":"one", "title":"Test", "category":"music", "tags":["jazz"], "moods":["stressed"], "energy":0.2}
    body = payload([candidate])
    body["analysis"]["themes"] = ["jazz"]
    result = rank_candidates(RankRequest.model_validate(body))[0]
    assert result.reasons[0].type == "request"
    assert result.reasons[0].basis == "jazz"


def test_explicit_comedy_outweighs_sad_mood_match():
    body = payload([
        {"id":"sad", "title":"Drama", "category":"movie", "tags":["drama"], "moods":["sad"], "energy":0.2},
        {"id":"comedy", "title":"Comedy", "category":"movie", "tags":["comedy"], "moods":["happy"], "energy":0.5},
    ])
    body["analysis"].update(mood="sad", themes=["comedy"], wantedCategories=["movie"])
    assert rank_candidates(RankRequest.model_validate(body))[0].id == "comedy"


def test_profile_interest_does_not_claim_previous_likes():
    candidate = {"id":"one", "title":"Test", "category":"music", "tags":["relax"], "moods":["stressed"], "energy":0.2}
    body = payload([candidate])
    reasons = rank_candidates(RankRequest.model_validate(body))[0].reasons
    assert next(reason.text for reason in reasons if reason.type == "profile") == "В твоих интересах: спокойный отдых."
    body["preferences"]["tagWeights"] = {"relax": 1.0}
    reasons = rank_candidates(RankRequest.model_validate(body))[0].reasons
    assert next(reason.text for reason in reasons if reason.type == "profile").startswith("Раньше тебе нравилось")


def test_uncertain_analysis_does_not_reward_an_unreliable_emotion():
    body = payload([
        {"id":"happy", "title":"Positive", "category":"music", "tags":[], "moods":["happy"], "energy":.5},
        {"id":"angry", "title":"Intense", "category":"music", "tags":[], "moods":["angry"], "energy":.5},
    ])
    body["analysis"].update(mood="happy", uncertain=True, themes=[])
    result = rank_candidates(RankRequest.model_validate(body))
    assert result[0].score == result[1].score
    assert all(item.components.mood_match == .5 for item in result)
    assert not any(reason.type in ("goal", "energy") for item in result for reason in item.reasons)


def test_exact_score_and_novelty():
    candidate = {"id":"one", "title":"Test", "category":"music", "tags":["relax"], "moods":["stressed"], "energy":0.2}
    request = RankRequest.model_validate(payload([candidate]))
    assert rank_candidates(request)[0].score == 1.0
    request.preferences.seen_ids = ["one"]
    assert rank_candidates(request)[0].score == 0.9


def test_deterministic_ties_independent_of_input_order():
    candidate = {"id":"b", "title":"Test", "category":"music", "tags":["relax"], "moods":["stressed"], "energy":0.2}
    candidates = [candidate, candidate | {"id":"a"}]
    forward = rank_candidates(RankRequest.model_validate(payload(candidates)))
    reverse = rank_candidates(RankRequest.model_validate(payload(candidates[::-1])))
    assert forward == reverse
    assert [row.id for row in forward] == ["a", "b"]


def test_no_preferences_and_empty_catalog(catalog):
    body = payload(catalog)
    body["preferences"] = {}
    body["analysis"]["themes"] = []
    result = rank_candidates(RankRequest.model_validate(body))
    assert all(row.components.preference_match == 0.5 for row in result)
    body["candidates"] = []
    assert rank_candidates(RankRequest.model_validate(body)) == []


def test_repeated_catalog_ranking(catalog):
    request = RankRequest.model_validate(payload(catalog))
    assert rank_candidates(request) == rank_candidates(request)


def test_duplicate_ids_rejected(catalog):
    with pytest.raises(ValidationError):
        RankRequest.model_validate(payload([catalog[0], catalog[0]]))
