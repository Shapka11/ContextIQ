# ContextIQ feedback API v1

## Architecture and ownership

The first release extends the existing account/session authentication and ProductFolder identity. Existing products become projects with the same IDs. SavedReviews and their original payloads remain intact. Migration/backfill exposes their history through the new API. PostgreSQL and SQLite are supported. A database-backed worker processes persisted jobs after restart. The Python inference contract and bundled weights remain unchanged.

The lead owns this contract, frontend/src/types/, frontend/src/api/, Program.cs, runtime configuration, documentation and end-to-end verification. Backend owns Data, Models, Services, Endpoints and server tests. Backend may add individual DTO files matching the approved TypeScript definitions, subject to lead review. UI owns Workspace, app, layout, ui, workspace styles and features/workspace. Intake owns features/intake, audio components, ReviewsPage and reviewData. No executor edits another owner's files.

## Authentication and projects

Bearer tokens from POST /api/accounts/register or /api/accounts/login with `{ "email": "...", "password": "..." }`. Response `{ "userId": "uuid", "email": "...", "token": "...", "expiresAt": "ISO8601" }`. POST /api/accounts/logout revokes the active token.

GET /api/v1/projects returns `Project[]`. POST with `{ "name": "Project name" }` returns 201 and `Project`. Project is `{ "id": "uuid", "name": "...", "count": 0 }`. Account membership and project ownership are required on every v1 route. Missing or inaccessible resources return 404. Existing /api/products and /api/reviews remain supported.

## Public collection link

A project has one link. Only the authenticated project owner can read and manage it.

| Method | Path | Result |
| --- | --- | --- |
| GET | `/api/v1/projects/{projectId}/collection-link` | 200 with the current state |
| POST | `/api/v1/projects/{projectId}/collection-link` | 200, enables the form on first use and preserves an existing address and state |
| PATCH | `/api/v1/projects/{projectId}/collection-link` | 200, accepts `{"enabled":false}` or `{"enabled":true}` |
| POST | `/api/v1/projects/{projectId}/collection-link/rotate` | 200, revokes the old address immediately and preserves the active or paused state |

The initial response is `{"status":"disabled","path":null,"lastReceivedAt":null,"receivedCount":0}`. Once created, `status` is `active` or `paused`, `path` is `/f/{token}`, and `lastReceivedAt` becomes a UTC timestamp after the first successful receipt. The count and timestamp include receipts from previous addresses. PATCH and rotate return 404 before creation.

`GET /api/v1/public/forms/{token}` returns `{"name":"Project name"}` for an active token. `POST` on the same route accepts `{"text":"Feedback","rating":5,"submissionId":"b9ffdf27-7cd5-4bcb-a39e-e3418ea74fcd"}` and returns 202 with an empty body. Text is trimmed and limited to 1–8000 characters. Rating is an integer from 1 to 5 or null. The server assigns the project, receipt time and reserved source `public_form`. A repeat with the same submission ID and identical normalized content returns 202 and preserves one record. Different content with that ID returns 409. The ID is scoped to the project and survives link rotation.

The public routes require no session and return 404 for unknown, paused or revoked links. JSON bodies are limited to 64 KiB. The rate limit is 30 requests per minute across public GET and POST, with 429 on rejection. The server uses the connection peer IP by default. Behind a trusted reverse proxy, set `PublicForms__TrustedProxy` to its exact IP and have the proxy overwrite `X-Real-IP` with the client IP. Clients share the peer's limit when that setting is absent. Treat the form URL as a submission credential and keep it out of access logs.

The receipt is committed before 202. Analysis runs on the existing background queue, so a newly accepted receipt can appear in the inbox while its processing status is still `queued` or `processing`.

## Feedback

All following paths are relative to /api/v1/projects/{projectId}. The authoritative shared JSON types are exported by frontend/src/types/api.ts from feedback.ts. Client methods are accountApi and projectApi exported from frontend/src/api/index.ts.

POST /feedback accepts `{ "externalId": "r-42", "text": "Приложение нравится, но деньги списали дважды", "rating": 5, "source": "site", "occurredAt": "2026-12-17T12:30:00Z" }`. Respond 202 with `{ "id": "uuid", "processingStatus": "queued" }`. Text 1–8000 characters, integer rating 1–5 or null, source default manual, occurredAt default received UTC. Metadata is an optional JSON object. Empty externalId normalizes to null. The unique key is projectId + source + externalId when externalId is present. Identical replay returns the existing ID. Different content for that key returns 409. Identical text without an external ID is accepted separately.

POST /feedback/voice accepts multipart file (PCM WAV, existing size/duration limits) and optional source, rating, externalId, occurredAt and metadata. Respond 202, persist durable audio until processing, preserve the resulting transcript as text. Source describes channel, format describes text/voice. The `public_form` source is reserved for public intake. Direct text and voice requests using it are rejected, and CSV rows using it are reported as invalid.

