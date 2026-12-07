# Student Agent integration

Module 3 owns agent identities, private learner conversations, learning memory and practice proposals. This page describes the browser APIs and the server-side interfaces for the teams consuming them.

## Agent foundation

The API uses the existing same-origin session. Sign in as a student and use that session's `X-CSRF-Token` for writes. Derive the course UUID from the student's authorized course selection. The server derives the student identity from the session.

| Method and path | Response |
| --- | --- |
| `GET /api/v1/student/courses/{course_id}/agent` | Returns status without provisioning. |
| `PUT /api/v1/student/courses/{course_id}/agent` | Provisions the agent if needed and returns its status. No request body is required. Retrying returns the same agent for the enrollment. |

Both methods return HTTP 200 on success. An active enrolled student sees `unprovisioned` before provisioning and `active` afterward. An inactive enrollment or archived course returns `inactive` on GET with null `agent_id` and `created_at`. PUT requires an active enrollment in an active course. Restoration reopens the same agent. Each response uses `Cache-Control: no-store`.

### Fictional agent status response

```json
{
  "course_id": "13a7cae8-a462-41d4-93a9-b4abf3530bc0",
  "state": "active",
  "agent_id": "6d08c082-4443-4d0e-b2e8-a8a94cd03945",
  "created_at": "2026-12-02T10:30:00Z"
}
```

Missing or expired sessions return 401. Lecturer accounts and invalid write CSRF return 403. Unknown or out-of-scope enrollments and inactive writes return 404. Invalid UUIDs return 422. Responses use the shared `detail` error shape. OpenAPI describes the status model.

Run the fictional integration fixture from `backend` with `uv run --locked --managed-python pytest -q tests/test_student_agent.py`. It uses the shared auth and lecturer enrollment APIs. No student frontend, analytics implementation, or model runtime is required.

## Student-facing APIs

Paths below extend `/api/v1/student/courses/{course_id}/agent`. Every operation requires the student session, and every mutation requires CSRF. Out-of-scope conversation and citation IDs return 404. Invalid or disabled activity contexts return 403. The generated OpenAPI schema is available at `/api/v1/openapi.json`.

| Method and suffix | Contract |
| --- | --- |
| GET /conversations | List the caller's conversations. Pass the returned `next_after` as `after` when present. |
| POST /conversations | Send an optional title and a server-owned `context_id`. The context is verified before saving and pinned to the conversation. |
| GET /conversations/{id} | Read turns newest first. Pass the returned `next_before` as `before` for older turns. Revoked or changed sources hide the affected reply and citations. |
| DELETE /conversations/{id} | Delete the conversation and its turns. |
| POST /conversations/{id}/messages | Send `{"request_id":"<UUID>","message":"How does routing use prefixes?"}`. Reuse the request UUID on a retry of the same text. A conflicting reuse or stale conversation revision returns 409. Busy Ollama returns 429, and an unavailable or invalid model reply returns 503. Failed turns are unsaved. |
| GET /conversations/{id}/turns/{turn_id}/citations/{source_id} | Read a cited excerpt after rechecking activity, ownership, grants and source revision. An unavailable citation returns 404. |
| GET, PUT /preferences | Read or replace `study_style`, `collect_memory`, `share_lecturer` and `share_analytics`. All keys in a PUT should be sent together. |
| GET /memory | Return verified practice observations and current misconception status. Pass the returned `next_before` as `before`. |
| DELETE /memory/{observation_id} | Remove the observation from learning and sharing. A minimal deduplication tombstone prevents the same source attempt from recreating erased memory. |
| GET, POST /plans | GET accepts a `context_id` query parameter. POST takes `{"context_id":"<UUID>"}`. Full assistance in a verified revision or practice activity is required. Plans rank objectives by recent difficulty, suggest permitted materials and update as observations change. These are practice proposals. |

The embeddable React component is `StudentAgent` in `frontend/src/features/ai-agent/StudentAgent.tsx`. Module 2 can pass the authorized course UUID, session CSRF token and current server-owned activity context UUID. The shared app also mounts a standalone agent view at `/student/courses/{course_id}/agent` for the fictional demo and future shell integration.

