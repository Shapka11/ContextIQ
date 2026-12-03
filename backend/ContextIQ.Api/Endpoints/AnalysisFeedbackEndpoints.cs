using System.Security.Claims;
using System.Text.Json;
using ContextIQ.Api.Data;
using ContextIQ.Api.DTOs;
using ContextIQ.Api.Models;
using ContextIQ.Api.Services;
using Microsoft.EntityFrameworkCore;

namespace ContextIQ.Api.Endpoints;

public static class AnalysisFeedbackEndpoints
{
    public static void MapAnalysisFeedbackEndpoints(this RouteGroupBuilder api)
    {
        api.MapPut("/analysis-feedback/{moodEntryId:guid}", async (Guid moodEntryId, AnalysisFeedbackRequest input,
            ClaimsPrincipal user, AppDbContext db, CancellationToken token) =>
        {
            var userId = CurrentUser.Id(user);
            var moodEntry = await db.MoodEntries.SingleOrDefaultAsync(x => x.Id == moodEntryId && x.UserId == userId, token);
            if (moodEntry is null)
                throw new ApiException(404, "Check-in not found", "No check-in exists for the current user with this ID.");
            if (input.Verdict is not ("confirmed" or "corrected"))
                throw ApiException.Invalid("verdict must be confirmed or corrected.");
            var original = moodEntry.AnalysisJson is null
                ? new PythonAnalysis(moodEntry.DetectedMood, moodEntry.Energy, moodEntry.Valence, moodEntry.Themes, moodEntry.Confidence)
                : JsonSerializer.Deserialize<PythonAnalysis>(moodEntry.AnalysisJson)!;
            var correctedMood = input.Verdict is "confirmed" ? original.Mood : input.Mood;
            var wanted = input.Verdict is "confirmed" ? original.WantedCategories ?? [] : input.WantedCategories ?? [];
            var excluded = input.Verdict is "confirmed" ? original.ExcludedCategories ?? [] : input.ExcludedCategories ?? [];
            if (correctedMood is null || PythonContract.Moods.Contains(correctedMood) is false ||
                wanted.All(PythonContract.Categories.Contains) is false || excluded.All(PythonContract.Categories.Contains) is false ||
                wanted.ToHashSet(StringComparer.Ordinal).Overlaps(excluded))
                throw ApiException.Invalid("Corrected mood and categories must be valid; wanted and excluded categories cannot overlap.");
            var feedback = await db.AnalysisFeedbacks.SingleOrDefaultAsync(x => x.UserId == userId && x.MoodEntryId == moodEntryId, token);
            if (feedback is null)
            {
                feedback = new AnalysisFeedback { UserId = userId, MoodEntryId = moodEntryId };
                db.AnalysisFeedbacks.Add(feedback);
            }
            feedback.OriginalAnalysisJson = moodEntry.AnalysisJson ?? JsonSerializer.Serialize(original);
            feedback.ModelVersion = original.ModelVersion;
            feedback.Verdict = input.Verdict;
            feedback.CorrectedMood = correctedMood;
            feedback.WantedCategories = wanted.Distinct().OrderBy(value => value).ToArray();
            feedback.ExcludedCategories = excluded.Distinct().OrderBy(value => value).ToArray();
            feedback.Source = "user";
            feedback.CreatedAt = DateTime.UtcNow;
            await db.SaveChangesAsync(token);
            return Results.Ok(new AnalysisFeedbackResponse(feedback.Id, feedback.MoodEntryId, feedback.Verdict,
                feedback.CorrectedMood, feedback.WantedCategories, feedback.ExcludedCategories, feedback.Source, feedback.CreatedAt));
        }).WithName("SaveAnalysisFeedback").WithTags("Analysis feedback")
          .WithSummary("Подтвердить или исправить объединённый анализ")
          .WithDescription("Исправленная эмоция имеет scope=combined и не используется как отдельная истинная метка текста или голоса.")
          .Produces<AnalysisFeedbackResponse>().ProducesProblem(400).ProducesProblem(404);

        api.MapDelete("/analysis-feedback/{moodEntryId:guid}", async (Guid moodEntryId, ClaimsPrincipal user,
            AppDbContext db, CancellationToken token) =>
        {
            var deleted = await db.AnalysisFeedbacks
                .Where(x => x.MoodEntryId == moodEntryId && x.UserId == CurrentUser.Id(user)).ExecuteDeleteAsync(token);
            return deleted is 0 ? Results.NotFound() : Results.NoContent();
        }).WithName("DeleteAnalysisFeedback").WithTags("Analysis feedback").Produces(204).ProducesProblem(404);

        api.MapGet("/personal-data/export", async (ClaimsPrincipal user, AppDbContext db, CancellationToken token) =>
        {
            var userId = CurrentUser.Id(user);
            var analysis = await db.AnalysisFeedbacks.AsNoTracking().Where(x => x.UserId == userId)
                .OrderBy(x => x.CreatedAt).Select(x => new
                {
                    x.MoodEntryId, originalPrediction = x.OriginalAnalysisJson, x.ModelVersion, x.Verdict,
                    combinedMood = x.CorrectedMood, x.WantedCategories, x.ExcludedCategories,
                    labelScope = "combined", x.Source, evaluatedAt = x.CreatedAt
                }).ToArrayAsync(token);
            var recommendations = await (from feedback in db.Feedbacks.AsNoTracking()
                join recommendation in db.Recommendations.AsNoTracking() on new { feedback.RecommendationId, feedback.UserId } equals new { RecommendationId = recommendation.Id, recommendation.UserId }
                where feedback.UserId == userId && recommendation.DisplayedAt != null
                orderby feedback.CreatedAt
                select new { recommendation.MoodEntryId, recommendation.SnapshotJson, feedback.Rating, feedback.CreatedAt }).ToArrayAsync(token);
            return Results.Ok(new { schemaVersion = 1, adaptation = "local-rating-coefficients", training = "collection-only", analysis, recommendations });
        }).WithName("ExportPersonalData").WithTags("Profile")
          .WithSummary("Экспорт подтверждений и показанных оценённых карточек");
    }
}
