using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using ContextIQ.Api.Models;
using ContextIQ.Api.Services;
using Microsoft.AspNetCore.Hosting;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;

namespace ContextIQ.Tests;

public sealed class PublicCollectionTests
{
    private static CancellationToken Cancellation => CancellationToken.None;
    private sealed record LinkState(string Status, string? Path, DateTime? LastReceivedAt, long ReceivedCount);
    private sealed record Submission(string Text, int? Rating, Guid SubmissionId);

    [Fact]
    public async Task OwnerControlsOnlyTheirLinkAndPausedRotationRevokesOldPath()
    {
        using var app = new ApiFactory();
        using var owner = app.CreateClient();
        using var another = app.CreateClient();
        using var visitor = app.CreateClient();
        var project = await CreateProject(owner);
        await Register(another);
        var link = project + "/collection-link";
        Assert.Equal(new LinkState("disabled", null, null, 0), await owner.GetFromJsonAsync<LinkState>(link, Cancellation));

        await Expect(HttpStatusCode.Unauthorized, visitor.PostAsync(link, null, Cancellation));
        await Expect(HttpStatusCode.NotFound, another.GetAsync(link, Cancellation));
        await Expect(HttpStatusCode.NotFound, another.PostAsync(link, null, Cancellation));
        await Expect(HttpStatusCode.NotFound, another.PatchAsJsonAsync(link, new { enabled = false }, Cancellation));
        await Expect(HttpStatusCode.NotFound, another.PostAsync(link + "/rotate", null, Cancellation));

        var enabled = await Task.WhenAll(Enumerable.Range(0, 4)
            .Select(_ => WithState(owner.PostAsync(link, null, Cancellation))));
        var active = enabled[0];
        Assert.All(enabled, state => Assert.Equal(active, state));
        Assert.Equal("active", active.Status);
        Assert.Matches("^/f/[0-9a-f]{32}$", active.Path!);
        var oldForm = PublicPath(active);
        using (var details = await visitor.GetAsync(oldForm, Cancellation))
        {
            Assert.Equal(HttpStatusCode.OK, details.StatusCode);
            Assert.True(details.Headers.CacheControl?.NoStore);
            var body = await details.Content.ReadFromJsonAsync<JsonElement>(Cancellation);
            Assert.Single(body.EnumerateObject());
            Assert.Equal("Public form test", body.GetProperty("name").GetString());
        }

        var paused = await WithState(owner.PatchAsJsonAsync(link, new { enabled = false }, Cancellation));
        Assert.Equal(active with { Status = "paused" }, paused);
        Assert.Equal(paused, await WithState(owner.PostAsync(link, null, Cancellation)));
        await Expect(HttpStatusCode.NotFound, visitor.GetAsync(oldForm, Cancellation));
        await Expect(HttpStatusCode.NotFound, visitor.PostAsync(oldForm, new StringContent("invalid content"), Cancellation));
        var rotated = await WithState(owner.PostAsync(link + "/rotate", null, Cancellation));
        Assert.Equal("paused", rotated.Status);
        Assert.NotEqual(paused.Path, rotated.Path);
        await Expect(HttpStatusCode.NotFound, visitor.GetAsync(PublicPath(rotated), Cancellation));
        var resumed = await WithState(owner.PatchAsJsonAsync(link, new { enabled = true }, Cancellation));
        Assert.Equal(rotated with { Status = "active" }, resumed);
        await Expect(HttpStatusCode.OK, visitor.GetAsync(PublicPath(resumed), Cancellation));
        await Expect(HttpStatusCode.NotFound, visitor.GetAsync(oldForm, Cancellation));
        await Expect(HttpStatusCode.NotFound, visitor.PostAsJsonAsync(oldForm, new Submission("Revoked", null, Guid.NewGuid()), Cancellation));
    }

