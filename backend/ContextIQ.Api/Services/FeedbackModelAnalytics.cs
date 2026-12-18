using System.Text.Json;
using ContextIQ.Api.Data;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Caching.Memory;

namespace ContextIQ.Api.Services;

internal sealed class FeedbackModelAnalytics : IDisposable
{
    private readonly MemoryCache _observations = new(new MemoryCacheOptions { SizeLimit = 100_000 });

    // The worker increments Attempts when it claims a review. A correction only changes
    // the current classification, so it can reuse the original observation safely.
    public async Task<Dictionary<Guid, Observation>> Read(AppDbContext db, Guid projectId,
        IEnumerable<(Guid Id, int Attempts)> completed, CancellationToken token)
    {
        var result = new Dictionary<Guid, Observation>();
        var missing = new Dictionary<Guid, int>();
        foreach (var (id, attempts) in completed)
        {
            if (_observations.TryGetValue((projectId, id, attempts), out Observation? saved) && saved is not null)
                result.Add(id, saved);
            else
                missing.Add(id, attempts);
        }

        foreach (var batch in missing.Keys.Chunk(500))
        {
            var inputs = await db.FeedbackRecords.AsNoTracking()
                .Where(x => x.ProjectId == projectId && batch.Contains(x.Id) && x.ProcessingStatus == "completed" && x.AnalysisJson != null)
                .Select(x => new { x.Id, x.Attempts, x.AnalysisJson })
                .ToListAsync(token);
            foreach (var input in inputs)
            {
                if (missing[input.Id] != input.Attempts) continue;
                var observation = Parse(input.AnalysisJson!);
                _observations.Set((projectId, input.Id, input.Attempts), observation,
                    new MemoryCacheEntryOptions { Size = 1, SlidingExpiration = TimeSpan.FromMinutes(20) });
                result.Add(input.Id, observation);
            }
        }
        return result;
    }

    public void Dispose() => _observations.Dispose();

    internal sealed record Observation(string? Version, string? Emotion, string? EmotionClasses, string[]? TextEmotions,
        Dictionary<string, double>? Spectrum, string? Priority, string? PriorityReason, bool HasVoiceSignal);

    private static Observation Parse(string payload)
    {
        try
        {
            using var document = JsonDocument.Parse(payload);
            var root = document.RootElement;
            if (root.ValueKind == JsonValueKind.Object)
            {
                var classes = Object(root, "emotionScores") is JsonElement emotionScores
                    ? JsonSerializer.Serialize(emotionScores.EnumerateObject().Select(x => x.Name).Distinct(StringComparer.Ordinal)
                        .Order(StringComparer.Ordinal)) : null;
                var textEmotions = root.TryGetProperty("textEmotions", out var emotions) && emotions.ValueKind == JsonValueKind.Array
                    ? emotions.EnumerateArray().Where(x => x.ValueKind == JsonValueKind.String)
                        .Select(x => x.GetString()!).Where(x => !string.IsNullOrWhiteSpace(x)).Distinct(StringComparer.Ordinal).ToArray()
                    : null;
                var spectrum = Object(root, "spectrum") is JsonElement scores
                    ? scores.EnumerateObject().Where(x => !string.IsNullOrWhiteSpace(x.Name) && x.Value.ValueKind == JsonValueKind.Number &&
                        x.Value.TryGetDouble(out var score) && score is >= 0 and <= 1)
                        .GroupBy(x => x.Name, StringComparer.Ordinal)
                        .ToDictionary(x => x.Key, x => x.Last().Value.GetDouble(), StringComparer.Ordinal)
                    : null;
                return new(String(root, "modelVersion"), String(root, "emotion"), classes, textEmotions, spectrum,
                    String(root, "priority"), String(root, "priorityReason"), Object(root, "signal") is not null);
            }
        }
        catch (JsonException)
        {
            // Old saved reviews can contain incomplete historical model results.
        }
        return new(null, null, null, null, null, null, null, false);
    }

    private static JsonElement? Object(JsonElement root, string name) =>
        root.TryGetProperty(name, out var item) && item.ValueKind == JsonValueKind.Object ? item : null;

    private static string? String(JsonElement root, string name) =>
        root.TryGetProperty(name, out var item) && item.ValueKind == JsonValueKind.String
        && !string.IsNullOrWhiteSpace(item.GetString()) ? item.GetString() : null;
}
