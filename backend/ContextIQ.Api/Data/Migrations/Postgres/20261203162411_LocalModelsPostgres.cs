using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace ContextIQ.Api.Data.Migrations.Postgres
{
    /// <inheritdoc />
    public partial class LocalModelsPostgres : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "SnapshotJson",
                table: "Recommendations",
                type: "text",
                nullable: false,
                defaultValue: "{}");

            migrationBuilder.AddColumn<string>(
                name: "AnalysisJson",
                table: "MoodEntries",
                type: "text",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "Goal",
                table: "MoodEntries",
                type: "text",
                nullable: false,
                defaultValue: "support");

            migrationBuilder.AddColumn<string>(
                name: "State",
                table: "MoodEntries",
                type: "text",
                nullable: true);

            migrationBuilder.AddColumn<Guid>(
                name: "VoiceInputId",
                table: "MoodEntries",
                type: "uuid",
                nullable: true);

            migrationBuilder.CreateTable(
                name: "VoiceInputs",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "uuid", nullable: false),
                    UserId = table.Column<Guid>(type: "uuid", nullable: false),
                    ResultJson = table.Column<string>(type: "text", nullable: false),
                    CreatedAt = table.Column<DateTime>(type: "timestamp with time zone", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_VoiceInputs", x => x.Id);
                    table.ForeignKey(
                        name: "FK_VoiceInputs_Users_UserId",
                        column: x => x.UserId,
                        principalTable: "Users",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateIndex(
                name: "IX_VoiceInputs_UserId_CreatedAt",
                table: "VoiceInputs",
                columns: new[] { "UserId", "CreatedAt" });
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "VoiceInputs");

            migrationBuilder.DropColumn(
                name: "SnapshotJson",
                table: "Recommendations");

            migrationBuilder.DropColumn(
                name: "AnalysisJson",
                table: "MoodEntries");

            migrationBuilder.DropColumn(
                name: "Goal",
                table: "MoodEntries");

            migrationBuilder.DropColumn(
                name: "State",
                table: "MoodEntries");

            migrationBuilder.DropColumn(
                name: "VoiceInputId",
                table: "MoodEntries");
        }
    }
}
