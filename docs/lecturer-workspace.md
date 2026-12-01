# Lecturer notifications and settings

Open Notifications from the topbar bell. The menu shows the latest five entries. Notification History shows all or unread entries, with course and category filters and pages of 12. Opening an unread item marks it read before opening the authorized record. “Mark all as read” applies to the whole account, including items outside the current filters.

## Notification event catalog

| Event | Category | Condition and destination |
| --- | --- | --- |
| High-priority teaching recommendation | Teaching recommendations | A current high-priority finding needs review. Opens the specific recommendation. |
| Recommendation resolved | Teaching recommendations | Course evidence no longer meets a previously tracked finding. Opens its saved review. Resolution transitions are considered for seven days. |
| Published mission deadline approaching | Mission deadlines | The deadline is after the current UTC time and within the next 72 hours, inclusive. Opens the mission. |
| Draft deadline needs review | Mission deadlines | A draft has a deadline within 72 hours or is already overdue. Opens the draft for review. |
| Mission publication | Course activity | A currently published mission has a publication timestamp in the most recent seven days. Opens the mission so the lecturer can verify the course listing. |

Identifiers are stable for the lecturer, course, and event. A changed deadline produces a new event, and a new resolution transition can produce a new alert. A high-priority recommendation alerts once for its stable finding ID. An archived course stops generating notifications and retains its existing history. Generation uses actual records and excludes student names, performance, attendance, grades, submissions, and conversations from notification payloads. Ollama is independent of this feature.

The app refreshes on sign-in, when an active tab regains visibility, when the bell opens, after workspace record changes, and about once a minute while the tab is visible. Disabled categories do not produce entries during refresh. Re-enabling a category makes currently qualifying events eligible on the next refresh. Existing history remains available. Sounds are off by default. When enabled, they play on a visible, previously interacted-with tab if new unread alerts arrive and the browser permits audio. The application has no background delivery while closed, email alerts, or push delivery. Events that become eligible and then stop qualifying between visits may never appear.

## Settings

Profile lets a lecturer update the name on the existing user record. Email and role remain read-only. Light, Dark, and System use a single account preference shared by the Settings page and the topbar. All three notification categories and sounds have independent account preferences. Password changes require the current password and matching confirmation for a different password of 12–128 characters. Successful changes update the existing Argon2id hash, revoke all sessions for the account, and require the lecturer to sign in again.

## API and storage

All routes below use the prefix `/api/v1/lecturer-workspace`. They require a lecturer session. Mutations additionally require `X-CSRF-Token`. Responses use `Cache-Control: no-store`.

| Method | Route | Behavior |
| --- | --- | --- |
| GET | `/notifications` | List owned records ordered newest first. Filters are `unread`, `category`, and `course_id`. Pagination uses `offset` and `limit` (1–50). Returns filtered `total` and account-wide `unread`. |
| GET | `/notifications/unread-count` | Return the current account-wide unread count. |
| POST | `/notifications/refresh` | Reconcile actual records for active owned courses and return the unread count. |
| PATCH | `/notifications/{notification_id}/read` | Mark a single owned notification as read and return unread count. |
| POST | `/notifications/read-all` | Mark all owned notifications as read and return unread count. Send an empty JSON object or a UTC-aware `before` timestamp to limit the operation. |
| GET, PATCH | `/preferences` | Retrieve or partially update `appearance`, `recommendations`, `mission_deadlines`, `course_activity`, and `sounds`. |
| GET, PATCH | `/profile` | Retrieve the shared identity view or update `display_name` only. |
| POST | `/password` | Check `current_password`, `new_password`, and `confirmation`, then rotate the hash and revoke sessions. Returns HTTP 204. |

Alembic revision `0009_lecturer_workspace` adds `lecturer_preferences` and `lecturer_notifications`. Notifications use a composite foreign key for course and lecturer ownership, a stable primary key for deduplication, and indexes for history and unread counts. Downgrading to revision 0008 removes the two new tables and their data. The user, course, mission, and recommendation tables are preserved.

The fixture browser suite runs with local AI disabled and its own disposable database. From `frontend`, run `npm run build` then `node tests/agent-browser.mjs --notifications`. Use `LECTURER_AGENT_BROWSER_OUTPUT=.local/phase-4.6` to store captures under the ignored project directory.
