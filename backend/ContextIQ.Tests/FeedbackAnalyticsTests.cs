using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using ContextIQ.Api.Models;

namespace ContextIQ.Tests;

public sealed class FeedbackAnalyticsTests
{
    [Fact]
    public async Task AggregatesMatchFilteredTotalsAcrossPagesAndAfterCorrections()
    {
        using var app = new ApiFactory();
        using var client = app.CreateClient();
        var projectId = await CreateProject(client);
        var path = $"/api/v1/projects/{projectId}";
        var start = new DateTime(2026, 12, 1, 0, 0, 0, DateTimeKind.Utc);
        var end = start.AddDays(30);
        var period = "?from=2026-12-01&to=2026-12-31";

        var older = Review(projectId, start.AddTicks(-1), "negative", ["complaint"]);
        var repeated = Review(projectId, start, "mostly_negative", ["complaint", "complaint", "suggestion"], rating: 5,
            emotions: ["Гнев", "Гнев"], spectrum: new() { ["Гнев"] = 0.8, ["Грусть"] = 0.2 }, priority: "high");
        var voice = Review(projectId, start.AddDays(5), "very_negative", ["complaint"], format: "voice", version: "v2",
            emotions: ["Гнев", "Грусть"], spectrum: new() { ["Гнев"] = 0.9 });
        var noLabels = Review(projectId, start.AddDays(3), "mostly_positive", ["thanks"], emotions: [],
            spectrum: new() { ["Гнев"] = 0.2 });
        var reviewWithoutTone = Review(projectId, start.AddDays(8), null, ["other"], version: null);
        var reviewAtEnd = Review(projectId, end, "negative", ["complaint"]);
        var fillers = Enumerable.Range(1, 30)
            .Select(i => Review(projectId, start.AddDays(10).AddMinutes(i), i == 1 ? "negative" : "neutral", ["question"]))
            .ToArray();

        await app.WithDb(async db =>
        {
            db.FeedbackRecords.AddRange([older, repeated, voice, noLabels, reviewWithoutTone, reviewAtEnd, .. fillers]);
            db.FeedbackTopics.AddRange(new FeedbackTopic
            {
                FeedbackId = repeated.Id, ProjectId = projectId, Name = "Оплата"
            }, new FeedbackTopic
            {
                FeedbackId = repeated.Id, ProjectId = projectId, Name = "Оплата"
            }, new FeedbackTopic
            {
                FeedbackId = repeated.Id, ProjectId = projectId, Name = "Качество"
            }, new FeedbackTopic
            {
                FeedbackId = voice.Id, ProjectId = projectId, Name = "Оплата"
            });
            await db.SaveChangesAsync();
        });

        var overview = await Read(client, path + "/analytics" + period);
        Assert.Equal("UTC", overview.GetProperty("timeZone").GetString());
        Assert.Equal(34, Count(overview, "total"));
        Assert.Equal(34, Count(overview, "processed"));
        Assert.Equal(33, Count(overview, "classified"));
        Assert.Equal(3, Count(overview, "negativeTone"));
        Assert.Equal(33, overview.GetProperty("negativeTone").GetProperty("denominator").GetInt32());
        Assert.Equal(1d / 34, overview.GetProperty("negativeShare").GetProperty("value").GetDouble(), 8);
        Assert.Equal(1, Count(overview, "highRatingComplaints"));
        Assert.Equal(repeated.Id, Assert.Single(overview.GetProperty("urgent").EnumerateArray()).GetProperty("id").GetGuid());
        Assert.Equal("Требует внимания", overview.GetProperty("urgent")[0].GetProperty("priorityReason").GetString());
        Assert.Equal(3, overview.GetProperty("latest").GetArrayLength());

        var topics = overview.GetProperty("topics");
        Assert.Equal(2, Named(topics, "Оплата").GetProperty("count").GetInt32());
        Assert.Equal(2, Named(overview.GetProperty("kinds"), "complaint").GetProperty("count").GetInt32());
        var days = overview.GetProperty("daily");
        Assert.Equal("2026-12-01", days[0].GetProperty("date").GetString());
        Assert.Equal(0, days[0].GetProperty("negative").GetInt32());
        Assert.Equal(1, days[0].GetProperty("negativeTone").GetInt32());
        Assert.Equal(1, await DrilldownTotal(client, path, days[0], "negativeFilters"));

        var models = overview.GetProperty("models");
        var textEmotions = models.GetProperty("textEmotions");
        Assert.Equal(3, textEmotions.GetProperty("available").GetInt32());
        Assert.Equal(1, textEmotions.GetProperty("withoutLabels").GetInt32());
        Assert.Equal(2, Named(textEmotions.GetProperty("labels"), "Гнев").GetProperty("count").GetInt32());
        var spectrum = models.GetProperty("spectrum").GetProperty("groups");
        Assert.Equal(2, spectrum.GetArrayLength());
        Assert.Equal("v1", spectrum[0].GetProperty("modelVersion").GetString());
        Assert.Equal(2, spectrum[0].GetProperty("available").GetInt32());
        var anger = Named(spectrum[0].GetProperty("labels"), "Гнев");
        Assert.Equal(2, anger.GetProperty("count").GetInt32());
        Assert.Equal(0.5, anger.GetProperty("mean").GetDouble(), 8);
        Assert.Equal(1, Named(spectrum[0].GetProperty("labels"), "Грусть").GetProperty("count").GetInt32());
        var dominant = models.GetProperty("dominantEmotion");
        Assert.Equal(34, dominant.GetProperty("available").GetInt32());
        var voiceEmotion = Assert.Single(dominant.GetProperty("groups").EnumerateArray(),
            group => group.GetProperty("format").GetString() == "voice");
        Assert.Equal("text_audio", voiceEmotion.GetProperty("prediction").GetString());

        var allClickTargets = overview.GetProperty("sentiments").EnumerateArray()
            .Concat(overview.GetProperty("sources").EnumerateArray())
            .Concat(overview.GetProperty("formats").EnumerateArray())
            .Concat(overview.GetProperty("kinds").EnumerateArray())
            .Concat(overview.GetProperty("ratings").EnumerateArray())
            .Concat(topics.EnumerateArray()).Concat(textEmotions.GetProperty("labels").EnumerateArray());
        foreach (var target in allClickTargets)
            Assert.Equal(target.GetProperty("count").GetInt32(), await DrilldownTotal(client, path, target));
        foreach (var target in new[] { "total", "processed", "classified", "negativeTone", "urgentOpen", "highRatingComplaints", "rated" })
            Assert.Equal(Count(overview, target), await DrilldownTotal(client, path, overview.GetProperty(target)));
        foreach (var day in days.EnumerateArray())
            Assert.Equal(day.GetProperty("total").GetInt32(), await DrilldownTotal(client, path, day));

        var complaintOnly = await Read(client, path + "/analytics" + period + "&kind=complaint&topic=Оплата");
        Assert.Equal(1, await DrilldownTotal(client, path, Named(complaintOnly.GetProperty("kinds"), "suggestion")));
        Assert.Equal(1, await DrilldownTotal(client, path, Named(complaintOnly.GetProperty("topics"), "Качество")));
        var voiceOnly = await Read(client, path + "/analytics" + period + "&format=voice&textEmotion=Гнев");
        Assert.Equal(1, Count(voiceOnly, "total"));
        Assert.Equal(1, await DrilldownTotal(client, path, Named(voiceOnly.GetProperty("models")
            .GetProperty("textEmotions").GetProperty("labels"), "Грусть")));

        var corrections = $"/feedback/{repeated.Id}/corrections";
        foreach (var sentiment in new[] { "mixed", "very_positive" })
        {
            var correction = await client.PostAsJsonAsync(path + corrections,
                new { sentiment, kinds = new[] { "suggestion", "suggestion" }, priority = "normal" }, CancellationToken.None);
            Assert.Equal(HttpStatusCode.OK, correction.StatusCode);
        }
        var updated = await Read(client, path + "/analytics" + period);
        Assert.Equal(2, Count(updated, "negativeTone"));
        Assert.Equal(0, Count(updated, "urgentOpen"));
        Assert.Equal(0, Count(updated, "highRatingComplaints"));
        Assert.Equal(2, updated.GetProperty("models").GetProperty("correctionCount").GetInt32());
        Assert.Equal(1, updated.GetProperty("models").GetProperty("correctedReviews").GetInt32());
        Assert.Equal(1, Named(updated.GetProperty("kinds"), "suggestion").GetProperty("count").GetInt32());
        Assert.Equal(2, Named(updated.GetProperty("models").GetProperty("textEmotions").GetProperty("labels"), "Гнев").GetProperty("count").GetInt32());

        using var outsider = app.CreateClient();
        await CreateProject(outsider);
        Assert.Equal(HttpStatusCode.NotFound,
            (await outsider.GetAsync(path + "/analytics" + period, CancellationToken.None)).StatusCode);
    }

