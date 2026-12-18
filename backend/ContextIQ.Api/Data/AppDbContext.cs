using System.Text.Json;
using ContextIQ.Api.Models;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.ChangeTracking;
using Microsoft.EntityFrameworkCore.Storage.ValueConversion;

namespace ContextIQ.Api.Data;

public class AppDbContext(DbContextOptions options) : DbContext(options)
{
    public DbSet<Account> Accounts => Set<Account>();
    public DbSet<ProductFolder> Products => Set<ProductFolder>();
    public DbSet<SavedReview> SavedReviews => Set<SavedReview>();
    public DbSet<User> Users => Set<User>();
    public DbSet<GuestSession> GuestSessions => Set<GuestSession>();
    public DbSet<UserProfile> UserProfiles => Set<UserProfile>();
    public DbSet<MoodEntry> MoodEntries => Set<MoodEntry>();
    public DbSet<CatalogItem> CatalogItems => Set<CatalogItem>();
    public DbSet<Recommendation> Recommendations => Set<Recommendation>();
    public DbSet<Feedback> Feedbacks => Set<Feedback>();
    public DbSet<VoiceInput> VoiceInputs => Set<VoiceInput>();
    public DbSet<AnalysisFeedback> AnalysisFeedbacks => Set<AnalysisFeedback>();
    public DbSet<FeedbackRecord> FeedbackRecords => Set<FeedbackRecord>();
    public DbSet<CollectionLink> CollectionLinks => Set<CollectionLink>();
    public DbSet<ImportJobRecord> ImportJobs => Set<ImportJobRecord>();
    public DbSet<FeedbackTopic> FeedbackTopics => Set<FeedbackTopic>();
    public DbSet<FeedbackCorrectionRecord> FeedbackCorrections => Set<FeedbackCorrectionRecord>();

