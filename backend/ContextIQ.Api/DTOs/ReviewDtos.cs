namespace ContextIQ.Api.DTOs;

public sealed record ReviewTextRequest(string Text);
public sealed record ReviewEvidence(string Category, string Quote);
public sealed record ReviewResult(string Text, string Sentiment, string[] Kinds, string Priority,
    string? PriorityReason, string? Emotion, string? ModelVersion, ReviewEvidence[]? Evidence = null,
    Dictionary<string, double>? EmotionScores = null, string[]? Cues = null,
    ReviewAspect[]? Aspects = null, System.Text.Json.JsonElement? Signal = null,
    Dictionary<string, double>? Spectrum = null, string[]? TextEmotions = null);
public sealed record ReviewAspect(string Name, string Sentiment, string Quote);
