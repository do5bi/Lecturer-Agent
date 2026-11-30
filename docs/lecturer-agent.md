# Central Lecturer Agent

The agent is a Module 1 workspace for lecturer-owned courses. Conversations and questions persist in the application database. They are separate from student-agent conversations. Agent requests never modify academic records. The only writes are conversation changes and private material index maintenance.

## Retrieval and model boundary

1. Resolve the lecturer session and verify course ownership. Pin the course to the conversation at creation.
2. Match the question against titles and available content. Short follow-ups can reuse terms from the last question in the same conversation. Read course records, topics, objectives, enrollments, mission instructions and status, and the effective student-assistance policy. The model boundary omits the separate student profile records. Grades, submissions and learning progress are unavailable.
3. If the lecturer selects **Search uploaded materials**, match text from private files. Return server-assigned source IDs with authorized links. Each source describes its provenance.
4. In evidence mode, show the retrieved records and missing information. The provider interface accepts separate model instructions and structured question, history and evidence data. The mock provider is explicitly labeled. A model response must return current source IDs and valid provenance before being presented. Invalid outputs and timeouts return the evidence with a safe message.
5. Persist the turn and use a revision check so simultaneous sends cannot interleave. Deleting a conversation also deletes its turns. Document excerpts are retrieved through versioned references and omitted from persisted evidence snapshots. Replaced, moved and deleted documents no longer appear in history for the old course or version.

No external provider ships in this phase. Set `LECTURER_AGENT_AI_PROVIDER=disabled` (or leave it empty) for local evidence lookup. `mock` opts into the labeled development adapter. An approved real integration must implement `LecturerAgentProvider`, register it through `create_app`, read its model and credentials from the environment, and pass the data handling and privacy review before sending any course data. No billing setup, credentials, telemetry or network calls are needed today.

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

Run the automated Agent browser smoke test from the repository root with `node frontend/tests/agent-browser.mjs` after building the frontend. It uses the existing Playwright MCP installation under `.local/design-toolkit` and a temporary fictional database. Set `PLAYWRIGHT_MCP_CLI` to use an existing MCP CLI at a different path, and `PLAYWRIGHT_BROWSER` to select an installed browser other than Edge. Ports 8012 and 5182 must be available.
