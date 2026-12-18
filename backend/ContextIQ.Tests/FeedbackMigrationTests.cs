using ContextIQ.Api.Data;
using ContextIQ.Api.Models;
using Microsoft.Data.Sqlite;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;

namespace ContextIQ.Tests;

public sealed class FeedbackMigrationTests
{
    [Fact]
    public void PostgresUpgradeScriptPreservesLegacyTables()
    {
        var options = new DbContextOptionsBuilder<PostgresAppDbContext>()
            .UseNpgsql("Host=localhost;Database=isolated_migration_test;Username=test;Password=test")
            .Options;
        using var db = new PostgresAppDbContext(options);
        var migrator = db.GetService<IMigrator>();
        var baseline = migrator.GenerateScript("0", "20261217163346_ReviewWorkspacePostgres");
        var upgrade = migrator.GenerateScript("20261217163346_ReviewWorkspacePostgres", options: MigrationsSqlGenerationOptions.Idempotent);

        Assert.Contains("CREATE TABLE \"FeedbackRecords\"", upgrade);
        Assert.Contains("CREATE TABLE \"ImportJobs\"", upgrade);
        Assert.DoesNotContain("DROP TABLE \"SavedReviews\"", upgrade);
        Assert.DoesNotContain("DROP TABLE \"Products\"", upgrade);
        Assert.DoesNotContain("DELETE FROM \"SavedReviews\"", upgrade);
        Assert.False(db.Database.HasPendingModelChanges());

        File.WriteAllText(Path.Combine(AppContext.BaseDirectory, "postgres-feedback-baseline.sql"), baseline);
        File.WriteAllText(Path.Combine(AppContext.BaseDirectory, "postgres-feedback-upgrade.sql"), upgrade);
    }

    [Fact]
    public async Task UpgradePreservesExistingProjectAndOriginalReviewPayload()
    {
        var path = Path.Combine(AppContext.BaseDirectory, $"migration-{Guid.NewGuid():N}.db");
        var options = new DbContextOptionsBuilder<SqliteAppDbContext>()
            .UseSqlite($"Data Source={path};Foreign Keys=True")
            .Options;
        var user = new User();
        var project = new ProductFolder { UserId = user.Id, Name = "Existing project" };
        var original = new SavedReview
        {
            ProductId = project.Id,
            Source = "voice",
            CreatedAt = DateTime.UtcNow.AddDays(-10),
            Payload = "{\"text\":\"Сохранённая расшифровка\",\"sentiment\":\"mixed\",\"kinds\":[\"complaint\"],\"priority\":\"normal\",\"modelVersion\":\"original-trained-model\"}"
        };

        try
        {
            await using (var before = new SqliteAppDbContext(options))
            {
                await before.GetService<IMigrator>().MigrateAsync("20261217163346_ReviewWorkspaceSqlite", CancellationToken.None);
                before.Users.Add(user);
                before.Accounts.Add(new Account
                {
                    UserId = user.Id,
                    Email = $"migration-{user.Id:N}@example.invalid",
                    PasswordHash = "migration-fixture"
                });
                before.Products.Add(project);
                before.SavedReviews.Add(original);
                await before.SaveChangesAsync(CancellationToken.None);
            }

            await using (var after = new SqliteAppDbContext(options))
            {
                await after.Database.MigrateAsync(CancellationToken.None);
                var preservedProject = await after.Products.SingleAsync(CancellationToken.None);
                var preservedReview = await after.SavedReviews.SingleAsync(CancellationToken.None);

                Assert.Equal(project.Id, preservedProject.Id);
                Assert.Equal(project.Name, preservedProject.Name);
                Assert.Equal(user.Id, preservedProject.UserId);
                Assert.Equal(original.Id, preservedReview.Id);
                Assert.Equal(original.ProductId, preservedReview.ProductId);
                Assert.Equal(original.CreatedAt, preservedReview.CreatedAt);
                Assert.Equal(original.Source, preservedReview.Source);
                Assert.Equal(original.Payload, preservedReview.Payload);
                Assert.False(after.Database.HasPendingModelChanges());
                Assert.Empty(await after.FeedbackRecords.ToArrayAsync(CancellationToken.None));
                Assert.Empty(await after.ImportJobs.ToArrayAsync(CancellationToken.None));
            }
        }
        finally
        {
            SqliteConnection.ClearAllPools();
            foreach (var suffix in new[] { "", "-wal", "-shm" })
            {
                File.Delete(path + suffix);
            }
        }
    }
}
