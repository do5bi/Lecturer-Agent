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
| POST /conversations/{id}/messages | Send `{"request_id":"<UUID>","message":"How does routing use prefixes?"}`. Reuse the request UUID on a retry of the same text. A conflicting reuse or stale conversation revision returns 409. Busy Ollama returns 429, and an unavailable or invalid model reply returns 503. Failed turns are unsaved. When the message has subnet values or a suspected misconception, an unavailable model instead gives a deterministic reply that names the problem, with the computed facts and any check question. The reply may carry `check`, one practice question without its answer key. |
| GET /conversations/{id}/turns/{turn_id}/citations/{source_id} | Read a cited excerpt after rechecking activity, ownership, grants and source revision. An unavailable citation returns 404. |
| GET, PUT /preferences | Read or replace `study_style`, `collect_memory`, `share_lecturer` and `share_analytics`. All keys in a PUT should be sent together. |
| GET /memory | Return verified practice observations and current misconception status. Pass the returned `next_before` as `before`. |
| DELETE /memory/{observation_id} | Remove the observation from learning and sharing. A minimal deduplication tombstone prevents the same source attempt from recreating erased memory. |
| GET, POST /plans | GET accepts a `context_id` query parameter. POST takes `{"context_id":"<UUID>"}`. Full assistance in a verified revision or practice activity is required. Plans rank objectives by recent difficulty, suggest permitted materials and update as observations change. These are practice proposals. |

## Chat never becomes evidence; only graded answers do

A chat message is never a learning observation. Neither the message text nor anything inferred from it is stored as evidence or shown to a lecturer.

- **Computed subnet facts.** `subnet_facts.py` parses CIDR prefixes, dotted masks and IPv4 addresses in the message (or the previous student message on a follow-up) and computes mask, network, broadcast, block size and host counts with Python's `ipaddress` module. They go to the model as trusted facts in the system instruction. The student text stays in the user message as untrusted data. `check_reply` compares the reply with the facts. A contradiction gets one retry, then a short deterministic answer built from the facts, so a wrong value is never shown.
- **Suspected misconception.** `misconception_classifier.py` scores the message with a TF-IDF + logistic-regression model trained only on SYNTHETIC sentences (`backend/ml/misconceptions`, metrics in `metrics.json`). The suspicion is dropped below the threshold, or when the `ipaddress` checks show the student's own numbers are right. The suspicion is held only for the current response. It is never stored, logged or shown to the lecturer.
- **Check question.** Above the threshold, the reply offers "Let's check this with a quick question" with one practice question the student has not answered whose wrong options test that code. The question is chosen after the reply. It never asks what the reply or the conversation already said: a question is skipped when its answer, or its prefix, address or mask, appeared there. With no such question left, no check is shown. Module 2 supplies it through `StudentAgentContracts.check_question`. Only lecture revision, practice quizzes and post-assessment review offer one; graded work and protected assessments never do. It also works with the mock provider and when Ollama is offline.
- **Graded answer.** `POST /api/v1/student/courses/{course_id}/practice/checks` with `{"attempt_id":"<UUID>","question_id":"<quiz UUID>:<key>","selected":1}` grades the answer with the practice answer key and records it through `record_verified_attempt` with source `practice`. Memory off means the answer is graded but not saved. Analytics sharing applies as for any practice answer. A second answer with the same attempt ID returns 409.

Retrain from `backend` with `uv run --locked --managed-python python -m ml.misconceptions.build_dataset` and then `python -m ml.misconceptions.train`. scikit-learn is a dev dependency. The API scores the exported JSON in plain Python and loads no pickle.

The student workspace mounts `StudentAgent` from `frontend/src/features/student/StudentAgent.tsx` at `/student/courses/{course_id}/agent`. It uses Module 3's typed client in `frontend/src/features/ai-agent/agentApi.ts` with the authorized course UUID, session CSRF token, and selected lecture-topic UUID.

## Backend contracts for teammates

The shared app registers adapters through `create_app(student_contracts=StudentAgentContracts(...))`. These are in-process contracts in `backend/app/modules/ai_agent/contracts.py`. Their callers must use authenticated server-side identities and current records. Student input carries opaque identifiers only.

