using System.Globalization;
using System.Text.Json;
using ContextIQ.Api.Data;
using ContextIQ.Api.Models;
using ContextIQ.Api.Services;
using Microsoft.EntityFrameworkCore;

namespace ContextIQ.Api.Endpoints;

public static partial class FeedbackV1Endpoints
{
    private static readonly string[] PositiveTones = ["positive", "mostly_positive", "very_positive"];
    private static readonly string[] NegativeTones = ["negative", "mostly_negative", "very_negative"];
    private static readonly string[] ProcessingStatuses = ["queued", "processing", "completed", "failed"];
    private static readonly string[] Formats = ["text", "voice"];

    private sealed record FeedbackSelection(DateTime? From, DateTime? To, string? Q, string? Source, string? Sentiment,
        string? Kind, string? Priority, string? Status, string? Flag, string? Topic, int? Rating, string? Format,
        string? ProcessingStatus, string? TextEmotion, string? AlsoTopic, string? AlsoTextEmotion)
    {
        public FeedbackSelection WithFlag(string added) => this with
        {
            Flag = string.Join(',', (Flag ?? "").Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
                .Append(added).Distinct(StringComparer.Ordinal))
        };

        public FeedbackSelection WithKind(string kind) => Kind is null || Kind == kind
            ? this with { Kind = kind } : WithFlag("kind_" + kind);

        public FeedbackSelection WithRating(int rating) => Rating is null || Rating == rating
            ? this with { Rating = rating } : WithFlag("rating_" + rating.ToString(CultureInfo.InvariantCulture));

        public FeedbackSelection WithTopic(string topic)
        {
            if (Topic is null || Topic == topic) return this with { Topic = topic };
            return this with { AlsoTopic = JsonSerializer.Serialize(ExtraLabels(AlsoTopic).Append(topic).Distinct(StringComparer.Ordinal)) };
        }

        public FeedbackSelection WithEmotion(string emotion)
        {
            if (TextEmotion is null || TextEmotion == emotion) return this with { TextEmotion = emotion };
            return this with { AlsoTextEmotion = JsonSerializer.Serialize(ExtraLabels(AlsoTextEmotion).Append(emotion).Distinct(StringComparer.Ordinal)) };
        }

        public Dictionary<string, object?> ToFilters()
        {
            var filters = new Dictionary<string, object?>();
            if (From is not null) filters["from"] = AsUtc(From.Value);
            if (To is not null) filters["to"] = AsUtc(To.Value);
            if (!string.IsNullOrWhiteSpace(Q)) filters["q"] = Q;
            if (!string.IsNullOrWhiteSpace(Source)) filters["source"] = Source;
            if (!string.IsNullOrWhiteSpace(Sentiment)) filters["sentiment"] = Sentiment;
            if (!string.IsNullOrWhiteSpace(Kind)) filters["kind"] = Kind;
            if (!string.IsNullOrWhiteSpace(Priority)) filters["priority"] = Priority;
            if (!string.IsNullOrWhiteSpace(Status)) filters["status"] = Status;
            if (!string.IsNullOrWhiteSpace(Flag)) filters["flag"] = Flag;
            if (!string.IsNullOrWhiteSpace(Topic)) filters["topic"] = Topic;
            if (Rating is not null) filters["rating"] = Rating.Value.ToString(CultureInfo.InvariantCulture);
            if (Format is not null) filters["format"] = Format;
            if (ProcessingStatus is not null) filters["processingStatus"] = ProcessingStatus;
            if (TextEmotion is not null) filters["textEmotion"] = TextEmotion;
            if (AlsoTopic is not null) filters["alsoTopic"] = AlsoTopic;
            if (AlsoTextEmotion is not null) filters["alsoTextEmotion"] = AlsoTextEmotion;
            return filters;
        }
    }

    // A calendar date without an explicit offset addresses the same day as the daily UTC groups.
    private static DateTime AsUtc(DateTime value) => value.Kind == DateTimeKind.Unspecified
        ? DateTime.SpecifyKind(value, DateTimeKind.Utc) : value.ToUniversalTime();

