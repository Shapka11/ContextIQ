using System.Net.Mail;
using System.Security.Cryptography;
using System.Text.Json;
using ContextIQ.Api.Data;
using ContextIQ.Api.DTOs;
using ContextIQ.Api.Models;
using ContextIQ.Api.Services;
using Microsoft.AspNetCore.Identity;
using Microsoft.AspNetCore.WebUtilities;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Options;

namespace ContextIQ.Api.Endpoints;

public record Credentials(string Email, string Password);
public record CreateProduct(string Name);

public static class WorkspaceEndpoints
{
    static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    public static void MapWorkspace(this WebApplication app, RouteGroupBuilder personal)
    {
        foreach (var action in new[] { "register", "login" })
        {
            app.MapPost("/api/accounts/" + action, async (Credentials input, AppDbContext db,
                IOptions<Configuration.SessionOptions> settings, CancellationToken ct) =>
            {
                var email = input.Email?.Trim().ToLowerInvariant();
                if (email is not { Length: <= 254 } || !MailAddress.TryCreate(email, out var address)
                    || address.Address != email || !address.Host.Contains('.') ||
                    input.Password is not { Length: >= 8 and <= 128 } || string.IsNullOrWhiteSpace(input.Password))
                    return Results.BadRequest();

                var hasher = new PasswordHasher<Account>();
                var account = await db.Accounts.SingleOrDefaultAsync(x => x.Email == email, ct);
                if (action == "register")
                {
                    if (account != null) return Results.Conflict();
                    var user = new User();
                    account = new Account { UserId = user.Id, Email = email, PasswordHash = "" };
                    account.PasswordHash = hasher.HashPassword(account, input.Password);
                    db.Users.Add(user);
                    db.UserProfiles.Add(new UserProfile { UserId = user.Id });
                    db.Accounts.Add(account);
                }
                else if (account == null || hasher.VerifyHashedPassword(account, account.PasswordHash,
                             input.Password) == PasswordVerificationResult.Failed)
                    return Results.Unauthorized();

                var token = WebEncoders.Base64UrlEncode(RandomNumberGenerator.GetBytes(32));
                var expires = DateTime.UtcNow.AddDays(settings.Value.LifetimeDays);
                db.GuestSessions.Add(new GuestSession { UserId = account.UserId,
                    TokenHash = GuestAuthentication.Hash(token), ExpiresAt = expires });
                try { await db.SaveChangesAsync(ct); }
                catch (DbUpdateException) when (action == "register" && db.Accounts.Any(a => a.Email == email))
                { return Results.Conflict(); }
                return Results.Ok(new { account.UserId, account.Email, token, expiresAt = expires });
            }).RequireRateLimiting("sessions");
        }
        personal.MapPost("/accounts/logout", async (HttpContext ctx, AppDbContext db, CancellationToken ct) =>
        {
            var hash = GuestAuthentication.Hash(ctx.Request.Headers.Authorization.ToString()[7..]);
            await db.GuestSessions.Where(s => s.TokenHash == hash).ExecuteDeleteAsync(ct);
            return Results.NoContent();
        });

        var products = personal.MapGroup("/products");
        products.MapGet("", async (HttpContext ctx, AppDbContext db, CancellationToken ct) =>
        {
            var uid = CurrentUser.Id(ctx.User);
            if (!await db.Accounts.AnyAsync(x => x.UserId == uid, ct)) return Results.Forbid();
            return Results.Ok(await db.Products.Where(p => p.UserId == uid).OrderBy(p => p.Name)
                .Select(p => new { p.Id, p.Name, Count = db.SavedReviews.Count(r => r.ProductId == p.Id) })
                .ToListAsync(ct));
        });
        products.MapPost("", async (CreateProduct input, HttpContext ctx, AppDbContext db, CancellationToken ct) =>
        {
            var uid = CurrentUser.Id(ctx.User);
            if (!await db.Accounts.AnyAsync(x => x.UserId == uid, ct)) return Results.Forbid();
            if (input.Name?.Trim() is not { Length: > 0 and <= 100 } name) return Results.BadRequest();
            var folder = new ProductFolder { Name = name, UserId = uid };
            db.Products.Add(folder);
            try { await db.SaveChangesAsync(ct); }
            catch (DbUpdateException) when (db.Products.Any(x => x.Name == name && x.UserId == uid))
            { return Results.Conflict(); }
            return Results.Ok(new { folder.Id, folder.Name, Count = 0 });
        });
        products.MapGet("/{id:guid}/reviews", async (Guid id, HttpContext ctx, AppDbContext db, CancellationToken ct) =>
        {
            await CheckOwner(id, ctx, db, ct);
            var rows = await db.SavedReviews.AsNoTracking().Where(r => r.ProductId == id)
                .OrderByDescending(r => r.CreatedAt).ToListAsync(ct);
            return Results.Ok(rows.Select(r => new { r.Id, r.Source,
                CreatedAt = DateTime.SpecifyKind(r.CreatedAt, DateTimeKind.Utc),
                Result = JsonSerializer.Deserialize<ReviewResult>(r.Payload, Json) }));
        });
    }

    public static async Task CheckOwner(Guid? productId, HttpContext ctx, AppDbContext db, CancellationToken ct)
    {
        var uid = CurrentUser.Id(ctx.User);
        if (productId != null && !await db.Products.AnyAsync(p => p.Id == productId && p.UserId == uid, ct))
            throw new ApiException(404, "Not found", "Product not found.");
    }

    public static async Task<ReviewResult> Save(ReviewResult result, Guid? productId, string source,
        AppDbContext db, CancellationToken ct)
    {
        if (productId is Guid id)
        {
            var saved = new SavedReview { ProductId = id, Source = source,
                Payload = JsonSerializer.Serialize(result, Json) };
            db.SavedReviews.Add(saved);
            db.FeedbackRecords.Add(new FeedbackRecord
            {
                Id = saved.Id, ProjectId = id, Text = result.Text, Source = "manual",
                Format = source == "voice" ? "voice" : "text", OccurredAt = saved.CreatedAt, CreatedAt = saved.CreatedAt,
                ProcessingStatus = "completed", AnalysisJson = JsonSerializer.Serialize(result, Json), CurrentSentiment = result.Sentiment,
                CurrentKindsJson = JsonSerializer.Serialize(result.Kinds, Json), CurrentPriority = result.Priority
            });
            await db.SaveChangesAsync(ct);
        }
        return result;
    }
}