    [Fact]
    public async Task ParallelReplaysAreIdempotentAndStatisticsIgnoreHistoricalSourceLabels()
    {
        using var app = new ApiFactory();
        using var owner = app.CreateClient();
        using var visitor = app.CreateClient();
        var project = await CreateProject(owner);
        var projectId = Guid.Parse(project.Split('/')[^1]);
        var link = project + "/collection-link";
        var request = new Submission("  Деньги списали дважды  ", 5, Guid.NewGuid());
        await app.WithDb(async db =>
        {
            db.FeedbackRecords.Add(new FeedbackRecord
            {
                ProjectId = projectId, Source = FeedbackRecord.PublicFormSource, Text = "Existing import",
                ExternalId = request.SubmissionId.ToString(), ProcessingStatus = "completed"
            });
            await db.SaveChangesAsync(Cancellation);
        });

        var form = PublicPath(await WithState(owner.PostAsync(link, null, Cancellation)));
        await Expect(HttpStatusCode.BadRequest, owner.PostAsJsonAsync(project + "/feedback",
            new { text = "Private attempt", source = " PUBLIC_FORM " }, Cancellation));
        await Expect(HttpStatusCode.BadRequest, visitor.PostAsJsonAsync(form, request with { Rating = 6 }, Cancellation));
        await Expect(HttpStatusCode.BadRequest, visitor.PostAsJsonAsync(form, new { text = "Missing UUID", rating = 4 }, Cancellation));
        await Expect(HttpStatusCode.BadRequest, visitor.PostAsJsonAsync(form, new
        {
            text = "Forged submission", request.SubmissionId, projectId, source = "manual"
        }, Cancellation));

        var responses = await Task.WhenAll(Enumerable.Range(0, 8)
            .Select(_ => visitor.PostAsJsonAsync(form, request, Cancellation)));
        foreach (var response in responses)
        {
            using (response)
            {
                Assert.Equal(HttpStatusCode.Accepted, response.StatusCode);
                Assert.Null(response.Headers.Location);
                Assert.Empty(await response.Content.ReadAsStringAsync(Cancellation));
            }
        }
        await Expect(HttpStatusCode.Accepted, visitor.PostAsJsonAsync(form, request with { Text = request.Text.Trim() }, Cancellation));
        await Expect(HttpStatusCode.Conflict, visitor.PostAsJsonAsync(form, request with { Rating = 4 }, Cancellation));
        var updated = await owner.GetFromJsonAsync<LinkState>(link, Cancellation);
        Assert.Equal(1, updated!.ReceivedCount);
        Assert.Equal(DateTimeKind.Utc, updated.LastReceivedAt!.Value.Kind);
        await app.WithDb(async db =>
        {
            var row = await db.FeedbackRecords.SingleAsync(f => f.PublicSubmissionId == request.SubmissionId, Cancellation);
            Assert.Equal(projectId, row.ProjectId);
            Assert.Equal(FeedbackRecord.PublicFormSource, row.Source);
            Assert.Equal(request.Text.Trim(), row.Text);
            Assert.Equal(request.Rating, row.Rating);
            Assert.Equal(updated.LastReceivedAt, row.OccurredAt);
        });
    }

    [Fact]
    public async Task PublicRoutesBoundStreamingBodiesAndThrottleUntrustedForwardedAddresses()
    {
        using var app = new ApiFactory();
        using var owner = app.CreateClient();
        using var visitor = app.CreateClient();
        var project = await CreateProject(owner);
        var form = PublicPath(await WithState(owner.PostAsync(project + "/collection-link", null, Cancellation)));
        await Expect(HttpStatusCode.RequestEntityTooLarge, visitor.PostAsJsonAsync(form, new Submission(new string('a', 65537), 5, Guid.NewGuid()), Cancellation));
        using var oversized = new StreamingJson(65537);
        await Expect(HttpStatusCode.RequestEntityTooLarge, visitor.PostAsync(form, oversized, Cancellation));

        for (var i = 0; i < 29; i++)
        {
            using var request = new HttpRequestMessage(HttpMethod.Get, form);
            request.Headers.Add("X-Real-IP", $"198.51.100.{i + 1}");
            using var response = await visitor.SendAsync(request, Cancellation);
            if (i < 28)
                Assert.Equal(HttpStatusCode.OK, response.StatusCode);
            else
            {
                Assert.Equal(HttpStatusCode.TooManyRequests, response.StatusCode);
                Assert.NotNull(response.Headers.RetryAfter);
                Assert.Equal("application/problem+json", response.Content.Headers.ContentType?.MediaType);
            }
        }
    }

