using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using ContextIQ.Api.Models;
using Microsoft.EntityFrameworkCore;
using ContextIQ.Api.Models;
using Microsoft.EntityFrameworkCore;

namespace ContextIQ.Tests;

public sealed class FeedbackV1Tests
{
    [Fact]
    public async Task ClassificationCorrectionPreservesPredictionAndUpdatesDrilldowns()
    {
        using var app = new ApiFactory();
        using var client = app.CreateClient();
        await Register(client, $"classification-{Guid.NewGuid():N}@example.invalid");
        var projectResponse = await client.PostAsJsonAsync("/api/v1/projects", new { name = "Classification acceptance" }, CancellationToken.None);
        var project = await projectResponse.Content.ReadFromJsonAsync<JsonElement>(CancellationToken.None);
        var path = $"/api/v1/projects/{project.GetProperty("id").GetGuid()}";
        var accepted = await client.PostAsJsonAsync(path + "/feedback", new { text = "Деньги списали дважды", rating = 5, source = "site" }, CancellationToken.None);
        Assert.Equal(HttpStatusCode.Accepted, accepted.StatusCode);
        var identity = await accepted.Content.ReadFromJsonAsync<JsonElement>(CancellationToken.None);
        var detailPath = path + "/feedback/" + identity.GetProperty("id").GetGuid();
        var completed = await WaitForFeedback(client, detailPath);
        Assert.Equal("completed", completed.GetProperty("processingStatus").GetString());
        var originalAnalysis = completed.GetProperty("analysis").GetRawText();

        var analytics = await client.GetFromJsonAsync<JsonElement>(path + "/analytics?source=site&flag=has_rating", CancellationToken.None);
        Assert.Equal(1, analytics.GetProperty("highRatingComplaints").GetProperty("value").GetInt32());
        var filters = analytics.GetProperty("highRatingComplaints").GetProperty("filters");
        var query = string.Join('&', filters.EnumerateObject().Select(property => $"{Uri.EscapeDataString(property.Name)}={Uri.EscapeDataString(property.Value.ToString())}"));
        var matching = await client.GetFromJsonAsync<JsonElement>(path + "/feedback?" + query, CancellationToken.None);
        Assert.Equal(1, matching.GetProperty("total").GetInt32());

        var status = await client.PatchAsJsonAsync(detailPath, new { workflowStatus = "resolved" }, CancellationToken.None);
        Assert.Equal(HttpStatusCode.OK, status.StatusCode);
        analytics = await client.GetFromJsonAsync<JsonElement>(path + "/analytics", CancellationToken.None);
        Assert.Equal(0, analytics.GetProperty("urgentOpen").GetProperty("value").GetInt32());

        foreach (var sentiment in new[] { "neutral", "positive" })
        {
            var correction = await client.PostAsJsonAsync(detailPath + "/corrections", new { sentiment, kinds = new[] { "question", "thanks" }, priority = "normal" }, CancellationToken.None);
            Assert.Equal(HttpStatusCode.OK, correction.StatusCode);
        }
        var corrected = await client.GetFromJsonAsync<JsonElement>(detailPath, CancellationToken.None);
        Assert.Equal(originalAnalysis, corrected.GetProperty("analysis").GetRawText());
        Assert.Equal("positive", corrected.GetProperty("classification").GetProperty("sentiment").GetString());
        Assert.Equal(2, corrected.GetProperty("classification").GetProperty("kinds").GetArrayLength());
        Assert.Equal(2, corrected.GetProperty("corrections").GetArrayLength());
        Assert.All(corrected.GetProperty("corrections").EnumerateArray(), entry =>
        {
            Assert.NotEqual(Guid.Empty, entry.GetProperty("authorId").GetGuid());
            Assert.NotEqual(Guid.Empty, entry.GetProperty("id").GetGuid());
            Assert.True(entry.GetProperty("createdAt").GetDateTime().Kind is DateTimeKind.Utc);
            Assert.Equal(2, entry.GetProperty("kinds").GetArrayLength());
            Assert.Equal("normal", entry.GetProperty("priority").GetString());
        });
        analytics = await client.GetFromJsonAsync<JsonElement>(path + "/analytics", CancellationToken.None);
        Assert.Equal(0, analytics.GetProperty("highRatingComplaints").GetProperty("value").GetInt32());
        Assert.Equal(5, analytics.GetProperty("averageRating").GetProperty("value").GetDouble());
    }

