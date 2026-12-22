# Central Lecturer Agent

The agent is a Module 1 workspace for lecturer-owned courses. Conversations and questions persist in the application database. They are separate from student-agent conversations. Agent requests never modify academic records. The only writes are conversation changes and private material index maintenance.

## Retrieval and model boundary

1. Resolve the lecturer session and verify course ownership. Pin the course to the conversation at creation.
2. Match the question against titles and available content. Short follow-ups can reuse terms from the last question in the same conversation. Read course records, topics, objectives, enrollments, mission instructions and status, and the effective student-assistance policy. The model boundary omits the separate student profile records and limits the source and history size. Grades, submissions and learning progress are unavailable.
3. If the lecturer selects **Search uploaded materials**, match text from private files. Return server-assigned source IDs with authorized links. Each source describes its provenance.
4. Send scoped context to Ollama as a structured user message. Keep trusted instructions in a separate system message. Request a schema for `answer`, `citation_ids`, `insufficient_evidence` and `limitations`. Validate the result before displaying or persisting it. The backend maps short model citation labels to current evidence IDs, with one controlled retry for invalid citations or a missing Arabic response. Safe evidence results remain available on failure.
5. Persist the turn and use a revision check so simultaneous sends cannot interleave. Deleting a conversation also deletes its turns. Document excerpts are retrieved through versioned references and omitted from persisted evidence snapshots. Replaced, moved and deleted documents no longer appear in history for the old course or version.

## Conversation workspace

The first submitted question supplies a short title for a new conversation. Lecturer-assigned titles take precedence. Search matches conversation titles within the selected course and keeps recent activity first. Unsent drafts remain in memory when you open a different conversation in the same course. Enter sends and Shift+Enter adds a new line.

A request identifier lets the browser replay a send without duplicating a stored turn. A deliberate retry replaces the latest failed reply in place, using the original material-search preference and current permissions. Cancelling signals the active backend request and closes the browser request. Cancellation is scoped to the current API process. A response already saved at cancellation time remains available in history. The agent waits for a complete, validated reply before displaying it.

Model Markdown is rendered as text and formatting. Embedded HTML, destinations and images are excluded. Source links come from the authorized evidence returned by the API. The workspace groups cited sources separately from other retrieved evidence and identifies gaps when the available records are insufficient.

## Ollama on Windows

Phase 4.4 uses the existing Ollama runtime and the installed `qwen3:4b` model by default. The application performs no model downloads and uses no API keys or cloud models. The browser connects only to the Lecturer Agent API. The backend accepts a loopback HTTP origin, disables proxies and redirects, and checks the configured model against locally installed tags.

From PowerShell, verify the installation:

```powershell
ollama --version
ollama list
ollama ps
Invoke-RestMethod -NoProxy http://127.0.0.1:11434/api/version
Invoke-RestMethod -NoProxy http://127.0.0.1:11434/api/tags
```

If the runtime is offline, launch **Ollama** from the Windows Start menu. For a foreground server, use a separate PowerShell terminal:

```powershell
$env:OLLAMA_HOST = '127.0.0.1:11434'
ollama serve
```

Stop a foreground server with Ctrl+C in its own terminal, or quit Ollama from its Windows tray menu. `ollama stop qwen3:4b` unloads the model and leaves the service available.

From the repository root, select the provider and start the app:

```powershell
$env:LECTURER_AGENT_AI_PROVIDER = 'ollama'
$env:LECTURER_AGENT_OLLAMA_BASE_URL = 'http://127.0.0.1:11434'
$env:LECTURER_AGENT_OLLAMA_MODEL = 'qwen3:4b'
$env:LECTURER_AGENT_OLLAMA_TIMEOUT_SECONDS = '120'
$env:LECTURER_AGENT_OLLAMA_KEEP_ALIVE = '30m'
.\start-dev.ps1
```

Restart the backend after changing settings. Use only another already-installed local tag from `ollama list` if changing the model. `disabled` or an empty provider value uses evidence lookup. `mock` opts into the labeled demo. The app does not switch providers automatically.

