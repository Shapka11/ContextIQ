using System.Text.Json.Serialization;

namespace ContextIQ.Api.DTOs;

public sealed record PythonHealth
{
    [JsonRequired]
    public string Status { get; init; }

    [JsonRequired]
    public string TextAnalysisMode { get; init; }

    [JsonRequired]
    public string Version { get; init; }

    public string? ReviewModel { get; init; }

    public PythonHealth(string status, string textAnalysisMode, string version, string? reviewModel = null)
    {
        Status = status;
        TextAnalysisMode = textAnalysisMode;
        Version = version;
        ReviewModel = reviewModel;
    }
}
