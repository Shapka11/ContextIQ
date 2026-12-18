using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using ContextIQ.Api.Data;
using ContextIQ.Api.DTOs;
using ContextIQ.Api.Services;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.Data.Sqlite;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Diagnostics;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.DependencyInjection.Extensions;

namespace ContextIQ.Tests;

public sealed class PythonStub : HttpMessageHandler
{
    public bool Offline { get; set; }
    public bool UnknownRankId { get; set; }
    public bool RejectAudio { get; set; }
    public PythonRankRequest? LastRank { get; private set; }
    public PythonAnalyzeRequest? LastAnalyze { get; private set; }
    public List<string> Paths { get; } = [];
    public static readonly PythonAnalysis Analysis = new("stressed", 0.25, -0.4, ["relax"], 0.8);

    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct)
    {
        Paths.Add(request.RequestUri!.AbsolutePath);
        if (Offline) throw new HttpRequestException("simulated offline; secret should never reach caller");
        HttpResponseMessage response;
        switch (request.RequestUri.AbsolutePath)
        {
            case "/internal/reviews/text":
                var review = await request.Content!.ReadFromJsonAsync<ReviewTextRequest>(CancellationToken.None);
                response = Json(new ReviewResult(review!.Text, "mixed", ["complaint"], "high",
                    "Повторное списание денег", null, "test-local-review-v1",
                    Aspects: [new ReviewAspect("Оплата", "negative", review.Text)]));
                break;
            case "/internal/reviews/voice":
                response = Json(new ReviewResult("Тестовая расшифровка", "mixed", ["complaint"], "high",
                    "Повторное списание денег", null, "test-local-review-v1"));
                break;
            case "/health":
                response = Json(new PythonHealth("ok", "demo", "1.0.0"));
                break;
            case "/internal/analyze":
                var body = await request.Content!.ReadFromJsonAsync<PythonAnalyzeRequest>(ct);
                LastAnalyze = body;
                Assert.NotNull(body);
                Assert.True(!string.IsNullOrWhiteSpace(body.Text) || !string.IsNullOrWhiteSpace(body.Emoji) || body.State is not null || body.VoiceProbabilities is not null);
                response = Json(Analysis);
                response.Headers.Add("X-Analysis-Mode", "demo");
                break;
            case "/internal/rank":
                LastRank = await request.Content!.ReadFromJsonAsync<PythonRankRequest>(ct);
                Assert.NotNull(LastRank);
                Assert.All(LastRank.Candidates, c => Assert.True(PythonContract.Catalog(c)));
                var items = LastRank.Candidates.Select((c, index) => new PythonRankedItem(
                    UnknownRankId ? "unrequested-id" : c.Id, Math.Max(0, 0.99 - index * 0.01), new(1, 0.5, 0.8, 1),
                    "Совпадает с тестовым контекстом.", [new("request", c.Category, "Совпадает с тестовым контекстом.")])).ToArray();
                response = Json(items);
                break;
            case "/internal/audio-features":
                Assert.StartsWith("multipart/form-data", request.Content!.Headers.ContentType!.ToString());
                var bytes = await request.Content.ReadAsByteArrayAsync(ct);
                Assert.Contains("RIFF", System.Text.Encoding.Latin1.GetString(bytes));
                response = RejectAudio ? new(HttpStatusCode.UnprocessableEntity) { Content = JsonContent.Create(new { detail = "secret" }) }
                    : Json(new PythonAudioFeatures(1, 8000, 0.35, 0.5, 440, 440));
                break;
            case "/internal/voice":
                response = Json(new PythonVoice("Хочу музыку", [0.1, 0.7, 0.1, 0.1],
                    new PythonAudioFeatures(1, 8000, 0.35, 0.5, 440, 440), "test-audio-v1", "whisper-base", "ok"));
                break;
            default: throw new InvalidOperationException(request.RequestUri.ToString());
        }
        return response;
    }
    public static HttpResponseMessage Json<T>(T value) => new(HttpStatusCode.OK) { Content = JsonContent.Create(value) };
}

public sealed class ApiFactory(string? persistentDatabasePath = null) : WebApplicationFactory<Program>
{
    private readonly string databasePath = persistentDatabasePath ?? Path.Combine(AppContext.BaseDirectory, $"test-{Guid.NewGuid():N}.db");
    public PythonStub Python { get; } = new();
    public bool SimulateTransientDatabaseFailure { get; set; }

    private sealed class DatabaseFailureInterceptor(Func<bool> enabled) : SaveChangesInterceptor
    {
        public override ValueTask<InterceptionResult<int>> SavingChangesAsync(
            DbContextEventData eventData, InterceptionResult<int> result, CancellationToken cancellationToken = default) =>
            enabled()
                ? ValueTask.FromException<InterceptionResult<int>>(new InvalidOperationException(
                    "Transient database failure", new Npgsql.NpgsqlException("private database connection details")))
                : base.SavingChangesAsync(eventData, result, cancellationToken);
    }
    protected override void ConfigureWebHost(IWebHostBuilder builder)
    {
        builder.UseEnvironment("Development");
        builder.ConfigureServices(services =>
        {
            services.RemoveAll<DbContextOptions<SqliteAppDbContext>>();
            services.RemoveAll<SqliteAppDbContext>();
            services.AddDbContext<SqliteAppDbContext>(o => o.UseSqlite($"Data Source={databasePath};Foreign Keys=True")
                .AddInterceptors(new DatabaseFailureInterceptor(() => SimulateTransientDatabaseFailure)));
            services.AddHttpClient<PythonAiClient>().ConfigurePrimaryHttpMessageHandler(() => Python);
        });
    }

    public async Task WithDb(Func<AppDbContext, Task> action)
    {
        await using var scope = Services.CreateAsyncScope();
        await action(scope.ServiceProvider.GetRequiredService<AppDbContext>());
    }

    protected override void Dispose(bool disposing)
    {
        base.Dispose(disposing);
        if (!disposing) return;
        SqliteConnection.ClearAllPools();
        if (persistentDatabasePath is null)
            foreach (var suffix in new[] { "", "-wal", "-shm" }) File.Delete(databasePath + suffix);
    }
}
