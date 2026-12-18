namespace ContextIQ.Api.DTOs;

public sealed record CreateFeedbackV1
{
    public string? Text { get; init; }

    public string? Source { get; init; }

    public int? Rating { get; init; }

    public string? ExternalId { get; init; }

    public DateTime? OccurredAt { get; init; }

    public System.Text.Json.JsonElement? Metadata { get; init; }
}
