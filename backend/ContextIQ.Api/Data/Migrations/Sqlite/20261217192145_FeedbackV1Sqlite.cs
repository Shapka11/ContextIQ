using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace ContextIQ.Api.Data.Migrations.Sqlite
{
    /// <inheritdoc />
    public partial class FeedbackV1Sqlite : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "FeedbackRecords",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "TEXT", nullable: false),
                    ProjectId = table.Column<Guid>(type: "TEXT", nullable: false),
                    Text = table.Column<string>(type: "TEXT", maxLength: 8000, nullable: false),
                    Source = table.Column<string>(type: "TEXT", maxLength: 100, nullable: false),
                    Format = table.Column<string>(type: "TEXT", maxLength: 10, nullable: false),
                    AudioBytes = table.Column<byte[]>(type: "BLOB", nullable: true),
                    Rating = table.Column<int>(type: "INTEGER", nullable: true),
                    ExternalId = table.Column<string>(type: "TEXT", maxLength: 200, nullable: true),
                    ContentHash = table.Column<string>(type: "TEXT", nullable: true),
                    OccurredAt = table.Column<DateTime>(type: "TEXT", nullable: false),
                    CreatedAt = table.Column<DateTime>(type: "TEXT", nullable: false),
                    MetadataJson = table.Column<string>(type: "TEXT", nullable: true),
                    ProcessingStatus = table.Column<string>(type: "TEXT", maxLength: 20, nullable: false),
                    WorkflowStatus = table.Column<string>(type: "TEXT", maxLength: 20, nullable: false),
                    Error = table.Column<string>(type: "TEXT", nullable: true),
                    AnalysisJson = table.Column<string>(type: "TEXT", nullable: true),
                    CorrectionJson = table.Column<string>(type: "TEXT", nullable: true),
                    CorrectionHistoryJson = table.Column<string>(type: "TEXT", nullable: false),
                    CurrentSentiment = table.Column<string>(type: "TEXT", maxLength: 32, nullable: true),
                    CurrentKindsJson = table.Column<string>(type: "TEXT", nullable: true),
                    CurrentPriority = table.Column<string>(type: "TEXT", maxLength: 16, nullable: true),
                    CorrectionAuthorId = table.Column<Guid>(type: "TEXT", nullable: true),
                    CorrectionCreatedAt = table.Column<DateTime>(type: "TEXT", nullable: true),
                    Attempts = table.Column<int>(type: "INTEGER", nullable: false),
                    LeaseUntil = table.Column<DateTime>(type: "TEXT", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_FeedbackRecords", x => x.Id);
                    table.ForeignKey(
                        name: "FK_FeedbackRecords_Products_ProjectId",
                        column: x => x.ProjectId,
                        principalTable: "Products",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateTable(
                name: "ImportJobs",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "TEXT", nullable: false),
                    ProjectId = table.Column<Guid>(type: "TEXT", nullable: false),
                    UserId = table.Column<Guid>(type: "TEXT", nullable: false),
                    FileName = table.Column<string>(type: "TEXT", nullable: false),
                    FileBytes = table.Column<byte[]>(type: "BLOB", nullable: false),
                    ColumnsJson = table.Column<string>(type: "TEXT", nullable: false),
                    Status = table.Column<string>(type: "TEXT", nullable: false),
                    Total = table.Column<int>(type: "INTEGER", nullable: false),
                    Processed = table.Column<int>(type: "INTEGER", nullable: false),
                    Accepted = table.Column<int>(type: "INTEGER", nullable: false),
                    Duplicates = table.Column<int>(type: "INTEGER", nullable: false),
                    Failed = table.Column<int>(type: "INTEGER", nullable: false),
                    ErrorsJson = table.Column<string>(type: "TEXT", nullable: false),
                    CreatedAt = table.Column<DateTime>(type: "TEXT", nullable: false),
                    NextRow = table.Column<int>(type: "INTEGER", nullable: false),
                    LeaseUntil = table.Column<DateTime>(type: "TEXT", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_ImportJobs", x => x.Id);
                    table.ForeignKey(
                        name: "FK_ImportJobs_Products_ProjectId",
                        column: x => x.ProjectId,
                        principalTable: "Products",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateTable(
                name: "FeedbackCorrections",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "TEXT", nullable: false),
                    FeedbackId = table.Column<Guid>(type: "TEXT", nullable: false),
                    AuthorId = table.Column<Guid>(type: "TEXT", nullable: false),
                    CreatedAt = table.Column<DateTime>(type: "TEXT", nullable: false),
                    Sentiment = table.Column<string>(type: "TEXT", maxLength: 32, nullable: false),
                    KindsJson = table.Column<string>(type: "TEXT", nullable: false),
                    Priority = table.Column<string>(type: "TEXT", maxLength: 16, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_FeedbackCorrections", x => x.Id);
                    table.ForeignKey(
                        name: "FK_FeedbackCorrections_FeedbackRecords_FeedbackId",
                        column: x => x.FeedbackId,
                        principalTable: "FeedbackRecords",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateTable(
                name: "FeedbackTopics",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "TEXT", nullable: false),
                    FeedbackId = table.Column<Guid>(type: "TEXT", nullable: false),
                    ProjectId = table.Column<Guid>(type: "TEXT", nullable: false),
                    Name = table.Column<string>(type: "TEXT", maxLength: 200, nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_FeedbackTopics", x => x.Id);
                    table.ForeignKey(
                        name: "FK_FeedbackTopics_FeedbackRecords_FeedbackId",
                        column: x => x.FeedbackId,
                        principalTable: "FeedbackRecords",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                    table.ForeignKey(
                        name: "FK_FeedbackTopics_Products_ProjectId",
                        column: x => x.ProjectId,
                        principalTable: "Products",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateIndex(
                name: "IX_FeedbackCorrections_FeedbackId_CreatedAt",
                table: "FeedbackCorrections",
                columns: new[] { "FeedbackId", "CreatedAt" });

            migrationBuilder.CreateIndex(
                name: "IX_FeedbackRecords_ProcessingStatus_CreatedAt",
                table: "FeedbackRecords",
                columns: new[] { "ProcessingStatus", "CreatedAt" });

            migrationBuilder.CreateIndex(
                name: "IX_FeedbackRecords_ProjectId_CurrentPriority_WorkflowStatus_OccurredAt",
                table: "FeedbackRecords",
                columns: new[] { "ProjectId", "CurrentPriority", "WorkflowStatus", "OccurredAt" });

            migrationBuilder.CreateIndex(
                name: "IX_FeedbackRecords_ProjectId_CurrentSentiment_OccurredAt",
                table: "FeedbackRecords",
                columns: new[] { "ProjectId", "CurrentSentiment", "OccurredAt" });

            migrationBuilder.CreateIndex(
                name: "IX_FeedbackRecords_ProjectId_OccurredAt",
                table: "FeedbackRecords",
                columns: new[] { "ProjectId", "OccurredAt" });

            migrationBuilder.CreateIndex(
                name: "IX_FeedbackRecords_ProjectId_Source_ExternalId",
                table: "FeedbackRecords",
                columns: new[] { "ProjectId", "Source", "ExternalId" },
                unique: true,
                filter: "\"ExternalId\" IS NOT NULL");

            migrationBuilder.CreateIndex(
                name: "IX_FeedbackTopics_FeedbackId",
                table: "FeedbackTopics",
                column: "FeedbackId");

            migrationBuilder.CreateIndex(
                name: "IX_FeedbackTopics_ProjectId_Name",
                table: "FeedbackTopics",
                columns: new[] { "ProjectId", "Name" });

            migrationBuilder.CreateIndex(
                name: "IX_ImportJobs_ProjectId_CreatedAt",
                table: "ImportJobs",
                columns: new[] { "ProjectId", "CreatedAt" });

            migrationBuilder.CreateIndex(
                name: "IX_ImportJobs_Status_CreatedAt",
                table: "ImportJobs",
                columns: new[] { "Status", "CreatedAt" });
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "FeedbackCorrections");

            migrationBuilder.DropTable(
                name: "FeedbackTopics");

            migrationBuilder.DropTable(
                name: "ImportJobs");

            migrationBuilder.DropTable(
                name: "FeedbackRecords");
        }
    }
}
