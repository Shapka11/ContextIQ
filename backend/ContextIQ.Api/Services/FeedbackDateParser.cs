using System.Globalization;
using System.Text.RegularExpressions;

namespace ContextIQ.Api.Services;

public static class FeedbackDateParser
{
    private const string IsoDatePattern = @"^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d{1,7})?(?:Z|[+-]\d{2}:\d{2}))?$";

    private static readonly Regex IsoDate = new(IsoDatePattern, RegexOptions.CultureInvariant);

    public static DateTime? GetOccurredAt(string? value)
    {
        if (string.IsNullOrWhiteSpace(value)) return null;

        var text = value.Trim();
        if (IsoDate.IsMatch(text) is false || DateTimeOffset.TryParse(text,
                CultureInfo.InvariantCulture, DateTimeStyles.AssumeUniversal, out var date) is false)
        {
            throw new FormatException("Дата должна быть ГГГГ-ММ-ДД или ISO 8601 с часовым поясом.");
        }

        return date.UtcDateTime;
    }
}