## Backend contracts for teammates

The shared app registers adapters through `create_app(student_contracts=StudentAgentContracts(...))`. These are in-process contracts in `backend/app/modules/ai_agent/contracts.py`. Their callers must use authenticated server-side identities and current records. Student input carries opaque identifiers only.

- **Module 1 and Module 2 activity resolution.** Implement `resolve_activity(db, enrollment, context_id) -> ActivityContext | None`. Look up the server-issued activity and verify course, enrollment, current eligibility, approval state and revision. Return `None` on missing or ambiguous context. Increment the context revision whenever its meaning or eligibility changes. Module 3 applies Module 1's effective activity policy. Official quizzes, midterms and finals remain Disabled. Conceptual and Guided Hints use bounded deterministic guidance. Only Full can invoke the provider. An external assessment copied into a legitimately authorized study context cannot be independently classified from free text, so the host workflow must avoid advertising unrestricted revision context inside protected activities.
- **Module 1 material authorization.** Implement `material_grants(db, enrollment) -> Collection[str]`. Return only material UUIDs the learner can read and that are approved for AI use. The retrieval service intersects those IDs with the current course before accessing storage. It uses the existing extractor and can reuse versioned indexes. History and citation opens revalidate the current grant and version. In the absence of grants, only current course descriptions, topics, and objectives are available. Specific mission content awaits an authorized projection.
- **Module 2 evidence writes.** Call `learning.record_verified_attempt` after verifying a first-party practice record and its subject. Pass the canonical student and course IDs, source `student_learning`, and a `VerifiedAttempt` containing attempt UUID, objective UUID, outcome, optional controlled misconception code, aware observation timestamp and provenance. A verified follow-up may include the Module 3 practice plan ID for the same objective. The caller owns the transaction. Duplicate identical attempts are idempotent. Conflicting payloads return 409. Opted-out or erased observations yield no result. Chat messages do not become learning observations. Two distinct verified errors with the same code are required to surface a recurring misconception. A later correct observation resolves it. When that result is linked to an earlier practice plan, the resolution includes the plan reference as evidence of follow-up. Private recommendations adapt based on the most recent evidence.
- **Module 1 insight reads.** Call `insights.lecturer_insights(db, lecturer_id, course_id)` with the authenticated lecturer. The service checks ownership, active course, current enrollment and the learner's sharing preference. Returned summaries contain objective and provenance records with opaque subjects and supporting observation identifiers. Raw submissions, chat, and memory text are excluded.
- **Module 4 event reads.** Call `insights.analytics_snapshot(db, lecturer_id, course_id)` after authenticating and authorizing the viewing course owner. Replace the previous course snapshot with the current one. Stable `event_id` values identify duplicates. Absent event IDs revoke withdrawn consent, enrollment, or erased observations. The typed v1 event includes course, objective, opaque subject, observation time, outcome, optional misconception category and provenance. The consumer owns metric definitions, aggregation, cohort thresholds and retained caches. These contracts currently run within the app. Cross-service delivery requires an agreed authenticated transport.

### Fictional Module 4 event

```json
{
  "event_id": "69570226-9a73-5f8f-ba47-39d7bef1b3f8",
  "schema_version": 1,
  "type": "objective.practice_observed",
  "course_id": "13a7cae8-a462-41d4-93a9-b4abf3530bc0",
  "objective_id": "ed65daf7-b3d8-4185-8e95-cda8e81e8e7f",
  "subject": "6d08c082-4443-4d0e-b2e8-a8a94cd03945",
  "outcome": "incorrect",
  "misconception_code": "prefix_confusion",
  "practice_plan_id": null,
  "occurred_at": "2026-12-02T10:30:00Z",
  "provenance": "demo"
}
```

Live activity record classification, learner-material grants, and consumer wiring belong to the relevant owners. In the default application, unresolved activity fails closed and sharing is off until the learner enables it. The current application does not expose cross-module services as browser endpoints. The integration tests exercise both producer and consumer contracts through fictional adapters.