    private static string[] ExtraLabels(string? value)
    {
        if (value is null) return [];
        string[] labels;
        try { labels = JsonSerializer.Deserialize<string[]>(value) ?? []; }
        catch (JsonException) { throw ApiException.Invalid("Additional labels must be a JSON array."); }
        if (labels.Length > 20 || labels.Any(x => string.IsNullOrWhiteSpace(x) || x.Length > 200))
            throw ApiException.Invalid("Unsupported additional labels.");
        return labels.Distinct(StringComparer.Ordinal).ToArray();
    }

    private static IQueryable<FeedbackRecord> Filter(AppDbContext db, Guid projectId, FeedbackSelection selection)
    {
        var (from, to, q, source, sentiment, kind, priority, status, flag, topic, rating, format, processingStatus,
            textEmotion, alsoTopic, alsoTextEmotion) = selection;
        if (rating is < 1 or > 5) throw ApiException.Invalid("rating must be between 1 and 5.");
        if (sentiment is not null && !Sentiments.Contains(sentiment)) throw ApiException.Invalid("Unsupported sentiment filter.");
        if (kind is not null && !Kinds.Contains(kind)) throw ApiException.Invalid("Unsupported kind filter.");
        if (priority is not null && !Priorities.Contains(priority)) throw ApiException.Invalid("Unsupported priority filter.");
        if (format is not null && !Formats.Contains(format)) throw ApiException.Invalid("Unsupported format filter.");
        if (processingStatus is not null && !ProcessingStatuses.Contains(processingStatus)) throw ApiException.Invalid("Unsupported processingStatus filter.");
        if (!string.IsNullOrWhiteSpace(status) && !Statuses.Contains(status)) throw ApiException.Invalid("Unsupported status value.");
        if (textEmotion is not null && (string.IsNullOrWhiteSpace(textEmotion) || textEmotion.Length > 200))
            throw ApiException.Invalid("Unsupported textEmotion filter.");

        var query = db.FeedbackRecords.AsNoTracking().Where(x => x.ProjectId == projectId);
        if (from is not null && to is not null && AsUtc(from.Value) >= AsUtc(to.Value))
            throw ApiException.Invalid("from must be earlier than to.");
        if (from is not null) query = query.Where(x => x.OccurredAt >= AsUtc(from.Value));
        if (to is not null) query = query.Where(x => x.OccurredAt < AsUtc(to.Value));
        if (!string.IsNullOrWhiteSpace(q)) query = query.Where(x => x.Text.Contains(q));
        if (!string.IsNullOrWhiteSpace(source)) query = query.Where(x => x.Source == source);
        if (rating is not null) query = query.Where(x => x.Rating == rating);
        if (!string.IsNullOrWhiteSpace(status)) query = query.Where(x => x.WorkflowStatus == status);
        if (sentiment is not null) query = query.Where(x => x.CurrentSentiment == sentiment);
        if (kind is not null) query = query.Where(x => (x.CurrentKindsJson ?? "").Contains("\"" + kind + "\""));
        if (priority is not null) query = query.Where(x => x.CurrentPriority == priority);
        if (format is not null) query = query.Where(x => x.Format == format);
        if (processingStatus is not null) query = query.Where(x => x.ProcessingStatus == processingStatus);
        var topics = ExtraLabels(alsoTopic);
        foreach (var name in string.IsNullOrWhiteSpace(topic) ? topics : topics.Append(topic).Distinct(StringComparer.Ordinal))
            query = query.Where(x => db.FeedbackTopics.Any(t => t.FeedbackId == x.Id && t.Name == name));
        var emotions = ExtraLabels(alsoTextEmotion);
        foreach (var label in textEmotion is null ? emotions : emotions.Append(textEmotion).Distinct(StringComparer.Ordinal))
        {
            var matchingIds = TextEmotionIds(db, projectId, label);
            query = query.Where(x => matchingIds.Contains(x.Id));
        }
        if (!string.IsNullOrWhiteSpace(flag))
        {
            var flags = flag.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).Distinct(StringComparer.Ordinal).ToArray();
            if (flags.Length == 0) throw ApiException.Invalid("Unsupported flag value.");
            foreach (var value in flags)
            {
                query = value switch
                {
                    "urgent_open" => query.Where(IsUrgent),
                    "high_rating_complaint" => query.Where(x => x.ProcessingStatus == "completed" &&
                        (x.CurrentKindsJson ?? "").Contains("\"complaint\"") && (x.Rating == 4 || x.Rating == 5)),
                    "has_rating" => query.Where(x => x.Rating != null),
                    "negative_completed" => query.Where(x => x.ProcessingStatus == "completed" && x.CurrentSentiment == "negative"),
                    "processed" => query.Where(x => x.ProcessingStatus == "completed" && x.AnalysisJson != null),
                    "classified" => query.Where(x => x.ProcessingStatus == "completed" && x.AnalysisJson != null &&
                        x.CurrentSentiment != null && Sentiments.Contains(x.CurrentSentiment)),
                    "tone_negative" => query.Where(x => x.ProcessingStatus == "completed" && x.AnalysisJson != null &&
                        x.CurrentSentiment != null && NegativeTones.Contains(x.CurrentSentiment)),
                    "tone_positive" => query.Where(x => x.ProcessingStatus == "completed" && x.AnalysisJson != null &&
                        x.CurrentSentiment != null && PositiveTones.Contains(x.CurrentSentiment)),
                    "tone_neutral" => query.Where(x => x.ProcessingStatus == "completed" && x.AnalysisJson != null && x.CurrentSentiment == "neutral"),
                    "tone_mixed" => query.Where(x => x.ProcessingStatus == "completed" && x.AnalysisJson != null && x.CurrentSentiment == "mixed"),
                    "tone_undetermined" => query.Where(x => x.ProcessingStatus == "completed" && x.AnalysisJson != null && x.CurrentSentiment == "undetermined"),
                    _ when value.StartsWith("kind_", StringComparison.Ordinal) && Kinds.Contains(value[5..]) =>
                        query.Where(x => (x.CurrentKindsJson ?? "").Contains("\"" + value.Substring(5) + "\"")),
                    _ when value.Length == 8 && value.StartsWith("rating_", StringComparison.Ordinal) && value[7] is >= '1' and <= '5' =>
                        query.Where(x => x.Rating == value[7] - '0'),
                    _ => throw ApiException.Invalid("Unsupported flag value.")
                };
            }
        }
        return query;
    }

    private static readonly System.Linq.Expressions.Expression<Func<FeedbackRecord, bool>> IsUrgent =
        x => x.CurrentPriority == "high" && x.WorkflowStatus != "resolved" && x.WorkflowStatus != "closed";

    private static IQueryable<Guid> TextEmotionIds(AppDbContext db, Guid projectId, string label)
    {
        if (db.Database.IsSqlite())
            return db.Database.SqlQuery<Guid>($"""
                SELECT f."Id" AS "Value"
                FROM "FeedbackRecords" f
                WHERE f."ProjectId" = {projectId} AND f."ProcessingStatus" = 'completed'
                AND EXISTS (
                    SELECT 1 FROM json_each(CASE WHEN json_valid(f."AnalysisJson") THEN
                        CASE WHEN json_type(f."AnalysisJson", '$.textEmotions') = 'array'
                            THEN json_extract(f."AnalysisJson", '$.textEmotions') END END) e
                    WHERE e.type = 'text' AND e.value = {label})
                """);

        return db.Database.SqlQuery<Guid>($"""
            SELECT f."Id" AS "Value"
            FROM "FeedbackRecords" f
            WHERE f."ProjectId" = {projectId} AND f."ProcessingStatus" = 'completed'
            AND EXISTS (
                SELECT 1 FROM jsonb_array_elements(
                    CASE WHEN jsonb_typeof(f."AnalysisJson"::jsonb -> 'textEmotions') = 'array'
                    THEN f."AnalysisJson"::jsonb -> 'textEmotions' ELSE '[]'::jsonb END
                ) e(value)
                WHERE e.value = to_jsonb(CAST({label} AS text)))
            """);
    }
}
