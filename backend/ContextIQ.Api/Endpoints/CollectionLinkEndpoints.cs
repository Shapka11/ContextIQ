using System.Security.Cryptography;
using System.Text.Json;
using ContextIQ.Api.Data;
using ContextIQ.Api.Models;
using ContextIQ.Api.Services;
using Microsoft.AspNetCore.Http.Json;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Options;

namespace ContextIQ.Api.Endpoints;

public static class CollectionLinkEndpoints
{
    internal const string PublicApiPrefix = "/api/v1/public/forms";
    private const int MaxSubmissionBytes = 64 * 1024;
    private const int TokenLength = 32;

    private sealed record LinkState(string Status, string? Path, DateTime? LastReceivedAt, long ReceivedCount);
    private sealed record UpdateLink(bool? Enabled);
    private sealed record PublicSubmission(string? Text, int? Rating, Guid? SubmissionId);

    public static void MapCollectionLink(this RouteGroupBuilder projects)
    {
        var links = projects.MapGroup("/collection-link");
        links.MapGet("", GetLink);
        links.MapPost("", CreateLink);
        links.MapPatch("", ChangeLink);
        links.MapPost("/rotate", RotateLink);
    }

    public static void MapPublicForms(this WebApplication app)
    {
        var forms = app.MapGroup(PublicApiPrefix).AllowAnonymous().RequireRateLimiting("public-forms");
        forms.MapGet("/{formToken}", GetForm);
        forms.MapPost("/{formToken}", Submit);
    }

    private static async Task<IResult> GetLink(Guid projectId, HttpContext ctx, AppDbContext db, CancellationToken token)
    {
        await FeedbackV1Endpoints.EnsureOwner(projectId, ctx, db, token);
        return Results.Ok(await ReadState(projectId, db, token));
    }

    private static async Task<IResult> CreateLink(Guid projectId, HttpContext ctx, AppDbContext db, CancellationToken token)
    {
        await FeedbackV1Endpoints.EnsureOwner(projectId, ctx, db, token);
        if (!await db.CollectionLinks.AnyAsync(link => link.ProjectId == projectId, token))
        {
            var link = new CollectionLink { ProjectId = projectId, Enabled = true, Token = CreateToken() };
            db.CollectionLinks.Add(link);
            try
            {
                await db.SaveChangesAsync(token);
            }
            catch (DbUpdateException)
            {
                db.Entry(link).State = EntityState.Detached;
                if (!await db.CollectionLinks.AnyAsync(x => x.ProjectId == projectId, token))
                    throw;
            }
        }
        return Results.Ok(await ReadState(projectId, db, token));
    }

    private static async Task<IResult> ChangeLink(Guid projectId, UpdateLink input, HttpContext ctx, AppDbContext db, CancellationToken token)
    {
        await FeedbackV1Endpoints.EnsureOwner(projectId, ctx, db, token);
        if (input.Enabled is not bool enabled)
            throw ApiException.Invalid("enabled must be a boolean.");

        var changed = await db.CollectionLinks.Where(link => link.ProjectId == projectId)
            .ExecuteUpdateAsync(setters => setters.SetProperty(link => link.Enabled, enabled), token);
        return changed == 0 ? Results.NotFound() : Results.Ok(await ReadState(projectId, db, token));
    }

    private static async Task<IResult> RotateLink(Guid projectId, HttpContext ctx, AppDbContext db, CancellationToken token)
    {
        await FeedbackV1Endpoints.EnsureOwner(projectId, ctx, db, token);
        var replacement = CreateToken();
        var changed = await db.CollectionLinks.Where(link => link.ProjectId == projectId)
            .ExecuteUpdateAsync(setters => setters.SetProperty(link => link.Token, replacement), token);
        return changed == 0 ? Results.NotFound() : Results.Ok(await ReadState(projectId, db, token));
    }

    private static async Task<LinkState> ReadState(Guid projectId, AppDbContext db, CancellationToken token)
    {
        var link = await db.CollectionLinks.AsNoTracking().SingleOrDefaultAsync(x => x.ProjectId == projectId, token);
        if (link is null)
            return new LinkState("disabled", null, null, 0);

        var receipts = await db.FeedbackRecords.Where(x => x.ProjectId == projectId && x.PublicSubmissionId != null)
            .GroupBy(x => x.ProjectId)
            .Select(g => new { Count = g.LongCount(), LastReceivedAt = g.Max(x => x.CreatedAt) })
            .SingleOrDefaultAsync(token);
        return new LinkState(link.Enabled ? "active" : "paused", $"/f/{link.Token}", receipts?.LastReceivedAt, receipts?.Count ?? 0);
    }

