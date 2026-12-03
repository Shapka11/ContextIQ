using System.Text.Json;
using ContextIQ.Api.Data;
using ContextIQ.Api.DTOs;
using ContextIQ.Api.Models;
using Microsoft.EntityFrameworkCore;

namespace ContextIQ.Api.Services;

public sealed class CatalogProviderService(AppDbContext db, PythonAiClient python, IConfiguration configuration)
{
    public async Task<(CatalogItem[] Items, string Status)> RefreshAsync(PythonAnalysis analysis, UserProfile profile, CancellationToken ct)
    {
        if (!configuration.GetValue<bool>("Catalog:ExternalEnabled")) return ([], "local");
        var requested = analysis.WantedCategories is { Length: > 0 } ? analysis.WantedCategories :
            profile.FavoriteCategories.Length > 0 ? profile.FavoriteCategories : PythonContract.Categories;
        var categories = requested.Except(analysis.ExcludedCategories ?? []).ToArray();
        PythonDiscovery result;
        try
        {
            result = await python.DiscoverAsync(new(categories, analysis.Themes.Concat(profile.FavoriteGenres).Distinct().Take(30).ToArray()), ct);
        }
        catch (ApiException) { return ([], "unavailable"); }
        var items = new List<CatalogItem>();
        foreach (var row in result.Items)
        {
            var id = DbSeeder.CatalogId(row.Id);
            var tags = JsonSerializer.Serialize(row.Tags);
            var moods = JsonSerializer.Serialize(row.Moods);
            // Both supported databases use JSON strings for arrays and support this parameterized upsert.
            await db.Database.ExecuteSqlInterpolatedAsync($"INSERT INTO \"CatalogItems\" (\"Id\", \"SourceId\", \"Title\", \"Category\", \"Tags\", \"MoodTags\", \"Energy\", \"ExternalUrl\") VALUES ({id}, {row.Id}, {row.Title}, {row.Category}, {tags}, {moods}, {row.Energy}, {row.ExternalUrl}) ON CONFLICT (\"SourceId\") DO UPDATE SET \"Title\" = excluded.\"Title\", \"Tags\" = excluded.\"Tags\", \"MoodTags\" = excluded.\"MoodTags\", \"Energy\" = excluded.\"Energy\", \"ExternalUrl\" = excluded.\"ExternalUrl\"", ct);
            items.Add(new CatalogItem { Id = id, SourceId = row.Id, Title = row.Title, Category = row.Category,
                Tags = row.Tags, MoodTags = row.Moods, Energy = row.Energy, ExternalUrl = row.ExternalUrl });
        }
        return (items.ToArray(), result.Status);
    }
}
