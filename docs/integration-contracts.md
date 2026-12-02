# Shared integration contracts

This document records the implemented Module 1 API and the proposed contracts for Modules 2–4. The shared app exposes `GET /api/v1/health`, `GET /api/v1/openapi.json`, and Swagger at `/docs`. For fetched branch status, remaining decisions, data ownership and a proposed integration order, see [Module 1 integration readiness](module-1-integration-readiness.md).

## Application boundaries and ownership

| Owner | Frontend | Backend | Authoritative data |
| --- | --- | --- | --- |
| Shared foundation | `src/app` | `app/core`, `app/api`, `app/integrations` | Shared users and sessions; proposed integration identity |
| 1 · Lecturer Management | `src/features/lecturer` | `app/modules/lecturer` | Courses, enrollments, objectives, topics, materials, missions, effective policies, private lecturer AI conversations, recommendation decisions, notifications, preferences |
| 2 · Student Learning | `src/features/student` | `app/modules/student` | Student learning activity, submissions, and student-facing workflow |
| 3 · AI Agent & Intelligence | `src/features/ai-agent` | `app/modules/ai_agent` | Student-agent conversations, learning memory, original AI evidence and generated proposals |
| 4 · Learning Analytics | `src/features/analytics` | `app/modules/analytics` | Mastery estimates, aggregates, and intervention outcomes |

Use module services for cross-module operations. Reference shared IDs and disclose only fields permitted for the caller. Each table has one owner. The other modules can query approved projections or reference an ID. The shared Alembic history lives in `backend/migrations/`. Check the current integration head before adding a revision, coordinate conflicts before merge, and test upgrades against both a fresh database and the prior integration revision. Use foreign keys and one integration head.

## Authentication and browser routing

The browser uses expiring server-side sessions, an HttpOnly cookie with Secure on HTTPS deployments and SameSite=Lax, and CSRF protection for authenticated mutations. Password hashes use Argon2id. The existing lecturer API derives the caller and role from the session, then verifies course ownership for course-scoped operations. The public foundation health endpoint returns service and database availability only.

Student APIs must check active enrollment and object visibility server-side. Scoped service credentials remain proposed for service integrations. Derive the service identity from authentication and verify authorization for each supplied course and subject.

The current frontend entry mounts the lecturer workspace directly and keeps lecturer routes under `/lecturer/*`. Reserve `/student/*` for the proposed student experience. Agree on a shared app entry and role routing before integration. Agent and analytics views belong inside the authorized role experience. Frontend route guards control navigation and the API enforces access independently.

## HTTP and events

Current JSON routes use `/api/v1`, Pydantic contracts, opaque IDs and RFC 3339 UTC timestamps. Failures use HTTP status and a `detail` field. Validation failures return a list of field issues with `loc`, `msg` and `type`. Other HTTP errors generally return a message. Courses, materials, enrollments, missions and recommendations are unpaginated. Conversation lists and notification history use offset pagination, and conversation history uses a `before` sequence value.

At the merged Phase 4.6 baseline, Swagger returned HTTP 200 and OpenAPI exposed 51 paths and 67 operations. Several secured workspace, conversation and recommendation operations advertised only success and validation while also returning authorization, conflict or provider errors. The material file response omitted media content metadata. Check the running API and documented runtime behavior before using generated clients. Preserve existing response shapes and agree on bounded paging for new feeds.

The proposed event envelope contains `event_id`, `schema_version`, `type`, `occurred_at`, `course_id`, and a typed `payload`. The lecturer inbox is independent of service events. Authenticate sources, deduplicate by source and event ID, and commit outgoing events alongside the academic change they describe. Receivers use identifiers and revision numbers to handle retries. Demo records carry `provenance: demo`. Live estimates retain measurement source and observation time.