- **Module 1 and Module 2 activity resolution.** Implement `resolve_activity(db, enrollment, context_id) -> ActivityContext | None`. Look up the server-issued activity and verify course, enrollment, current eligibility, approval state and revision. Return `None` on missing or ambiguous context. Increment the context revision whenever its meaning or eligibility changes. Module 3 applies Module 1's effective activity policy. Official quizzes, midterms and finals remain Disabled. Conceptual and Guided Hints use bounded deterministic guidance. Only Full can invoke the provider. An external assessment copied into a legitimately authorized study context cannot be independently classified from free text, so the host workflow must avoid advertising unrestricted revision context inside protected activities.
- **Module 1 material authorization.** Implement `material_grants(db, enrollment) -> Collection[str]`. Return only material UUIDs the learner can read and that are approved for AI use. The retrieval service intersects those IDs with the current course before accessing storage. It uses the existing extractor and can reuse versioned indexes. History and citation opens revalidate the current grant and version. In the absence of grants, only current course descriptions, topics, and objectives are available. Specific mission content awaits an authorized projection.
- **Module 2 evidence writes.** Call `learning.record_verified_attempt` after verifying a first-party practice record and its subject. Pass the canonical student and course IDs, source `student_learning`, and a `VerifiedAttempt` containing attempt UUID, objective UUID, outcome, optional controlled misconception code, aware observation timestamp and provenance. A verified follow-up may include the Module 3 practice plan ID for the same objective. The caller owns the transaction. Duplicate identical attempts are idempotent. Conflicting payloads return 409. Opted-out or erased observations yield no result. Chat messages never become learning observations; only graded answers do. Two distinct verified errors with the same code are required to surface a recurring misconception. A later correct observation resolves it. When that result is linked to an earlier practice plan, the resolution includes the plan reference as evidence of follow-up. Private recommendations adapt based on the most recent evidence.
- **Module 2 check questions.** Implement `check_question(db, enrollment, code, mentioned) -> CheckQuestion | None`. Return one practice question the learner has not answered whose wrong options test the code, without its answer key. Skip any question whose answer, or whose prefix or address, is in `mentioned`. Module 3 passes only the code and `mentioned`, the numeric values (prefixes, addresses, masks and numbers) from the conversation and the reply, never the chat text. Questions used only for checks live in `CHECK_ITEMS` in `student/practice.py`.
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

Events may also carry two optional fields. `question_id` is a stable, cross-student question identifier, such as `<quiz UUID>:<question key>`. `source` is the activity type: `quiz`, `assignment`, `lab` or `practice`. Both are `null` for producers that do not send them. They are stored as `question_id` and `activity_source` on the observation, because the existing `source` column records the intake channel. `misconception_code` must come from `learning.MISCONCEPTION_CODES`. Add a code there before a producer uses it.

Live activity record classification, learner-material grants, and consumer wiring belong to the relevant owners. In the default application, unresolved activity fails closed and sharing is off until the learner enables it. The current application does not expose cross-module services as browser endpoints. The integration tests exercise both producer and consumer contracts through fictional adapters.

## Demo and verification

Follow the [Student Learning demo setup](student-learning.md) with a dedicated local database. Sign in as a fictional NET302 student and open **Personal Agent**. Activate the agent, choose a lecture topic, and start a conversation. Select `LECTURER_AGENT_AI_PROVIDER=ollama` to use the installed `qwen3:4b` model, or `mock` for labeled deterministic replies. Leave `LECTURER_AGENT_STUDENT_AGENT_DEMO` unset for NET302. That switch selects the standalone backend fixture used by the imported Module 3 tests.

Run `uv run --locked --managed-python pytest -q` and `uv run --locked --managed-python alembic check` against a migrated database. From the repository root, run `node frontend/tests/student-browser.mjs` to verify the integrated browser workflow. It uses the real Module 3 API with the labeled mock provider and a disposable database. The live Ollama quality check is a separate local check.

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

## Diagnose repeated replies with real Ollama

Student chat sends recent exchanges as alternating `user` and `assistant` messages. The final `user` message contains the current question, with optional applicable course context before it. The Student Agent sends Ollama `think: false` and appends Qwen3's documented `/no_think` soft switch to the current model message. The switch is absent from saved student messages and earlier turns. The structured reply schema still validates citations and separates the final answer from reasoning.

To compare plain Ollama chat with the application path, run this from `backend/` with the configured local `qwen3:4b` instance running:

```powershell
$env:PYTHONPATH = (Get-Location).Path
uv run --locked --managed-python python tests/diagnose_student_ollama.py
```

Add `--replay` to also send each exact application payload directly to Ollama, then send it again with just the output schema removed. This adds two calls per turn. The runner uses a new fictional database and writes the Ollama version, installed model template, final response fields, complete chat payloads, and API results to the printed JSON path under `.local/`. The report excludes login credentials, cookies, CSRF values, separate thinking output, and content identified as reasoning. The acceptance checks reject a response that runs out of tokens, exposes recognizable reasoning in its final answer, or introduces a Python lesson without teaching a concept. The repeated Python question may receive the same correct answer with temperature zero. The report verifies that each submission reaches Ollama as a new turn.

### Compare thinking controls on Windows