## Demo and verification

Use a **fresh, dedicated SQLite database** under `.local/`. Run the following from the repository root in PowerShell with the repository's normal uv settings.

```powershell
$env:LECTURER_AGENT_DATABASE_URL = 'sqlite:///./.local/student-agent-demo.sqlite3'
$env:LECTURER_AGENT_STUDENT_AGENT_DEMO = 'true'
$env:LECTURER_AGENT_AI_PROVIDER = 'mock'
$env:STUDENT_AGENT_DEMO_PASSWORD = Read-Host 'Local fictional password (at least 12 characters)'
Push-Location backend
uv run --locked --managed-python alembic upgrade head
$env:PYTHONPATH = (Get-Location).Path
uv run --locked --managed-python python tests/student_agent_demo.py
Remove-Item Env:STUDENT_AGENT_DEMO_PASSWORD
uv run --locked --managed-python uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Run Vite normally in a second terminal. Open `http://127.0.0.1:5173/student/courses/4e865cb6-3fbd-46c6-a3d1-31787a6de725/agent` and sign in as `student-agent@example.test`. Create a conversation, ask how routing uses destination prefixes, open a source, reload, generate a plan, and review the seeded fictional misconception. Demo mode authorizes only the seeded fictional account and course. Change the provider to `ollama` and restart to try real Windows inference with the installed `qwen3:4b` model. Keep the dedicated database for that run.

Run `uv run --locked --managed-python pytest -q` and `uv run --locked --managed-python alembic check` against a migrated database. Run `npm run build` and then `node frontend/tests/student-agent-browser.mjs` from the repository root with Playwright installed in the local toolkit. The browser runner supports `STUDENT_AGENT_TEST_PYTHON`, `PLAYWRIGHT_MODULE` and `PLAYWRIGHT_CHROMIUM_PATH` overrides and uses disposable data, mock AI, and loopback ports 8023 and 5193. The live Ollama quality check is a separate local check.

## Adapter acceptance and owner handoff

Run the contract suite from `backend/` with `uv run --locked --managed-python pytest -q tests/test_student_agent_adapter_acceptance.py`. The suite calls the real Module 3 HTTP routes through `create_app(student_contracts=..., student_provider=...)` and uses fictional owner decisions. The doubles are fixtures for the integration boundary. Production decisions come from the owning services.

### Module 2 activity context

`resolve_activity(db, enrollment, context_id) -> ActivityContext | None` receives the active `CourseEnrollment` selected by Module 3 for the authenticated student and requested course. `context_id` is an opaque UUID string or `None`. Use it as a lookup key for a server-issued activity record. The owner must verify that the record belongs to the supplied course and enrollment, is currently eligible, and has a known activity classification.

| Owner decision for the supplied input | Adapter output | Module 3 outcome |
| --- | --- | --- |
| Verified lecture revision, current owner revision `r1` | `ActivityContext(Activity.LECTURE_REVISION, "r1")` | The effective academic policy determines whether help is allowed. |
| Missing or unknown key, wrong course, wrong enrollment, withdrawn eligibility, or unresolved classification | `None` | Conversation and plan creation return 403 before retrieval or inference. |
| Verified official quiz, midterm, or final | `ActivityContext(Activity.OFFICIAL_QUIZZES, "r1")`, or the corresponding exam enum | The policy returns Disabled and Module 3 returns 403 without invoking inference, even for an existing conversation. |
| The same key remains eligible, with a changed owner revision | The same classification or its new verified classification, with the current revision token, such as `"r2"` | Existing replies for the older context are withheld. A changed revision during inference discards the result and returns 409 if the revised context still allows assistance. Revoked eligibility returns 403. |

Use a stable revision token for the current decision. Change it when the authoritative activity changes in a way that affects its meaning or eligibility. Ineligible records yield `None`. Module 2 passes the issued context UUID to the existing `StudentAgent` component. Verify a first-party practice attempt before calling `record_verified_attempt`. An identical retry returns the same observation ID. Conflicting content for the same source, attempt and objective returns 409.