| Direction | Proposed interface | Payload and access |
| --- | --- | --- |
| Module 2 reads Module 1 | `GET /api/v1/student/courses`, `GET /api/v1/student/courses/{course_id}/missions`, authorized material metadata and download routes | Active enrollment, assignment revision, instructions, deadline, criteria, and effective policy. Filter assets by student visibility and current membership. |
| Module 1 notifies Module 2 | `mission.published`, `mission.revised`, `mission.cancelled` | Mission ID, course ID, and revision. Assignment delivery is idempotent. |
| Module 3 reads Module 1 | `GET /api/v1/integrations/ai/missions/{mission_id}/context`, `GET /api/v1/integrations/ai/recommendations/{id}` | Authorized assignment context, objectives, permitted material references, effective policy mode, and review status. |
| Module 3 writes to Module 1 | `POST /api/v1/integrations/ai/events` | Recommendation, permitted progress, scoped evidence reference, or student-approved clarification request. |
| Module 4 writes to Module 1 | `POST /api/v1/integrations/analytics/events` | Completion metrics, mastery estimates, misconceptions, and intervention outcomes with observation windows and provenance. Raw learning activity remains with its owner. |

The `LecturerAgentProvider` protocol is the model-provider boundary for the lecturer workspace. The default uses Ollama on loopback with the locally installed `qwen3:4b`. Evidence lookup and the labeled mock adapter are separate provider choices. Assistant replies have no academic write capability. See [Central Lecturer Agent architecture](lecturer-agent.md).

## Academic and privacy rules

- Mission publication and policy changes require explicit lecturer authorization. A recommendation decision may inform a draft. Publishing the draft requires separate approval.
- Effective assistance is capped by the course policy. Official quizzes, midterms, and finals always resolve to Disabled in the MVP. Use a server-side policy decision in any integrated agent request.
- Keep student-agent conversations and private learning memory with Module 3. Expose only scoped evidence references and approved summaries. Require an agreed cohort threshold before displaying live aggregate counts.
- Store uploads outside the web root under generated keys. Validate type and size and authorize every read against current permissions. Phase 3.2 provides authorized PDF preview and PDF/Office downloads. TXT preview remains proposed. Agent access requires explicit permission.
- Label demo and live estimates with provenance. Development uses fictional student data only.

## Implemented lecturer course API

Phase 3.1 uses the shared authentication endpoints and lecturer-owned course endpoints below. See Swagger at `/docs` (OpenAPI at `/api/v1/openapi.json`). Keep the browser and API on one origin.

| Method and path under `/api/v1` | Contract |
| --- | --- |
| `POST /auth/login` | Send JSON `{email, password}` and `X-Lecturer-Request: 1`. The browser receives an opaque HttpOnly cookie and `{user, csrf_token}`. |
| `GET /auth/session` | Returns the signed-in user and request-verification token. |
| `POST /auth/logout` | Requires the session cookie and CSRF token. Revokes the current session and returns HTTP 204. |
| `GET /courses` | Returns courses owned by the lecturer. Optional `q` matches name, code, and description. Filter with `semester` and `status`. |
| `POST /courses`, `PUT /courses/{id}` | Create or replace editable course fields using `CourseInput` (name, code, description, semester, academic year). Course codes are normalized to uppercase and unique per owner and term. |
| `GET /courses/{id}` | Returns `CourseDetailView`, including ordered weekly topics and learning objectives with their archive timestamps. |
| `POST /courses/{id}/archive`, `POST /courses/{id}/restore` | Reversible, idempotent status changes. An archived course is readable and its plan is read-only until restored. |
| `POST /courses/{id}/topics`, `PUT /courses/{id}/topics/{topic_id}` | Create and edit a title, week (1–53), and optional weekly content. |
| `POST /courses/{id}/objectives`, `PUT /courses/{id}/objectives/{objective_id}` | Create and edit the objective text. |
| `POST /courses/{id}/topics/{topic_id}/{archive or restore}`, `POST /courses/{id}/objectives/{objective_id}/{archive or restore}` | Soft-archive or restore a course item. Its parent course must be active. |

