using System.Globalization;
using ContextIQ.Api.Data;
using ContextIQ.Api.Services;
using Microsoft.EntityFrameworkCore;

namespace ContextIQ.Api.Endpoints;

public static partial class FeedbackV1Endpoints
{
    private sealed record AnalyticsGroup(string Name, int Count, Dictionary<string, object?> Filters);
    private static readonly string[] ToneGroups = ["positive", "neutral", "negative", "mixed", "undetermined"];
    private const int ExcerptCount = 3;
    private const int ExcerptLength = 240;

    private static async Task<IResult> Analytics(Guid projectId, HttpContext ctx, AppDbContext db,
        FeedbackModelAnalytics modelAnalytics, CancellationToken token, DateTime? from = null, DateTime? to = null,
        string? q = null, string? source = null, string? sentiment = null, string? kind = null, string? priority = null,
        string? status = null, string? flag = null, string? topic = null, int? rating = null, string? format = null,
        string? processingStatus = null, string? textEmotion = null, string? alsoTopic = null, string? alsoTextEmotion = null)
    {
        await EnsureOwner(projectId, ctx, db, token);
        var selection = new FeedbackSelection(from, to, q, source, sentiment, kind, priority, status, flag, topic, rating,
            format, processingStatus, textEmotion, alsoTopic, alsoTextEmotion);
        var query = Filter(db, projectId, selection);

        // Avoid retrieving the review body, audio, metadata or model payload for every selected row.
        var rows = await query.Select(x => new
        {
            x.Id, x.Source, x.Format, x.Rating, x.OccurredAt, x.ProcessingStatus, x.WorkflowStatus,
            x.CurrentSentiment, x.CurrentKindsJson, x.CurrentPriority, x.Attempts,
            analyzed = x.ProcessingStatus == "completed" && x.AnalysisJson != null,
            urgent = x.CurrentPriority == "high" && x.WorkflowStatus != "resolved" && x.WorkflowStatus != "closed"
        }).ToListAsync(token);
        var analyzed = rows.Where(x => x.analyzed).ToArray();
        var classified = analyzed.Where(x => x.CurrentSentiment is not null && Sentiments.Contains(x.CurrentSentiment)).ToArray();
        var rated = rows.Where(x => x.Rating is not null).ToArray();
        var urgent = rows.Where(x => x.urgent).ToArray();
        var ratingCounts = rated.ToLookup(x => x.Rating);
        var toneCounts = classified.ToLookup(x => ToneGroup(x.CurrentSentiment!));
        var complaintCount = rows.Count(x => x.ProcessingStatus == "completed" && x.Rating is 4 or 5 &&
            ContainsKind(x.CurrentKindsJson, "complaint"));
        var daily = rows.GroupBy(x => AsUtc(x.OccurredAt).Date).OrderBy(x => x.Key).Select(day =>
        {
            var daySelection = ForDay(selection, day.Key);
            return new
            {
                date = day.Key.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture),
                total = day.Count(),
                negative = day.Count(x => x.ProcessingStatus == "completed" && x.CurrentSentiment == "negative"),
                negativeTone = day.Count(x => x.analyzed && x.CurrentSentiment is not null && NegativeTones.Contains(x.CurrentSentiment)),
                filters = daySelection.ToFilters(),
                negativeFilters = daySelection.WithFlag("tone_negative").ToFilters()
            };
        }).ToArray();

        var ids = query.Select(x => x.Id);
        var topicRows = await db.FeedbackTopics.AsNoTracking().Where(x => ids.Contains(x.FeedbackId))
            .GroupBy(x => x.Name).Select(g => new { name = g.Key, count = g.Select(x => x.FeedbackId).Distinct().Count() })
            .OrderByDescending(x => x.count).ThenBy(x => x.name).Take(10).ToListAsync(token);
        var correctionRows = await db.FeedbackCorrections.AsNoTracking().Where(x => ids.Contains(x.FeedbackId))
            .GroupBy(x => x.FeedbackId).Select(g => g.Count()).ToListAsync(token);

