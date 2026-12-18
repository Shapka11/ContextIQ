namespace ContextIQ.Api.DTOs;

public sealed record ImportColumnsV1
{
    public string Text { get; init; } = "";

    public string? Source { get; init; }

    public string? Rating { get; init; }

    public string? ExternalId { get; init; }

    public string? OccurredAt { get; init; }
}
