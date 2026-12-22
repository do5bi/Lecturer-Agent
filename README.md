# Lecturer Agent

Lecturer Agent is a shared university learning platform for SLAY HACKS 2026. The platform uses one React frontend, one FastAPI backend, and one configurable database. The lecturer workspace includes a labeled development AI adapter.

## One-time Windows setup

Install Node.js 26.13.1 LTS with npm 11.20.0, Git, and uv. Commands below use PowerShell and start from the repository root. uv can install the pinned Python for this project even when the Windows Python launcher has no registered interpreter.

```powershell
Copy-Item .env.example .env
$env:UV_PYTHON_INSTALL_DIR = Join-Path $PWD '.local/python'
$env:UV_CACHE_DIR = Join-Path $PWD '.local/uv-cache'
uv python install 3.13.18 --no-bin
Push-Location backend
uv sync --locked --managed-python
uv run --locked --managed-python alembic upgrade head
Pop-Location
```

Set both `UV_` variables in every new terminal before running `uv`. Without them, uv uses its global Python and cache, and can rebuild `backend/.venv`.

Copy the environment example once. Keep any existing local configuration on subsequent runs.

Install the frontend dependencies from the repository root.

```powershell
Push-Location frontend
npm.cmd ci
Pop-Location
```

## Development sign-in

After migrating, seed the fictional account and NET302. Set `LECTURER_AGENT_DEV_PASSWORD` first: without it, the seed waits at a hidden password prompt, and a noninteractive shell appears to hang. From the repository root:

```powershell
$env:UV_PYTHON_INSTALL_DIR = Join-Path $PWD '.local/python'
$env:UV_CACHE_DIR = Join-Path $PWD '.local/uv-cache'
$env:LECTURER_AGENT_DEV_PASSWORD = Read-Host 'Local demo password (12-128 characters)'
Push-Location backend
uv run --locked --managed-python python -m app.seed_development
Pop-Location
Remove-Item Env:LECTURER_AGENT_DEV_PASSWORD
```

Choose a local password of 12–128 characters when prompted and sign in as `lecturer@example.test` at the frontend URL. For noninteractive setup, pass the password through the process-only `LECTURER_AGENT_DEV_PASSWORD` environment variable. Keep that value out of Git. Rerunning the seed preserves the existing password, course edits, and archive states. NET302 objectives are created only with a new course, so recreate the local database to pick up newly added demo objectives.

Course Management persists courses, weekly topics, and learning objectives in SQLite. The demo login is for local development. Keep the application on loopback until deployment access controls and rate limits are configured. The local launcher disables raw access logging. Redact query strings at the production ingress to protect private searches.

## Quick demo for judges

After the one-time setup, `prepare-demo.ps1` builds two separate fictional demo databases under `.local/demo/` and starts the app on either one. It asks for a lecturer password and a student password. Sign in at http://127.0.0.1:5173 as `lecturer@example.test`, or as `maya.chen@example.test`, `idris.rahman@example.test` or `sofia.reyes@example.test`. Stop any app on ports 8000 and 5173 first.

```powershell
.\prepare-demo.ps1                 # build both databases once
.\prepare-demo.ps1 -Start story    # synthetic Week 3/7/12 Learning Analytics story
.\prepare-demo.ps1 -Start live     # clean course for the live student demo, with Ollama
```

**With Ollama:** install it, run `ollama pull qwen3:4b`, and start the Ollama app. The tutor and the Lecturer Agent then answer with the local model. On a laptop CPU, a reply took 12 to 41 seconds in our tests. The first reply is the slowest, because it also loads the model.

**Without Ollama:** everything except free-form AI replies still works: courses, missions, materials, practice quizzes, Learning Analytics and policies. The agents say "Ollama is offline. Start Ollama on this computer and try again." Subnet questions still get a correct answer computed with Python's `ipaddress` module, and a check question. For labelled demo replies instead, set `LECTURER_AGENT_AI_PROVIDER=mock` in `.env` before starting.

See the [demo script](docs/demo-script.md) for the steps and tested sentences.

## Start both services on Windows

After completing the one-time setup above, run this from the repository root:

```powershell
.\start-dev.ps1
```

The script starts Uvicorn and Vite in the background, checks the direct API and database, checks the frontend page and proxied API, and leaves both services running. It writes startup and error output under `.local/dev-logs/`. If either port is already occupied, the script reports the conflict. Check the owner with `Get-NetTCPConnection -LocalPort 5173,8000 -State Listen` before stopping an existing server.

## Local URLs

| Local service | URL |
| --- | --- |
| Frontend | http://127.0.0.1:5173 |
| Swagger UI | http://127.0.0.1:8000/docs |
| API health | http://127.0.0.1:8000/api/v1/health |
| OpenAPI | http://127.0.0.1:8000/api/v1/openapi.json |

Health returns HTTP 200 with `{"status":"ok","database":"reachable"}` when a database query succeeds. Open Swagger and run **GET /api/v1/health** or check the proxied health endpoint at the frontend origin. Swagger loads UI assets from a CDN.

## Checks

In a PowerShell terminal at the repository root, after setup:

```powershell
$env:UV_PYTHON_INSTALL_DIR = Join-Path $PWD '.local/python'
$env:UV_CACHE_DIR = Join-Path $PWD '.local/uv-cache'
Push-Location backend
uv run --locked --managed-python pytest -q
uv run --locked --managed-python alembic current
Pop-Location
Push-Location frontend
npm.cmd ci
npm.cmd run build
Pop-Location
```