        var observations = await modelAnalytics.Read(db, projectId, analyzed.Select(x => (x.Id, x.Attempts)), token);
        var modelRows = analyzed.Where(x => observations.ContainsKey(x.Id))
            .Select(x => new ModelRow(x.Format, observations[x.Id])).ToArray();
        var latestRows = rows.OrderByDescending(x => x.OccurredAt).ThenByDescending(x => x.Id).Take(ExcerptCount).ToArray();
        var urgentRows = urgent.OrderByDescending(x => x.OccurredAt).ThenByDescending(x => x.Id).Take(ExcerptCount).ToArray();
        var excerptIds = latestRows.Concat(urgentRows).Select(x => x.Id).Distinct().ToArray();
        var texts = await db.FeedbackRecords.AsNoTracking().Where(x => x.ProjectId == projectId && excerptIds.Contains(x.Id))
            .Select(x => new { x.Id, text = x.Text.Substring(0, ExcerptLength) })
            .ToDictionaryAsync(x => x.Id, x => x.text, token);
        var excerpts = latestRows.Concat(urgentRows).DistinctBy(x => x.Id).ToDictionary(x => x.Id, x =>
        {
            observations.TryGetValue(x.Id, out var observation);
            var hasPriorityReason = observation?.Priority == x.CurrentPriority;
            return new
            {
                id = x.Id,
                text = texts.GetValueOrDefault(x.Id, ""),
                occurredAt = AsUtc(x.OccurredAt),
                source = x.Source,
                format = x.Format,
                processingStatus = x.ProcessingStatus,
                workflowStatus = x.WorkflowStatus,
                sentiment = x.CurrentSentiment,
                priority = x.CurrentPriority,
                priorityReason = hasPriorityReason ? observation?.PriorityReason : null,
                priorityCorrected = observation?.Priority is not null && !hasPriorityReason
            };
        });

