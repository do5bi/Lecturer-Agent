# Student Learning

Module 2 uses the shared React application and FastAPI session, with SQLite and Alembic underneath. Student views reuse course and appearance controls, typography, panels, buttons, breakpoints, and keyboard navigation from the lecturer workspace. The shared entry routes by the authenticated role. The server authorizes each student request against the current course and enrollment.

## Try the fictional workflow on Windows

Complete the [README setup](../README.md) first. Use a new database in `.local` for the demo. From the repository root in PowerShell:

```powershell
$env:UV_PYTHON_INSTALL_DIR = Join-Path $PWD '.local/python'
$env:UV_CACHE_DIR = Join-Path $PWD '.local/uv-cache'
$env:LECTURER_AGENT_DATABASE_URL = 'sqlite:///./.local/student-demo/demo.sqlite3'
$env:LECTURER_AGENT_MATERIAL_STORAGE_DIR = Join-Path $PWD '.local/student-demo/materials'
$uvLauncher = (Get-Command uv.exe -ErrorAction SilentlyContinue).Source
if (!$uvLauncher) { $uvLauncher = Join-Path $PWD 'uv.exe' }
Push-Location backend
& $uvLauncher run --locked --managed-python alembic upgrade head
& $uvLauncher run --locked --managed-python python -m app.modules.student.demo
Pop-Location
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\start-dev.ps1
```

Use the same terminal to launch both services with the selected database. If Node was unpacked locally, add its directory to this terminal’s PATH before running the launcher. The demo seed prompts for the fictional student and lecturer passwords. Running the demo seed again resets the three fictional student passwords and revokes their sessions. The existing lecturer password stays in use.

1. Open `http://127.0.0.1:5173` and sign in as `lecturer@example.test`.
2. Upload a fictional Subnetting material to the Subnetting topic. Enable **Share with active students in this course** on the material form.
3. Create a mission for the same topic with written instructions and a future deadline. Explicitly publish it using the lecturer controls.
4. Sign out. Sign in as `maya.chen@example.test`, `idris.rahman@example.test`, or `sofia.reyes@example.test`. Open NET302, review the material, start the mission, submit a written response, and try the demo practice quiz. Visit **Progress** for the student's own mission and practice history.
5. Open **Personal Agent**, activate it for the course, and choose a lecture topic before starting a conversation. Full tutoring uses the local Ollama model configured for the shared app. See the [student agent runtime guide](student-agent.md) for the demo provider and optional student model override.

## Routes and data

| Browser path | Shared API under `/api/v1` |
| --- | --- |
| `/student` | `GET /student/dashboard` for recent changes, upcoming deadlines, learning materials, and activity counts |
| `/student/courses` | `GET /student/courses` for active enrollments |
| `/student/courses/{course_id}` | `GET /student/courses/{course_id}` for course, topics, objectives, shared materials, and the effective lecture-revision assistance level |
| Course material preview and download | `GET /student/courses/{course_id}/materials/{material_id}/file`, with `preview=true` for PDFs |
| Course `/missions` and `/missions/{assignment_id}` | List and detail GETs, with CSRF-protected POSTs at the detail path plus `/start` or `/submit` |
| Course `/practice` | `GET /practice`, `GET /practice/attempts`, and `POST /practice/{quiz_id}/attempts` below the course API path |
| `/student/progress` and course `/progress` | Module 2 mission and practice history, plus Module 4's course `/progress` estimate contract when present |
| Course `/agent`, `/plan`, and `/privacy` | Module 3's course `/agent` status, conversations, citations, plan, memory, and preferences |

Migration `0010_student_workspace` extends `0009_lecturer_workspace`. It adds `student_assignments`, `student_practice_attempts`, and the lecturer-owned `learning_materials.student_visible` field. Existing material stays private until the lecturer opts in. The upgrade snapshots already-published missions for active enrollments in the current database. Run a connected Alembic upgrade so the data backfill can read the existing records. Revision `0012_module2_module3` joins the existing Module 2 and Module 3 migration lines at one head.

### Module 1 handoff

