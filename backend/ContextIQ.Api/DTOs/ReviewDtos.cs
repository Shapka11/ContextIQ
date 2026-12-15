namespace ContextIQ.Api.DTOs;

public sealed record ReviewTextRequest(string Text);
public sealed record ReviewEvidence(string Category, string Quote);
public sealed record ReviewResult(string Text, string Sentiment, string[] Kinds, string Priority,
    string? PriorityReason, string? Emotion, string? ModelVersion, ReviewEvidence[]? Evidence = null);
