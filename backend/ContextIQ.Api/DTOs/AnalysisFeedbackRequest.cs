namespace ContextIQ.Api.DTOs;

public sealed record AnalysisFeedbackRequest(string Verdict, string? Mood = null,
    string[]? WantedCategories = null, string[]? ExcludedCategories = null);