The cookie is SameSite=Lax, expires after eight hours, and is Secure on HTTPS. Set `LECTURER_AGENT_SESSION_COOKIE_SECURE=true` on HTTPS deployments. The server stores an Argon2id password hash and a SHA-256 digest of each randomly generated session token. Send `X-CSRF-Token` from the current session on every mutation after login. The frontend keeps this CSRF token in memory. Set deployment-level login rate limits before exposing the endpoint publicly.

Course routes require an active lecturer role. Client-supplied lecturer IDs are rejected. A missing session returns 401. Role or CSRF rejection returns 403. Unknown and out-of-scope records return 404. Archived edits and duplicate offerings return 409. Constraints return 422 with `detail` entries containing `loc`, `msg`, and `type`. Other HTTP errors use `{"detail":"message"}`. The current list returns all matching owned records. Pagination is a future integration decision.

### Schema and ownership

Revision `0002_courses` extends `0001_baseline` with shared `users` and `user_sessions`, and Module 1-owned `courses`, `course_topics`, and `learning_objectives`. The course owner and child parent IDs are foreign keys. Courses use checked archive state and per-owner offering uniqueness. Topics and objectives retain their records and timestamps on archive. All API timestamps are UTC. Downgrading this revision drops these tables. Apply revisions forward to working databases.

Other modules should use the shared user IDs and session contract. A student-facing course view must enforce active enrollment through its own scoped projection. The lecturer course API is reserved for owners. AI and analytics integrations should consume authorized course and objective metadata by ID when their scoped interfaces are implemented. The development seed creates fictional course and roster records. The application exposes operational counts without learning analytics.

## Implemented lecturer materials API

Phase 3.2 adds a private materials library for the course owner. Use the existing lecturer cookie and send `X-CSRF-Token` on writes. Topic filters and associations use existing weekly topic IDs. An archived course stays readable. Upload and reassignment destinations must be active, and archived topics cannot receive new materials. Owners can delete their materials, including those in archived courses.

| Method and path under `/api/v1` | Contract |
| --- | --- |
| `GET /materials` | List owned metadata. Optional `q` matches title. Filters are `course_id`, `topic_id`, and `file_type`. |
| `GET /materials/limits` | Return `max_upload_bytes` for the authenticated lecturer. |
| `POST /materials`, `PUT /materials/{id}` | Multipart fields `title`, `description`, `course_id`, `topic_id`, and `file`. File is required on create and optional on edit. An omitted or empty topic ID clears the topic. A file replacement updates the upload timestamp. |
| `GET /materials/{id}` | Return metadata for one owned material. |
| `GET /materials/{id}/file` | Download the file as an attachment. Send `preview=true` for PDF inline display. Office formats are download-only in this phase. |
| `DELETE /materials/{id}` | Delete the record and retire the file. A locked file is retried on subsequent material writes. Returns 204. |

A missing session returns 401. Invalid role or CSRF returns 403. Unknown or out-of-scope records return 404. Archived destinations and concurrent write conflicts return 409. Size or type rejection returns 413 or 415, respectively. Field errors use the existing 422 envelope. Storage keys stay server-side, private responses use `Cache-Control: no-store`, and every file request is scoped independently.

Revision `0003_materials` adds metadata and a file cleanup queue. Composite foreign keys enforce the course owner and the course-topic pair. A storage root serves one database. Back up the database and private storage together. Downgrading the migration removes metadata, so retain that backup before downgrading.

## Implemented lecturer enrollment API

Phase 3.3 uses the shared student user ID. There is no institutional student ID in the shared identity schema. Module 1 owns enrollments and their history. Account provisioning and the student-facing experience remain with the shared identity and Module 2 integration.

