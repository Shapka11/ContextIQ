using System.Text.Json;
using ContextIQ.Api.Data;
using ContextIQ.Api.DTOs;
using ContextIQ.Api.Models;
using Microsoft.EntityFrameworkCore;

namespace ContextIQ.Api.Services;

public sealed class FeedbackProcessingService : BackgroundService
{
    private readonly IServiceScopeFactory _scopes;
    private readonly ILogger<FeedbackProcessingService> _logger;

    public FeedbackProcessingService(IServiceScopeFactory scopes, ILogger<FeedbackProcessingService> logger)
    {
        _scopes = scopes;
        _logger = logger;
    }

    protected override async Task ExecuteAsync(CancellationToken token)
    {
        while (token.IsCancellationRequested is false)
        {
            try
            {
                using var scope = _scopes.CreateScope();
                var db = scope.ServiceProvider.GetRequiredService<AppDbContext>();
                var ai = scope.ServiceProvider.GetRequiredService<PythonAiClient>();
                var now = DateTime.UtcNow;
                if (await ProcessImport(db, token)) continue;
                var item = await db.FeedbackRecords.AsNoTracking().Where(x => x.ProcessingStatus == "queued" || (x.ProcessingStatus == "processing" && x.LeaseUntil < now))
                    .OrderBy(x => x.CreatedAt).FirstOrDefaultAsync(token);
                if (item is null)
                {
                    await Task.Delay(TimeSpan.FromSeconds(1), token);
                    continue;
                }

                var claimed = await db.FeedbackRecords.Where(x => x.Id == item.Id && (x.ProcessingStatus == "queued" || (x.ProcessingStatus == "processing" && x.LeaseUntil < now)))
                    .ExecuteUpdateAsync(setters => setters.SetProperty(x => x.ProcessingStatus, "processing")
                        .SetProperty(x => x.LeaseUntil, now.AddMinutes(5)).SetProperty(x => x.Attempts, x => x.Attempts + 1)
                        .SetProperty(x => x.Error, (string?)null), token);
                if (claimed == 0) continue;
                item = await db.FeedbackRecords.SingleAsync(x => x.Id == item.Id, token);
                ReviewResult? result = null;
                try
                {
                    if (item.Format == "voice")
                    {
                        await using var audio = new MemoryStream(item.AudioBytes ?? []);
                        result = await ai.AnalyzeReviewVoiceAsync(audio, token);
                        item.Text = result.Text;
                        item.AudioBytes = null;
                    }
                    else
                    {
                        result = await ai.AnalyzeReviewTextAsync(new ReviewTextRequest(item.Text), token);
                    }
                    item.AnalysisJson = JsonSerializer.Serialize(result, new JsonSerializerOptions(JsonSerializerDefaults.Web));
                    if (item.CorrectionJson is null)
                    {
                        item.CurrentSentiment = result.Sentiment;
                        item.CurrentKindsJson = JsonSerializer.Serialize(result.Kinds, new JsonSerializerOptions(JsonSerializerDefaults.Web));
                        item.CurrentPriority = result.Priority;
                    }
                    if (result.Aspects is not null)
                    {
                        var topics = result.Aspects.Where(x => string.IsNullOrWhiteSpace(x.Name) is false)
                            .Select(x => x.Name.Trim()).Distinct(StringComparer.OrdinalIgnoreCase).Take(100).ToArray();
                        foreach (var topic in topics)
                        {
                            if (await db.FeedbackTopics.AnyAsync(x => x.FeedbackId == item.Id && x.Name == topic, token) is false)
                                db.FeedbackTopics.Add(new FeedbackTopic { FeedbackId = item.Id, ProjectId = item.ProjectId, Name = topic });
                        }
                    }
                    item.ProcessingStatus = "completed";
                    item.Error = null;
                    item.LeaseUntil = null;
                }
                catch (OperationCanceledException) when (token.IsCancellationRequested)
                {
                    item.ProcessingStatus = "queued";
                    item.LeaseUntil = null;
                    await db.SaveChangesAsync(CancellationToken.None);
                    throw;
                }
                catch (Exception ex)
                {
                    item.ProcessingStatus = "failed";
                    item.Error = ex is ApiException api ? api.Message : "Не удалось выполнить анализ. Попробуйте позже.";
                    item.LeaseUntil = null;
                    _logger.LogWarning("Feedback analysis failed for {FeedbackId}: {ErrorType}", item.Id, ex.GetType().Name);
                }
                await db.SaveChangesAsync(token);
            }
            catch (OperationCanceledException) when (token.IsCancellationRequested)
            {
                break;
            }
            catch (Exception ex)
            {
                _logger.LogError("Feedback worker loop failed: {ErrorType}", ex.GetType().Name);
                await Task.Delay(TimeSpan.FromSeconds(2), token);
            }
        }
    }

