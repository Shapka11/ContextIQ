namespace ContextIQ.Api.Models;

public sealed class CollectionLink
{
    public Guid ProjectId { get; set; }
    public string Token { get; set; } = "";
    public bool Enabled { get; set; }
}