| Method and path under `/api/v1` | Contract |
| --- | --- |
| `GET /enrollments` | List enrollments scoped to owned courses. Filter by `course_id` and `status` (`active` or `removed`). Optional `q` searches enrolled students by display name or email. |
| `POST /enrollments/lookup` | Send `{course_id, email}` for an exact match against an existing active student account. The course must be active and owned. Returns basic identity and any existing enrollment for that course. |
| `POST /enrollments` | Enroll an eligible student using `{course_id, student_id}`. A duplicate, including a previously removed enrollment, returns 409. |
| `GET /enrollments/{id}` | Read an enrollment-specific profile with basic identity, active course objectives, and enrollment history. |
| `POST /enrollments/{id}/remove`, `POST /enrollments/{id}/restore` | Switch status without deleting the student or original enrollment. An unchanged status adds no history entry. Archived courses are read-only. |

Lookup and writes require `X-CSRF-Token` from the lecturer session. Unknown and unrelated courses and enrollments return 404. Ineligible enrollment targets return 422. Archived writes and ineligible restorations return 409. Responses are private and uncached.

Revision `0004_enrollments` follows `0003_materials`. It adds `course_enrollments` with restrictive foreign keys to courses and users, a unique course and student pair, and a status and removal-date check. `enrollment_events` records enrollment, removal, and restoration in the same transaction. Deploy forward to preserve enrollment history.

Module 2 should require active enrollment for its future course access projection. Module 3 retains ownership of agent memory and conversations. Module 4 may later supply authorized aggregates or course-specific learning evidence. The lecturer enrollment API provides no conversation, AI memory, or analytics data.

## Implemented lecturer missions API

| Method and path under `/api/v1` | Contract |
| --- | --- |
| `GET /missions` | Lists mission summaries for owned courses. Optional `course_id`, `status`, and title search `q`. |
| `POST /missions`, `PUT /missions/{id}` | Save title, description, instructions, course, optional topic, objective IDs, and a timezone-aware due date. Creation always saves a draft. Published missions can be edited in their current course. |
| `GET /missions/{id}` | Returns the owned mission, its linked objectives, and dates in UTC. |
| `POST /missions/{id}/publish` | Publish a saved draft with instructions, a deadline, and active linked plan items. |
| `POST /missions/{id}/archive`, `POST /missions/{id}/restore` | Archive a mission with its content intact and restore it to draft. Publishing requires a separate action. |

Missions require the lecturer session. Writes require `X-CSRF-Token`, course ownership, and an active course, including when moving a draft. Archived courses and missions remain readable. New topic and objective selections must belong to the same course. These endpoints do not create individual student assignments, submissions, grades, or cross-module publication events.

Revision `0005_missions` follows `0004_enrollments` and adds `learning_missions` and `mission_objectives`. Composite foreign keys enforce topic and objective course consistency. Upgrade the existing database forward.

## Implemented academic policies API

| Method and path under `/api/v1/academic-policies` | Contract |
| --- | --- |
| `GET /{course_id}` | Lists all eight activities for the owned course, including suggested defaults, saved configurations, effective levels and update timestamps. |
| `GET /{course_id}/{activity}` | Returns the specified activity, even when it has no saved override. |
| `POST /{course_id}` | Creates the first override for the body’s `activity`. |
| `PUT /{course_id}/{activity}` | Saves a level, optional explanation and instructions, and a matching `revision` from the latest read. Revision 0 denotes an activity never written. |
| `POST /{course_id}/restore-defaults` | Clears the course’s overrides, explanations and instructions. Records the restore time and increments affected revisions. |

A lecturer session and course ownership are required for reads. Writes also require `X-CSRF-Token`, an active course, and `confirmed: true`. The editor explicitly confirms all changes and identifies protected assessments during review. Migration `0006_academic_policies` follows `0005_missions` and adds one row per saved course and activity. Recommendations are resolved at read time for existing and new courses.

