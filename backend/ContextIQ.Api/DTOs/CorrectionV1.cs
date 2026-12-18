namespace ContextIQ.Api.DTOs;

public sealed record CorrectionV1
{
    public string Sentiment { get; init; } = "";

    public string[] Kinds { get; init; } = [];

    public string Priority { get; init; } = "";
}
