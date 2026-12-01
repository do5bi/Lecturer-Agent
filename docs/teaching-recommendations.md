# Teaching recommendations

The Teaching Decision Desk evaluates the selected lecturer-owned course and ranks actionable findings. The Overview summarizes live course counts, recommends a next action, and lists upcoming published missions. **AI Recommendations** contains the evidence and review controls. The topbar course switcher controls both views and exposes archived courses for read-only review.

## Data flow

1. Authenticate the lecturer and authorize the course. Collect active plan records, material metadata, aggregate enrollment counts, mission status and objective links, and effective academic policies in a fixed number of course-scoped queries.
2. Evaluate rules without Ollama. Each rule declares a category and uses server-issued evidence and destination links. An absence is supported by the evaluated course or topic scope. Reading the desk never interprets attendance, grades, engagement, submissions, or progress.
3. Sort by High, Medium, and Low priority, within each placing factual findings ahead of optional teaching suggestions. Break ties by rule identifier, title, and recommendation ID. The desk chooses the highest-priority pending item for review unless a different item is selected.
4. Reconcile observed findings into the recommendation table. The UI reevaluates on entry or explicit refresh. GET reads project the current state without writing. Reviews and refreshes validate CSRF and serialize writes. Review requests must match the current row revision.
5. Run optional Ollama interpretation only after the lecturer requests it. The existing agent provider receives the selected evidence and effective policy levels. Reviewed academic records remain unchanged.

## Rule catalog

| Rule ID | Trigger and dependencies | Priority | Suggested action and resolution |
| --- | --- | --- | --- |
| planning.no_objectives | No active learning objective records | Medium | Add measurable objectives. Resolves when an active objective exists. |
| planning.no_topics | No active weekly topic records | Medium | Add weekly topics. Resolves when an active topic exists. |
| materials.none | No material metadata records in the course library | Medium | Add a learning resource. Resolves when a material is registered. |
| materials.topic_gap | The course has materials, but an active topic has zero material associations | Low | Link a resource to the topic. Resolves when a link is recorded, the topic is archived, or the course library becomes empty. |
| missions.draft_due | A draft has a planned UTC deadline within seven days or in the past | High | Review readiness and the planned deadline in Learning Missions. Resolves on publication, archive, deadline removal, or moving the deadline outside the window. A changed deadline or overdue boundary creates a distinct review item. |
| missions.topic_gap | An active topic has material associations and no non-archived mission | Low | Decide whether a learning mission is useful. Resolves when a draft or published mission is linked, associated materials disappear, or the topic is archived. Evidence includes the topic and one authorized document reference. |
| missions.objective_gap | A published mission has no link to an active objective and the course has active objectives | Medium | Review the mission and link a relevant objective. Resolves when an active objective is linked or the publication or active-objective prerequisite no longer holds. |
| policies.review_defaults | No explicit course policy overrides exist | Low | Review the applicable defaults. Resolves when an override is saved. Restrictive policies and effective defaults are valid. |
| enrollments.none_active | No active enrollment records | Medium | Confirm whether enrollment is expected. Resolves when an enrollment becomes active. The evidence includes the removed count without individual identities. |
| strategy.objective_activity | An active topic and active course objective exist | Low, optional | Consider a formative activity anchored to the first active objective in stable creation order. Resolves when the referenced objective changes, is archived, or the active plan no longer supports the suggestion. No topic-to-objective relation is assumed. |

High priority is reserved for draft deadlines that need timely review. Medium denotes missing course setup, active roster records, or a published mission's missing objective link. Low denotes a topic association, policy review, or optional planning action. Priorities express urgency and relevance without a confidence score.

Weekly topics use ordinal week numbers. The records lack a course calendar or scheduled dates for topics. The engine uses UTC mission deadlines and avoids describing a numbered topic as imminent. Material availability here reflects registered and linked metadata. The existing material endpoint checks storage and access when opening an actual file.

## Identity and review lifecycle

A fingerprint hashes the rule, evidence subject, and material trigger inputs. The public UUID is derived from the course and fingerprint. Refreshing an unchanged condition leaves its identity and review status intact. A materially changed fingerprint yields a new pending item and resolves the old item. A resolved identity that becomes true again is reopened as pending, with its retained history.

