using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace ContextIQ.Api.Data.Migrations.Postgres
{
    /// <inheritdoc />
    public partial class PublicCollectionPostgres : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<Guid>(
                name: "PublicSubmissionId",
                table: "FeedbackRecords",
                type: "uuid",
                nullable: true);

            migrationBuilder.CreateTable(
                name: "CollectionLinks",
                columns: table => new
                {
                    ProjectId = table.Column<Guid>(type: "uuid", nullable: false),
                    Token = table.Column<string>(type: "character varying(32)", maxLength: 32, nullable: false),
                    Enabled = table.Column<bool>(type: "boolean", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_CollectionLinks", x => x.ProjectId);
                    table.ForeignKey(
                        name: "FK_CollectionLinks_Products_ProjectId",
                        column: x => x.ProjectId,
                        principalTable: "Products",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.CreateIndex(
                name: "IX_FeedbackRecords_ProjectId_PublicSubmissionId",
                table: "FeedbackRecords",
                columns: new[] { "ProjectId", "PublicSubmissionId" },
                unique: true,
                filter: "\"PublicSubmissionId\" IS NOT NULL");

            migrationBuilder.CreateIndex(
                name: "IX_CollectionLinks_Token",
                table: "CollectionLinks",
                column: "Token",
                unique: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "CollectionLinks");

            migrationBuilder.DropIndex(
                name: "IX_FeedbackRecords_ProjectId_PublicSubmissionId",
                table: "FeedbackRecords");

            migrationBuilder.DropColumn(
                name: "PublicSubmissionId",
                table: "FeedbackRecords");
        }
    }
}
