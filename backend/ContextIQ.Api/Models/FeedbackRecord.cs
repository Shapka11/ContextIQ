namespace ContextIQ.Api.Models;

public sealed class FeedbackRecord
{
    public const string PublicFormSource = "public_form";

    public Guid Id { get; set; } = Guid.NewGuid();
    public Guid ProjectId { get; set; }
    public string Text { get; set; } = "";
    public string Source { get; set; } = "manual";
    public string Format { get; set; } = "text";
    public byte[]? AudioBytes { get; set; }
    public int? Rating { get; set; }
    public string? ExternalId { get; set; }
    public Guid? PublicSubmissionId { get; set; }
    public string? ContentHash { get; set; }
    public DateTime OccurredAt { get; set; } = DateTime.UtcNow;
    public DateTime CreatedAt { get; set; } = DateTime.UtcNow;
    public string? MetadataJson { get; set; }
    public string ProcessingStatus { get; set; } = "queued";
    public string WorkflowStatus { get; set; } = "new";
    public string? Error { get; set; }
    public string? AnalysisJson { get; set; }
    public string? CorrectionJson { get; set; }
    public string CorrectionHistoryJson { get; set; } = "[]";
    public string? CurrentSentiment { get; set; }
    public string? CurrentKindsJson { get; set; }
    public string? CurrentPriority { get; set; }
    public Guid? CorrectionAuthorId { get; set; }
    public DateTime? CorrectionCreatedAt { get; set; }
    public int Attempts { get; set; }
    public DateTime? LeaseUntil { get; set; }
}