    [Fact]
    public async Task LegacyHistoryBackfillsConcurrentlyWithoutChangingOriginalPayload()
    {
        using var app = new ApiFactory();
        using var client = app.CreateClient();
        await Register(client, $"legacy-{Guid.NewGuid():N}@example.invalid");
        var response = await client.PostAsJsonAsync("/api/v1/projects", new { name = "Legacy acceptance" }, CancellationToken.None);
        var project = await response.Content.ReadFromJsonAsync<JsonElement>(CancellationToken.None);
        var projectId = project.GetProperty("id").GetGuid();
        var original = new SavedReview
        {
            ProductId = projectId,
            Source = "voice",
            Payload = "{\"text\":\"Исторический отзыв\",\"sentiment\":\"mixed\",\"kinds\":[\"complaint\"],\"priority\":\"normal\",\"aspects\":[{\"name\":\"Оплата\",\"sentiment\":\"negative\",\"quote\":\"Исторический отзыв\"}],\"unknownLegacyField\":\"preserved\"}"
        };
        await app.WithDb(async db =>
        {
            db.SavedReviews.Add(original);
            db.SavedReviews.Add(new SavedReview { ProductId = projectId, Source = "text", Payload = "Malformed historical payload" });
            await db.SaveChangesAsync(CancellationToken.None);
        });

        var lists = await Task.WhenAll(Enumerable.Range(0, 4).Select(_ => client.GetAsync("/api/v1/projects", CancellationToken.None)));
        Assert.All(lists, list => Assert.Equal(HttpStatusCode.OK, list.StatusCode));
        var feedback = await client.GetFromJsonAsync<JsonElement>($"/api/v1/projects/{projectId}/feedback", CancellationToken.None);
        Assert.Equal(2, feedback.GetProperty("total").GetInt32());
        var detail = await client.GetFromJsonAsync<JsonElement>($"/api/v1/projects/{projectId}/feedback/{original.Id}", CancellationToken.None);
        Assert.Equal("voice", detail.GetProperty("format").GetString());
        Assert.Equal("preserved", detail.GetProperty("analysis").GetProperty("unknownLegacyField").GetString());
        var topics = await client.GetFromJsonAsync<JsonElement>($"/api/v1/projects/{projectId}/analytics", CancellationToken.None);
        Assert.Equal("Оплата", topics.GetProperty("topics")[0].GetProperty("name").GetString());
        await app.WithDb(async db =>
        {
            Assert.Equal(original.Payload, (await db.SavedReviews.AsNoTracking().SingleAsync(row => row.Id == original.Id, CancellationToken.None)).Payload);
            Assert.Equal(2, await db.FeedbackRecords.CountAsync(CancellationToken.None));
        });
    }

    [Fact]
    public async Task OfflineAnalysisPersistsFailureAndWorkerProcessesFollowingJobs()
    {
        using var app = new ApiFactory();
        using var client = app.CreateClient();
        await Register(client, $"offline-{Guid.NewGuid():N}@example.invalid");
        var projectResponse = await client.PostAsJsonAsync("/api/v1/projects", new { name = "Recovery acceptance" }, CancellationToken.None);
        var project = await projectResponse.Content.ReadFromJsonAsync<JsonElement>(CancellationToken.None);
        var path = $"/api/v1/projects/{project.GetProperty("id").GetGuid()}/feedback";
        app.Python.Offline = true;
        var response = await client.PostAsJsonAsync(path, new { text = "Проверка сбоя" }, CancellationToken.None);
        var accepted = await response.Content.ReadFromJsonAsync<JsonElement>(CancellationToken.None);
        var detailPath = path + "/" + accepted.GetProperty("id").GetGuid();
        var failed = await WaitForFeedback(client, detailPath);
        Assert.Equal("failed", failed.GetProperty("processingStatus").GetString());
        Assert.False(string.IsNullOrWhiteSpace(failed.GetProperty("error").GetString()));
        Assert.DoesNotContain("secret", failed.GetProperty("error").GetString(), StringComparison.OrdinalIgnoreCase);
        Assert.Equal(JsonValueKind.Null, failed.GetProperty("analysis").ValueKind);
        var rejected = await client.PostAsJsonAsync(detailPath + "/corrections", new { sentiment = "neutral", kinds = new[] { "other" }, priority = "normal" }, CancellationToken.None);
        Assert.Equal(HttpStatusCode.Conflict, rejected.StatusCode);

        app.Python.Offline = false;
        response = await client.PostAsJsonAsync(path, new { text = "Следующий отзыв" }, CancellationToken.None);
        accepted = await response.Content.ReadFromJsonAsync<JsonElement>(CancellationToken.None);
        var recovered = await WaitForFeedback(client, path + "/" + accepted.GetProperty("id").GetGuid());
        Assert.Equal("completed", recovered.GetProperty("processingStatus").GetString());
        Assert.Equal("test-local-review-v1", recovered.GetProperty("analysis").GetProperty("modelVersion").GetString());
    }

