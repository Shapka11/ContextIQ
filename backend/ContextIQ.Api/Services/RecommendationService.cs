using ContextIQ.Api.Data;
using ContextIQ.Api.DTOs;
using ContextIQ.Api.Models;
using Microsoft.EntityFrameworkCore;
using System.Text.Json;

namespace ContextIQ.Api.Services;

public sealed class RecommendationService(AppDbContext db, PythonAiClient python, CatalogProviderService catalogProvider)
{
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
        var seenIds = await db.Recommendations.Where(x => x.UserId == userId)
            .Select(x => x.CatalogItem.SourceId).Distinct().OrderBy(x => x).Take(10000).ToArrayAsync(ct);
        var ranked = await python.RankRecommendationsAsync(new(result.Analysis,
            new(profile.FavoriteCategories, profile.FavoriteGenres, seenIds), candidates.Select(i =>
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
        return new(ToResponse(mood), recommendations.Select(r => new RecommendationResponse(r.Id, ToResponse(byDatabaseId[r.CatalogItemId]), r.Score, r.Explanation)).ToArray(), discovery.Status);
    }

    public static MoodResponse ToResponse(MoodEntry m) => new(m.Id, m.Text, m.Emoji,
        m.AnalysisJson is null ? new(m.DetectedMood, m.Energy, m.Valence, m.Themes, m.Confidence) :
            JsonSerializer.Deserialize<PythonAnalysis>(m.AnalysisJson)!, m.AnalysisMode, m.CreatedAt, m.Goal, m.State);
    public static CatalogResponse ToResponse(CatalogItem i) => new(i.Id, i.SourceId, i.Title, i.Category, i.Tags, i.Energy, i.MoodTags, i.ExternalUrl,
        i.SourceId.StartsWith("itunes:") ? "Apple iTunes" : i.SourceId.StartsWith("openlibrary:") ? "Open Library" : "Локальная подборка");
}
