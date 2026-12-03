using ContextIQ.Api.Data;
using ContextIQ.Api.DTOs;
using ContextIQ.Api.Models;
using Microsoft.EntityFrameworkCore;
using System.Text.Json;

namespace ContextIQ.Api.Services;

public sealed class RecommendationService(AppDbContext db, PythonAiClient python, CatalogProviderService catalogProvider)
{
    private const int InitialPageSize = 10;

    public async Task<CheckInResponse> CheckInAsync(Guid userId, CheckInRequest request, CancellationToken ct)
    {
        var text = request.Text ?? "";
        var emoji = request.Emoji ?? "";
        if (request.Goal is not ("support" or "change") || (request.State is not null && !PythonContract.States.Contains(request.State)))
            throw ApiException.Invalid("Unknown goal or selected state.");
        PythonVoice? voice = null;
        if (request.VoiceInputId is not null)
        {
            var stored = await db.VoiceInputs.AsNoTracking().SingleOrDefaultAsync(x => x.Id == request.VoiceInputId && x.UserId == userId, ct);
            if (stored is null) throw new ApiException(404, "Voice input not found", "Voice input does not exist for this session.");
            voice = JsonSerializer.Deserialize<PythonVoice>(stored.ResultJson);
            if (voice?.Status != "ok") throw ApiException.Invalid("The recording contains insufficient speech.");
            if (string.IsNullOrWhiteSpace(text)) text = voice.Transcript;
        }
        if (text.Length > 8000 || emoji.Length > 100 || (string.IsNullOrWhiteSpace(text) && string.IsNullOrWhiteSpace(emoji) && request.State is null && voice is null))
            throw ApiException.Invalid("Provide text (up to 8000 characters) or emoji (up to 100 characters).");
        var profile = await db.UserProfiles.AsNoTracking().SingleAsync(x => x.UserId == userId, ct);
        var result = await python.AnalyzeMoodAsync(new(text, emoji, request.State, voice?.Probabilities), ct);
        var discovery = await catalogProvider.RefreshAsync(result.Analysis, profile, ct);
        var externalCategories = discovery.Items.Select(i => i.Category).Distinct().ToArray();
        var catalog = await db.CatalogItems.AsNoTracking().Where(x => !x.SourceId.StartsWith("itunes:") && !x.SourceId.StartsWith("openlibrary:"))
            .OrderBy(x => x.SourceId).Take(1000).ToListAsync(ct);
        // Current-query provider results replace seeded candidates for their categories; unrelated cached searches do not leak into the pool.
        catalog = catalog.Where(i => !externalCategories.Contains(i.Category)).Concat(discovery.Items).ToList();
        var candidates = catalog.Where(i => !i.Tags.Any(t => profile.DislikedGenres.Contains(t.Trim().ToLowerInvariant()))).ToArray();
        var seenIds = await db.Recommendations.Where(x => x.UserId == userId && x.DisplayedAt != null)
            .Select(x => x.CatalogItem.SourceId).Distinct().OrderBy(x => x).Take(10000).ToArrayAsync(ct);
        var ratings = await (from feedback in db.Feedbacks.AsNoTracking()
            join recommendation in db.Recommendations.AsNoTracking() on new { feedback.RecommendationId, feedback.UserId } equals new { RecommendationId = recommendation.Id, recommendation.UserId }
            join item in db.CatalogItems.AsNoTracking() on recommendation.CatalogItemId equals item.Id
            where feedback.UserId == userId
            select new { feedback.Rating, item.Category, item.Tags }).ToArrayAsync(ct);
        var correctedIntents = await db.AnalysisFeedbacks.AsNoTracking().Where(x => x.UserId == userId)
            .Select(x => new { x.WantedCategories, x.ExcludedCategories }).ToArrayAsync(ct);
        var categorySignals = ratings.Select(x => new { x.Category, Weight = (double)x.Rating })
            .Concat(correctedIntents.SelectMany(x => x.WantedCategories.Select(category => new { Category = category, Weight = 1.0 })))
            .Concat(correctedIntents.SelectMany(x => x.ExcludedCategories.Select(category => new { Category = category, Weight = -1.0 })));
        var categoryWeights = categorySignals.GroupBy(x => x.Category).ToDictionary(x => x.Key, x => x.Average(value => value.Weight));
        var tagWeights = ratings.SelectMany(x => x.Tags.Select(tag => new { Tag = tag.Trim().ToLowerInvariant(), x.Rating }))
            .GroupBy(x => x.Tag).ToDictionary(x => x.Key, x => x.Average(value => value.Rating));
        var ranked = await python.RankRecommendationsAsync(new(result.Analysis,
            new(profile.FavoriteCategories, profile.FavoriteGenres, seenIds, categoryWeights, tagWeights), candidates.Select(i =>
                new PythonCatalogItem(i.SourceId, i.Title, i.Category, i.Tags, i.MoodTags, i.Energy)).ToArray(), request.Goal), ct);
        var byId = candidates.ToDictionary(x => x.SourceId, StringComparer.Ordinal);
        var mood = new MoodEntry
        {
            UserId = userId,
            Text = text,
            Emoji = emoji,
            DetectedMood = result.Analysis.Mood,
            Energy = result.Analysis.Energy,
            Valence = result.Analysis.Valence,
            Themes = result.Analysis.Themes,
            Confidence = result.Analysis.Confidence,
            AnalysisMode = result.Mode,
            AnalysisJson = JsonSerializer.Serialize(result.Analysis),
            Goal = request.Goal,
            State = request.State,
            VoiceInputId = request.VoiceInputId
        };
        var recommendations = ranked.Select((r, index) => new Recommendation
        {
            UserId = userId,
            MoodEntryId = mood.Id,
            CatalogItemId = byId[r.Id].Id,
            Score = r.Score,
            Explanation = r.Explanation,
            ReasonsJson = JsonSerializer.Serialize(r.Reasons ?? []),
            MoodMatch = r.Components.MoodMatch,
            PreferenceMatch = r.Components.PreferenceMatch,
            ContextMatch = r.Components.ContextMatch,
            Novelty = r.Components.Novelty,
            Position = index + 1,
            DisplayedAt = index < InitialPageSize ? mood.CreatedAt : null,
            CreatedAt = mood.CreatedAt,
            SnapshotJson = JsonSerializer.Serialize(new
            {
                schemaVersion = 1, goal = request.Goal, state = request.State, analysis = result.Analysis,
                preferences = new { categories = profile.FavoriteCategories.ToArray(), tags = profile.FavoriteGenres.ToArray(), dislikedGenres = profile.DislikedGenres.ToArray(), seenIds },
                item = new PythonCatalogItem(byId[r.Id].SourceId, byId[r.Id].Title, byId[r.Id].Category,
                    byId[r.Id].Tags.ToArray(), byId[r.Id].MoodTags.ToArray(), byId[r.Id].Energy),
                position = index + 1, baselineScore = r.BaselineScore ?? r.Score, components = r.Components,
                algorithmVersion = r.RankingVersion, modelVersion = result.Analysis.ModelVersion,
                createdAt = mood.CreatedAt
            }, new JsonSerializerOptions(JsonSerializerDefaults.Web))
        }).ToArray();
        db.MoodEntries.Add(mood);
        db.Recommendations.AddRange(recommendations);
        await db.SaveChangesAsync(ct);
        var byDatabaseId = byId.Values.ToDictionary(i => i.Id);
        var firstPage = recommendations.Take(InitialPageSize).Select(r => ToResponse(r, byDatabaseId[r.CatalogItemId])).ToArray();
        var categoryCounts = recommendations.GroupBy(r => byDatabaseId[r.CatalogItemId].Category).ToDictionary(group => group.Key, group => group.Count());
        return new(ToResponse(mood), firstPage, categoryCounts, recommendations.Length > InitialPageSize, discovery.Status);
    }

