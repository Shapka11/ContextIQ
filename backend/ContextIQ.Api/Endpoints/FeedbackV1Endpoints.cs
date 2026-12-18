using System.Text.Json;
using ContextIQ.Api.Data;
using ContextIQ.Api.DTOs;
using ContextIQ.Api.Models;
using ContextIQ.Api.Services;
using Microsoft.EntityFrameworkCore;

namespace ContextIQ.Api.Endpoints;

public static partial class FeedbackV1Endpoints
{
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);
    private static readonly string[] Sentiments = ["positive", "negative", "neutral", "mixed", "very_positive", "very_negative", "mostly_positive", "mostly_negative", "undetermined"];
    private static readonly string[] Kinds = ["complaint", "suggestion", "thanks", "question", "comparison", "other"];
    private static readonly string[] Priorities = ["normal", "high"];
    private static readonly string[] Statuses = ["new", "in_progress", "waiting", "resolved", "closed"];

    public static void MapFeedbackV1(this WebApplication app)
    {
        var api = app.MapGroup("/api/v1").RequireAuthorization().ProducesProblem(401).ProducesProblem(404);
        api.MapGet("/projects", ListProjects);
        api.MapPost("/projects", CreateProject);
        var projects = api.MapGroup("/projects/{projectId:guid}");
        projects.MapCollectionLink();
        projects.MapPost("/feedback", CreateFeedback);
        projects.MapPost("/feedback/voice", CreateVoice).DisableAntiforgery();
        projects.MapGet("/feedback", ListFeedback);
        projects.MapGet("/feedback/{id:guid}", GetFeedback);
        projects.MapPatch("/feedback/{id:guid}", UpdateWorkflow);
        projects.MapPost("/feedback/{id:guid}/corrections", CorrectClassification);
        projects.MapGet("/analytics", Analytics);
        projects.MapPost("/imports", CreateImport).DisableAntiforgery();
        projects.MapGet("/imports", ListImports);
        projects.MapGet("/imports/{id:guid}", GetImport);
    }

    private static async Task<IResult> ListProjects(HttpContext ctx, AppDbContext db, CancellationToken token)
    {
        var user = CurrentUser.Id(ctx.User);
        await BackfillLegacy(user, db, token);
        return Results.Ok(await db.Products.AsNoTracking().Where(p => p.UserId == user).OrderBy(p => p.Name)
            .Select(p => new { id = p.Id, name = p.Name, count = db.FeedbackRecords.Count(f => f.ProjectId == p.Id) + db.SavedReviews.Count(r => r.ProductId == p.Id && db.FeedbackRecords.Any(f => f.Id == r.Id) == false) })
            .ToListAsync(token));
    }

    private static async Task<IResult> CreateProject(CreateProjectV1 input, HttpContext ctx, AppDbContext db, CancellationToken token)
    {
        if (await db.Accounts.AnyAsync(x => x.UserId == CurrentUser.Id(ctx.User), token) is false) return Results.Forbid();
        var name = input.Name?.Trim();
        if (string.IsNullOrWhiteSpace(name) || name.Length > 100) throw ApiException.Invalid("Project name must contain 1 to 100 characters.");
        var project = new ProductFolder { UserId = CurrentUser.Id(ctx.User), Name = name };
        db.Products.Add(project);
        try { await db.SaveChangesAsync(token); }
        catch (DbUpdateException) { throw new ApiException(409, "Project already exists", "A project with this name already exists."); }
        return Results.Created($"/api/v1/projects/{project.Id}", new { id = project.Id, name = project.Name, count = 0 });
    }

    private static async Task<IResult> CreateFeedback(Guid projectId, CreateFeedbackV1 input, HttpContext ctx, AppDbContext db, CancellationToken token)
    {
        await EnsureOwner(projectId, ctx, db, token);
        ValidateInput(input.Text, input.Rating);
        var source = NormalizeSource(input.Source);
        var ext = NormalizeExternal(input.ExternalId);
        if (source.Length > 100 || ext?.Length > 200) throw ApiException.Invalid("Source or externalId is too long.");
        if (input.Metadata is JsonElement metadataValue && metadataValue.ValueKind is not (JsonValueKind.Object or JsonValueKind.Null))
            throw ApiException.Invalid("metadata must be a JSON object or null.");
        if (input.OccurredAt is DateTime eventDate && eventDate == default) throw ApiException.Invalid("occurredAt must be an ISO 8601 date.");
        var existed = await ExistingExternal(projectId, source, ext, db, token);
        var metadataJson = input.Metadata?.ValueKind == JsonValueKind.Null ? null : input.Metadata?.GetRawText();
        if (existed is not null) return DuplicateResult(existed, input.Text!, input.Rating, input.OccurredAt, metadataJson, "text");
        var row = NewFeedback(projectId, input.Text!, source, input.Rating, ext, input.OccurredAt, input.Metadata, null);
        db.FeedbackRecords.Add(row);
        try { await db.SaveChangesAsync(token); }
        catch (DbUpdateException) when (ext is not null)
        {
            db.Entry(row).State = EntityState.Detached;
            var winner = await ExistingExternal(projectId, source, ext, db, token);
            if (winner is null) throw;
            return DuplicateResult(winner, input.Text!, input.Rating, input.OccurredAt, metadataJson, "text");
        }
        return Results.Accepted($"/api/v1/projects/{projectId}/feedback/{row.Id}", new { id = row.Id, processingStatus = "queued" });
    }

    private static async Task<IResult> CreateVoice(Guid projectId, HttpRequest request, HttpContext ctx, AppDbContext db, CancellationToken token)
    {
        await EnsureOwner(projectId, ctx, db, token);
        if (request.HasFormContentType is false) throw ApiException.Invalid("Multipart form data is required.");
        var form = await request.ReadFormAsync(token);
        var file = form.Files.GetFile("file");
        if (file is null || file.Length is <= 0 or > AudioEndpoints.MaxAudioBytes) throw new ApiException(413, "Invalid audio", "Upload a WAV file up to 20 MiB.");
        await using var stream = file.OpenReadStream();
        await AudioEndpoints.ValidateWavAsync(file, stream, token);
        stream.Position = 0;
        using var buffer = new MemoryStream();
        await stream.CopyToAsync(buffer, token);
        var rating = ParseRating(form["rating"]);
        var source = NormalizeSource(form["source"]);
        var ext = NormalizeExternal(form["externalId"]);
        if (source.Length > 100 || ext?.Length > 200) throw ApiException.Invalid("Source or externalId is too long.");
        var existed = await ExistingExternal(projectId, source, ext, db, token);
        JsonElement? metadata;
        try { metadata = string.IsNullOrWhiteSpace(form["metadata"]) ? null : JsonDocument.Parse(form["metadata"]!).RootElement; }
        catch (JsonException) { throw ApiException.Invalid("metadata must be valid JSON."); }
        if (metadata is JsonElement metadataValue && metadataValue.ValueKind is not (JsonValueKind.Object or JsonValueKind.Null))
            throw ApiException.Invalid("metadata must be a JSON object or null.");
        var occurredAt = ParseDate(form["occurredAt"]);
        var audioBytes = buffer.ToArray();
        var contentHash = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(audioBytes));
        if (existed is not null)
        {
            if (existed.ContentHash != contentHash || existed.Rating != rating || (occurredAt is not null && existed.OccurredAt != occurredAt) || MetadataMatches(existed.MetadataJson, metadata?.GetRawText()) is false)
                throw new ApiException(409, "External ID conflict", "This externalId already exists with different content.");
            return Results.Accepted(value: new { id = existed.Id, processingStatus = existed.ProcessingStatus });
        }
        var row = NewFeedback(projectId, "", source, rating, ext, occurredAt, metadata, audioBytes);
        row.ContentHash = contentHash;
        db.FeedbackRecords.Add(row);
        try { await db.SaveChangesAsync(token); }
        catch (DbUpdateException) when (ext is not null)
        {
            db.Entry(row).State = EntityState.Detached;
            var winner = await ExistingExternal(projectId, source, ext, db, token);
            if (winner is null || winner.ContentHash != contentHash || winner.Rating != rating || (occurredAt is not null && winner.OccurredAt != occurredAt) || MetadataMatches(winner.MetadataJson, metadata?.GetRawText()) is false)
                throw new ApiException(409, "External ID conflict", "This externalId already exists with different content.");
            return Results.Accepted(value: new { id = winner.Id, processingStatus = winner.ProcessingStatus });
        }
        return Results.Accepted($"/api/v1/projects/{projectId}/feedback/{row.Id}", new { id = row.Id, processingStatus = "queued" });
    }

    private static async Task<IResult> ListFeedback(Guid projectId, HttpContext ctx, AppDbContext db, CancellationToken token,
        string? q = null, DateTime? from = null, DateTime? to = null, string? source = null, string? sentiment = null,
        string? kind = null, string? priority = null, string? status = null, string? flag = null, string? topic = null,
        int? rating = null, string? sort = null, int page = 1, int pageSize = 25, string? format = null,
        string? processingStatus = null, string? textEmotion = null, string? alsoTopic = null, string? alsoTextEmotion = null)
    {
        await EnsureOwner(projectId, ctx, db, token);
        var selection = new FeedbackSelection(from, to, q, source, sentiment, kind, priority, status, flag, topic, rating,
            format, processingStatus, textEmotion, alsoTopic, alsoTextEmotion);
        var query = Filter(db, projectId, selection);
        var total = await query.CountAsync(token);
        var order = sort ?? "occurredAt_desc";
        query = order switch
        {
            "occurredAt_asc" => query.OrderBy(x => x.OccurredAt).ThenBy(x => x.Id),
            "priority_desc" => query.OrderByDescending(x => x.CurrentPriority == "high").ThenByDescending(x => x.OccurredAt),
            "rating_desc" => query.OrderByDescending(x => x.Rating).ThenByDescending(x => x.OccurredAt),
            "rating_asc" => query.OrderBy(x => x.Rating).ThenByDescending(x => x.OccurredAt),
            "occurredAt_desc" => query.OrderByDescending(x => x.OccurredAt).ThenByDescending(x => x.Id),
            _ => throw ApiException.Invalid("Unsupported sort value.")
        };
        var safePage = Math.Max(1, page);
        var safeSize = Math.Clamp(pageSize, 1, 100);
        var rows = await query.Skip((safePage - 1) * safeSize).Take(safeSize).ToListAsync(token);
        var correctionRows = await db.FeedbackCorrections.AsNoTracking().Where(x => rows.Select(r => r.Id).Contains(x.FeedbackId)).OrderBy(x => x.CreatedAt).ToListAsync(token);
        return Results.Ok(new { items = rows.Select(row => ToItem(row, correctionRows.Where(x => x.FeedbackId == row.Id))), total, page = safePage, pageSize = safeSize });
    }

    private static async Task<IResult> GetFeedback(Guid projectId, Guid id, HttpContext ctx, AppDbContext db, CancellationToken token)
    {
        await EnsureOwner(projectId, ctx, db, token);
        var row = await db.FeedbackRecords.AsNoTracking().SingleOrDefaultAsync(x => x.ProjectId == projectId && x.Id == id, token);
        if (row is null) return Results.NotFound();
        var corrections = await db.FeedbackCorrections.AsNoTracking().Where(x => x.FeedbackId == row.Id).OrderBy(x => x.CreatedAt).ToListAsync(token);
        return Results.Ok(ToItem(row, corrections));
    }

    private static async Task<IResult> UpdateWorkflow(Guid projectId, Guid id, UpdateWorkflowV1 input, HttpContext ctx, AppDbContext db, CancellationToken token)
    {
        await EnsureOwner(projectId, ctx, db, token);
        if (Statuses.Contains(input.WorkflowStatus) is false) throw ApiException.Invalid("Unsupported workflowStatus.");
        var row = await db.FeedbackRecords.SingleOrDefaultAsync(x => x.ProjectId == projectId && x.Id == id, token);
        if (row is null) return Results.NotFound();
        row.WorkflowStatus = input.WorkflowStatus;
        await db.SaveChangesAsync(token);
        var corrections = await db.FeedbackCorrections.AsNoTracking().Where(x => x.FeedbackId == row.Id).OrderBy(x => x.CreatedAt).ToListAsync(token);
        return Results.Ok(ToItem(row, corrections));
    }

    private static async Task<IResult> CorrectClassification(Guid projectId, Guid id, CorrectionV1 input, HttpContext ctx, AppDbContext db, CancellationToken token)
    {
        await EnsureOwner(projectId, ctx, db, token);
        ValidateClassification(input.Sentiment, input.Kinds, input.Priority);
        var row = await db.FeedbackRecords.SingleOrDefaultAsync(x => x.ProjectId == projectId && x.Id == id, token);
        if (row is null) return Results.NotFound();
        if (row.ProcessingStatus != "completed") throw new ApiException(409, "Feedback is still processing", "Classification can be corrected after analysis is complete.");
        row.CorrectionJson = JsonSerializer.Serialize(new { sentiment = input.Sentiment, kinds = input.Kinds, priority = input.Priority }, Json);
        var correction = new
        {
            id = Guid.NewGuid(),
            authorId = CurrentUser.Id(ctx.User),
            createdAt = DateTime.UtcNow,
            sentiment = input.Sentiment,
            kinds = input.Kinds,
            priority = input.Priority
        };
        row.CorrectionAuthorId = correction.authorId;
        row.CorrectionCreatedAt = correction.createdAt;
        row.CurrentSentiment = input.Sentiment;
        row.CurrentKindsJson = JsonSerializer.Serialize(input.Kinds, Json);
        row.CurrentPriority = input.Priority;
        db.FeedbackCorrections.Add(new FeedbackCorrectionRecord
        {
            Id = correction.id, FeedbackId = row.Id, AuthorId = correction.authorId,
            CreatedAt = correction.createdAt, Sentiment = input.Sentiment, KindsJson = JsonSerializer.Serialize(input.Kinds, Json), Priority = input.Priority
        });
        await db.SaveChangesAsync(token);
        var correctionRows = await db.FeedbackCorrections.AsNoTracking().Where(x => x.FeedbackId == row.Id).OrderBy(x => x.CreatedAt).ToListAsync(token);
        return Results.Ok(ToItem(row, correctionRows));
    }

    private static object ToItem(FeedbackRecord row, IEnumerable<FeedbackCorrectionRecord>? correctionRows = null)
    {
        JsonElement? analysis = row.AnalysisJson is null ? null : JsonDocument.Parse(row.AnalysisJson).RootElement;
        JsonElement? classification = null;
        if (row.CorrectionJson is not null) classification = JsonDocument.Parse(row.CorrectionJson).RootElement;
        else if (analysis is JsonElement value && value.ValueKind == JsonValueKind.Object)
        {
            var result = new Dictionary<string, object?>();
            foreach (var key in new[] { "sentiment", "kinds", "priority" }) if (value.TryGetProperty(key, out var property)) result[key] = property;
            classification = JsonSerializer.SerializeToElement(result, Json);
        }
        var corrections = (correctionRows ?? []).Select(x => new
        {
            id = x.Id,
            authorId = x.AuthorId,
            createdAt = x.CreatedAt,
            sentiment = x.Sentiment,
            kinds = JsonDocument.Parse(x.KindsJson).RootElement,
            priority = x.Priority
        }).ToArray();
        return new
        {
            id = row.Id,
            projectId = row.ProjectId,
            row.Text,
            row.Source,
            format = row.Format,
            row.Rating,
            externalId = row.ExternalId,
            occurredAt = AsUtc(row.OccurredAt),
            createdAt = AsUtc(row.CreatedAt),
            metadata = ParseMetadata(row.MetadataJson),
            processingStatus = row.ProcessingStatus,
            workflowStatus = row.WorkflowStatus,
            error = row.Error,
            analysis,
            classification,
            corrections
        };
    }

    private static object? ParseMetadata(string? value) => value is null ? null : JsonDocument.Parse(value).RootElement;

    private static async Task<IResult> CreateImport(Guid projectId, HttpRequest request, HttpContext ctx, AppDbContext db, CancellationToken token)
    {
        await EnsureOwner(projectId, ctx, db, token);
        if (request.HasFormContentType is false) throw ApiException.Invalid("Multipart form data is required.");
        var form = await request.ReadFormAsync(token);
        var file = form.Files.GetFile("file");
        if (file is null || file.Length is <= 0 or > 10485760) throw new ApiException(413, "Invalid CSV", "Upload a CSV file up to 10 MiB.");
        ImportColumnsV1? columns;
        try { columns = JsonSerializer.Deserialize<ImportColumnsV1>(form["columns"]!, Json); }
        catch (JsonException) { throw ApiException.Invalid("columns must contain a valid mapping JSON object."); }
        if (columns is null || string.IsNullOrWhiteSpace(columns.Text)) throw ApiException.Invalid("Map the text column.");
        using var memory = new MemoryStream();
        await file.CopyToAsync(memory, token);
        var bytes = memory.ToArray();
        string text;
        try { text = new System.Text.UTF8Encoding(false, true).GetString(bytes).TrimStart('\uFEFF'); }
        catch (System.Text.DecoderFallbackException) { throw ApiException.Invalid("CSV must be valid UTF-8."); }
        List<(string[] Cells, int Line)> rows;
        try { rows = CsvRows.Parse(text, 50002); }
        catch (FormatException) { throw ApiException.Invalid("CSV contains malformed quoted fields."); }
        if (rows.Count > 50001) throw ApiException.Invalid("CSV can contain up to 50,000 data rows.");
        var header = rows.FirstOrDefault().Cells?.Select(value => value.Trim()).ToArray();
        if (header is null || header.Length == 0 || header.Distinct(StringComparer.Ordinal).Count() != header.Length ||
            header.Contains(columns.Text) is false || (columns.Source is not null && header.Contains(columns.Source) is false) ||
            (columns.Rating is not null && header.Contains(columns.Rating) is false) || (columns.ExternalId is not null && header.Contains(columns.ExternalId) is false) ||
            (columns.OccurredAt is not null && header.Contains(columns.OccurredAt) is false)) throw ApiException.Invalid("A mapped CSV header was not found or is duplicated.");
        var job = new ImportJobRecord
        {
            ProjectId = projectId, UserId = CurrentUser.Id(ctx.User), FileName = Path.GetFileName(file.FileName), FileBytes = bytes,
            ColumnsJson = JsonSerializer.Serialize(columns, Json), Total = Math.Max(0, rows.Count - 1)
        };
        db.ImportJobs.Add(job);
        await db.SaveChangesAsync(token);
        return Results.Accepted($"/api/v1/projects/{projectId}/imports/{job.Id}", ImportItem(job));
    }

    private static async Task<IResult> ListImports(Guid projectId, HttpContext ctx, AppDbContext db, CancellationToken token)
    {
        await EnsureOwner(projectId, ctx, db, token);
        return Results.Ok(await db.ImportJobs.AsNoTracking().Where(x => x.ProjectId == projectId).OrderByDescending(x => x.CreatedAt).Take(100).ToListAsync(token).ContinueWith(t => t.Result.Select(ImportItem), token));
    }

    private static async Task<IResult> GetImport(Guid projectId, Guid id, HttpContext ctx, AppDbContext db, CancellationToken token)
    {
        await EnsureOwner(projectId, ctx, db, token);
        var job = await db.ImportJobs.AsNoTracking().SingleOrDefaultAsync(x => x.ProjectId == projectId && x.Id == id, token);
        return job is null ? Results.NotFound() : Results.Ok(ImportItem(job));
    }

    private static object ImportItem(ImportJobRecord item) => new { id = item.Id, projectId = item.ProjectId, fileName = item.FileName, status = item.Status, item.Total, item.Processed, item.Accepted, item.Duplicates, item.Failed, errors = JsonDocument.Parse(item.ErrorsJson).RootElement, createdAt = item.CreatedAt };
    private static FeedbackRecord NewFeedback(Guid projectId, string text, string source, int? rating, string? externalId, DateTime? occurredAt, JsonElement? metadata, byte[]? audio) => new()
    {
        ProjectId = projectId, Text = text.Trim(), Source = source, Rating = rating, ExternalId = externalId,
        OccurredAt = occurredAt?.ToUniversalTime() ?? DateTime.UtcNow, CreatedAt = DateTime.UtcNow,
        MetadataJson = metadata?.ValueKind == JsonValueKind.Null ? null : metadata?.GetRawText(), Format = audio is null ? "text" : "voice", AudioBytes = audio
    };
    private static void ValidateInput(string? text, int? rating)
    {
        if (string.IsNullOrWhiteSpace(text) || text.Trim().Length > 8000) throw ApiException.Invalid("Text must contain 1 to 8000 characters.");
        if (rating is not null && rating is < 1 or > 5) throw ApiException.Invalid("Rating must be between 1 and 5.");
    }
    private static string NormalizeSource(string? source)
    {
        var normalized = string.IsNullOrWhiteSpace(source) ? "manual" : source.Trim();
        if (normalized.Equals(FeedbackRecord.PublicFormSource, StringComparison.OrdinalIgnoreCase))
            throw ApiException.Invalid("The public_form source is reserved for public form submissions.");
        return normalized;
    }
    private static string? NormalizeExternal(string? value) => string.IsNullOrWhiteSpace(value) ? null : value.Trim();
    private static int? ParseRating(string? value) => string.IsNullOrWhiteSpace(value) ? null : int.TryParse(value, out var n) && n is >= 1 and <= 5 ? n : throw ApiException.Invalid("Rating must be between 1 and 5.");
    private static DateTime? ParseDate(string? value)
    {
        try { return FeedbackDateParser.GetOccurredAt(value); }
        catch (FormatException) { throw ApiException.Invalid("occurredAt must be an ISO 8601 date."); }
    }
    private static void ValidateClassification(string sentiment, string[] kinds, string priority)
    {
        if (Sentiments.Contains(sentiment) is false || Priorities.Contains(priority) is false || kinds is null || kinds.Length == 0 || kinds.Any(x => Kinds.Contains(x) is false)) throw ApiException.Invalid("Classification contains an unsupported label.");
    }
    private static async Task<FeedbackRecord?> ExistingExternal(Guid projectId, string source, string? externalId, AppDbContext db, CancellationToken token) => externalId is null ? null : await db.FeedbackRecords.SingleOrDefaultAsync(x => x.ProjectId == projectId && x.Source == source && x.ExternalId == externalId, token);
    private static IResult DuplicateResult(FeedbackRecord item, string text, int? rating, DateTime? occurredAt, string? metadata, string format)
    {
        if (item.Format != format || item.Text != text.Trim() || item.Rating != rating ||
            (occurredAt is not null && item.OccurredAt != occurredAt.Value.ToUniversalTime()) || MetadataMatches(item.MetadataJson, metadata) is false)
            throw new ApiException(409, "External ID conflict", "This externalId already exists with different content.");
        return Results.Accepted(value: new { id = item.Id, processingStatus = item.ProcessingStatus });
    }

    private static bool MetadataMatches(string? left, string? right)
    {
        if (left is null or "null") return right is null or "null";
        if (right is null or "null") return false;

        return JsonElement.DeepEquals(JsonSerializer.Deserialize<JsonElement>(left), JsonSerializer.Deserialize<JsonElement>(right));
    }
    internal static async Task EnsureOwner(Guid projectId, HttpContext ctx, AppDbContext db, CancellationToken token)
    {
        if (await db.Products.AnyAsync(p => p.Id == projectId && p.UserId == CurrentUser.Id(ctx.User), token) is false) throw new ApiException(404, "Not found", "Project not found.");
    }
    private static async Task BackfillLegacy(Guid userId, AppDbContext db, CancellationToken token)
    {
        while (true)
        {
            var legacy = await db.SavedReviews.AsNoTracking()
                .Where(r => db.Products.Any(p => p.Id == r.ProductId && p.UserId == userId) && db.FeedbackRecords.Any(f => f.Id == r.Id) == false)
                .OrderBy(r => r.Id).Take(250).ToListAsync(token);
            if (legacy.Count == 0) break;
            foreach (var saved in legacy) AddLegacy(saved, db);
            try { await db.SaveChangesAsync(token); }
            catch (DbUpdateException)
            {
                foreach (var entry in db.ChangeTracker.Entries<FeedbackRecord>().Where(x => x.State == EntityState.Added).ToArray()) entry.State = EntityState.Detached;
                foreach (var entry in db.ChangeTracker.Entries<FeedbackTopic>().Where(x => x.State == EntityState.Added).ToArray()) entry.State = EntityState.Detached;
                var ids = legacy.Select(x => x.Id).ToArray();
                var raced = await db.FeedbackRecords.AsNoTracking().Where(x => ids.Contains(x.Id)).Select(x => x.Id).ToListAsync(token);
                var racedIds = raced.ToHashSet();
                foreach (var saved in legacy.Where(x => racedIds.Contains(x.Id) is false)) AddLegacy(saved, db);
                if (db.ChangeTracker.Entries<FeedbackRecord>().Any(x => x.State == EntityState.Added)) await db.SaveChangesAsync(token);
            }
        }
    }

    private static void AddLegacy(SavedReview saved, AppDbContext db)
    {
        ReviewResult? analysis = null;
        try { analysis = JsonSerializer.Deserialize<ReviewResult>(saved.Payload, Json); } catch (JsonException) { }
        var text = analysis?.Text ?? saved.Payload;
        if (text.Length > 8000) text = text[..8000];
        db.FeedbackRecords.Add(new FeedbackRecord
        {
            Id = saved.Id, ProjectId = saved.ProductId, Text = text, Source = "manual",
            Format = saved.Source == "voice" ? "voice" : "text", OccurredAt = saved.CreatedAt, CreatedAt = saved.CreatedAt, ProcessingStatus = analysis is null ? "failed" : "completed",
            Error = analysis is null ? "Legacy analysis could not be parsed." : null, AnalysisJson = analysis is null ? null : saved.Payload,
            CurrentSentiment = analysis?.Sentiment, CurrentKindsJson = analysis is null ? null : JsonSerializer.Serialize(analysis.Kinds, Json), CurrentPriority = analysis?.Priority
        });
        if (analysis?.Aspects is null) return;
        foreach (var aspect in analysis.Aspects.Where(x => string.IsNullOrWhiteSpace(x.Name) is false).Select(x => x.Name.Trim()).Distinct(StringComparer.OrdinalIgnoreCase).Take(100))
            db.FeedbackTopics.Add(new FeedbackTopic { FeedbackId = saved.Id, ProjectId = saved.ProductId, Name = aspect });
    }
}
