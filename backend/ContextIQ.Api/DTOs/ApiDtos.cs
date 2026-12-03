namespace ContextIQ.Api.DTOs;

public sealed record GuestSessionResponse(Guid UserId, string Token, DateTime ExpiresAt);
public sealed record ProfileResponse(Guid UserId, string[] FavoriteGenres, string[] DislikedGenres, string[] FavoriteCategories, DateTime UpdatedAt);
public sealed record UpdateProfileRequest(string[]? FavoriteGenres = null, string[]? DislikedGenres = null, string[]? FavoriteCategories = null);
public sealed record CheckInRequest(string? Text = "", string? Emoji = "", string Goal = "support", string? State = null, Guid? VoiceInputId = null);
public sealed record CatalogResponse(Guid Id, string SourceId, string Title, string Category, string[] Tags, double Energy, string[] MoodTags, string? ExternalUrl, string Source = "local");
public sealed record RecommendationResponse(Guid Id, CatalogResponse Item, double Score, string Explanation,
    PythonExplanationReason[] Reasons, PythonComponents Components);
public sealed record MoodResponse(Guid Id, string Text, string Emoji, PythonAnalysis Analysis, string AnalysisMode, DateTime CreatedAt, string Goal = "support", string? State = null);
public sealed record VoiceResponse(Guid Id, string Transcript, double[]? Probabilities, PythonAudioFeatures Features, string ModelVersion, string AsrVersion, string Status);
public sealed record CheckInResponse(MoodResponse MoodEntry, RecommendationResponse[] Recommendations,
    Dictionary<string, int> CategoryCounts, bool HasMore, string CatalogStatus = "local");
public sealed record HistoryResponse(int Page, int PageSize, int Total, MoodResponse[] Items);
public sealed record FeedbackRequest(Guid RecommendationId, int Rating);
public sealed record FeedbackResponse(Guid Id, Guid RecommendationId, int Rating, DateTime CreatedAt);
public sealed record HealthResponse(string Status, string Database, PythonHealth? Python);