    [Fact]
    public async Task RestartKeepsLinkAndProcessesPersistedReceipt()
    {
        var databasePath = Path.Combine(Path.GetTempPath(), $"contextiq-public-{Guid.NewGuid():N}.db");
        try
        {
            string managementPath;
            string publicPath;
            AuthenticationHeaderValue? authorization;
            var request = new Submission("Queued before restart", null, Guid.NewGuid());
            using (var app = new ApiFactory(databasePath))
            using (var startup = app.WithWebHostBuilder(builder => builder.ConfigureServices(services =>
                services.Remove(services.Single(s => s.ServiceType == typeof(IHostedService) &&
                    s.ImplementationType == typeof(FeedbackProcessingService))))))
            using (var owner = startup.CreateClient())
            using (var visitor = startup.CreateClient())
            {
                managementPath = await CreateProject(owner) + "/collection-link";
                authorization = owner.DefaultRequestHeaders.Authorization;
                publicPath = PublicPath(await WithState(owner.PostAsync(managementPath, null, Cancellation)));
                await Expect(HttpStatusCode.Accepted, visitor.PostAsJsonAsync(publicPath, request, Cancellation));
            }

            using var restarted = new ApiFactory(databasePath);
            using var restoredOwner = restarted.CreateClient();
            using var restoredVisitor = restarted.CreateClient();
            restoredOwner.DefaultRequestHeaders.Authorization = authorization;
            await Expect(HttpStatusCode.OK, restoredVisitor.GetAsync(publicPath, Cancellation));
            await Expect(HttpStatusCode.Accepted, restoredVisitor.PostAsJsonAsync(publicPath, request, Cancellation));
            var state = await restoredOwner.GetFromJsonAsync<LinkState>(managementPath, Cancellation);
            Assert.Equal(1, state!.ReceivedCount);
            await restarted.WithDb(async db =>
            {
                var deadline = DateTime.UtcNow.AddSeconds(10);
                while (DateTime.UtcNow < deadline &&
                    !await db.FeedbackRecords.AnyAsync(row => row.PublicSubmissionId == request.SubmissionId && row.ProcessingStatus == "completed", Cancellation))
                    await Task.Delay(50, Cancellation);

                var receipt = await db.FeedbackRecords.SingleAsync(row => row.PublicSubmissionId == request.SubmissionId, Cancellation);
                Assert.Equal("completed", receipt.ProcessingStatus);
                Assert.Contains("test-local-review-v1", receipt.AnalysisJson);
            });
        }
        finally
        {
            foreach (var suffix in new[] { "", "-wal", "-shm" })
                File.Delete(databasePath + suffix);
        }
    }

    private static async Task Register(HttpClient client)
    {
        using var response = await client.PostAsJsonAsync("/api/accounts/register",
            new { email = $"forms-{Guid.NewGuid():N}@example.test", password = "correct-horse-battery" }, Cancellation);
        response.EnsureSuccessStatusCode();
        var body = await response.Content.ReadFromJsonAsync<JsonElement>(Cancellation);
        client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", body.GetProperty("token").GetString());
    }

    private static async Task<string> CreateProject(HttpClient client)
    {
        await Register(client);
        using var response = await client.PostAsJsonAsync("/api/v1/projects", new { name = "Public form test" }, Cancellation);
        response.EnsureSuccessStatusCode();
        var body = await response.Content.ReadFromJsonAsync<JsonElement>(Cancellation);
        return $"/api/v1/projects/{body.GetProperty("id").GetGuid()}";
    }

    private static string PublicPath(LinkState state) => "/api/v1/public/forms/" + state.Path![3..];

    private static async Task<LinkState> WithState(Task<HttpResponseMessage> request)
    {
        using var response = await request;
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        return (await response.Content.ReadFromJsonAsync<LinkState>(Cancellation))!;
    }

    private static async Task Expect(HttpStatusCode status, Task<HttpResponseMessage> request)
    {
        using var response = await request;
        Assert.Equal(status, response.StatusCode);
    }

    private sealed class StreamingJson : HttpContent
    {
        private readonly byte[] bytes;

        public StreamingJson(int length)
        {
            bytes = new byte[length];
            Headers.ContentType = new MediaTypeHeaderValue("application/json");
        }

        protected override Task SerializeToStreamAsync(Stream stream, TransportContext? context) =>
            stream.WriteAsync(bytes, Cancellation).AsTask();

        protected override bool TryComputeLength(out long length)
        {
            length = 0;
            return false;
        }
    }
}
