namespace ContextIQ.Api.Models;

public sealed class AnalysisFeedback
{
    public Guid Id { get; set; } = Guid.NewGuid();
    public Guid UserId { get; set; }
    public Guid MoodEntryId { get; set; }
    public string OriginalAnalysisJson { get; set; } = "{}";
    public string ModelVersion { get; set; } = "legacy";
    public string Verdict { get; set; } = "confirmed";
    public string CorrectedMood { get; set; } = "";
    public string[] WantedCategories { get; set; } = [];
    public string[] ExcludedCategories { get; set; } = [];
    public string Source { get; set; } = "user";
    public DateTime CreatedAt { get; set; } = DateTime.UtcNow;
}
