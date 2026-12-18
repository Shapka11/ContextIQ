namespace ContextIQ.Api.Models;

public sealed class FeedbackTopic
{
    public Guid Id { get; set; } = Guid.NewGuid();
    public Guid FeedbackId { get; set; }
    public Guid ProjectId { get; set; }
    public string Name { get; set; } = "";
}
