# Learning Analytics (Module 4)

Module 4 turns learning evidence into course-level insight for the lecturer: who needs support, the likely reason, what to change, and whether the change worked. **Every number is an estimate from evidence, not an official grade.** No language model computes any number.

Code lives in `backend/app/modules/analytics/` and `frontend/src/features/analytics/`. The lecturer page is **Learning Analytics** in the Intelligence section of the sidebar (`/lecturer/analytics`).

## Run the demo

Complete the README setup and the development seed first. Then, from `backend/`:

```powershell
uv run --locked --managed-python alembic upgrade head
uv run --locked --managed-python python -m app.modules.analytics.seed --reset
```

The seed loads **SYNTHETIC** evidence for the three fictional NET302 students. Rows are stored with `provenance = 'synthetic'`, and the page shows a "Synthetic demo data" badge. `--reset` also clears approved demo interventions, so the approval can be demonstrated again.

Demo flow: open Learning Analytics, then select **Week 3**, where Subnet masks is weak. Select **Week 7**: Subnetting is weak with Subnet masks as the likely root cause. Approve the suggested intervention, then select **Week 12** to see the impact.

For a clean live demo, `python -m app.modules.analytics.seed --graph-only` creates the concept graph with no evidence. See the [demo script](demo-script.md).

`LECTURER_AGENT_ANALYTICS_MIN_GROUP` sets the smallest group that is shown. The default is 2 for the three-student demo. Use 3 to 5 for real classes.

## Rules

| Rule | Definition |
| --- | --- |
| Mastery | Recency-weighted accuracy per student and concept. The newest attempt has weight 1, then 0.8, 0.64, and so on (0.8^rank). Fewer than 2 attempts gives "Not assessed". Strong ≥ 0.75, weak < 0.50. |
| Student status | `need_support` if any assessed concept is below 0.50, otherwise `on_track`. A student with no assessed concept is counted as `not_assessed`. |
| Root cause | A weak concept whose prerequisite is also weak points to that prerequisite. A prerequisite that was never assessed gives "verify with a fresh question first". |
| Class level | Uses only students with `share_progress` consent. Groups of 1 to MIN_GROUP−1 are hidden; zero is shown. If `need_support` is hidden, `on_track` is hidden too. |
| Common errors | Distinct students per (concept, misconception) in the 21 days before `as_of`. Only students with `share_misconceptions` consent are counted, and groups smaller than MIN_GROUP are dropped. The API returns counts, never student IDs. |
| Insights | Rule-based suggestions, one each for a class root cause, an unverified prerequisite, low class mastery, or a common error. A lecturer must approve a suggestion; nothing is applied automatically. |
| Impact | *pre* is the targeted students' mastery from evidence before the intervention. *post* uses only evidence after it, on questions that student had not seen before. Normalized gain is (post − pre) / (1 − pre). The view always shows a small-sample caveat. |

Every analytics endpoint accepts `as_of=YYYY-MM-DD`, which includes that whole UTC day. An intervention approved while replaying a snapshot takes effect from that replayed date (`created_at`), and the wall-clock approval is kept in `approved_at`.

## API

All paths are under `/api/v1`. Lecturer routes require the lecturer role and course ownership; writes require the `X-CSRF-Token` header.

| Method and path | Returns |
| --- | --- |
| `GET /analytics/courses/{course_id}/snapshots` | Week 3, 7 and 12 dates, counted from the Monday of the first evidence week |
| `GET /analytics/courses/{course_id}/summary?as_of=` | Enrolled, sharing, on track, need support, class mastery per concept, common errors, root causes |
| `GET /analytics/courses/{course_id}/knowledge-map?as_of=` | Concept nodes with mastery level, top error, root cause and suggested action, plus edges |
| `GET /analytics/courses/{course_id}/insights?as_of=` | Suggested actions that need approval |
| `GET /analytics/courses/{course_id}/interventions` | Approved interventions |
| `POST /analytics/interventions` | Body `{"course_id", "insight_id", "as_of"?, "description"?}`. The server recomputes the insight and its target students; the browser never sends or receives student IDs. Returns 409 when the suggestion is no longer current. |
| `GET /analytics/interventions/{id}/impact?as_of=` | Per-student rows labelled "Student A/B…", class averages, normalized gain and caveat |
| `GET /student/courses/{course_id}/progress?as_of=` | **For Module 2.** The signed-in student's own estimates. The student comes from the session. Lecturers get 403; a student not enrolled in the course gets 404. |

## Privacy boundary

- The lecturer sees aggregates only, from students who consented. No private chat content and no individual misconceptions are returned.
- Impact rows use pseudonymous labels, never names or IDs.
- The estimates never indicate cheating, intent, or ability. A suspected gap is a hypothesis to verify with a fresh question.

## Tables owned by Module 4

| Table | Purpose |
| --- | --- |
| `analytics_concepts`, `analytics_prerequisites` | The concept graph. `objective_id` optionally maps a Module 1 learning objective onto a concept. |
| `analytics_evidence` | A replaceable cache of evidence rows, with `provenance` `synthetic` or `module3` |
| `analytics_consent` | `share_progress` and `share_misconceptions` per student. Missing means no sharing. |
| `analytics_interventions`, `analytics_intervention_targets` | Lecturer-approved interventions and their target students |

## For teammates

### Module 3: evidence format

Module 4 reads Module 3 through `insights.analytics_snapshot(db, lecturer_id, course_id)`, if that module is installed. `adapters.replace_module3_snapshot` maps each `objective.practice_observed` event to this evidence shape:

```json
{
  "student_id": "<user UUID, resolved from the agent subject>",
  "course_id": "<course UUID>",
  "concept_id": "<analytics concept whose objective_id equals the event objective_id>",
  "source": "quiz | assignment | lab | chat | practice",
  "question_id": "subnet-q7",
  "correct": true,
  "misconception": "wrong_block_size",
  "ts": "2026-11-20T10:00:00Z"
}
```

Module 3 events may carry an optional `question_id` (stable across students) and `source` (`quiz`, `assignment`, `lab` or `practice`). The adapter uses both when present. A missing `question_id` makes every attempt its own question, so the impact view cannot exclude repeated questions. A missing or unknown `source` maps to `practice`. Module 3 validates `misconception_code` against its fixed `MISCONCEPTION_CODES`, so counts group correctly. Module 2's practice quiz sends these fields.

Module 3's `share_analytics` decides sharing per course. A student with a Module 3 agent in a course counts as sharing there only while the latest snapshot released evidence for them. Turning sharing off removes their events and their sharing status at the next sync. The global `analytics_consent` table is used only for students without a Module 3 agent in the course, such as the synthetic demo.

### Module 1

The sidebar entry and route are wired in `routes.tsx` and `LecturerWorkspace.tsx`, with a few lines each. To link a concept to a course objective, set `analytics_concepts.objective_id`; the seed links all four concepts to the matching NET302 objectives through `OBJECTIVE_HINTS` in `seed.py`.

### Module 2

Embed `StudentProgress` from `frontend/src/features/analytics/StudentProgress.tsx` with the authorized `courseId`. It calls the student progress route above.

### Migration order

`0010_learning_analytics` follows `0009_lecturer_workspace`. Module 3's branch also starts at `0009` with `0010_student_agents`. Whoever merges second sets their first migration's `down_revision` to the other branch's head, so the history stays linear, and updates the expected head in `tests/test_foundation.py`.