    private static async Task<IResult> GetForm(string formToken, AppDbContext db, CancellationToken token)
    {
        if (!IsValidToken(formToken))
            return Results.NotFound();

        var form = await (from link in ActiveLink(formToken, db)
                          join project in db.Products on link.ProjectId equals project.Id
                          select new { name = project.Name }).SingleOrDefaultAsync(token);
        return form is null ? Results.NotFound() : Results.Ok(form);
    }

    private static async Task<IResult> Submit(string formToken, HttpRequest request, AppDbContext db, IOptions<JsonOptions> json, CancellationToken token)
    {
        if (!IsValidToken(formToken))
            return Results.NotFound();
        var projectId = await ActiveLink(formToken, db).Select(x => (Guid?)x.ProjectId).SingleOrDefaultAsync(token);
        if (projectId is not Guid project)
            return Results.NotFound();

        var input = await ReadSubmission(request, json.Value.SerializerOptions, token);
        var text = input.Text?.Trim();
        if (string.IsNullOrEmpty(text) || text.Length > 8000 || text.Contains('\0'))
            throw ApiException.Invalid("Text must contain 1 to 8000 characters without null characters.");
        if (input.Rating is < 1 or > 5)
            throw ApiException.Invalid("Rating must be between 1 and 5.");
        if (input.SubmissionId is not Guid submissionId)
            throw ApiException.Invalid("submissionId must be a UUID.");

        await using var transaction = await db.Database.BeginTransactionAsync(token);
        // Hold the link's write lock until accepting the receipt, so a pause or rotation cannot overtake it.
        var active = await ActiveLink(formToken, db).Where(x => x.ProjectId == project)
            .ExecuteUpdateAsync(setters => setters.SetProperty(x => x.Enabled, true), token);
        if (active == 0)
            return Results.NotFound();

        var existing = await db.FeedbackRecords.AsNoTracking()
            .SingleOrDefaultAsync(x => x.ProjectId == project && x.PublicSubmissionId == submissionId, token);
        if (existing is not null)
        {
            return existing.Text == text && existing.Rating == input.Rating
                ? Results.Accepted()
                : Results.Problem(statusCode: 409, title: "Submission ID conflict",
                    detail: "This submissionId was already accepted with different content.");
        }

        var now = DateTime.UtcNow;
        db.FeedbackRecords.Add(new FeedbackRecord
        {
            ProjectId = project, Source = FeedbackRecord.PublicFormSource, Text = text, Rating = input.Rating,
            PublicSubmissionId = submissionId, OccurredAt = now, CreatedAt = now
        });
        await db.SaveChangesAsync(token);
        await transaction.CommitAsync(token);
        return Results.Accepted();
    }

    private static async Task<PublicSubmission> ReadSubmission(HttpRequest request, JsonSerializerOptions json, CancellationToken token)
    {
        if (request.ContentLength > MaxSubmissionBytes)
            throw SubmissionTooLarge();
        if (!request.HasJsonContentType())
            throw new ApiException(415, "Unsupported media type", "Use application/json.");

        var buffer = new byte[MaxSubmissionBytes + 1];
        var length = await request.Body.ReadAtLeastAsync(buffer, buffer.Length, throwOnEndOfStream: false, cancellationToken: token);
        if (length > MaxSubmissionBytes)
            throw SubmissionTooLarge();
        try
        {
            return JsonSerializer.Deserialize<PublicSubmission>(buffer.AsSpan(0, length), json)
                ?? throw ApiException.Invalid("A JSON submission object is required.");
        }
        catch (JsonException)
        {
            throw ApiException.Invalid("Provide valid JSON with text, optional rating, and submissionId.");
        }
    }

    private static ApiException SubmissionTooLarge() => new(413, "Request too large", "The form accepts a JSON body up to 64 KiB.");

    private static IQueryable<CollectionLink> ActiveLink(string formToken, AppDbContext db) =>
        db.CollectionLinks.Where(x => x.Token == formToken && x.Enabled);

    private static string CreateToken() => RandomNumberGenerator.GetHexString(TokenLength, lowercase: true);

    private static bool IsValidToken(string value) => value.Length == TokenLength &&
        value.All(c => c is >= '0' and <= '9' or >= 'a' and <= 'f');
}
