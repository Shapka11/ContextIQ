using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace ContextIQ.Api.Data.Migrations.Postgres
{
    /// <inheritdoc />
    public partial class PersonalizationPaginationPostgres : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<double>(
                name: "ContextMatch",
                table: "Recommendations",
                type: "double precision",
                nullable: false,
                defaultValue: 0.0);

            migrationBuilder.AddColumn<DateTime>(
                name: "DisplayedAt",
                table: "Recommendations",
                type: "timestamp with time zone",
                nullable: true);

            migrationBuilder.AddColumn<double>(
                name: "MoodMatch",
                table: "Recommendations",
                type: "double precision",
                nullable: false,
                defaultValue: 0.0);

            migrationBuilder.AddColumn<double>(
                name: "Novelty",
                table: "Recommendations",
                type: "double precision",
                nullable: false,
                defaultValue: 0.0);

            migrationBuilder.AddColumn<int>(
                name: "Position",
                table: "Recommendations",
                type: "integer",
                nullable: false,
                defaultValue: 0);

            migrationBuilder.AddColumn<double>(
                name: "PreferenceMatch",
                table: "Recommendations",
                type: "double precision",
                nullable: false,
                defaultValue: 0.0);

            migrationBuilder.AddColumn<string>(
                name: "ReasonsJson",
                table: "Recommendations",
                type: "character varying(2000)",
                maxLength: 2000,
                nullable: false,
                defaultValue: "[]");

            migrationBuilder.Sql("UPDATE \"Recommendations\" SET \"DisplayedAt\" = \"CreatedAt\";");

            migrationBuilder.CreateTable(
                name: "AnalysisFeedbacks",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "uuid", nullable: false),
                    UserId = table.Column<Guid>(type: "uuid", nullable: false),
                    MoodEntryId = table.Column<Guid>(type: "uuid", nullable: false),
                    OriginalAnalysisJson = table.Column<string>(type: "text", nullable: false),
                    ModelVersion = table.Column<string>(type: "character varying(100)", maxLength: 100, nullable: false),
                    Verdict = table.Column<string>(type: "character varying(20)", maxLength: 20, nullable: false),
                    CorrectedMood = table.Column<string>(type: "character varying(20)", maxLength: 20, nullable: false),
                    WantedCategories = table.Column<string>(type: "text", nullable: false),
                    ExcludedCategories = table.Column<string>(type: "text", nullable: false),
                    Source = table.Column<string>(type: "character varying(20)", maxLength: 20, nullable: false),
                    CreatedAt = table.Column<DateTime>(type: "timestamp with time zone", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_AnalysisFeedbacks", x => x.Id);
                    table.ForeignKey(
                        name: "FK_AnalysisFeedbacks_MoodEntries_MoodEntryId_UserId",
                        columns: x => new { x.MoodEntryId, x.UserId },
                        principalTable: "MoodEntries",
                        principalColumns: new[] { "Id", "UserId" },
                        onDelete: ReferentialAction.Cascade);
                    table.ForeignKey(
                        name: "FK_AnalysisFeedbacks_Users_UserId",
                        column: x => x.UserId,
                        principalTable: "Users",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateIndex(
                name: "IX_Recommendations_UserId_MoodEntryId_Position",
                table: "Recommendations",
                columns: new[] { "UserId", "MoodEntryId", "Position" });

            migrationBuilder.CreateIndex(
                name: "IX_AnalysisFeedbacks_MoodEntryId_UserId",
                table: "AnalysisFeedbacks",
                columns: new[] { "MoodEntryId", "UserId" });

            migrationBuilder.CreateIndex(
                name: "IX_AnalysisFeedbacks_UserId_MoodEntryId",
                table: "AnalysisFeedbacks",
                columns: new[] { "UserId", "MoodEntryId" },
                unique: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "AnalysisFeedbacks");

            migrationBuilder.DropIndex(
                name: "IX_Recommendations_UserId_MoodEntryId_Position",
                table: "Recommendations");

            migrationBuilder.DropColumn(
                name: "ContextMatch",
                table: "Recommendations");

            migrationBuilder.DropColumn(
                name: "DisplayedAt",
                table: "Recommendations");

            migrationBuilder.DropColumn(
                name: "MoodMatch",
                table: "Recommendations");

            migrationBuilder.DropColumn(
                name: "Novelty",
                table: "Recommendations");

            migrationBuilder.DropColumn(
                name: "Position",
                table: "Recommendations");

            migrationBuilder.DropColumn(
                name: "PreferenceMatch",
                table: "Recommendations");

            migrationBuilder.DropColumn(
                name: "ReasonsJson",
                table: "Recommendations");
        }
    }
}
