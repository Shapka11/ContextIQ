namespace ContextIQ.Api.DTOs;

public sealed record AnalysisFeedbackResponse(Guid Id, Guid MoodEntryId, string Verdict, string Mood,
    string[] WantedCategories, string[] ExcludedCategories, string Source, DateTime CreatedAt);