    private static async Task<JsonElement> WaitForFeedback(HttpClient client, string path)
    {
        var deadline = DateTime.UtcNow.AddSeconds(15);
        while (DateTime.UtcNow < deadline)
        {
            var item = await client.GetFromJsonAsync<JsonElement>(path, CancellationToken.None);
            if (item.GetProperty("processingStatus").GetString() is "completed" or "failed") return item;
            await Task.Delay(100, CancellationToken.None);
        }
        throw new TimeoutException("Feedback worker did not finish in the isolated test database.");
    }

    [Fact]
    public async Task FeedbackIsIdempotentAndScopedToOwningProject()
    {
        using var app = new ApiFactory();
        using var owner = app.CreateClient();
        await Register(owner, "owner-v1@example.test");
        var projectResponse = await owner.PostAsJsonAsync("/api/v1/projects", new { name = "Support" });
        Assert.Equal(HttpStatusCode.Created, projectResponse.StatusCode);
        var project = await projectResponse.Content.ReadFromJsonAsync<JsonElement>();
        var projectId = project.GetProperty("id").GetGuid();
        var request = new { externalId = "case-1", text = "Charged twice", source = "site", rating = 5 };
        var firstResponse = await owner.PostAsJsonAsync($"/api/v1/projects/{projectId}/feedback", request);
        Assert.Equal(HttpStatusCode.Accepted, firstResponse.StatusCode);
        var first = await firstResponse.Content.ReadFromJsonAsync<JsonElement>();
        var feedbackId = first.GetProperty("id").GetGuid();
        var replay = await owner.PostAsJsonAsync($"/api/v1/projects/{projectId}/feedback", request);
        Assert.Equal(HttpStatusCode.Accepted, replay.StatusCode);
        Assert.Equal(first.GetProperty("id").GetGuid(), (await replay.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("id").GetGuid());

        var conflict = await owner.PostAsJsonAsync($"/api/v1/projects/{projectId}/feedback", new { externalId = "case-1", text = "Different text", source = "site", rating = 5 });
        Assert.Equal(HttpStatusCode.Conflict, conflict.StatusCode);
        Assert.Equal("application/problem+json", conflict.Content.Headers.ContentType?.MediaType);

        await app.WithDb(async db =>
        {
            var stored = await db.FeedbackRecords.SingleAsync(x => x.Id == feedbackId);
            stored.ProcessingStatus = "completed";
            stored.AnalysisJson = "{\"text\":\"Charged twice\",\"sentiment\":\"negative\",\"kinds\":[\"complaint\"],\"priority\":\"normal\",\"priorityReason\":null,\"emotion\":null,\"modelVersion\":\"test\"}";
            stored.CurrentSentiment = "negative";
            stored.CurrentKindsJson = "[\"complaint\"]";
            stored.CurrentPriority = "normal";
            await db.SaveChangesAsync();
        });
        var correction = await owner.PostAsJsonAsync($"/api/v1/projects/{projectId}/feedback/{feedbackId}/corrections",
            new { sentiment = "mixed", kinds = new[] { "complaint" }, priority = "high" });
        Assert.Equal(HttpStatusCode.OK, correction.StatusCode);
        var corrected = await correction.Content.ReadFromJsonAsync<JsonElement>();
        Assert.Equal("negative", corrected.GetProperty("analysis").GetProperty("sentiment").GetString());
        Assert.Equal("mixed", corrected.GetProperty("classification").GetProperty("sentiment").GetString());
        Assert.Single(corrected.GetProperty("corrections").EnumerateArray());
        var workflow = await owner.PatchAsJsonAsync($"/api/v1/projects/{projectId}/feedback/{feedbackId}", new { workflowStatus = "in_progress" });
        Assert.Equal("in_progress", (await workflow.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("workflowStatus").GetString());
        var urgentRows = await owner.GetFromJsonAsync<JsonElement>($"/api/v1/projects/{projectId}/feedback?flag=urgent_open");
        Assert.Equal(1, urgentRows.GetProperty("total").GetInt32());
        var complaintAnalytics = await owner.GetFromJsonAsync<JsonElement>($"/api/v1/projects/{projectId}/analytics");
        Assert.Equal(1, complaintAnalytics.GetProperty("highRatingComplaints").GetProperty("value").GetInt32());

        using var other = app.CreateClient();
        await Register(other, "other-v1@example.test");
        var hidden = await other.GetAsync($"/api/v1/projects/{projectId}/feedback");
        Assert.Equal(HttpStatusCode.NotFound, hidden.StatusCode);
    }

    private static async Task<string> Register(HttpClient client, string email)
    {
        var response = await client.PostAsJsonAsync("/api/accounts/register", new { email, password = "correct-horse-battery" });
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var token = (await response.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("token").GetString()!;
        client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);
        return token;
    }
}