### Module 1 material access

`material_grants(db, enrollment) -> Collection[str]` receives the same authenticated enrollment. Return the current material UUID strings that satisfy both learner visibility and AI-use approval for that enrollment. For example, return `{"13a7cae8-a462-41d4-93a9-b4abf3530bc0"}` for one explicitly approved material, or `set()` when none qualify. Use current owner decisions on every call. A revoked grant must disappear from the next result.

Module 3 intersects IDs with the enrollment’s course before retrieval. With an empty result or an absent adapter, private uploads are excluded. A revoked grant makes the existing citation return 404 and hides the associated historical reply. When a file is replaced under the same material ID, Module 1 persists the new material version. Old citations return 404, and new retrieval uses the replacement if the learner still has a grant. A context or material adapter uses the session supplied by Module 3 for its lookup. The caller owns transaction completion.

### Sharing consumers

Lecturer and analytics consent can be withdrawn independently. Tests confirm that withdrawing one removes its projection while preserving the other and the student’s own memory. Modules 1 and 4 should verify this behavior through their live consumers. Module 4 replaces its preceding snapshot and removes absent event IDs.

## Opt-in live Ollama smoke test

The Student Agent uses `OllamaStudentProvider` with the shared `OllamaLecturerAgentProvider` exchange. The default local model is `qwen3:4b`. The smoke runner reads the existing `LECTURER_AGENT_OLLAMA_*` settings, including `BASE_URL`, `MODEL`, `TIMEOUT_SECONDS` and `KEEP_ALIVE`. It uses the existing fictional student and course in a disposable SQLite database under `.local/`.

With your intended model already installed, start the local Ollama server. To measure a cold start, unload that model on your test machine before running and avoid other inference requests during the measurement. For the default model, run `ollama stop qwen3:4b` while leaving the server running. Run this from `backend/` in PowerShell:

```powershell
$env:PYTHONPATH = (Get-Location).Path
uv run --locked --managed-python python tests/live_student_ollama.py
```

The runner checks for a grounded answer and opens its citations. It also checks a fresh greeting and a style request for unsolicited demo-course content. It checks both general tutoring without matching evidence and a model reply when the retrieved course sources are insufficient. It checks a syntactically valid but absent model tag without pulling a model. The default outage case injects a connection error in the test client's Ollama transport, then restores real transport and verifies a retry on the same app and conversation. A server already offline at startup is reported as an actual outage.

To test a real server shutdown and restart in the same run, use a quiet local test machine and follow the two interactive prompts:

```powershell
uv run --locked --managed-python python tests/live_student_ollama.py --manual-outage
```

The JSON Lines report contains the model tag, case outcomes, selected HTTP and provider states, and end-to-end response times in seconds. It uses Ollama's `/api/ps` to confirm that the model is unloaded before the cold measurement and resident before the warm measurement. An already-resident or unconfirmed model skips the corresponding measurement. The report excludes questions, replies, citation excerpts and credentials. A failed case returns exit status 1. The runner does not run during default pytest collection and makes no changes to production authorization settings.

## Tutoring and practice responses

With a verified activity and Full assistance, the tutor can use general educational knowledge, greet the student, carry context across recent turns, and create original examples or practice feedback. Authorized course sources are preferred for course claims. The turn's `knowledge_basis` distinguishes course citations, general knowledge, mixed answers and deterministic guidance. `insufficient_evidence` describes course support. A useful general explanation can still have that flag set. Official dates and lecturer announcements require the official course channel.

The latest student message sets the topic. The prompt can include up to three same-conversation exchanges and the study preference. With memory enabled, it includes only verified learning signals whose objectives match the latest message. Retrieval uses that message, while prior turns help the model interpret follow-ups. This keeps unrelated course topics and saved observations out of a casual exchange. History with stale or revoked source dependencies is excluded. Responses are checked against current permissions and learning context before saving. Practice plans keep server-selected objectives, evidence IDs and difficulty. The model can propose an activity for each objective. Malformed output or unavailable generation uses the standard activity and labels it accordingly. Existing plans remain readable.