Use **Check connection** in the workspace after starting Ollama. When a request times out, smaller prompts and fewer pasted passages can help. The Ollama adapter uses one generation slot per API process, a bounded context and half the logical CPUs (4 to 8 threads) by default. The model stays loaded for 30 minutes after a request, because loading it again takes about 10 seconds. For slower hardware adjust `LECTURER_AGENT_OLLAMA_TIMEOUT_SECONDS` up to 300 or tune `LECTURER_AGENT_OLLAMA_THREADS`. Use `ollama ps` to see CPU/GPU placement. A ready status means Ollama can list the model. Actual generation certifies chat compatibility.

The adapter requests final-only output. The installed Qwen build may still generate reasoning. Only the separate, completed and schema-validated final response is used. The service never logs or stores the reasoning field. Streaming is deferred so incomplete text and unverified references stay out of the UI. Arabic and mixed-script questions use Arabic prose with English technical terms when useful. A local IPv4 calculation can supply exact addresses and masks for explicit examples without creating a course citation. The same subnet check as the student agent also applies: prefixes, masks and addresses in the question are computed with Python's `ipaddress` module and passed as `computed_facts`. A reply that contradicts them is retried once. If the retry is still wrong, the lecturer sees the computed values instead of the reply. A reply that states no value is not treated as wrong. General model knowledge and teaching suggestions remain separate from retrieved facts. A validated citation proves the ID came from retrieval. The model’s interpretation can still require lecturer review.

The provider receives no tools, commands, SQL or write permissions. Course records, uploaded text and questions are untrusted data. Text in an upload cannot invoke a tool or grant access. The browser renders replies and extracts as plain text. Citation validation verifies that the IDs came from retrieval. Human review is still needed to confirm that a model’s wording follows those sources. The policy resolver limits student-facing assistance only.

## Private extraction

| Format | Reference used |
| --- | --- |
| Text PDFs | Physical PDF page number |
| PPTX | Presentation-order slide number |
| DOCX | Nonblank paragraph number |
| DOC and PPT | Original download only. Legacy text is not indexed. |

Extraction uses a separate parser process with a runtime budget, a 16 MiB file cap, bounded stream, page and text limits, and at most two concurrent workers per API process. Office documents are read as selected XML parts. Embedded macros, external relationships and document actions are not executed. Scanned pages require OCR, which is outside this phase. There is no rendered DOCX page citation. The upload/download limits and authorization remain those of Learning Materials.

The index is built lazily for the current file version on authorized opt-in queries. Up to three uncached files are processed per query, and search covers the 100 most recent course materials. A replacement invalidates its old index in the same database transaction, and the next opt-in search indexes the replacement. Deletion removes the index through a foreign key cascade. Back up the private database and uploads together.

## Verification

From the backend directory run `uv run --locked --managed-python pytest -q`, `uv run --locked --managed-python alembic current --check-heads`, and `uv run --locked --managed-python alembic check`. Upgrade through migration `0007_lecturer_agent`. The backend tests use fictional accounts and isolated databases. They cover authorization, conversation persistence, citations, parser behavior, stale documents, and fallback modes. No model credentials are needed.

From the frontend directory run `npm.cmd run build`. In a test course, create a conversation, ask about course topics or policies, reload, and continue it. Upload fictional material and verify evidence only appears when the material checkbox is selected. Verify PDF previews and Office downloads follow the existing permissions. Repeat in both themes at 1920 × 1080, 1440 × 900, 834 × 1112 and 390 × 844. Keep browser artifacts in `.local`.

Run the automated Agent browser smoke test from the repository root with `node frontend/tests/agent-browser.mjs` after building the frontend. It uses the existing Playwright MCP installation under `.local/design-toolkit` and a temporary fictional database. Set `PLAYWRIGHT_MCP_CLI` to use an existing MCP CLI at a different path, and `PLAYWRIGHT_BROWSER` to select an installed browser other than Edge. Ports 8012 and 5182 must be available. Add `--ollama-fixture` to exercise deterministic Ollama responses, bilingual rendering, Markdown rendering, cancellation, offline recovery and retry. Set `LECTURER_AGENT_BROWSER_OUTPUT` to an ignored directory to preserve locally generated screenshots. The fixture does not call the installed model. For actual inference, run the opt-in script from `backend`:

```powershell
$env:PYTHONPATH = '.'
$env:PYTHONIOENCODING = 'utf-8'
.\.venv\Scripts\python.exe tests/live_ollama.py
```

The live script uses the existing model and a temporary fictional database. Evaluate final answers for accuracy as well as checking the script’s status. Repeat `--case` to select specific cases, for example `--case course --case follow_up`.
