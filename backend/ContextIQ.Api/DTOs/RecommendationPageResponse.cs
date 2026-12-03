namespace ContextIQ.Api.DTOs;

public sealed record RecommendationPageResponse(RecommendationResponse[] Items, int Total, bool HasMore);