        var strictNegative = rows.Count(x => x.ProcessingStatus == "completed" && x.CurrentSentiment == "negative");
        return Results.Ok(new
        {
            total = new { value = rows.Count, filters = selection.ToFilters() },
            negativeShare = new
            {
                value = analyzed.Length == 0 ? (double?)null : (double)strictNegative / analyzed.Length,
                filters = selection.WithFlag("negative_completed").ToFilters()
            },
            averageRating = new
            {
                value = rated.Length == 0 ? (double?)null : rated.Average(x => x.Rating!.Value),
                filters = selection.WithFlag("has_rating").ToFilters()
            },
            urgentOpen = new { value = urgent.Length, filters = selection.WithFlag("urgent_open").ToFilters() },
            highRatingComplaints = new { value = complaintCount, filters = selection.WithFlag("high_rating_complaint").ToFilters() },
            daily,
            timeZone = "UTC",
            topics = topicRows.Select(x => new AnalyticsGroup(x.name, x.count, selection.WithTopic(x.name).ToFilters())),
            processed = new { value = analyzed.Length, filters = selection.WithFlag("processed").ToFilters() },
            classified = new { value = classified.Length, filters = selection.WithFlag("classified").ToFilters() },
            negativeTone = new
            {
                value = toneCounts["negative"].Count(),
                denominator = classified.Length,
                filters = selection.WithFlag("tone_negative").ToFilters()
            },
            processingStatuses = rows.GroupBy(x => x.ProcessingStatus).Select(g =>
                new AnalyticsGroup(g.Key, g.Count(), (selection with { ProcessingStatus = g.Key }).ToFilters())),
            sentiments = ToneGroups.Select(name =>
                new AnalyticsGroup(name, toneCounts[name].Count(), selection.WithFlag("tone_" + name).ToFilters())),
            kinds = Rank(Kinds.Select(name => new AnalyticsGroup(name, analyzed.Count(x => ContainsKind(x.CurrentKindsJson, name)),
                selection.WithKind(name).WithFlag("processed").ToFilters()))),
            sources = Rank(rows.GroupBy(x => x.Source).Select(g =>
                new AnalyticsGroup(g.Key, g.Count(), (selection with { Source = g.Key }).ToFilters()))),
            formats = Rank(rows.GroupBy(x => x.Format).Select(g =>
                new AnalyticsGroup(g.Key, g.Count(), (selection with { Format = g.Key }).ToFilters()))),
            rated = new { value = rated.Length, filters = selection.WithFlag("has_rating").ToFilters() },
            ratings = Enumerable.Range(1, 5).Select(score => new AnalyticsGroup(score.ToString(CultureInfo.InvariantCulture),
                ratingCounts[score].Count(), selection.WithRating(score).ToFilters())),
            latest = latestRows.Select(x => excerpts[x.Id]),
            urgent = urgentRows.Select(x => excerpts[x.Id]),
            models = SummarizeModels(modelRows, selection, correctionRows)
        });
    }

    private static bool ContainsKind(string? kinds, string kind) => kinds?.Contains("\"" + kind + "\"", StringComparison.Ordinal) == true;

    private static string ToneGroup(string tone) => PositiveTones.Contains(tone) ? "positive" : NegativeTones.Contains(tone) ? "negative" : tone;

    private static IEnumerable<AnalyticsGroup> Rank(IEnumerable<AnalyticsGroup> groups) =>
        groups.Where(x => x.Count > 0).OrderByDescending(x => x.Count).ThenBy(x => x.Name, StringComparer.Ordinal);

    private static FeedbackSelection ForDay(FeedbackSelection selection, DateTime day)
    {
        var start = selection.From is DateTime from && AsUtc(from) > day ? AsUtc(from) : day;
        var endOfDay = day == DateTime.MaxValue.Date ? (DateTime?)null : day.AddDays(1);
        var end = selection.To is DateTime to && (endOfDay is null || AsUtc(to) < endOfDay) ? AsUtc(to) : endOfDay;
        return selection with { From = start, To = end };
    }

    private sealed record ModelRow(string Format, FeedbackModelAnalytics.Observation Observation)
    {
        public string Prediction => Format == "text" ? "text" :
            Observation.HasVoiceSignal && Observation.EmotionClasses is not null ? "text_audio" : "unspecified";
    }

    private static object SummarizeModels(ModelRow[] rows, FeedbackSelection selection, List<int> corrections)
    {
        var textEmotions = rows.Where(x => x.Observation.TextEmotions is not null).ToArray();
        var dominant = rows.Where(x => x.Observation.Emotion is not null).ToArray();
        var spectrum = rows.Where(x => x.Observation.Spectrum?.Count > 0 && x.Observation.Version is not null).ToArray();
        return new
        {
            versions = rows.GroupBy(x => x.Observation.Version).OrderByDescending(g => g.Count()).ThenBy(g => g.Key, StringComparer.Ordinal)
                .Select(g => new
                {
                    name = g.Key, count = g.Count(),
                    formats = g.GroupBy(x => x.Format).OrderBy(x => x.Key, StringComparer.Ordinal).Select(x => new { name = x.Key, count = x.Count() })
                }),
            textEmotions = new
            {
                available = textEmotions.Length,
                withoutLabels = textEmotions.Count(x => x.Observation.TextEmotions!.Length == 0),
                labels = Rank(textEmotions.SelectMany(x => x.Observation.TextEmotions!).GroupBy(x => x)
                    .Select(g => new AnalyticsGroup(g.Key, g.Count(), selection.WithEmotion(g.Key).ToFilters())))
            },
            dominantEmotion = new
            {
                available = dominant.Length,
                groups = dominant.GroupBy(x => (x.Observation.Version, x.Format, x.Observation.EmotionClasses, x.Prediction))
                    .OrderBy(g => g.Key.Version, StringComparer.Ordinal).ThenBy(g => g.Key.Format, StringComparer.Ordinal)
                    .ThenBy(g => g.Key.EmotionClasses, StringComparer.Ordinal).ThenBy(g => g.Key.Prediction, StringComparer.Ordinal)
                    .Select(g => new
                    {
                        modelVersion = g.Key.Version, format = g.Key.Format, prediction = g.Key.Prediction, available = g.Count(),
                        labels = g.GroupBy(x => x.Observation.Emotion!).OrderByDescending(x => x.Count()).ThenBy(x => x.Key, StringComparer.Ordinal)
                            .Select(x => new { name = x.Key, count = x.Count() })
                    })
            },
            spectrum = new
            {
                available = spectrum.Length,
                groups = spectrum.GroupBy(x => (x.Observation.Version, x.Format))
                    .OrderBy(g => g.Key.Version, StringComparer.Ordinal).ThenBy(g => g.Key.Format, StringComparer.Ordinal)
                    .Select(g => new
                    {
                        modelVersion = g.Key.Version, format = g.Key.Format, available = g.Count(),
                        labels = g.SelectMany(x => x.Observation.Spectrum!).GroupBy(x => x.Key)
                            .Select(x => new { name = x.Key, count = x.Count(), mean = x.Average(score => score.Value) })
                            .OrderByDescending(x => x.mean).ThenBy(x => x.name, StringComparer.Ordinal)
                    })
            },
            correctionCount = corrections.Sum(),
            correctedReviews = corrections.Count
        };
    }
}