Run the same command with `--thinking-probe` for a controlled comparison. It sends the same prompt with native `think: false`, with that flag plus the Qwen soft switch, and with the official Qwen3 non-thinking generation prefix. The prefix pre-fills an empty, closed thinking block and is sent through Ollama's raw generate request to bypass its installed chat template.

```powershell
uv run --locked --managed-python python tests/diagnose_student_ollama.py --thinking-probe
```

Review `thinking_probe` in the report for clean completion, thinking presence, stop reason, and token count. If the native cases fail and the raw prefill passes, that supports the installed chat template or its handling by Ollama as the cause. Review the reported Ollama version and template, then retest with an Ollama version and Qwen3 template that honor the non-thinking control. The raw probe is diagnostic only. It does not edit the model or replace the production chat path. The [Qwen model card](https://huggingface.co/Qwen/Qwen3-4B#switching-between-thinking-and-non-thinking-mode) describes both controls, and the [Ollama thinking API](https://docs.ollama.com/capabilities/thinking) describes the request flag.

For tutoring, the production adapter retries a recognizable reasoning leak, a token-budget cutoff, or an intro-only response once within the original timeout. If the retry is still unusable, it returns an error instead of saving a turn. Ordinary general knowledge no longer requires the model to set `insufficient_evidence=true`. The public Student Agent reply still uses that flag to mark an answer with no verified course evidence, and citation IDs still have to come from authorized sources.

| Result | Where to investigate |
| --- | --- |
| Direct plain chat repeats or loses the topic | Review the installed model template and Ollama version first. |
| Plain chat works and exact replay repeats | Compare the replay without the schema. If removing the schema helps, investigate constrained output. If both repeat, compare the system message and history with plain chat. |
| Ollama's final answer differs from the API answer on the same call | Inspect the parser and policy result. The report marks `parsed_answer_matches`. |
| A new turn has the wrong input, or a retry invokes Ollama again | Inspect `wire_correct`, `new_turn`, `replay_correct`, and `persisted_turns_match`. |

To try the live browser path, start the shared application with Ollama enabled and use the fictional course and topic from the demo steps. Reload the conversation to verify that its reply is saved.

## Compact model and integration acceptance

`qwen2.5:3b` is the recommended Student Agent model for the hackathon. It passed all seven compact acceptance checks with live CPU Ollama on Linux. Install it in Ollama and repeat the compact test from `backend/` in PowerShell to verify the Windows installation. The optional Student Agent override leaves the lecturer model unchanged. The two model adapters still share one inference gate. Without the override, the Student Agent uses the existing Ollama model setting.

```powershell
ollama pull qwen2.5:3b
$env:PYTHONPATH = (Get-Location).Path
$env:LECTURER_AGENT_STUDENT_OLLAMA_MODEL = 'qwen2.5:3b'
uv run --locked --managed-python python tests/diagnose_student_ollama.py --acceptance
```

The report covers a greeting, a general fact, tutor identity, a Python explanation, a contextual lesson that explains concepts, a requested Python example with a real assignment, a grounded course answer with an openable citation, and a protected assessment with zero model calls. It uses fictional records and leaves the default backend test suite offline. The override can be removed with `Remove-Item Env:LECTURER_AGENT_STUDENT_OLLAMA_MODEL`.

A paired Qwen2.5:3B comparison reused the same messages, settings and 550-token limit and removed only the Ollama `format` field. The schema-constrained answers passed 0 of 3 teaching and general-knowledge checks. Plain text passed the factual question and the requested Python example. The broader lesson hit the token limit in plain text. An incomplete source-free Qwen2.5:3B tutor answer now uses plain text for its existing single retry. Course evidence, required citations, and practice generation retain the schema on both attempts. The retry still checks answer quality and creates no citation IDs.

The fictional course contains routing and longest-prefix evidence. A subnetting question without matching course material is handled as general knowledge and has no course citation. Citations to uploaded material require an authorized material grant: the lecturer shares the material with students and separately approves it for the Personal Agent.

Module 4's published `feature/module-4-learning-analytics` consumer reads the current v1 snapshot. A disposable assembly with Module 3 verified stable IDs, idempotent snapshot replacement and removal on consent withdrawal. For the team integration, combine both router registrations and retain both metadata imports. Both Alembic lines descend from `0009_lecturer_workspace`. Use an agreed Alembic merge revision with both existing heads as parents if either line may already have been applied. This keeps the published revision IDs valid and creates one application head. Update the shared foundation test to check that agreed head. No additional Module 3 schema change is required.

Module 2 supplies trusted lecture-revision contexts through the shared app. Module 2 also supplies verified practice attempts and material grants. A grant needs both student sharing and the lecturer's separate agent-use approval. The agent rejects unresolved activities and omits documents without that approval. When bringing in Module 4, reconcile `develop`'s migration head with `0012_module2_module3`, and verify snapshot replacement after consent withdrawal.
