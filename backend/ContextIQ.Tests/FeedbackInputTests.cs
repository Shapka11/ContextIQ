using ContextIQ.Api.Services;

namespace ContextIQ.Tests;

public sealed class FeedbackInputTests
{
    [Fact]
    public void CsvPreservesQuotedDelimitersAndPhysicalLines()
    {
        var rows = CsvRows.Parse("id;review\r\n42;\"Спасибо, всё хорошо;\r\nновая строка\"\r\n43;другой отзыв\r\n");

        Assert.Equal(3, rows.Count);
        Assert.Equal(2, rows[1].Line);
        Assert.Equal(4, rows[2].Line);
        Assert.Equal("Спасибо, всё хорошо;\r\nновая строка", rows[1].Cells[1]);
    }

    [Theory]
    [InlineData("2026-02-30")]
    [InlineData("01/02/2026")]
    [InlineData("2026-12-17T12:30:00")]
    public void NonIsoOrInvalidCalendarDateIsRejected(string value)
    {
        var error = Assert.Throws<FormatException>(() => FeedbackDateParser.GetOccurredAt(value));

        Assert.Equal("Дата должна быть ГГГГ-ММ-ДД или ISO 8601 с часовым поясом.", error.Message);
    }

    [Fact]
    public void IsoOffsetConvertsToUtc()
    {
        var date = FeedbackDateParser.GetOccurredAt("2026-12-17T15:30:00+03:00");

        Assert.Equal(new DateTime(2026, 12, 17, 12, 30, 0, DateTimeKind.Utc), date);
    }
}
