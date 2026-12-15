using ContextIQ.Api.DTOs;
using ContextIQ.Api.Services;

namespace ContextIQ.Api.Endpoints;

public static class ReviewEndpoints
{
    public static void MapReviewEndpoints(this RouteGroupBuilder api)
    {
        var reviews = api.MapGroup("/reviews").WithTags("Reviews").RequireRateLimiting("ai");

        reviews.MapPost("/text", async (ReviewTextRequest input, PythonAiClient python, CancellationToken ct) =>
        {
            if (string.IsNullOrWhiteSpace(input.Text) || input.Text.Length > 8000)
                throw ApiException.Invalid("Provide 1 to 8000 characters of review text.");
            return Results.Ok(await python.AnalyzeReviewTextAsync(input, ct));
        }).WithSummary("Анализ текстового отзыва").Produces<ReviewResult>();

        reviews.MapPost("/voice", async (IFormFile file, PythonAiClient python, CancellationToken ct) =>
        {
            await using var stream = file.OpenReadStream();
            await AudioEndpoints.ValidateWavAsync(file, stream, ct);
            return Results.Ok(await python.AnalyzeReviewVoiceAsync(stream, ct));
        }).DisableAntiforgery().WithSummary("Расшифровка и анализ голосового отзыва")
          .Produces<ReviewResult>().ProducesProblem(413).ProducesProblem(422).ProducesProblem(503);
    }
}