    [Fact]
    public async Task AnalyticsDistinguishesNoClassificationFromZeroNegatives()
    {
        using var app = new ApiFactory();
        using var client = app.CreateClient();
        var projectId = await CreateProject(client);
        var path = $"/api/v1/projects/{projectId}";
        var empty = await Read(client, path + "/analytics");
        Assert.Equal(0, Count(empty, "total"));
        Assert.Equal(0, empty.GetProperty("daily").GetArrayLength());
        Assert.Equal(JsonValueKind.Null, empty.GetProperty("negativeShare").GetProperty("value").ValueKind);

        var processing = new FeedbackRecord { ProjectId = projectId, ProcessingStatus = "processing", LeaseUntil = DateTime.UtcNow.AddMinutes(30) };
        var failed = new FeedbackRecord { ProjectId = projectId, ProcessingStatus = "failed" };
        await app.WithDb(async db =>
        {
            db.FeedbackRecords.AddRange(processing, failed);
            await db.SaveChangesAsync();
        });
        var pending = await Read(client, path + "/analytics");
        Assert.Equal(2, Count(pending, "total"));
        Assert.Equal(0, Count(pending, "classified"));
        Assert.Equal(0, pending.GetProperty("negativeTone").GetProperty("denominator").GetInt32());
        Assert.Equal(JsonValueKind.Null, pending.GetProperty("negativeShare").GetProperty("value").ValueKind);
        foreach (var state in pending.GetProperty("processingStatuses").EnumerateArray())
            Assert.Equal(state.GetProperty("count").GetInt32(), await DrilldownTotal(client, path, state));
    }

