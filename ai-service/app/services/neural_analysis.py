"""Common neural review inference for offline CLI and HTTP."""
import re

from app.services.review_details import details
from app.services.reviews import CLAUSES, STABLE, classify_review


# Normalize only the spectrum input. Quotes, voice and business rules use the original.
NEGATION = r"\b(?:не могу сказать,?\s+что\s+(?:я\s+)?|не\s+(?:очень\s+)?)"
CONTEXT = (
    (re.compile(NEGATION + r"(доволен|довольна|довольны)\b", re.I), r"не\1"),
    (re.compile(NEGATION + r"(?:спокоен|спокойна|спокойны)\b", re.I), "тревожусь"),
    (re.compile(NEGATION + r"рад([аы]?)\b", re.I), r"огорчен\1"),
)


def spectrum_input(text):
    for pattern, replacement in CONTEXT:
        text = pattern.sub(replacement, text)
    return STABLE.sub("работает стабильно", text)


def ironic_failure(text):
    from ml.review_fragments import praise_tail

    tail = praise_tail(text)
    if not tail:
        return None
    outcome = classify_review(tail)
    # Require independent evidence of a failure, not just an irony prediction.
    if {e["category"] for e in outcome["evidence"]} != {"problem"}:
        return None
    return tail


def analyze_network(network, text, parts=None):
    original, scores = network.predict_scores(text, parts)
    irony = getattr(network, "irony", None) is not None and network.possible_irony(text)
    tail = ironic_failure(text) if irony else None
    if network.spectrum is None:
        result = classify_review(text, original, nuanced=network.nuance is not None)
        result.update(details(text, result["sentiment"]))
    else:
        clauses = list(dict.fromkeys(c.strip() for c in CLAUSES.split(text) if c.strip()))
        # Bound inference on long transcripts. Rules still inspect every clause.
        if len(clauses)>32:
            clauses = clauses[:16]+clauses[-16:]
        inputs = list(dict.fromkeys([text, *clauses]))
        normalized = [spectrum_input(tail if t == text and tail else t) for t in inputs]
        predictions = dict(zip(inputs, network.predict_spectrum(normalized)))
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
            feelings = network.predict_spectrum(normalized[:1], use_adapter=False)[0][1]
        result["spectrum"] = feelings
        result["text_emotions"] = [name for name in sorted(feelings,key=feelings.get,reverse=True)
                                   if feelings[name] >= .65]
    if tail:
        result.update(classify_review(tail, "negative", nuanced=True))
        result.update(details(tail, "negative", predictions))
    if irony:
        result["evidence"].insert(0,dict(category="possibleIrony",quote=text))
    return dict(text=text, emotion=max(scores,key=scores.get), emotion_scores=scores,
                model_version=network.version, **result)
