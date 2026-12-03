"""Text-first fusion policy. Defaults are not metrics from paired training data."""
from dataclasses import dataclass

import numpy as np

POLICY_VERSION = "text75-v1"
TEXT_WEIGHT = .75
MIN_MARGIN = .15


@dataclass(frozen=True)
class FusionResult:
    probabilities: np.ndarray
    uncertain: bool
    weights: dict[str, float]


def margin(values):
    ordered = np.sort(values)
    return float(ordered[-1] - ordered[-2])


def fuse(distributions, text_threshold=.5, voice_threshold=.65):
    if not distributions:
        return FusionResult(np.array([0.,0.,0.,1.]), True, {})
    thresholds = {"text":text_threshold,"voice":voice_threshold}
    branches = {source:np.asarray(values,dtype=np.float64) for source,values in distributions.items()}
    reliable = {source:float(values.max()) >= thresholds[source] and margin(values) >= MIN_MARGIN
                for source,values in branches.items()}
    if len(branches) == 1:
        source = next(iter(branches))
        return FusionResult(branches[source], not reliable[source], {source:1.})
    weights = {"text":TEXT_WEIGHT,"voice":1-TEXT_WEIGHT}
    # A branch below its calibrated threshold cannot veto a reliable branch.
    if reliable["text"] != reliable["voice"]:
        weights = {source:float(accepted) for source,accepted in reliable.items()}
    probabilities = sum(branches[source] * weight for source,weight in weights.items())
    threshold = sum(thresholds[source] * weight for source,weight in weights.items())
    uncertain = not any(reliable.values()) or float(probabilities.max()) < threshold or margin(probabilities) < MIN_MARGIN
    return FusionResult(probabilities, uncertain, weights)
