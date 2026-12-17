"""Common neural review inference for offline CLI and HTTP."""
from app.services.review_details import details
from app.services.reviews import CLAUSES, classify_review


def analyze_network(network, text, parts=None):
    original, scores = network.predict_scores(text, parts)
    if network.spectrum is None:
        result = classify_review(text, original, nuanced=network.nuance is not None)
        result.update(details(text, result["sentiment"]))
    else:
        clauses = list(dict.fromkeys(c.strip() for c in CLAUSES.split(text) if c.strip()))
        # Bound inference on long transcripts. Rules still inspect every clause.
        if len(clauses)>32:
            clauses = clauses[:16]+clauses[-16:]
        inputs = list(dict.fromkeys([text, *clauses]))
        predictions = dict(zip(inputs,network.predict_spectrum(inputs)))
        tones, feelings, _ = predictions[text]
        winner = max(tones, key=tones.get)
        # Keep the older classifier as a fallback for ambiguous phrases.
        tone = winner if tones[winner] >= .65 else original
        result = classify_review(text,tone,nuanced=True)
        result.update(details(text,result["sentiment"],predictions))
        # A negated negative adjective alone is not reliable evidence of sadness.
        if (getattr(network, "adapter", None) is not None and len(clauses)==1
                and not result["cues"] and result["sentiment"]=="mostly_positive"
                and {item["category"] for item in result["evidence"]} == {"qualifiedPraise"}):
            feelings = network.predict_spectrum([text], use_adapter=False)[0][1]
        result["spectrum"] = feelings
        result["text_emotions"] = [name for name in sorted(feelings,key=feelings.get,reverse=True)
                                   if feelings[name] >= .65]
    if getattr(network, "irony", None) is not None and network.possible_irony(text):
        result["evidence"].insert(0,dict(category="possibleIrony",quote=text))
    return dict(text=text, emotion=max(scores,key=scores.get), emotion_scores=scores,
                model_version=network.version, **result)
