# Module 1 integration readiness

Phase 5 reviewed the shared repository at the merged Module 1 baseline `61a89e8` after PR #10. This document identifies integration dependencies for a team demo and for later deployment. The detailed implemented HTTP contracts are in [Shared integration contracts](integration-contracts.md).

## Verified repository state

| Fetched ref | Commit | Relative to `origin/main` | Observed implementation |
| --- | --- | --- | --- |
| `origin/main` | `61a89e8` | Current | Module 1 and shared foundation. Module 2–4 frontend and backend folders are reserved. |
| `origin/develop` | `b8a075e` | 24 behind, 0 ahead | Initial shared foundation. |
| `origin/feature/module-2-student` | `b8a075e` | 24 behind, 0 ahead | Initial shared foundation. |
| `origin/feature/module-3-ai-agent` | `b8a075e` | 24 behind, 0 ahead | Initial shared foundation. |
| `origin/feature/module-4-analytics` | `b8a075e` | 24 behind, 0 ahead | Initial shared foundation. |

The comparison used fetched refs and each merge base. Work outside these refs was not inspected. No student, student-agent, analytics, or service-event consumer was available for interoperability testing. The current React `App` renders the lecturer workspace at the top level. Future role routing and navigation need a shared entry point before adding a student experience. Keep existing lecturer deep links and centralize route registration so the two workspaces can select their own shell without competing for the location.

## Responsibilities

| Owner | Implemented boundary | Integration work to coordinate |
| --- | --- | --- |
| Shared platform steward | One React/Vite app, one FastAPI app, SQLAlchemy, SQLite, Alembic, shared user/session models, shared frontend request helper, same-origin browser access | Own role-based app entry, endpoint prefixes, session/cookie rules, lockfiles and shared migration history. Coordinate approved service authentication and deployment controls. |
| Module 1, Lecturer Workspace | Lecturer workflows, ownership and scopes, academic planning, materials, enrolled-student roster, missions and effective policies, private lecturer agent, recommendations, notifications and preferences | Keep these write paths lecturer-owned. Provide reusable membership and policy decisions and agree on explicit read projections with Modules 2–4. |
| Module 2, Student Workspace | Fetched foundation only | Build the student shell and projection of enrolled courses and published missions. Own submissions and student workflow state if implemented. |
| Module 3, AI Agent | Fetched foundation only | Reuse provider transport and typed interface. Own learner-agent conversations and apply trusted activity classification and policy checks before retrieval or inference. |
| Module 4, Analytics | Fetched foundation only | Own aggregate metrics, versioned evidence projections, cohort safeguards and provenance. Keep raw events with their originating owner. |

## Data ownership and shared entities

Identifiers below are stable internal identifiers. Just having an ID grants no authority. Keep canonical ownership in one database and authorize both projections and the destinations they link to.

| Entity and scope | Writer and identity | Sharing boundary |
| --- | --- | --- |
| User and session | Shared `users.id` UUID string, role `lecturer` or `student`. `user_sessions` stores token digests and expiry. | Reuse shared user identifiers. Never expose session digests, CSRF tokens, password hashes, or email discovery to other roles. No institutional ID or student account onboarding API exists. |
| Course offering | Module 1 `courses.id`. Offering uniqueness is lecturer plus normalized code, semester, and academic year. Course also exposes an active or archived state. | Use UUIDs in links, foreign keys and events. A code can repeat across owners or terms. |
| Objective and weekly topic | Module 1 `learning_objectives.id` and `course_topics.id`, both scoped by `course_id`. | An authorized projection may expose active text and ordinal week. Topics have no scheduled date. |
| Enrollment and event | Module 1 `course_enrollments.id`. The pair `course_id, student_id` is unique, and `enrollment_events` records state changes. | Student access begins at active enrollment and also requires course eligibility. Provide an authorized membership decision to Modules 2 and 3. Keep removed rows for history and deny current access. |
| Material | Module 1 `learning_materials.id`; single owner and course, optional same-course topic, generated private storage key and retirement queue. | Authorize metadata and file downloads independently. A learner visibility grant and learner retrieval policy are still needed. Lecturer upload, topic association, or AI opt-in alone does not grant learner access. |
| Mission and objective association | Module 1 `learning_missions.id` and `mission_objectives`. States are draft, published and archived; restoration returns to draft. A due date is stored in UTC. | Modules 2 and 3 should consume the currently published revision through an authorized projection. Assignment delivery, submission links and cross-module event emission are future work. |
| Academic policy | Module 1, keyed by course and activity. The configuration and `effective.level` are distinct values; edits carry revisions. | Module 3 reads the effective policy after access checks. Client prompts, mission instructions and configured values cannot raise the result. |
| Lecturer AI artifact | Module 1 owns course-scoped conversations, turns, and private authorized material indexes. | Restrict to the owning lecturer. No student history, learner agent state, or direct access to the raw indexes is part of the integration. |
| Recommendation decision | Module 1 course/owner-scoped ID, current state, priority, revisions, transition timestamps and an optional validation cache. | Analytics may propose evidence through a future scoped interface. Review decisions stay lecturer-owned and do not mutate academic records. |
| Notification and preference | Module 1 account-scoped preferences and course/lecturer-scoped notices. | Deliver through the lecturer inbox only. Notifications are derived from current records; they are not a service integration queue. |
| Submissions, assessment results and learning events | Future Module 2 and other approved event sources | Confirm collection and ownership before exposing. |
| Learner conversations and outcomes | Future Module 3 for learner conversations, Module 4 for authorized analytics | Keep conversations private. Use approved summaries or cohort aggregates, each with explicit provenance and permissions. |

