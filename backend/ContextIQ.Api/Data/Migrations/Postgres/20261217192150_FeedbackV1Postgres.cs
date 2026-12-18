using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace ContextIQ.Api.Data.Migrations.Postgres
{
    /// <inheritdoc />
    public partial class FeedbackV1Postgres : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "FeedbackRecords",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "uuid", nullable: false),
                    ProjectId = table.Column<Guid>(type: "uuid", nullable: false),
                    Text = table.Column<string>(type: "character varying(8000)", maxLength: 8000, nullable: false),
                    Source = table.Column<string>(type: "character varying(100)", maxLength: 100, nullable: false),
                    Format = table.Column<string>(type: "character varying(10)", maxLength: 10, nullable: false),
                    AudioBytes = table.Column<byte[]>(type: "bytea", nullable: true),
                    Rating = table.Column<int>(type: "integer", nullable: true),
                    ExternalId = table.Column<string>(type: "character varying(200)", maxLength: 200, nullable: true),
                    ContentHash = table.Column<string>(type: "text", nullable: true),
                    OccurredAt = table.Column<DateTime>(type: "timestamp with time zone", nullable: false),
                    CreatedAt = table.Column<DateTime>(type: "timestamp with time zone", nullable: false),
                    MetadataJson = table.Column<string>(type: "text", nullable: true),
                    ProcessingStatus = table.Column<string>(type: "character varying(20)", maxLength: 20, nullable: false),
                    WorkflowStatus = table.Column<string>(type: "character varying(20)", maxLength: 20, nullable: false),
                    Error = table.Column<string>(type: "text", nullable: true),
                    AnalysisJson = table.Column<string>(type: "text", nullable: true),
                    CorrectionJson = table.Column<string>(type: "text", nullable: true),
                    CorrectionHistoryJson = table.Column<string>(type: "text", nullable: false),
                    CurrentSentiment = table.Column<string>(type: "character varying(32)", maxLength: 32, nullable: true),
                    CurrentKindsJson = table.Column<string>(type: "text", nullable: true),
                    CurrentPriority = table.Column<string>(type: "character varying(16)", maxLength: 16, nullable: true),
                    CorrectionAuthorId = table.Column<Guid>(type: "uuid", nullable: true),
                    CorrectionCreatedAt = table.Column<DateTime>(type: "timestamp with time zone", nullable: true),
                    Attempts = table.Column<int>(type: "integer", nullable: false),
                    LeaseUntil = table.Column<DateTime>(type: "timestamp with time zone", nullable: true)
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
                    Id = table.Column<Guid>(type: "uuid", nullable: false),
                    ProjectId = table.Column<Guid>(type: "uuid", nullable: false),
                    UserId = table.Column<Guid>(type: "uuid", nullable: false),
                    FileName = table.Column<string>(type: "text", nullable: false),
                    FileBytes = table.Column<byte[]>(type: "bytea", nullable: false),
                    ColumnsJson = table.Column<string>(type: "text", nullable: false),
                    Status = table.Column<string>(type: "text", nullable: false),
                    Total = table.Column<int>(type: "integer", nullable: false),
                    Processed = table.Column<int>(type: "integer", nullable: false),
                    Accepted = table.Column<int>(type: "integer", nullable: false),
                    Duplicates = table.Column<int>(type: "integer", nullable: false),
                    Failed = table.Column<int>(type: "integer", nullable: false),
                    ErrorsJson = table.Column<string>(type: "text", nullable: false),
                    CreatedAt = table.Column<DateTime>(type: "timestamp with time zone", nullable: false),
                    NextRow = table.Column<int>(type: "integer", nullable: false),
                    LeaseUntil = table.Column<DateTime>(type: "timestamp with time zone", nullable: true)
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
                    Id = table.Column<Guid>(type: "uuid", nullable: false),
                    FeedbackId = table.Column<Guid>(type: "uuid", nullable: false),
                    AuthorId = table.Column<Guid>(type: "uuid", nullable: false),
                    CreatedAt = table.Column<DateTime>(type: "timestamp with time zone", nullable: false),
                    Sentiment = table.Column<string>(type: "character varying(32)", maxLength: 32, nullable: false),
                    KindsJson = table.Column<string>(type: "text", nullable: false),
                    Priority = table.Column<string>(type: "character varying(16)", maxLength: 16, nullable: false)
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
                    Id = table.Column<Guid>(type: "uuid", nullable: false),
                    FeedbackId = table.Column<Guid>(type: "uuid", nullable: false),
                    ProjectId = table.Column<Guid>(type: "uuid", nullable: false),
                    Name = table.Column<string>(type: "character varying(200)", maxLength: 200, nullable: false)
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
                name: "IX_FeedbackRecords_ProjectId_CurrentPriority_WorkflowStatus_Oc~",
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
