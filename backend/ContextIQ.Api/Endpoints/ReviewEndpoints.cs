using ContextIQ.Api.Data;
using ContextIQ.Api.DTOs;
using ContextIQ.Api.Services;

namespace ContextIQ.Api.Endpoints;

public static class ReviewEndpoints
{
    public static void MapReviewEndpoints(this RouteGroupBuilder api)
    {
        var reviews = api.MapGroup("/reviews").WithTags("Reviews").RequireRateLimiting("ai");

        reviews.MapPost("/text", async (ReviewTextRequest input, Guid? productId, HttpContext ctx, AppDbContext db, PythonAiClient python, CancellationToken ct) =>
        {
            await WorkspaceEndpoints.CheckOwner(productId, ctx, db, ct);
            if (string.IsNullOrWhiteSpace(input.Text) || input.Text.Length > 8000)
                throw ApiException.Invalid("Provide 1 to 8000 characters of review text.");
            return Results.Ok(await WorkspaceEndpoints.Save(await python.AnalyzeReviewTextAsync(input, ct), productId, "text", db, ct));
        }).WithSummary("Анализ текстового отзыва").Produces<ReviewResult>();

        reviews.MapPost("/voice", async (IFormFile file, Guid? productId, HttpContext ctx, AppDbContext db, PythonAiClient python, CancellationToken ct) =>
        {
            await WorkspaceEndpoints.CheckOwner(productId, ctx, db, ct);
            await using var stream = file.OpenReadStream();
            await AudioEndpoints.ValidateWavAsync(file, stream, ct);
            return Results.Ok(await WorkspaceEndpoints.Save(await python.AnalyzeReviewVoiceAsync(stream, ct), productId, "voice", db, ct));
        }).DisableAntiforgery().WithSummary("Расшифровка и анализ голосового отзыва")
          .Produces<ReviewResult>().ProducesProblem(413).ProducesProblem(422).ProducesProblem(503);
    }
}
