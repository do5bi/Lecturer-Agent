# Shared integration contracts

This document proposes team conventions. Phase 1 implements `GET /api/v1/health`, `GET /api/v1/openapi.json`, and Swagger at `/docs`. The academic routes and events below are proposed interfaces.

## Application boundaries and ownership

| Owner | Frontend | Backend | Authoritative data |
| --- | --- | --- | --- |
| Shared foundation | `src/app` | `app/core`, `app/api`, `app/integrations` | Proposed shared users, role bindings, sessions, and integration identity |
| 1 · Lecturer Management | `src/features/lecturer` | `app/modules/lecturer` | Courses, enrollments, objectives, topics, material permissions, missions and assignments, assistance policies, recommendation decisions, lecturer activity |
| 2 · Student Learning | `src/features/student` | `app/modules/student` | Student learning activity, submissions, and student-facing workflow |
| 3 · AI Agent & Intelligence | `src/features/ai-agent` | `app/modules/ai_agent` | Student-agent conversations, learning memory, original AI evidence and generated proposals |
| 4 · Learning Analytics | `src/features/analytics` | `app/modules/analytics` | Mastery estimates, aggregates, and intervention outcomes |

Use module services for cross-module operations. Reference shared IDs and disclose only fields permitted for the caller. Each table has one owner. The other modules can query approved projections or reference an ID. The shared Alembic history lives in `backend/migrations/`. Check the current integration head before adding a revision, coordinate conflicts before merge, and test upgrades against both a fresh database and the prior integration revision. Use foreign keys and one integration head.

## Authentication and browser routing

Proposed browser authentication uses expiring server-side sessions, an HttpOnly cookie with Secure on HTTPS deployments and SameSite=Lax, and CSRF protection for mutations. Store password hashes using Argon2id. Resolve the caller server-side and enforce both role and course membership or ownership for every course-scoped operation. Use scoped service credentials for integration requests. Derive service identity from authentication and verify authorization for each supplied course and subject. The foundation health endpoint is public and returns no record or configuration details.

Use one frontend router and shared shell. Reserve `/lecturer/*` and `/student/*` for their respective experiences. Agent and analytics views appear within the owning role experience and reuse shared modules. Route guards control navigation. The API enforces access independently.

## HTTP and events

Use `/api/v1`, JSON, Pydantic request and response models, stable opaque IDs, and RFC 3339 UTC timestamps. Document payloads and response codes in OpenAPI. Agree on a shared error envelope before implementing academic endpoints. Use explicit status codes for authentication, authorization, validation, conflicts, and temporary failures. Use cursor pagination for growing feeds.

The event envelope contains `event_id`, `schema_version`, `type`, `occurred_at`, `course_id`, and a typed `payload`. Authenticate sources, deduplicate by source and event ID, and commit outgoing events alongside the academic change they describe. Receivers use identifiers and revision numbers to handle retries. Demo records carry `provenance: demo`. Live estimates retain measurement source and observation time.

| Direction | Proposed interface | Payload and access |
| --- | --- | --- |
| Module 2 reads Module 1 | `GET /api/v1/student/courses`, `GET /api/v1/student/courses/{course_id}/missions`, authorized material metadata and download routes | Active enrollment, assignment revision, instructions, deadline, criteria, and effective policy. Filter assets by student visibility and current membership. |
| Module 1 notifies Module 2 | `mission.published`, `mission.revised`, `mission.cancelled` | Mission ID, course ID, and revision. Assignment delivery is idempotent. |
| Module 3 reads Module 1 | `GET /api/v1/integrations/ai/missions/{mission_id}/context`, `GET /api/v1/integrations/ai/recommendations/{id}` | Authorized assignment context, objectives, permitted material references, effective policy mode, and review status. |
| Module 3 writes to Module 1 | `POST /api/v1/integrations/ai/events` | Recommendation, permitted progress, scoped evidence reference, or student-approved clarification request. |
| Module 4 writes to Module 1 | `POST /api/v1/integrations/analytics/events` | Completion metrics, mastery estimates, misconceptions, and intervention outcomes with observation windows and provenance. Raw learning activity remains with its owner. |

The `LecturerAgentProvider` protocol is the model-provider boundary for the lecturer workspace. `MockLecturerAgentProvider` returns a deterministic reply marked `demo`. A future adapter can supply scoped evidence references. Lecturer actions always go through application services.

## Academic and privacy rules

- Mission publication and policy changes require explicit lecturer authorization. A recommendation decision may inform a draft. Publishing the draft requires separate approval.
- Effective assistance is capped by the course policy. Official quizzes, midterms, and finals always resolve to Disabled in the MVP. Use a server-side policy decision in any integrated agent request.
- Keep student-agent conversations and private learning memory with Module 3. Expose only scoped evidence references and approved summaries. Require an agreed cohort threshold before displaying live aggregate counts.
- Store uploads outside the web root under generated keys. Validate type and size and authorize every read against current permissions. Start with PDF and TXT previews and authorized DOCX and PPTX downloads. Agent access requires explicit permission.
- Label demo and live estimates with provenance. Development uses fictional student data only.

## Team decisions pending

Agree on shared identity and service credentials, course and student identifier ownership, the exact error and event envelopes, pagination, migration stewardship, frontend route ownership, and evidence disclosure thresholds. Confirm the first deployment environment and decide when to introduce a live provider.