- Publication, revision, and archive call the delivery adapter inside the lecturer transaction. The adapter creates a per-enrollment snapshot of the published requirements and deadline. Existing assignments retain their original instructions. A student enrolled after a revision receives the current instructions. Archiving cancels unfinished assignments, and republishing creates a new assignment. Completed work remains private. A move to another course after archiving leaves prior submissions scoped to their original enrollment.
- The lecturer remains the authority for enrollments, visibility, publication, and policy. The student API cannot perform those lecturer actions. Module 2 reuses the same private streaming implementation for authorized previews and downloads. Current material visibility, archived topics, and active enrollment are checked for every open. A mission exposes resources from its associated topic only when those resources are still shared.
- Module 2 stores start, submission, and cancellation timestamps. A submission carries a validated written response and can be retried with the same text. Lecturer feedback on submissions, group-project workflow, and cross-service event delivery require owner APIs. The current synchronous hooks preserve revisions within the shared database. A durable external outbox for `mission.published`, `mission.revised`, and `mission.cancelled` is a separate integration contract.

### Module 3 integration

The shared app registers the Module 3 routes imported from `origin/develop` at commit `1683002`. The student workspace uses Module 3's typed client for chat, plans, and privacy. Conversations persist in Module 3's per-enrollment agent records. Browser tests exercise these routes with Module 3's labeled mock provider.

The shared app passes `app.modules.student.agent_context.resolve_activity` to Module 3. It verifies current lecture-revision topics for the authenticated enrollment and returns a revision derived from the topic and enrollment timestamps. Module 3 checks the effective policy before retrieval and inference. Official quizzes, midterms, and finals remain disabled.

Human-readable file access does not imply AI access. `material_grants` in `student/agent_context.py` returns only materials that the student can open and that the lecturer separately approved with **Let the student Personal Agent read and cite this material** (`agent_use`, off by default). A new file or a course change turns that approval off again. Live practice ingestion needs a stable mapping between verified attempt questions and canonical objective IDs plus agreed consent handling. Three demo quizzes cover the four NET302 analytics concepts, with at least four questions per concept. Tests compute every answer key with Python's `ipaddress` module or plain arithmetic. Each quiz is scored on the server and persists attempts under Module 2. In the same transaction, it sends one verified attempt per question to Module 3's `record_verified_attempt`, with `question_id` `<quiz UUID>:<question key>`, `source` `practice` and provenance `demo`. Each question names its NET302 objective, and each wrong option maps to a fixed misconception code in `practice.py`. It never guesses a misconception from free text. Nothing is sent until the student enables the personal agent. Module 3 then applies the memory and analytics-sharing choices. The browser consumes Module 3’s observation removal and consent endpoints. A memory correction request and completion metadata for individual learning-plan items need Module 3 contracts.

### Module 4 handoff

The student progress view reads the current student's own `GET /api/v1/student/courses/{course_id}/progress` projection from `origin/feature/module-4-learning-analytics` when available. Mastery is labeled as estimated, and synthesized evidence must have provenance supplied by the owner. Module 2 does not compute mastery from quiz scores or copy student submissions into analytics. Confirm that the owner projection rejects archived courses and verify consent revocation before wiring live evidence.

Module 4 remains a separate integration for this branch. Coordinate its migration head and shared entry point registration with the module owners before bringing it in.

## Verification

Run the backend tests and the production build from the [README checks](../README.md). The student API tests cover enrollment revocation, file visibility, mission version pinning and cancellation, private submission, practice scoring, and migration backfill.

The browser check uses an ignored disposable database and Chrome profile. With Node on PATH, install the browser driver locally and run it from the repository root:

```powershell
npm.cmd install --no-save --no-package-lock --prefix .local/browser-tools playwright-core
node frontend/tests/student-browser.mjs
```

The default Chrome executable is the Windows system installation. Use `PLAYWRIGHT_CHROMIUM_PATH`, `PLAYWRIGHT_MODULE`, or `STUDENT_TEST_PYTHON` to point at a different local installation. The script verifies shared authentication, an authorized file, publication and completion, practice scoring, responsive layouts, both themes, and Module 3 chat, plans, and consent with its mock model. The mastery panel is checked with a labeled analytics fixture. Screenshots are stored under `.local/student-browser`.