    private static async Task<bool> ProcessImport(AppDbContext db, CancellationToken token)
    {
        var now = DateTime.UtcNow;
        var job = await db.ImportJobs.Where(x => x.Status == "queued" || (x.Status == "processing" && x.LeaseUntil < now))
            .OrderBy(x => x.CreatedAt).FirstOrDefaultAsync(token);
        if (job is null) return false;
        var claimed = await db.ImportJobs.Where(x => x.Id == job.Id && (x.Status == "queued" || (x.Status == "processing" && x.LeaseUntil < now)))
            .ExecuteUpdateAsync(setters => setters.SetProperty(x => x.Status, "processing").SetProperty(x => x.LeaseUntil, now.AddMinutes(5)), token);
        if (claimed == 0) return true;
        job = await db.ImportJobs.SingleAsync(x => x.Id == job.Id, token);
        string content;
        try { content = new System.Text.UTF8Encoding(false, true).GetString(job.FileBytes).TrimStart('\uFEFF'); }
        catch (System.Text.DecoderFallbackException)
        {
            job.Status = "failed";
            job.ErrorsJson = "[{\"row\":1,\"message\":\"CSV is not valid UTF-8.\"}]";
            job.Failed = 1;
            job.Processed = job.Total;
            job.LeaseUntil = null;
            await db.SaveChangesAsync(token);
            return true;
        }
        List<(string[] Cells, int Line)> rows;
        try { rows = CsvRows.Parse(content); }
        catch (FormatException)
        {
            job.Status = "failed";
            job.ErrorsJson = "[{\"row\":1,\"message\":\"Некорректные кавычки в CSV.\"}]";
            job.Failed = 1;
            job.Processed = job.Total;
            job.LeaseUntil = null;
            await db.SaveChangesAsync(token);
            return true;
        }
        var columns = JsonSerializer.Deserialize<ImportColumnsV1>(job.ColumnsJson, new JsonSerializerOptions(JsonSerializerDefaults.Web))!;
        var headers = rows[0].Cells.Select(value => value.Trim()).ToArray();
        var textIndex = Array.IndexOf(headers, columns.Text);
        var sourceIndex = columns.Source is null ? -1 : Array.IndexOf(headers, columns.Source);
        var ratingIndex = columns.Rating is null ? -1 : Array.IndexOf(headers, columns.Rating);
        var externalIndex = columns.ExternalId is null ? -1 : Array.IndexOf(headers, columns.ExternalId);
        var dateIndex = columns.OccurredAt is null ? -1 : Array.IndexOf(headers, columns.OccurredAt);
        var errors = JsonSerializer.Deserialize<List<object>>(job.ErrorsJson, new JsonSerializerOptions(JsonSerializerDefaults.Web)) ?? [];
        for (var index = job.NextRow; index < rows.Count - 1; index++)
        {
            token.ThrowIfCancellationRequested();
            var cells = rows[index + 1].Cells;
            var physicalRow = rows[index + 1].Line;
            try
            {
                if (cells.Length != headers.Length) throw new FormatException("Количество колонок не совпадает с заголовком.");
                var text = Cell(cells, textIndex)?.Trim();
                if (string.IsNullOrWhiteSpace(text) || text.Length > 8000) throw new FormatException("Текст должен содержать от 1 до 8000 символов.");
                int? rating = null;
                if (ratingIndex >= 0 && string.IsNullOrWhiteSpace(Cell(cells, ratingIndex)) is false)
                {
                    if (int.TryParse(Cell(cells, ratingIndex), out var parsed) is false || parsed is < 1 or > 5) throw new FormatException("Оценка должна быть целым числом от 1 до 5.");
                    rating = parsed;
                }
                DateTime? occurred = null;
                if (dateIndex >= 0 && string.IsNullOrWhiteSpace(Cell(cells, dateIndex)) is false)
                {
                    occurred = FeedbackDateParser.GetOccurredAt(Cell(cells, dateIndex));
                }
                var source = string.IsNullOrWhiteSpace(Cell(cells, sourceIndex)) ? "manual" : Cell(cells, sourceIndex)!.Trim();
                if (source.Equals(FeedbackRecord.PublicFormSource, StringComparison.OrdinalIgnoreCase))
                    throw new FormatException("Источник public_form доступен только публичной форме.");
                var externalId = string.IsNullOrWhiteSpace(Cell(cells, externalIndex)) ? null : Cell(cells, externalIndex)!.Trim();
                if (source.Length > 100 || externalId?.Length > 200) throw new FormatException("Источник или внешний ID превышает допустимую длину.");
                var already = externalId is null ? null : await db.FeedbackRecords.SingleOrDefaultAsync(x => x.ProjectId == job.ProjectId && x.Source == source && x.ExternalId == externalId, token);
                if (already is not null)
                {
                    if (already.Text != text || already.Rating != rating || (occurred is not null && already.OccurredAt != occurred)) throw new FormatException("Внешний ID уже существует с другими данными.");
                    job.Duplicates++;
                }
                else
                {
                    db.FeedbackRecords.Add(new FeedbackRecord
                    {
                        ProjectId = job.ProjectId, Text = text!, Source = source,
                        Rating = rating, ExternalId = externalId, OccurredAt = occurred ?? DateTime.UtcNow, CreatedAt = DateTime.UtcNow
                    });
                    job.Accepted++;
                }
            }
            catch (FormatException ex)
            {
                errors.Add(new { row = physicalRow, message = ex.Message });
                job.Failed++;
            }
            job.Processed++;
            job.NextRow = index + 1;
            job.ErrorsJson = JsonSerializer.Serialize(errors, new JsonSerializerOptions(JsonSerializerDefaults.Web));
            job.LeaseUntil = DateTime.UtcNow.AddMinutes(5);
            await db.SaveChangesAsync(token);
        }
        job.Status = "completed";
        job.LeaseUntil = null;
        await db.SaveChangesAsync(token);
        return true;
    }

    private static string? Cell(string[] row, int index) => index < 0 || index >= row.Length ? null : row[index];
}