## API dependency matrix

All proposed routes and events below are subject to ownership and authorization review. Existing lecturer routes cannot serve as learner or service endpoints.

| Consumer | Existing dependency | Proposed contract |
| --- | --- | --- |
| Module 2 | Shared browser session at `/api/v1/auth/*`, canonical user/course/enrollment IDs, mission and material models, effective policy resolver | Student routes under `/api/v1/student/*` and pages under `/student/*`; project only active enrollments, published missions, approved objectives and visible materials. |
| Module 2 mission delivery | Source of truth is Module 1's published mission state | After event and revision semantics are agreed, feed `mission.published`, `mission.revised` and `mission.cancelled` through authenticated, idempotent delivery. Decide the behavior of existing student work if a mission is withdrawn or altered. |
| Module 3 model generation | `LecturerAgentProvider.respond`, typed request and reply models, local Ollama adapter in `app/integrations` | Reuse transport/provider handling with a separate learner context builder and authorization. Restrict context to approved course projections and verified citations. |
| Module 3 policy and evidence | `policy_service.get_effective_policy(db, course, activity)`; source-level authorization in each lecturer workflow | Module 2 supplies trusted role, enrollment, mission and activity classification. Module 3 resolves effective policy before model invocation and whenever scope changes. Use opaque evidence references and authorize each open. |
| Module 4 analytics | Real counts and metadata from courses, objectives, ordinal weeks, materials, enrollments, mission status, effective policy, and recommendation decisions | Agree on observation windows, measurement definitions, deduplication, provenance, coverage, cohort thresholds and redaction. Add scoped read projections or authenticated events when data owners and contracts are ready. |

### 2 · Student workflow

1. Resolve the shared user identity and require the student role and active enrollment at every course read.
2. Return a course-scoped, field-allowlisted projection. Require current publication and eligibility for a mission and explicit learner visibility for each material. Deny archived, removed, draft, or cross-course access according to the approved product rules.
3. Authorize every nested objective or file destination independently. Keep lecturer policies and operational settings private and expose only the allowed student-facing instructions and effective activity decision.
4. Keep lecturer drafts, private consultations, recommendations, notifications, account settings, and student records for other users outside the projection. Student submissions and revision-aware assignment behavior have no implementation in the fetched refs.

### 3 · AI workflow

The existing provider boundary takes typed course context, instructions and allowed citation IDs; it returns bounded text, evidence references, provenance and uncertainty. The Ollama adapter is backend-only and loopback-only, with default `qwen3:4b` and explicit `disabled` evidence-only and `mock` demo modes. It uses a process-local inference gate, timeout and cooperative cancellation. Access and provider failure checks are enforced inside the lecturer workflow, where conversation creation, follow-up context, retries and citation links remain scoped to the course and lecturer. Citation validation checks permitted identifiers. Credibility and semantic support require separate evaluation. Deterministic recommendations and notifications remain available when the model is unavailable.

A student agent can share this plumbing without reusing private lecturer routes or private conversation records. Resolve a trusted activity and the effective course policy before retrieval or invocation; official quizzes, midterms and finals always resolve to Disabled, and archived or unconfigured activities fail closed where configured defaults do not apply. Never use a client-selected activity or a generated explanation as authority to grant assistance. Once authorized, retrieve only course-scoped learner-visible evidence and expose only approved learner artifacts. Decide process routing or durable cancellation before scaling beyond one serving process. Keep model responses read-only.

### 4 · Analytics workflow

Course counts, active enrollments, named plan records, mission statuses, material metadata, academic policy configuration and recommendation states describe teaching operations. They cannot establish completion, attendance, engagement, assessment results, submissions, learning performance or individual outcomes. The current dashboard and recommendation engine have no authorized projection for those outcomes.

Before integrating learning analytics, define source record/version, course and measurement keys, validity window, timestamp, units and denominator, source coverage, effective course membership, and suppression of small cohorts. Establish how reference IDs, revocations, corrections and ingestion retries propagate. Show data provenance and availability where it is consumed. A missing input should remain unavailable in the UI.