    protected override void OnModelCreating(ModelBuilder model)
    {
        model.Entity<Account>(b =>
        {
            b.HasKey(x => x.UserId);
            b.HasIndex(x => x.Email).IsUnique();
            b.HasOne<User>().WithOne().HasForeignKey<Account>(x => x.UserId);
        });
        model.Entity<ProductFolder>(b =>
        {
            b.HasIndex(x => new { x.UserId, x.Name }).IsUnique();
            b.HasOne<Account>().WithMany().HasForeignKey(x => x.UserId);
        });
        model.Entity<SavedReview>(b =>
        {
            b.HasIndex(x => new { x.ProductId, x.CreatedAt });
            b.HasOne<ProductFolder>().WithMany().HasForeignKey(x => x.ProductId);
        });
        model.Entity<VoiceInput>(b =>
        {
            b.HasKey(x => x.Id);
            b.HasIndex(x => new { x.UserId, x.CreatedAt });
            b.HasOne<User>().WithMany().HasForeignKey(x => x.UserId).OnDelete(DeleteBehavior.Cascade);
        });
        model.Entity<User>().HasKey(x => x.Id);
        model.Entity<GuestSession>(b =>
        {
            b.HasKey(x => x.Id);
            b.Property(x => x.TokenHash).HasMaxLength(64).IsRequired();
            b.HasIndex(x => x.TokenHash).IsUnique();
            b.HasIndex(x => x.ExpiresAt);
            b.HasOne<User>().WithMany().HasForeignKey(x => x.UserId).OnDelete(DeleteBehavior.Cascade);
        });
        model.Entity<UserProfile>(b =>
        {
            b.HasKey(x => x.Id);
            b.HasIndex(x => x.UserId).IsUnique();
            b.HasOne<User>().WithOne().HasForeignKey<UserProfile>(x => x.UserId).OnDelete(DeleteBehavior.Cascade);
        });
        model.Entity<MoodEntry>(b =>
        {
            b.HasKey(x => x.Id);
            b.HasAlternateKey(x => new { x.Id, x.UserId });
            b.HasIndex(x => new { x.UserId, x.CreatedAt, x.Id });
            b.Property(x => x.Text).HasMaxLength(8000).IsRequired();
            b.Property(x => x.Emoji).HasMaxLength(100).IsRequired();
            b.Property(x => x.DetectedMood).HasMaxLength(20).IsRequired();
            b.Property(x => x.AnalysisMode).HasMaxLength(20).IsRequired();
            b.HasOne<User>().WithMany().HasForeignKey(x => x.UserId).OnDelete(DeleteBehavior.Cascade);
            b.ToTable(t => t.HasCheckConstraint("CK_Mood_Ranges", "\"Energy\" >= 0 AND \"Energy\" <= 1 AND \"Valence\" >= -1 AND \"Valence\" <= 1 AND \"Confidence\" >= 0 AND \"Confidence\" <= 1"));
        });
        model.Entity<CatalogItem>(b =>
        {
            b.HasKey(x => x.Id);
            b.Property(x => x.SourceId).HasMaxLength(100).IsRequired();
            b.HasIndex(x => x.SourceId).IsUnique();
            b.HasIndex(x => x.Category);
            b.Property(x => x.Title).HasMaxLength(300).IsRequired();
            b.Property(x => x.Category).HasMaxLength(20).IsRequired();
            b.Property(x => x.ExternalUrl).HasMaxLength(2048);
            b.ToTable(t => t.HasCheckConstraint("CK_Catalog_Energy", "\"Energy\" >= 0 AND \"Energy\" <= 1"));
        });
        model.Entity<Recommendation>(b =>
        {
            b.HasKey(x => x.Id);
            b.HasAlternateKey(x => new { x.Id, x.UserId });
            b.HasIndex(x => new { x.UserId, x.CreatedAt });
            b.HasIndex(x => new { x.UserId, x.MoodEntryId, x.Position });
            b.HasIndex(x => new { x.MoodEntryId, x.CatalogItemId }).IsUnique();
            b.Property(x => x.Explanation).HasMaxLength(2000).IsRequired();
            b.Property(x => x.ReasonsJson).HasMaxLength(2000).IsRequired();
            b.HasOne<User>().WithMany().HasForeignKey(x => x.UserId).OnDelete(DeleteBehavior.Cascade);
            b.HasOne<MoodEntry>().WithMany().HasForeignKey(x => new { x.MoodEntryId, x.UserId })
                .HasPrincipalKey(x => new { x.Id, x.UserId }).OnDelete(DeleteBehavior.Cascade);
            b.HasOne(x => x.CatalogItem).WithMany().HasForeignKey(x => x.CatalogItemId).OnDelete(DeleteBehavior.Restrict);
            b.ToTable(t => t.HasCheckConstraint("CK_Recommendation_Score", "\"Score\" >= 0 AND \"Score\" <= 1"));
        });
        model.Entity<AnalysisFeedback>(b =>
        {
            b.HasKey(x => x.Id);
            b.HasIndex(x => new { x.UserId, x.MoodEntryId }).IsUnique();
            b.Property(x => x.OriginalAnalysisJson).IsRequired();
            b.Property(x => x.ModelVersion).HasMaxLength(100).IsRequired();
            b.Property(x => x.Verdict).HasMaxLength(20).IsRequired();
            b.Property(x => x.CorrectedMood).HasMaxLength(20).IsRequired();
            b.Property(x => x.Source).HasMaxLength(20).IsRequired();
            b.HasOne<User>().WithMany().HasForeignKey(x => x.UserId).OnDelete(DeleteBehavior.Cascade);
            b.HasOne<MoodEntry>().WithMany().HasForeignKey(x => new { x.MoodEntryId, x.UserId })
                .HasPrincipalKey(x => new { x.Id, x.UserId }).OnDelete(DeleteBehavior.Cascade);
        });
        model.Entity<Feedback>(b =>
        {
            b.HasKey(x => x.Id);
            b.HasIndex(x => new { x.UserId, x.RecommendationId }).IsUnique();
            b.HasOne<User>().WithMany().HasForeignKey(x => x.UserId).OnDelete(DeleteBehavior.Cascade);
            b.HasOne<Recommendation>().WithMany().HasForeignKey(x => new { x.RecommendationId, x.UserId })
                .HasPrincipalKey(x => new { x.Id, x.UserId }).OnDelete(DeleteBehavior.Cascade);
            b.ToTable(t => t.HasCheckConstraint("CK_Feedback_Rating", "\"Rating\" IN (-1, 1)"));
        });
        model.Entity<FeedbackRecord>(b =>
        {
            b.HasKey(x => x.Id);
            b.Property(x => x.Text).HasMaxLength(8000).IsRequired();
            b.Property(x => x.Source).HasMaxLength(100).IsRequired();
            b.Property(x => x.Format).HasMaxLength(10).IsRequired();
            b.Property(x => x.ExternalId).HasMaxLength(200);
            b.Property(x => x.ProcessingStatus).HasMaxLength(20).IsRequired();
            b.Property(x => x.WorkflowStatus).HasMaxLength(20).IsRequired();
            b.Property(x => x.CurrentSentiment).HasMaxLength(32);
            b.Property(x => x.CurrentPriority).HasMaxLength(16);
            b.HasIndex(x => new { x.ProjectId, x.OccurredAt });
            b.HasIndex(x => new { x.ProjectId, x.CurrentSentiment, x.OccurredAt });
            b.HasIndex(x => new { x.ProjectId, x.CurrentPriority, x.WorkflowStatus, x.OccurredAt });
            b.HasIndex(x => new { x.ProjectId, x.Source, x.ExternalId }).IsUnique()
                .HasFilter("\"ExternalId\" IS NOT NULL");
            b.HasIndex(x => new { x.ProjectId, x.PublicSubmissionId }).IsUnique()
                .HasFilter("\"PublicSubmissionId\" IS NOT NULL");
            b.HasIndex(x => new { x.ProcessingStatus, x.CreatedAt });
            b.HasOne<ProductFolder>().WithMany().HasForeignKey(x => x.ProjectId).OnDelete(DeleteBehavior.Cascade);
        });
        model.Entity<CollectionLink>(b =>
        {
            b.HasKey(x => x.ProjectId);
            b.Property(x => x.Token).HasMaxLength(32).IsRequired();
            b.HasIndex(x => x.Token).IsUnique();
            b.HasOne<ProductFolder>().WithOne().HasForeignKey<CollectionLink>(x => x.ProjectId).OnDelete(DeleteBehavior.Cascade);
        });
        model.Entity<ImportJobRecord>(b =>
        {
            b.HasKey(x => x.Id);
            b.HasIndex(x => new { x.ProjectId, x.CreatedAt });
            b.HasIndex(x => new { x.Status, x.CreatedAt });
            b.HasOne<ProductFolder>().WithMany().HasForeignKey(x => x.ProjectId).OnDelete(DeleteBehavior.Cascade);
        });
        model.Entity<FeedbackTopic>(b =>
        {
            b.HasKey(x => x.Id);
            b.Property(x => x.Name).HasMaxLength(200).IsRequired();
            b.HasIndex(x => new { x.ProjectId, x.Name });
            b.HasIndex(x => x.FeedbackId);
            b.HasOne<FeedbackRecord>().WithMany().HasForeignKey(x => x.FeedbackId).OnDelete(DeleteBehavior.Cascade);
            b.HasOne<ProductFolder>().WithMany().HasForeignKey(x => x.ProjectId).OnDelete(DeleteBehavior.Cascade);
        });
        model.Entity<FeedbackCorrectionRecord>(b =>
        {
            b.HasKey(x => x.Id);
            b.Property(x => x.Sentiment).HasMaxLength(32).IsRequired();
            b.Property(x => x.Priority).HasMaxLength(16).IsRequired();
            b.HasIndex(x => new { x.FeedbackId, x.CreatedAt });
            b.HasOne<FeedbackRecord>().WithMany().HasForeignKey(x => x.FeedbackId).OnDelete(DeleteBehavior.Cascade);
        });

        var converter = new ValueConverter<string[], string>(
            v => JsonSerializer.Serialize(v, (JsonSerializerOptions?)null),
            v => JsonSerializer.Deserialize<string[]>(v, (JsonSerializerOptions?)null)!);
        var comparer = new ValueComparer<string[]>(
            (a, b) => a!.SequenceEqual(b!),
            v => v.Aggregate(0, (hash, s) => HashCode.Combine(hash, s.GetHashCode())),
            v => v.ToArray());
        foreach (var entity in model.Model.GetEntityTypes())
            foreach (var property in entity.GetProperties())
            {
                if (property.ClrType == typeof(string[]))
                {
                    property.SetValueConverter(converter);
                    property.SetValueComparer(comparer);
                    property.IsNullable = false;
                }
                if (property.ClrType == typeof(DateTime))
                    property.SetValueConverter(new ValueConverter<DateTime, DateTime>(
                        v => v.ToUniversalTime(), v => DateTime.SpecifyKind(v, DateTimeKind.Utc)));
            }
    }
}

public sealed class SqliteAppDbContext(DbContextOptions<SqliteAppDbContext> options) : AppDbContext(options);
public sealed class PostgresAppDbContext(DbContextOptions<PostgresAppDbContext> options) : AppDbContext(options);
