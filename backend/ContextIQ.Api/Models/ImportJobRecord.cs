namespace ContextIQ.Api.Models;

public sealed class ImportJobRecord
{
    public Guid Id { get; set; } = Guid.NewGuid();
    public Guid ProjectId { get; set; }
    public Guid UserId { get; set; }
    public string FileName { get; set; } = "import.csv";
    public byte[] FileBytes { get; set; } = [];
    public string ColumnsJson { get; set; } = "{}";
    public string Status { get; set; } = "queued";
    public int Total { get; set; }
    public int Processed { get; set; }
    public int Accepted { get; set; }
    public int Duplicates { get; set; }
    public int Failed { get; set; }
    public string ErrorsJson { get; set; } = "[]";
    public DateTime CreatedAt { get; set; } = DateTime.UtcNow;
    public int NextRow { get; set; }
    public DateTime? LeaseUntil { get; set; }
}
