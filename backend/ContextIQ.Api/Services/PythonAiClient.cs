using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using System.Text.Json.Serialization;
using ContextIQ.Api.Configuration;
using ContextIQ.Api.DTOs;
using Microsoft.Extensions.Options;

namespace ContextIQ.Api.Services;

public sealed class PythonAiClient(HttpClient http, IOptions<PythonAiOptions> options, ILogger<PythonAiClient> logger)
{
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web)
    {
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow
    };
    private const int MaxResponseBytes = 1024 * 1024;

    public async Task<AnalysisResult> AnalyzeMoodAsync(PythonAnalyzeRequest input, CancellationToken ct)
    {
        using var request = new HttpRequestMessage(HttpMethod.Post, "internal/analyze") { Content = JsonContent.Create(input, options: Json) };
        var (analysis, mode) = await SendAsync<PythonAnalysis>(request, ct);
        if (!PythonContract.Analysis(analysis) || !IsAnalysisMode(mode)) throw ApiException.Upstream();
        return new(analysis, mode);
    }

    public async Task<PythonDiscovery> DiscoverAsync(PythonDiscoveryRequest input, CancellationToken ct)
    {
        using var request = new HttpRequestMessage(HttpMethod.Post, "internal/catalog") { Content = JsonContent.Create(input, options: Json) };
        var (result, _) = await SendAsync<PythonDiscovery>(request, ct);
        if (result.Items is null || result.Items.Length > 48 || result.Items.Any(i => !PythonContract.Catalog(i)) ||
            result.Items.Select(i => i.Id).Distinct().Count() != result.Items.Length ||
            result.Status is not ("live" or "cached" or "partial" or "unavailable")) throw ApiException.Upstream();
        foreach (var item in result.Items)
        {
            if (!Uri.TryCreate(item.ExternalUrl, UriKind.Absolute, out var uri) || uri.Scheme != "https" ||
                uri.UserInfo.Length > 0 || item.ExternalUrl!.Length > 2048 ||
                !(item.Id.StartsWith("itunes:") && uri.Host.EndsWith(".apple.com", StringComparison.OrdinalIgnoreCase) ||
                  item.Id.StartsWith("openlibrary:") && uri.Host == "openlibrary.org")) throw ApiException.Upstream();
        }
        return result;
    }

    public async Task<PythonRankedItem[]> RankRecommendationsAsync(PythonRankRequest input, CancellationToken ct)
    {
        using var request = new HttpRequestMessage(HttpMethod.Post, "internal/rank") { Content = JsonContent.Create(input, options: Json) };
        var (items, _) = await SendAsync<PythonRankedItem[]>(request, ct);
        var ids = input.Candidates.Select(x => x.Id).ToHashSet(StringComparer.Ordinal);
        var eligible = input.Candidates.Count(c => !(input.Analysis.ExcludedCategories ?? []).Contains(c.Category) &&
            ((input.Analysis.WantedCategories ?? []).Length == 0 || input.Analysis.WantedCategories!.Contains(c.Category)));
        if (items.Length != eligible)
        {
            throw ApiException.Upstream();
        }

        var returnedIds = new HashSet<string>(StringComparer.Ordinal);
        var previousScore = double.PositiveInfinity;

        foreach (var item in items)
        {
            if (item is null || !ids.Contains(item.Id) || !returnedIds.Add(item.Id) ||
                (input.Analysis.ExcludedCategories ?? []).Contains(input.Candidates.Single(c => c.Id == item.Id).Category) ||
                ((input.Analysis.WantedCategories ?? []).Length > 0 && !input.Analysis.WantedCategories!.Contains(input.Candidates.Single(c => c.Id == item.Id).Category)))
            {
                throw ApiException.Upstream();
            }

            if (!PythonContract.Unit(item.Score) || item.Score > previousScore ||
                item.Explanation is null || item.Explanation.Length > 2000)
            {
                throw ApiException.Upstream();
            }

            if (item.Components is null ||
                !PythonContract.Unit(item.Components.MoodMatch) ||
                !PythonContract.Unit(item.Components.PreferenceMatch) ||
                !PythonContract.Unit(item.Components.ContextMatch) ||
                !PythonContract.Unit(item.Components.Novelty))
            {
                throw ApiException.Upstream();
            }

            if (item.Reasons is null || item.Reasons.Length > 4 || item.Reasons.Any(reason =>
                    reason.Type is not ("request" or "profile" or "goal" or "energy" or "novelty") ||
                    string.IsNullOrWhiteSpace(reason.Basis) || reason.Basis.Length > 100 ||
                    string.IsNullOrWhiteSpace(reason.Text) || reason.Text.Length > 300))
            {
                throw ApiException.Upstream();
            }

            previousScore = item.Score;
        }

        return items;
    }

    public async Task<PythonAudioFeatures> AnalyzeAudioAsync(Stream wav, CancellationToken ct)
    {
        using var multipart = new MultipartFormDataContent();
        var content = new StreamContent(wav);
        content.Headers.ContentType = new MediaTypeHeaderValue("audio/wav");
        multipart.Add(content, "file", "audio.wav");
        using var request = new HttpRequestMessage(HttpMethod.Post, "internal/audio-features") { Content = multipart };
        var (a, _) = await SendAsync<PythonAudioFeatures>(request, ct, audio: true);
        if (!double.IsFinite(a.DurationSeconds) || a.DurationSeconds is <= 0 or > 120 || a.SampleRate is < 1 or > 192000 ||
            !PythonContract.Unit(a.Rms) || !PythonContract.Unit(a.PeakAmplitude) || a.Rms > a.PeakAmplitude + 1e-9 ||
            !double.IsFinite(a.DominantFrequencyHz) || a.DominantFrequencyHz < 0 || a.DominantFrequencyHz > a.SampleRate / 2.0 ||
            !double.IsFinite(a.SpectralCentroidHz) || a.SpectralCentroidHz < 0 || a.SpectralCentroidHz > a.SampleRate / 2.0)
            throw ApiException.Upstream();
        return a;
    }

    public async Task<PythonVoice> AnalyzeVoiceAsync(Stream wav, CancellationToken ct)
    {
        using var multipart = new MultipartFormDataContent();
        var content = new StreamContent(wav);
        content.Headers.ContentType = new MediaTypeHeaderValue("audio/wav");
        multipart.Add(content, "file", "audio.wav");
        using var request = new HttpRequestMessage(HttpMethod.Post, "internal/voice") { Content = multipart };
        var (result, _) = await SendAsync<PythonVoice>(request, ct, audio: true);
        if (result.Status is not ("ok" or "insufficient_data") || result.Transcript is null || result.Transcript.Length > 8000 ||
            result.Features is null || string.IsNullOrWhiteSpace(result.ModelVersion) ||
            (result.Status == "ok" && (!PythonContract.Probabilities(result.Probabilities) || string.IsNullOrWhiteSpace(result.Transcript))) ||
            (result.Status == "insufficient_data" && (result.Probabilities is not null || result.Transcript.Length > 0)))
            throw ApiException.Upstream();
        return result;
    }

    public async Task<ReviewResult> AnalyzeReviewTextAsync(ReviewTextRequest input, CancellationToken ct)
    {
        using var request = new HttpRequestMessage(HttpMethod.Post, "internal/reviews/text")
        {
            Content = JsonContent.Create(input, options: Json)
        };
        return await ReadReviewAsync(request, ct);
    }

    public async Task<ReviewResult> AnalyzeReviewVoiceAsync(Stream wav, CancellationToken ct)
    {
        using var multipart = new MultipartFormDataContent();
        var content = new StreamContent(wav);
        content.Headers.ContentType = new MediaTypeHeaderValue("audio/wav");
        multipart.Add(content, "file", "review.wav");
        using var request = new HttpRequestMessage(HttpMethod.Post, "internal/reviews/voice") { Content = multipart };
        return await ReadReviewAsync(request, ct, audio: true);
    }

    private async Task<ReviewResult> ReadReviewAsync(HttpRequestMessage request, CancellationToken ct, bool audio = false)
    {
        var (result, _) = await SendAsync<ReviewResult>(request, ct, audio);
        if (string.IsNullOrWhiteSpace(result.Text) || result.Text.Length > 8000 ||
            result.Sentiment is not ("positive" or "negative" or "neutral" or "mixed" or "very_positive" or "very_negative" or "mostly_positive" or "mostly_negative" or "undetermined") ||
            result.Priority is not ("normal" or "high") || result.Kinds is not { Length: > 0 } ||
            result.Kinds.Any(k => k is not ("complaint" or "suggestion" or "thanks" or "question" or "comparison" or "other")) ||
            (result.Priority == "high" && string.IsNullOrWhiteSpace(result.PriorityReason)) ||
            (result.Emotion is not null && !PythonContract.Moods.Contains(result.Emotion)))
            throw ApiException.Upstream();
        return result;
    }

    public async Task<PythonHealth> CheckHealthAsync(CancellationToken ct)
    {
        using var request = new HttpRequestMessage(HttpMethod.Get, "health");
        var (health, _) = await SendAsync<PythonHealth>(request, ct);
        if (health.Status != "ok" || !IsAnalysisMode(health.TextAnalysisMode) || string.IsNullOrWhiteSpace(health.Version))
            throw ApiException.Upstream();
        return health;
    }

    private static bool IsAnalysisMode(string mode) => mode is "demo" or "openai" or "deepseek" or "local";

    private async Task<(T Value, string Mode)> SendAsync<T>(HttpRequestMessage request, CancellationToken ct, bool audio = false)
    {
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(ct);
        timeout.CancelAfter(TimeSpan.FromSeconds(request.RequestUri?.ToString() is "internal/voice" or "internal/reviews/voice" ? 210 : options.Value.TimeoutSeconds));
        try
        {
            using var response = await http.SendAsync(request, HttpCompletionOption.ResponseHeadersRead, timeout.Token);
            if (!response.IsSuccessStatusCode)
            {
                logger.LogWarning("Python endpoint {Endpoint} returned HTTP {Status}", request.RequestUri, (int)response.StatusCode);
                if (audio && response.StatusCode is HttpStatusCode.UnprocessableEntity or HttpStatusCode.RequestEntityTooLarge)
                    throw new ApiException((int)response.StatusCode, "Invalid audio", "Python rejected the WAV file. Use PCM mono/stereo, up to 120 seconds and 20 MiB.");
                if ((int)response.StatusCode >= 500 || response.StatusCode == HttpStatusCode.TooManyRequests) throw ApiException.Unavailable();
                throw ApiException.Upstream();
            }
            if (response.Content.Headers.ContentLength > MaxResponseBytes ||
                response.Content.Headers.ContentType?.MediaType != "application/json") throw ApiException.Upstream();
            await using var stream = await response.Content.ReadAsStreamAsync(timeout.Token);
            using var buffer = new MemoryStream();
            var bytes = new byte[8192];
            int read;
            while ((read = await stream.ReadAsync(bytes, timeout.Token)) > 0)
            {
                if (buffer.Length + read > MaxResponseBytes) throw ApiException.Upstream();
                await buffer.WriteAsync(bytes.AsMemory(0, read), timeout.Token);
            }
            var result = JsonSerializer.Deserialize<T>(buffer.GetBuffer().AsSpan(0, (int)buffer.Length), Json);
            if (result is null) throw ApiException.Upstream();
            var mode = response.Headers.TryGetValues("X-Analysis-Mode", out var modes) ? modes.First() : "";
            return (result, mode);
        }
        catch (OperationCanceledException) when (!ct.IsCancellationRequested)
        {
            logger.LogWarning("Python endpoint {Endpoint} timed out", request.RequestUri);
            throw ApiException.Unavailable();
        }
        catch (HttpRequestException)
        {
            logger.LogWarning("Python endpoint {Endpoint} could not be reached", request.RequestUri);
            throw ApiException.Unavailable();
        }
        catch (IOException)
        {
            logger.LogWarning("Python response stream failed for {Endpoint}", request.RequestUri);
            throw ApiException.Unavailable();
        }
        catch (JsonException)
        {
            logger.LogWarning("Python endpoint {Endpoint} returned incompatible JSON", request.RequestUri);
            throw ApiException.Upstream();
        }
    }
}