## Shared infrastructure and coordination

| Surface | Current behavior | Coordination |
| --- | --- | --- |
| Routing and initialization | One React entry and Vite proxy; one `create_app` registers all current routers. Existing `App` mounts Module 1 directly. | Route to the proper shell after session resolution. Allocate non-overlapping frontend paths and API routers. Preserve lecturer paths. |
| Roles and auth | HttpOnly same-origin cookie, SameSite=Lax, Secure on HTTPS, CSRF header for authenticated mutations, server-derived role and course ownership. | Keep one session implementation. Agree on shared provisioning and service credentials separately; do not reuse a lecturer’s browser cookie for background service calls. Set HTTPS and rate limiting before public exposure. |
| HTTP errors and paging | Runtime uses HTTP status and the FastAPI `detail` envelope. Courses, materials, enrollments, missions and recommendations are unpaginated; conversations and notifications use offset paging, and conversation detail has a `before` cursor. | Retain released response shapes. Agree on bounded, stable pagination for new feeds and document status codes and response types in OpenAPI. |
| Persistence | One SQLite DB and common `Base.metadata`. Composite constraints scope owned course children; SQLite connections enable foreign keys. Separate private material storage is associated with the database. | Never create replacement identity/course tables. Coordinate FK behavior, active-state rules and archival with owners. Rehearse concurrent writes with the intended deployment database and worker count. |
| Dependencies, styles and environment | Shared `backend/uv.lock` and `frontend/package-lock.json`, global `frontend/src/styles.css`, `LECTURER_AGENT_` environment namespace. | Coordinate lockfile, global CSS token and bootstrap changes in review. Prefer role-scoped styles. Register configuration keys centrally and keep real secrets and storage out of Git. |
| Events | Lecturer notifications are computed and stored on refresh. No cross-module outbox or receiver appeared in OpenAPI. | Agree on per-event ownership, durable transactional outbox, authorization, schema versioning and idempotency before enabling services. |
| Deployment | Local loopback MVP and SQLite were exercised. | Decide hosting, account provisioning, access limits, backups, upload malware screening, process topology and storage before enabling wide access. |

### Migration coordination and evidence

Current linear head is `0009_lecturer_workspace`. `0001_baseline` creates a foundation, followed by `0002_courses` for users, sessions, courses and planning, `0003_materials`, `0004_enrollments`, `0005_missions`, `0006_academic_policies`, `0007_lecturer_agent`, `0008_teaching_recommendations`, then `0009_lecturer_workspace` for notifications and preferences. Prefixes of migration filenames are organizational; use the actual Alembic revision ID for commands.

Coordinate each revision and its `down_revision` with the shared steward. Maintain one integration head, run upgrades on an empty database and a populated previous head, run schema drift and foreign-key checks, and rehearse any downgrade on disposable copies. Existing Module 1 downgrades drop feature tables. Downgrading from 0009 to 0008 destroys notification and preference rows. Backup and restore the database and private file storage as a pair if data rollback is required.

A fresh disposable SQLite database upgraded to 0009 and passed `PRAGMA integrity_check`, `PRAGMA foreign_key_check`, and `alembic check`. A second disposable database was seeded at 0008 with 4 users, 1 course, 7 topics, 3 objectives, 3 enrollments and 3 enrollment events. All prior table rows survived 0008 → 0009 → 0008 → 0009, and 0009-only fixtures were removed on downgrade. The live backend’s Swagger returned HTTP 200. Its OpenAPI schema had 51 paths and 67 operations. Five unauthenticated reads, across courses, materials, enrollments, missions and notifications, returned HTTP 401 with `Cache-Control: no-store`. OpenAPI identifies secured operations, but several runtime failure codes and download response media types need annotation before relying on generated clients.

## Proposed order and owner work

1. **Shared steward and Module 1** — start from current integration history, allocate routes and migration revisions, choose identity provisioning and safe deployment settings, agree on data reading, authorization and contract tests.
2. **Module 2** — build the smallest enrolled-student workflow, then test published mission and authorized material projections with active/removed enrollments, archived courses and unrelated accounts.
3. **Module 3** — bind student-agent requests to trusted role, scope and activity. Prove isolation from lecturer conversations and protected-assessment denial, then test evidence, unavailable-provider behavior, and cancellation.
4. **Module 4** — agree on authorized, raw-event owners and metric definitions after producer interfaces are stable. Integrate only approved projections, with provenance and cohort suppression.
5. **All owners** — exercise a joint fixture with one lecturer, multiple students, course access changes, mission revision, model availability changes, and a known empty analytics result. Validate one migration head and no duplicate models or role surfaces before declaring cross-module integration complete.