GET /feedback accepts q, from, to, source, sentiment, kind, priority, status, flag, topic, rating, sort, page, pageSize. UTC intervals are [from,to), sorting defaults occurredAt_desc, supported sorts occurredAt_desc, occurredAt_asc, priority_desc, rating_desc, rating_asc. Page starts at 1, default pageSize 25, max 100. flag supports urgent_open, high_rating_complaint, has_rating and negative_completed. Comma-separated flags are combined with AND. Analytics drilldowns compose flags with the original selection. status filters workflowStatus. Rating is an integer 1–5 encoded as query text. Returns `{ "items": [], "total": 0, "page": 1, "pageSize": 25 }`.

GET /feedback/{id} returns FeedbackItem, including nullable analysis/classification/error/rating/externalId/metadata. analysis preserves the original model response. classification contains current effective sentiment/kinds/priority. corrections records author and UTC timestamp. processingStatus is queued/processing/completed/failed. workflowStatus is new/in_progress/waiting/resolved/closed. PATCH /feedback/{id} with `{ "workflowStatus": "in_progress" }` returns updated FeedbackItem. POST /feedback/{id}/corrections with `{ "sentiment": "mixed", "kinds": ["complaint"], "priority": "high" }` returns updated FeedbackItem. Corrections require completed analysis and return 409 while processing or after failure. The original prediction remains accessible. Correction takes precedence in filters and analytics.

Model sentiments are positive, negative, neutral, mixed, very_positive, very_negative, mostly_positive, mostly_negative, undetermined. Kinds are complaint, suggestion, thanks, question, comparison, other. Priorities remain high/normal. Urgency is high with workflowStatus outside resolved/closed. Emotion alone never sets urgency.

## Analytics

GET /analytics accepts the same selection filters as the inbox. UTC days use an inclusive `from` and exclusive `to`. Each metric carries `filters` for the underlying rows. Use these filters as returned by the server, including `format`, `processingStatus`, `textEmotion` and `flag`. The endpoint ignores pagination.

- `total` counts all selected rows. `processed` counts completed rows with a stored result. `classified` additionally requires a known current sentiment.
- The legacy `negativeShare` is the strict negative fraction among analyzed rows, null without analysis. `negativeTone` contains a count and denominator and includes negative, mostly_negative and very_negative. `sentiments` groups positive variants in the same way. Daily entries keep strict `negative` and add `negativeTone` and day filters. Missing days have zero events.
- `processingStatuses`, `kinds`, `sources`, `formats`, `ratings` and `topics` contain name, count and filters. A review may occur under multiple kinds or topics but only once per label. Topics come from extracted aspects. `rated` counts non-null ratings. `averageRating` is null without ratings. `highRatingComplaints` counts complaints with a rating of 4 or 5, including mixed sentiment.
- `urgentOpen` counts high-priority rows outside resolved and closed states. `urgent` and `latest` contain up to three excerpts each.
- `models.textEmotions.available` includes empty label arrays and excludes null. Label counts use distinct reviews. `models.spectrum.groups` separates versions and formats, excludes unknown versions and reports mean and observation count per independent score. `models.dominantEmotion.groups` separates class vocabularies. `models.versions` reports coverage by format. The correction log supplies `correctionCount` and `correctedReviews`.
- Current classifications include operator corrections. Model results are read from the original analysis. The model observation cache is scoped to project, review and processing attempt. Loading the dashboard never triggers inference.

## CSV imports

POST /imports accepts multipart file and columns JSON, e.g. `{ "text": "Отзыв", "rating": "Оценка", "source": "Источник", "externalId": "ID", "occurredAt": "Дата" }`. Column values identify unique CSV headers. UTF-8 with optional BOM, comma or semicolon, quoted separators/newlines and escaped quotes. Header and file validation precede durable job creation. Invalid rows are recorded individually. Each accepted row queues feedback. External IDs give replay deduplication. No external ID means each import is a fresh submission. Return 202 ImportJob. GET /imports lists jobs, GET /imports/{id} returns progress. total is data rows, processed is accepted + duplicates + failed. Job completed means rows have been imported, feedback analysis has its own lifecycle. Errors contain original physical starting row and message. A bounded upload prevents excessive memory use.

## Failures

Errors use application/problem+json, e.g. `{ "title": "Invalid request", "status": 400, "detail": "Rating must be between 1 and 5.", "traceId": "..." }`. 400 invalid input, 401 missing/expired authentication, 404 inaccessible resource, 409 conflicting external ID, 413 upload limit, 422 invalid WAV, 503 dependency unavailable. Background analysis failures persist failed status with a safe error message.

## Intake component contract

frontend/src/features/intake/IntakePanel.tsx exports IntakePanel with props `{ projectId: string; mode: 'text' | 'voice' | 'csv'; onCreated: (id?: string) => void; onClose?: () => void }`. onCreated(feedbackId) opens the created feedback. CSV invokes onCreated() on completed import and retains its progress/report. Intake imports projectApi and shared types. Workspace provides a modal/container and refreshes list/analytics on completion. Intake owns its form styling under features/intake.
