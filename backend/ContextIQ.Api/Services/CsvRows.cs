namespace ContextIQ.Api.Services;

public static class CsvRows
{
    public static List<(string[] Cells, int Line)> Parse(string input, int maximumRows = int.MaxValue)
    {
        var rows = new List<(string[] Cells, int Line)>();
        var row = new List<string>();
        var field = new System.Text.StringBuilder();
        var quoted = false;
        var physicalLine = 1;
        var rowStartLine = 1;
        var headerCommas = 0;
        var headerSemicolons = 0;
        var inHeaderQuote = false;
        for (var index = 0; index < input.Length; index++)
        {
            var value = input[index];
            if (value == '"' && index + 1 < input.Length && input[index + 1] == '"' && inHeaderQuote) { index++; continue; }
            if (value == '"') inHeaderQuote = inHeaderQuote is false;
            else if (inHeaderQuote is false && value == ',') headerCommas++;
            else if (inHeaderQuote is false && value == ';') headerSemicolons++;
            if (inHeaderQuote is false && value is '\r' or '\n') break;
        }
        var delimiter = headerSemicolons > headerCommas ? ';' : ',';
        for (var i = 0; i < input.Length && rows.Count < maximumRows; i++)
        {
            var ch = input[i];
            if (quoted)
            {
                if (ch == '"' && i + 1 < input.Length && input[i + 1] == '"') { field.Append('"'); i++; }
                else if (ch == '"') quoted = false;
                else
                {
                    field.Append(ch);
                    if (ch == '\r' || ch == '\n')
                    {
                        if (ch == '\r' && i + 1 < input.Length && input[i + 1] == '\n') { field.Append('\n'); i++; }
                        physicalLine++;
                    }
                }
            }
            else if (ch == '"' && field.Length == 0) quoted = true;
            else if (ch == delimiter) { row.Add(field.ToString()); field.Clear(); }
            else if (ch == '\r' || ch == '\n')
            {
                if (ch == '\r' && i + 1 < input.Length && input[i + 1] == '\n') i++;
                row.Add(field.ToString()); field.Clear();
                if (row.Any(x => x.Length > 0)) rows.Add((row.ToArray(), rowStartLine));
                row.Clear();
                physicalLine++;
                rowStartLine = physicalLine;
            }
            else field.Append(ch);
        }
        if (quoted) throw new FormatException("CSV contains an unterminated quoted field.");
        if (field.Length > 0 || row.Count > 0)
        {
            row.Add(field.ToString());
            if (row.Any(x => x.Length > 0)) rows.Add((row.ToArray(), rowStartLine));
        }
        return rows;
    }
}