    public async Task<RecommendationPageResponse> Page(Guid userId, Guid moodEntryId, int offset, int limit, string? category, CancellationToken token)
    {
        if (offset < 0 || limit is < 1 or > 10 || category is not null && PythonContract.Categories.Contains(category) is false)
            throw ApiException.Invalid("offset must be non-negative; limit: 1–10; category must be known.");
        if (await db.MoodEntries.AnyAsync(x => x.Id == moodEntryId && x.UserId == userId, token) is false)
            throw new ApiException(404, "Check-in not found", "No check-in exists for the current user with this ID.");
        var query = db.Recommendations.Include(x => x.CatalogItem)
            .Where(x => x.UserId == userId && x.MoodEntryId == moodEntryId);
        if (category is not null) query = query.Where(x => x.CatalogItem.Category == category);
        var total = await query.CountAsync(token);
        var rows = await query.OrderBy(x => x.Position).Skip(offset).Take(limit).ToArrayAsync(token);
        var now = DateTime.UtcNow;
        foreach (var row in rows.Where(row => row.DisplayedAt is null)) row.DisplayedAt = now;
        await db.SaveChangesAsync(token);
        return new(rows.Select(row => ToResponse(row, row.CatalogItem)).ToArray(), total, offset + rows.Length < total);
    }

    public static MoodResponse ToResponse(MoodEntry m) => new(m.Id, m.Text, m.Emoji,
        m.AnalysisJson is null ? new(m.DetectedMood, m.Energy, m.Valence, m.Themes, m.Confidence) :
            JsonSerializer.Deserialize<PythonAnalysis>(m.AnalysisJson)!, m.AnalysisMode, m.CreatedAt, m.Goal, m.State);
    public static CatalogResponse ToResponse(CatalogItem i) => new(i.Id, i.SourceId, i.Title, i.Category, i.Tags, i.Energy, i.MoodTags, i.ExternalUrl,
        i.SourceId.StartsWith("itunes:") ? "Apple iTunes" : i.SourceId.StartsWith("openlibrary:") ? "Open Library" : "Локальная подборка");

    public static RecommendationResponse ToResponse(Recommendation recommendation, CatalogItem item) => new(
        recommendation.Id, ToResponse(item), recommendation.Score, recommendation.Explanation,
        JsonSerializer.Deserialize<PythonExplanationReason[]>(recommendation.ReasonsJson) ?? [],
        new(recommendation.MoodMatch, recommendation.PreferenceMatch, recommendation.ContextMatch, recommendation.Novelty));
}
