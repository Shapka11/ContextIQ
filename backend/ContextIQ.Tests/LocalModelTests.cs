using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using ContextIQ.Api.DTOs;
using Microsoft.EntityFrameworkCore;

namespace ContextIQ.Tests;

public sealed class LocalModelTests
{
    private static async Task Guest(HttpClient client)
    {
        var session = await (await client.PostAsync("/api/sessions/guest", null)).Content.ReadFromJsonAsync<GuestSessionResponse>();
        client.DefaultRequestHeaders.Authorization = new("Bearer", session!.Token);
    }

    [Fact]
    public async Task Voice_IsOwnedAndCheckinUsesServerProbabilitiesWithEditedTranscript()
    {
        using var app = new ApiFactory();
        using var owner = app.CreateClient();
        using var other = app.CreateClient();
        await Guest(owner);
        await Guest(other);
        using var wav = ApiTests.Wav();
        var upload = await owner.PostAsync("/api/audio/voice", wav);
        upload.EnsureSuccessStatusCode();
        var voice = (await upload.Content.ReadFromJsonAsync<VoiceResponse>())!;
        var foreign = await other.PostAsJsonAsync("/api/checkins", new { voiceInputId = voice.Id });
        Assert.Equal(HttpStatusCode.NotFound, foreign.StatusCode);
        var checkin = await owner.PostAsJsonAsync("/api/checkins", new { text = "Исправленный текст", voiceInputId = voice.Id, goal = "change", state = "tired" });
        checkin.EnsureSuccessStatusCode();
        Assert.Equal("Исправленный текст", app.Python.LastAnalyze!.Text);
        Assert.Equal(voice.Probabilities, app.Python.LastAnalyze.VoiceProbabilities);
        Assert.Equal("tired", app.Python.LastAnalyze.State);
        Assert.Equal("change", app.Python.LastRank!.Goal);
        await app.WithDb(async db =>
        {
            Assert.Equal(1, await db.VoiceInputs.CountAsync());
            var rec = await db.Recommendations.FirstAsync();
            var snapshot = JsonDocument.Parse(rec.SnapshotJson).RootElement;
            Assert.Equal("change", snapshot.GetProperty("goal").GetString());
            Assert.True(snapshot.TryGetProperty("preferences", out _));
            Assert.True(snapshot.TryGetProperty("baselineScore", out _));
            Assert.Equal("change", (await db.MoodEntries.SingleAsync()).Goal);
        });
    }

    [Fact]
    public async Task VoiceOnly_UsesStoredTranscriptAndRejectsForgedProbabilities()
    {
        using var app = new ApiFactory();
        using var client = app.CreateClient();
        await Guest(client);
        using var wav = ApiTests.Wav();
        var voice = await (await client.PostAsync("/api/audio/voice", wav)).Content.ReadFromJsonAsync<VoiceResponse>();
        (await client.PostAsJsonAsync("/api/checkins", new { voiceInputId = voice!.Id })).EnsureSuccessStatusCode();
        Assert.Equal("Хочу музыку", app.Python.LastAnalyze!.Text);
        var forged = await client.PostAsJsonAsync("/api/checkins", new { text = "test", voiceProbabilities = new[] { 1, 0, 0, 0 } });
        Assert.Equal(HttpStatusCode.BadRequest, forged.StatusCode);
    }

    [Theory]
    [InlineData("invented", "happy")]
    [InlineData("support", "invented")]
    public async Task UnknownGoalOrState_IsRejected(string goal, string state)
    {
        using var app = new ApiFactory();
        using var client = app.CreateClient();
        await Guest(client);
        Assert.Equal(HttpStatusCode.BadRequest, (await client.PostAsJsonAsync("/api/checkins", new { goal, state })).StatusCode);
    }
}
