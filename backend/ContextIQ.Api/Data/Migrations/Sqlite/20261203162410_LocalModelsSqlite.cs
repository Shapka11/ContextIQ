using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace ContextIQ.Api.Data.Migrations.Sqlite
{
    /// <inheritdoc />
    public partial class LocalModelsSqlite : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "SnapshotJson",
                table: "Recommendations",
                type: "TEXT",
                nullable: false,
                defaultValue: "{}");

            migrationBuilder.AddColumn<string>(
                name: "AnalysisJson",
                table: "MoodEntries",
                type: "TEXT",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "Goal",
                table: "MoodEntries",
                type: "TEXT",
                nullable: false,
                defaultValue: "support");

            migrationBuilder.AddColumn<string>(
                name: "State",
                table: "MoodEntries",
                type: "TEXT",
                nullable: true);

            migrationBuilder.AddColumn<Guid>(
                name: "VoiceInputId",
                table: "MoodEntries",
                type: "TEXT",
                nullable: true);

            migrationBuilder.CreateTable(
                name: "VoiceInputs",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "TEXT", nullable: false),
                    UserId = table.Column<Guid>(type: "TEXT", nullable: false),
                    ResultJson = table.Column<string>(type: "TEXT", nullable: false),
                    CreatedAt = table.Column<DateTime>(type: "TEXT", nullable: false)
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