The review workflow supports Pending → Accepted or Dismissed, Accepted → Dismissed, and Dismissed → Pending. Resolved is assigned by reevaluation. Accept acknowledges a proposed action. Publishing a mission, changing policies, managing enrollments, and uploading files use their separate authorized workflows. An archived course preserves saved review states and disables recommendation and analysis writes.

Migration 0008_teaching_recommendations adds one course-and-lecturer-fenced table with IDs, rule identifiers, priority, fingerprints, optimistic revisions, timestamps, the last 25 status transitions, and an optional validated analysis cache. It does not persist source records, private document contents, or student identities. Downgrading removes only the recommendation table. Back up recommendation history before downgrading a development database.

## API

All paths below are under /api/v1/courses/{course_id}/recommendations. Reads require the owning lecturer session. Writes also require X-CSRF-Token.

| Method | Suffix | Behavior |
| --- | --- | --- |
| GET | (root) | List ranked course recommendations and whether authorized analytics are available. Evaluate without changing the database. |
| GET | /{recommendation_id} | Return current evidence or a historical view when the condition is gone. |
| POST | /refresh | Evaluate the course, persist first observations, and reconcile resolved or returned conditions. |
| PATCH | /{recommendation_id} | Accept an action of accept, dismiss, or reopen with the current integer revision. |
| POST | /{recommendation_id}/analysis | Ask the existing local provider for a teaching suggestion about the current evidence. Accepts no prompt, evidence, priority, or ownership data from the client. |

Unknown or out-of-scope identifiers return 404. Stale review revisions, invalid lifecycle transitions, and archived-course writes return 409. Missing or invalid authorization returns the shared 401 or 403. Evidence documents use the existing private material endpoint.

## AI and analytics boundaries

The deterministic engine stays available with Ollama disabled, offline, or busy. **Explore with AI** sends one explicit analysis request to the existing loopback-only qwen3:4b provider. The engine supplies only the selected evidence and effective policy levels. It omits document content, student identities, and conversation history. Existing validation filters untrusted provider output and rejects citations outside the supplied scope. Analysis additionally requires a citation to recommendation evidence and screens unsupported learner statistics and suggestions to use AI in protected assessments. Only teacher-led formative activity or preparation is requested. Cached model replies are keyed by the current evidence and effective policies. The API rechecks course scope and freshness before retaining a reply.

**Discuss with Lecturer Agent** loads the authorized recommendation and offers a draft prompt in the shared conversation workspace. The lecturer can edit and send it explicitly. The link itself makes no model request. AI responses are interpretive suggestions that require lecturer review. Citation validation verifies the source reference. It cannot establish that every sentence is supported.

Future student performance rules should consume a course-scoped projection from the owning student or analytics module, subject to the permissions and minimum cohort thresholds in the integration contracts. Until that projection exists, the directory reports analytics_available as false and produces no student-performance findings.

## Verification commands

From the repository root, run the existing backend and frontend checks. After the production build, run the recommendation browser suite with the bundled local Playwright MCP installation.

    node frontend/tests/agent-browser.mjs --recommendations --ollama-fixture

Run real recommendation analysis separately from the backend directory. The script uses the installed local provider and an isolated fictional database.

    $env:PYTHONPATH = '.'
    .\.venv\Scripts\python.exe tests/live_ollama.py --recommendation

The directory and refresh endpoints return Server-Timing rules duration. The browser suite records median request and rule timings separately from its browser rendering sample. Fixture measurements do not include model generation.


## Observed local performance

The 1440 × 900 fixture browser showed the original desk shell at 478 ms and its static recommendation at 577 ms after the test opened the demo. The replacement displayed its first real finding at 505 ms from navigation. In that run the browser refresh request took 80 ms and its response-to-visible observation took 204 ms, including Playwright sampling. The baseline contained no recommendation API. These are individual local measurements, and the old and new recommendation surfaces have different data workloads.

The median of seven requests was 14.399 ms for the directory and 15.183 ms for refresh, with respective rule times of 0.351 ms and 0.464 ms. Tests used fictional records and loopback. The real qwen3:4b recommendation check ran separately and took 20.10 seconds, with a valid objective citation and an unchanged review state. The model and inference settings are unchanged.
