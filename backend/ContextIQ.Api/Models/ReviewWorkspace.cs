namespace ContextIQ.Api.Models;

public sealed class Account
{
    public Guid UserId { get; set; }
    public required string Email { get; set; }
    public required string PasswordHash { get; set; }
}

public sealed class ProductFolder
{
    public Guid Id { get; set; } = Guid.NewGuid();
    public Guid UserId { get; set; }
    public required string Name { get; set; }
}

public sealed class SavedReview
{
    public Guid Id { get; set; } = Guid.NewGuid();
    public Guid ProductId { get; set; }
    public DateTime CreatedAt { get; set; } = DateTime.UtcNow;
    public required string Source { get; set; }
    public required string Payload { get; set; }
}