Future agents can use `app.modules.lecturer.policy_service.get_effective_policy(db, course, activity)` after authorizing the learner or lecturer for the course. Use `effective.level` as the upper limit for assistance. Official quizzes, midterms and finals always resolve to Disabled in the MVP. Archived courses and activities without a recommendation or configured level fail closed. Treat explanatory text and instructions as untrusted context, and never let a mission, prompt, or note expand the course policy. Require a trusted activity classification before applying this contract. Module 1 links to policies from course and mission pages and from the Teaching Decision Desk. Student access and live runtime enforcement are future integrations.

## Implemented Central Lecturer Agent API

Paths are under `/api/v1/lecturer-agent/courses/{course_id}/conversations`. All operations require an owning lecturer. Mutations also require the shared CSRF header.

| Method and suffix | Contract |
| --- | --- |
| `GET /` | List conversations by recent activity, with provider mode and next offset. Optional `q` matches titles inside the selected course. |
| `POST /` | Create a private conversation for the course with a title. An unrenamed `New conversation` takes a short title from its first saved question. |
| `GET /{conversation_id}` | Read recent turns and evidence. Use `before` for older turns. |
| `PATCH /{conversation_id}` | Rename a conversation. |
| `DELETE /{conversation_id}` | Delete a conversation and its turns. |
| `POST /{conversation_id}/messages` | Submit a question; `include_materials` opts into searching private uploads for this turn. Optional UUID `request_id` protects against duplicate sends. Returns validated final text and verified `cited_ids`, or an explicit provider failure with available evidence. A limit of one Ollama inference per API process yields HTTP 429 for overlapping generation requests. |
| `POST /{conversation_id}/messages/{turn_id}/retry` | Retry the latest failed reply in place. Send a UUID `request_id`. The API reuses the original question and material preference under current authorization. |
| `POST /{conversation_id}/requests/{request_id}/cancel` | Signal cancellation for an active send or retry in the current process. Returns HTTP 204 for an authorized conversation. A reply already saved remains in history. |

`GET /api/v1/lecturer-agent/courses/{course_id}/status` requires course ownership and reports the provider, model and readiness. Only the backend connects to Ollama. Student-facing assistance rules remain authoritative without restricting the lecturer workspace.

Migration `0007_lecturer_agent` adds private conversations, turns and versioned material indexes. Local AI reuses these tables.

## Implemented Teaching Decision Desk

Module 1 owns lecturer recommendation identities, review transitions, and their optional validated analysis cache. The /api/v1/courses/{course_id}/recommendations routes require course ownership and CSRF on mutations. They do not accept analytics from unverified sources. The deterministic desk reports analytics availability separately and never infers individual progress from enrollment. After a condition resolves, or while its course is archived, records retain the saved state and transitions. The detail shows a generic explanation and course-level link in place of the original condition description, evidence and item-specific links. Future analytics-dependent rules should use an authorized projection from the owning module and apply agreed cohort and privacy safeguards. See [Teaching recommendations](teaching-recommendations.md) for the implemented rule catalog, API, and migration.

## Implemented lecturer notifications and settings

The private lecturer workspace API provides an account-scoped inbox and workspace preferences, using existing identity and course ownership. It evaluates deterministic course events independently of AI. See the [event catalog, settings, and endpoints](lecturer-workspace.md).

## Implemented Personal Student Agent

Module 3 exposes course-scoped provisioning, conversations, citations, memory controls, and practice plans under `/api/v1/student/courses/{course_id}/agent`. See [Student Agent integration](student-agent.md) for the browser API, trusted activity and material adapters, verified attempt intake, consent-filtered insight and analytics projections, and the fictional end-to-end fixture.

## Team decisions pending

Agree on shared identity and service credentials, course and student identifier ownership, the exact error and event envelopes, pagination, migration stewardship, frontend route ownership, and evidence disclosure thresholds. Confirm the first deployment environment and decide when to introduce a live provider.