    private static FeedbackRecord Review(Guid projectId, DateTime occurredAt, string? sentiment, string[] kinds,
        string format = "text", string? version = "v1", string[]? emotions = null, Dictionary<string, double>? spectrum = null,
        int? rating = null, string priority = "normal") => new()
    {
        ProjectId = projectId,
        Text = "Отзыв для проверки",
        Format = format,
        Source = format == "voice" ? "site" : "manual",
        Rating = rating,
        OccurredAt = occurredAt,
        ProcessingStatus = "completed",
        CurrentKindsJson = JsonSerializer.Serialize(kinds),
        CurrentSentiment = sentiment,
        CurrentPriority = priority,
        AnalysisJson = JsonSerializer.Serialize(new
        {
            sentiment, kinds, priority, modelVersion = version, textEmotions = emotions, spectrum,
            priorityReason = priority == "high" ? "Требует внимания" : null, emotion = "angry",
            emotionScores = new Dictionary<string, double> { ["angry"] = 1 },
            signal = format == "voice" ? new { duration = 2 } : null
        })
    };

    private static int Count(JsonElement analytics, string name) => analytics.GetProperty(name).GetProperty("value").GetInt32();

    private static JsonElement Named(JsonElement groups, string name) =>
        Assert.Single(groups.EnumerateArray(), x => x.GetProperty("name").GetString() == name);

    private static Task<JsonElement> Read(HttpClient client, string path) =>
        client.GetFromJsonAsync<JsonElement>(path, CancellationToken.None);

    private static async Task<int> DrilldownTotal(HttpClient client, string path, JsonElement group, string filters = "filters")
    {
        var query = string.Join('&', group.GetProperty(filters).EnumerateObject()
            .Select(pair => Uri.EscapeDataString(pair.Name) + "=" + Uri.EscapeDataString(pair.Value.GetString()!)));
        var page = await Read(client, path + "/feedback?pageSize=1&" + query);
        return page.GetProperty("total").GetInt32();
    }

    private static async Task<Guid> CreateProject(HttpClient client)
    {
        using var registration = await client.PostAsJsonAsync("/api/accounts/register",
            new { email = $"analytics-{Guid.NewGuid():N}@example.test", password = "correct-horse-battery" }, CancellationToken.None);
        var account = await registration.Content.ReadFromJsonAsync<JsonElement>(CancellationToken.None);
        client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", account.GetProperty("token").GetString());
        using var created = await client.PostAsJsonAsync("/api/v1/projects", new { name = "Analytics" }, CancellationToken.None);
        var project = await created.Content.ReadFromJsonAsync<JsonElement>(CancellationToken.None);
        return project.GetProperty("id").GetGuid();
    }
}