Vite proxies `/api` and `/docs` to the API during development and local preview. A deployment should serve the built frontend and API on the same origin via a reverse proxy. Set `LECTURER_AGENT_DATABASE_URL` in the deployment environment. Additional database engines need the matching SQLAlchemy driver and integration tests.

The lecturer overview uses course records and presents the evidence-based Teaching Decision Desk. Appearance preferences are stored per lecturer account. The live API health check verifies the configured database connection. The seeded fictional account uses the shared session API. The student Personal Agent applies each course's Lecture Revision policy, and Learning Analytics shows class-level estimates from students who chose to share.

## Learning Materials

Use **Learning Materials** in the lecturer sidebar or open it from a course or weekly topic. Upload PDF, PPT, PPTX, DOC, or DOCX files up to 20 MB by default. PDFs preview in browsers with an inline PDF viewer. Each supported format has a download action.

Set `LECTURER_AGENT_MATERIAL_MAX_UPLOAD_BYTES` to change the size limit and `LECTURER_AGENT_MATERIAL_STORAGE_DIR` to choose a private storage directory. Keep local uploads in the ignored `.local/materials` directory by default. Associate one storage directory with each database and back up the two together. File validation checks metadata and format structure. Office files are never rendered by the app. Production deployments should configure access and upload rate limits and add malware scanning for untrusted documents.

## Student Management

Open **Students** in the lecturer sidebar or use the **Students** tab on a course. Enroll an existing student by exact email. An enrollment can be removed and restored, with its history retained. Archived courses allow roster and profile reads. Restore the course to make changes.

The development seed adds three fictional student accounts and NET302 enrollments. Rerunning it preserves enrollment removals. The dashboard uses the database for active roster counts. A student profile links to Learning Missions for mission status and to Learning Analytics for class estimates, which never show a student's name.

## Student Learning

Use the shared sign-in with a student account. Active students go to `/student`, where they can review courses and shared materials, submit published missions, and practice with the labeled NET302 demo quiz. See the [Student Learning guide](docs/student-learning.md) for fictional sign-in setup, the browser checks, and the AI and analytics integration status.

## Learning Missions

Open **Learning Missions** in the sidebar or from a course. Save a draft, then publish it explicitly once instructions and a deadline are set. The editor uses your browser’s time zone and stores deadlines in UTC. Archiving retains the mission. Restoring returns it to draft.

The lecturer dashboard shows published missions, upcoming deadlines, and recent mission updates for the selected course. Publication delivers private assignments to enrolled students. Students can submit a written response from their workspace. A published mission shows each enrolled student's status, such as Completed. The lecturer mission API never returns a student's written response or a grade.

## Academic Policies

Open **Academic Policies** or follow the link from a course, mission, or the Teaching Decision Desk. Select a course to view its eight activities. Save an activity’s assistance level and optional explanation and instructions after reviewing the change. Restoring defaults clears that course’s custom settings and records the restore time for affected activities.

Official quizzes, midterms, and finals default to Disabled. A lecturer can confirm a custom configuration, and the MVP’s effective level stays Disabled for those assessments. Activities that need a course selection also resolve to Disabled until configured. The student Personal Agent applies the Lecture Revision level: Full Assistance uses the local model, Guided Hints and Conceptual Guidance give a fixed prompt without the model, and Disabled turns the agent off. Levels for other activities are stored for later integrations.

## Teaching recommendations

The Teaching Decision Desk and **AI Recommendations** use current course records and persist lecturer reviews. Refresh to reconcile changed records. The desk works offline. **Explore with AI** optionally interprets the selected finding through the existing local provider. See [rules, API and verification](docs/teaching-recommendations.md).

## Central Lecturer Agent

Open **Lecturer Agent** and choose a course. Start a private conversation and ask about course records. Select **Search uploaded materials** to include document excerpts. The default provider uses the already-installed local Ollama model `qwen3:4b` without an API key. Set `LECTURER_AGENT_AI_PROVIDER=disabled` for evidence lookup or `mock` for the labeled demo. See [Agent architecture and verification](docs/lecturer-agent.md) for provider setup, extraction limits, and testing.

From the repository root in PowerShell, verify the local runtime with `ollama list` and `Invoke-RestMethod -NoProxy http://127.0.0.1:11434/api/version`. Start the Windows Ollama app or run `ollama serve` with `$env:OLLAMA_HOST = '127.0.0.1:11434'` if nothing is listening. Run `.\start-dev.ps1` after setting your provider. See [Windows setup and troubleshooting](docs/lecturer-agent.md#ollama-on-windows).

See [Contributing](CONTRIBUTING.md) and [Integration contracts](docs/integration-contracts.md).

## Learning Analytics

Open **Learning Analytics** in the sidebar to replay estimated mastery at Week 3, 7 and 12, explore the knowledge map, approve a suggested intervention and see its impact. Load the labelled synthetic demo evidence from `backend` with `uv run --locked --managed-python python -m app.modules.analytics.seed --reset` after the development seed. See [Learning Analytics](docs/learning-analytics.md).

For a full presentation, `prepare-demo.ps1` builds two separate fictional databases under `.local/demo/`: one with the synthetic Week 3/7/12 story, and one clean database for the live student demo. It never touches `.local/data` or `.env`. See the [demo script](docs/demo-script.md).

## Lecturer notifications and settings

The topbar opens the private in-app notification history, appearance controls, and lecturer settings. See the [event catalog, API, delivery limits, and settings](docs/lecturer-workspace.md).
