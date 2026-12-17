from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

Unit = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Tag = Annotated[str, Field(min_length=1, max_length=100)]
Identifier = Annotated[str, Field(min_length=1, max_length=100)]


class Contract(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid", allow_inf_nan=False)


class Mood(StrEnum):
    happy = "happy"
    sad = "sad"
    stressed = "stressed"
    excited = "excited"
    neutral = "neutral"
    angry = "angry"


class AnalyzeRequest(Contract):
    text: str = Field(default="", max_length=8000)
    emoji: str = Field(default="", max_length=100)
    state: Literal["happy", "sad", "tired", "angry", "confident", "excited", "calm", "overloaded"] | None = None
    voice_probabilities: list[Unit] | None = Field(default=None, min_length=4, max_length=4)

    @model_validator(mode="after")
    def has_content(self):
        if self.voice_probabilities is not None and abs(sum(self.voice_probabilities) - 1) > .001:
            raise ValueError("Voice probabilities must sum to one")
        if not (self.text.strip() or self.emoji.strip() or self.state or self.voice_probabilities):
            raise ValueError("Provide text or emoji")
        return self


class MoodAnalysis(Contract):
    mood: Mood
    energy: Unit
    valence: float = Field(ge=-1, le=1)
    themes: list[Tag] = Field(max_length=30)
    confidence: Unit = Field(description="Heuristic certainty in demo mode; not a calibrated probability")
    wanted_categories: list[Literal["movie", "music", "book", "activity"]] = Field(default_factory=list, max_length=4)
    excluded_categories: list[Literal["movie", "music", "book", "activity"]] = Field(default_factory=list, max_length=4)
    distributions: dict[str, list[Unit]] = Field(default_factory=dict)
    uncertain: bool = False
    heuristic_metrics: bool = True
    model_version: str = "legacy"
    intent_source: str = "legacy"
    fusion_weights: dict[Literal["text", "voice"], Unit] | None = None


class AudioFeatures(Contract):
    duration_seconds: float = Field(gt=0)
    sample_rate: int = Field(gt=0)
    rms: float = Field(ge=0)
    peak_amplitude: float = Field(ge=0)
    dominant_frequency_hz: float = Field(ge=0)
    spectral_centroid_hz: float = Field(ge=0)


class CatalogItem(Contract):
    id: Identifier
    title: str = Field(min_length=1, max_length=300)
    category: Literal["movie", "music", "book", "activity"]
    tags: list[Tag] = Field(max_length=50)
    moods: list[Mood] = Field(min_length=1, max_length=5)
    energy: Unit
    external_url: str | None = Field(default=None, max_length=2048)


class DiscoveryRequest(Contract):
    categories: list[Literal["movie", "music", "book", "activity"]] = Field(max_length=4)
    themes: list[Tag] = Field(default_factory=list, max_length=30)


class DiscoveryResponse(Contract):
    items: list[CatalogItem]
    status: Literal["live", "cached", "partial", "unavailable"]


class Preferences(Contract):
    categories: list[Literal["movie", "music", "book", "activity"]] = Field(default_factory=list, max_length=4)
    tags: list[Tag] = Field(default_factory=list, max_length=50)
    seen_ids: list[Identifier] = Field(default_factory=list, max_length=10000)
    category_weights: dict[str, float] = Field(default_factory=dict, max_length=4)
    tag_weights: dict[str, float] = Field(default_factory=dict, max_length=100)


class RankRequest(Contract):
    analysis: MoodAnalysis
    preferences: Preferences = Field(default_factory=Preferences)
    candidates: list[CatalogItem] = Field(max_length=1000)
    goal: Literal["support", "change"] = "support"

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [item.id for item in self.candidates]
        if len(ids) != len(set(ids)):
            raise ValueError("Candidate IDs must be unique")
        return self


class ScoreComponents(Contract):
    mood_match: Unit
    preference_match: Unit
    context_match: Unit
    novelty: Unit


class ExplanationReason(Contract):
    type: Literal["request", "profile", "goal", "energy", "novelty"]
    basis: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=300)


class RankedItem(Contract):
    id: Identifier
    score: Unit
    components: ScoreComponents
    explanation: str
    reasons: list[ExplanationReason] = Field(default_factory=list, max_length=4)
    baseline_score: Unit | None = None
    ranking_version: str = "formula-v2"


class ReviewText(Contract):
    text: Annotated[str, Field(min_length=1, max_length=8000, pattern=r"\S")]


class ReviewEvidence(Contract):
    category: Literal["possibleIrony", "praise", "problem", "reservation", "qualifiedPraise", "advantage", "disadvantage", "resolution"]
    quote: str


class Aspect(Contract):
    name: str
    sentiment: str
    quote: str


class ReviewResult(Contract):
    spectrum: dict[str, Unit] | None = None
    text_emotions: list[str] | None = None
    aspects: list[Aspect] | None = None
    cues: list[str] | None = None
    emotion_scores: dict[str, Unit] | None = None
    signal: AudioFeatures | None = None
    evidence: list[ReviewEvidence]
    text: str
    sentiment: Literal["positive", "negative", "neutral", "mixed", "very_positive", "very_negative", "mostly_positive", "mostly_negative", "undetermined"]
    kinds: list[Literal["complaint", "suggestion", "question", "thanks", "comparison", "other"]]
    priority: Literal["normal", "high"]
    priority_reason: str | None
    emotion: Mood | None
    model_version: str | None
