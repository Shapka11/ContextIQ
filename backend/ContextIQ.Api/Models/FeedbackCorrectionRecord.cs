namespace ContextIQ.Api.Models;

public sealed class FeedbackCorrectionRecord
{
    public Guid Id { get; set; } = Guid.NewGuid();
    public Guid FeedbackId { get; set; }
    public Guid AuthorId { get; set; }
    public DateTime CreatedAt { get; set; } = DateTime.UtcNow;
    public string Sentiment { get; set; } = "";
    public string KindsJson { get; set; } = "[]";
    public string Priority { get; set; } = "normal";
}
