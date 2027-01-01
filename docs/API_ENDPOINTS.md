# Bot-Facing API Endpoints

All endpoints are under the `/api` prefix and require a bearer token unless noted.

## Authentication

Set the `Authorization` header on every request:

```
Authorization: Bearer <token>
```

Three token types exist (configured via env vars):

| Env var | Scope | Use |
|---------|-------|-----|
| `WEB_APP_API_TOKEN` | read + write | Legacy all-in-one token |
| `WEB_APP_API_READ_TOKEN` | read | Bot read operations |
| `WEB_APP_API_WRITE_TOKEN` | read + write | Bot write operations |

Unauthorized → `401`. Wrong scope → `403`.

## Replay Protection (write endpoints)

Optionally enabled via `BOT_API_REPLAY_PROTECTION_ENABLED=true`. When enabled, write
requests must include:

| Header | Format | Notes |
|--------|--------|-------|
| `X-Request-Timestamp` | Unix seconds | Must be within ±`BOT_API_REPLAY_WINDOW_SECONDS` (default 300) of server time |
| `X-Request-Nonce` | Unique string ≤128 chars | Rejected if seen before within TTL window |

Replay detected → `409`.

## Common requester query params (read endpoints)

| Param | Required | Description |
|-------|----------|-------------|
| `requesterDiscordId` | Yes | Discord snowflake of the requesting user |
| `requesterDiscordName` | No | Display name (for audit log) |
| `testMode` | No | `true` to impersonate another user (staff only) |
| `testAsDiscordId` | No | Discord ID to impersonate when `testMode=true` |

## Common requester body fields (write endpoints)

Same fields as above but in the JSON body.

## JSON bodies and lone surrogates (every write endpoint)

- **Body must be a JSON object.** Every write endpoint that reads a JSON body
  answers a body that is valid JSON but not an object (`[1]`, `7`, `true`,
  `"text"`, `[]`, `0`, `false`) with `400 {"error": "Request body must be a JSON
  object", "code": "invalid_body"}`. A missing, empty, unparseable or `null`
  body is still treated as `{}`, so the route's own required-field error answers
  as before. Exception: `POST /api/bot-log` takes an array, and keeps its own
  `expected a JSON array` 400 for anything else.
- **Lone UTF-16 surrogates.** JSON allows `"\ud800"` but the string cannot be
  stored. Routes that store text from the body either **refuse** it with `400
  {"code": "unencodable_text"}` before any write (each route's entry says so), or,
  where the call is itself a record of what happened and refusing would lose that
  record, **scrub** it: the lone surrogate becomes U+FFFD (`\ufffd`) and the call
  succeeds. The scrubbing routes are `POST /api/bot-log`,
  `POST /api/wiki-sync-ack`, `POST /api/retirement-automation/{id}/discord-failed`,
  and the display names on `POST /api/discord-activity/record`,
  `POST /api/discord-member-events/record` and `POST /api/staff/sync`.
- **Audit log.** Successful writes to character status, staff sync, wiki
  pages, boons, scene requests, rumors and contact threads add a log-only audit
  entry in the same commit. Refused, no-op and 409 requests add none, and a wiki
  page entry never holds the page text. Telemetry and bookkeeping routes do not
  audit.
- On replay-protected routes, a refused request still uses up its nonce; send a fresh one when retrying. Routes marked replay-exempt (for example `PUT /api/character/{name}/status`) have no nonce to spend.

---

## Database unavailable (any endpoint)

When Turso can't be reached (a timeout, a dropped connection, or a 502/503/504
from its edge), any endpoint that touches the database answers:

```
HTTP 503
Retry-After: 30
{"ok": false, "error": "db_unavailable"}
```

A 503 means nothing was committed, so it is safe to retry on the next poll. It
is only returned when the failed request was a read, a statement inside a
transaction that never committed, or a request that never reached Turso.

A write or `COMMIT` that reached Turso and then lost its answer may have been
applied, so it stays a 500 and still alerts: retrying a non-idempotent write
(for example `/api/discord-activity/record`, which adds counts) can apply it
twice. Errors where Turso answered and rejected the SQL are also still 500s.

Read queries outside a transaction are retried once on a dropped connection
before any of this; timeouts and writes are not retried. See
`apps/web/app/db_errors.py` and `apps/web/app/turso_http.py`.

### Transactions on Turso

**Status: not yet tested against real Turso.** The behaviour below has been
exercised only against a fake that models Turso's baton and transaction rules on
SQLite (`apps/web/tests/fake_turso.py`). A test against the dev database is
pending the owner's approval.

The adapter mirrors stdlib `sqlite3`: the first `INSERT`/`UPDATE`/`DELETE`/`REPLACE`
outside a transaction sends `BEGIN IMMEDIATE` and the write together as one
Hrana `batch` request (the write is conditioned on `BEGIN` succeeding), and every
later statement, reads included, rides that transaction until the request's
`commit()` or `rollback()`. So a route that fails after its first write saves
none of its writes. Plain `SELECT`s before the first write, and DDL and
`PRAGMA`, still autocommit.

What counts as a write is decided from the statement's first keyword after any
leading comments: anything not on a short list of reads, DDL and transaction
control opens a transaction and is never retried. That deliberately includes
`WITH ...` statements, whether they prefix a read or a write: telling them apart
means parsing the CTE list, and a wrong guess would send a write down the
retryable read path, where a lost answer applies it twice. A `WITH ... SELECT`
therefore opens a transaction and costs one extra round trip, at commit.

Costs and limits to know:

- **The write lock is held for the rest of the request.** `BEGIN IMMEDIATE` takes
  it at the first write, so concurrent writers wait for each other until the
  request commits. Keep write requests short.
- **Idle expiry.** Turso drops a transaction's connection (baton) after about 10
  seconds without a request. A route that writes, then waits longer than that
  (for example on a Google Sheets call) before its commit loses the transaction:
  the next statement or the commit raises `TursoTransactionLostError` and nothing
  from the transaction is saved. It is an ordinary unhandled error, not a 503: it
  is logged to the error log, and Discord is alerted only from the fifth
  occurrence of the same exception on the same route
  (`discord_alert.ESCALATION_THRESHOLD`). Do slow external calls before the first
  write or after the commit.
- **Ending a transaction is matched exactly.** While a transaction is open, only
  a statement that is exactly `COMMIT`, `END` or `ROLLBACK`, optionally with
  `TRANSACTION` and a trailing `;`, in any case, ends it and closes the stream.
  Everything else, including `ROLLBACK TO ...` in any spelling and any statement
  with comments or unusual whitespace, runs inside the transaction. A plain
  `ROLLBACK` written with comments is therefore not recognised: the stream stays
  open and the next commit fails with "COMMIT failed" rather than reporting a save
  that did not happen. SQLAlchemy and Alembic end transactions through
  `commit()`/`rollback()`, which send the exact statements.
- **A `SAVEPOINT` as the first statement.** Savepoints work inside a transaction
  (SQLAlchemy's `begin_nested()` flushes pending writes first, which opens one).
  With nothing written yet, the `SAVEPOINT` goes out on a stream that closes
  straight away, and a later `RELEASE` or `ROLLBACK TO` fails with "no such
  savepoint". No application code uses savepoints today.
- **Unhandled exceptions roll back.** The app's unhandled-exception handler
  (`app/__init__.py`) now rolls the failed request's session back before it logs
  the error, so the log write cannot commit the failed request's partial writes.
  If that rollback itself fails, no error-log row is written for that failure
  (the Discord alert path still runs, but counts only rows that were saved).

## GET /api/health

No authentication required. Liveness check.

**Response 200:**
```json
{ "ok": true }
```

---

## POST /api/bot-heartbeat

**Scope:** write | **Rate limit:** 120/min | **Replay protection:** exempt

Called by the bot on startup and then on its heartbeat loop interval (default every 120 seconds, configurable with bot env `BOT_HEARTBEAT_INTERVAL_MS`) to record a liveness timestamp.
The web app stores the timestamp in `AppSetting` under key `BOT_LAST_HEARTBEAT`.
Optional live-state fields in the POST body are also persisted for Settings UI status cards (for example, `wikiSyncCapable` stores to `BOT_LIVE_WIKI_SYNC_CAPABLE`).

**Response 200:**
```json
{ "ok": true }
```

---

## GET /api/bot-heartbeat

**Scope:** read | **Rate limit:** 60/min

Returns the time of the last bot heartbeat and its age in seconds.

**Response 200:**
```json
{
  "last_heartbeat": "2026-03-16T22:11:52.000000+00:00",
  "age_seconds": 47
}
```

`last_heartbeat` and `age_seconds` are `null` if no heartbeat has been received yet.

---

## GET /api/bot-config

**Scope:** read | **Rate limit:** 10/min

Returns stored overrides for bot feature flags, tuning, and channel IDs. The bot's `configSyncWorker` polls this endpoint to pick up runtime flag changes without restarting (default every 120 seconds, configurable with bot env `CONFIG_SYNC_INTERVAL_MS`).

**Response 200:**
```json
{
  "reviewNotifierEnabled": true,
  "submissionNotifierEnabled": false,
  "autoPeriodCreatorEnabled": false,
  "autoPeriodCloserEnabled": false,
  "claimReminderEnabled": true,
  "passageOfTimeEnabled": false,
  "huntConsequenceEnabled": false,
  "restartRequested": false,
  "passageOfTimeIntervalMs": 300000,
  "reviewNotifierIntervalMs": 120000,
  "submissionNotifierIntervalMs": 120000,
  "claimReminderIntervalMs": 900000,
  "announcementsChannelId": "123456789012345678",
  "cubbyArchiveForumId": "234567890123456789"
}
```

Fields without a database override return `null`. `cubbyArchiveForumId` is a single Discord forum channel ID for `/lasombra retired-prune`. The bot falls back to `CUBBY_ARCHIVE_FORUM_ID` when the field is `null`.

---

## POST /api/bot-restart-ack

**Scope:** write | **Rate limit:** 10/min | **Replay protection:** exempt

Bot shutdown handshake endpoint. Called just before bot process exit when
`restartRequested=true` is seen from `/api/bot-config`.

**Response 200:**
```json
{ "ok": true }
```

---

## POST /api/wiki-sync-ack

**Scope:** write | **Rate limit:** 30/min | **Replay protection:** exempt

Bot status callback for wiki sync runs.

**Body:**
```json
{
  "status": "running",
  "source": "manual",
  "runId": "run-manual-1"
}
```

| Field | Required | Values | Notes |
|-------|----------|--------|-------|
| `status` | Yes | `running`, `success`, `error` | Current sync lifecycle state |
| `source` | No | `manual`, `scheduled` | Defaults to `manual` when omitted |
| `runId` | No | string (<=64 chars) | Correlation ID for one sync run lifecycle |
| `error` | When `status=error` | string | Human-readable error summary |

Behavior notes:
- `status=running` with `source=manual` clears `BOT_WIKI_SYNC_REQUESTED`.
- `status=running` with `source=scheduled` **does not** clear `BOT_WIKI_SYNC_REQUESTED` (prevents scheduled runs from consuming staff-queued manual runs).
- Web stores `BOT_WIKI_SYNC_SOURCE` for UI/operator context.
- Each ack appends a row to `notion_sync_events` (bounded history) including `runId` when provided.
- A lone UTF-16 surrogate in `error` or `warnings` is replaced with U+FFFD rather than refused, so a failure report is always recorded.

**Response 200:**
```json
{ "ok": true, "retirementJobsSynced": 2 }
```

---

## POST /api/bot-log

**Scope:** write | **Rate limit:** 120/min | **Replay protection:** exempt

Bot log forwarder endpoint. Accepts an array of bot log entries and persists
warn/error records to the web DB (`app_log_entries`) for review in the admin UI.

**Body:**
```json
[
  {
    "ts": "2026-04-17T03:00:00.000000+00:00",
    "level": "warn",
    "event": "wiki_sync_scheduled_failed",
    "error": "timeout contacting web wiki API"
  }
]
```

A lone UTF-16 surrogate in any entry is replaced with U+FFFD and the entry is stored; the batch is not refused, so the error being reported is not lost. The replacement is the same on a resend, so `entryId` dedupe still works.

**Response 200:**
```json
{ "ok": true }
```

**Response 400:** Body is not a JSON array.

---

## GET /api/meta/active-roster

**Scope:** read | **Rate limit:** 60/min

Returns all active characters sorted alphabetically.

**Query params:**

| Param | Description |
|-------|-------------|
| `includeDiscordIds=1` | Return objects with `name` and `discordId` instead of plain strings. Used by the staff broadcast command for player @mention autocomplete. |

**Response 200 (default):**
```json
{
  "characters": ["Alice", "Bob", "Carol"]
}
```

**Response 200 (`includeDiscordIds=1`):**
```json
{
  "characters": [
    { "name": "Alice", "discordId": "123456789012345678" },
    { "name": "Bob", "discordId": null },
    { "name": "Carol", "discordId": "987654321098765432" }
  ]
}
```

---

## GET /api/calendar/state

**Scope:** read | **Rate limit:** 60/min

Server Time (#501) for the bot: whether the web app's generated schedule is in
charge, which IC night it is, and the transitions to announce in the window
`(after, until]`.

**Query params:**
- `after`, `until`: ISO-8601 instants **with a UTC offset** (`2027-01-04T18:00:00Z`).
  `until` defaults to now and `after` to ten minutes before `until`. `after` must be
  earlier than `until`. A window longer than seven days is cut to the seven days
  ending at `until`, and the response has `clamped: true`.

**Response 200:**
```json
{
  "scheduleActive": true,
  "cutoverAt": "2027-01-04T12:00:00-06:00",
  "restart": true,
  "nightKey": "2027-01-04",
  "nightKeyUntil": "2027-01-18T12:00:00-06:00",
  "current": {"kind": "night", "label": "Night 1", "nightNumber": 1, "phase": "active",
              "startsAt": "...", "endsAt": "...", "untilAt": "..."},
  "transitions": [
    {"kind": "session_start", "at": "2027-01-04T12:00:00-06:00", "nightNumber": 1,
     "sessionInStory": 1, "sessionsPerStory": 6, "storyInChronicle": 1, "storiesPerChronicle": 4,
     "sessionEndsAt": "2027-01-17T12:00:00-06:00", "sunriseForNight": null}
  ],
  "clamped": false
}
```

- `cutoverAt` is `null` while no cutover is set in `packages/rules/server_calendar.json`
  (it ships set to 2027-01-04).
- `restart` is true when the game starts over at the cutover. The bot then posts
  nothing on its `PASSAGE_*` cadence before the cutover.
- `current` is the entry whose window holds `until`, or `null` if none does.
- `nightKey` is the start date of the latest night that has begun (it stays the
  same through that night's daytime and any downtime after it), or `null` before
  the first night.
- `nightKeyUntil` is when the next night opens (`null` if none is known). The bot
  treats `nightKey` as unknown from then until it asks again.
  `scheduleActive` is true once `until` is at or after the cutover.
- `phase` is `active` (the session is running), `daytime` (from the second Sunday
  noon to Monday noon) or `downtime`.
- Transitions come only from the generated schedule:
  - `session_start` (Monday noon). `sunriseForNight` is the night whose open scenes
    now face sunrise, or `null` after a downtime or for the first night.
  - `session_end` (the second Sunday noon), with `daytimeUntil` and `nextIsDowntime`.
  - `downtime_start` (Monday noon), with `endsAt`, `chronicleEnds` and `sunriseForNight`.

**400:** `after` or `until` is not an ISO instant with an offset, or `after` is not
earlier than `until`.

---

## GET /api/meta/claim-context

**Scope:** read | **Rate limit:** 60/min

Returns active characters and open play periods for the requesting user.
Staff see all active characters; players see only their own.

**Query params:** common requester params

**Response 200:**
```json
{
  "activeCharacters": ["Alice", "Bob"],
  "openPeriods": ["Night 77 - 3/1 - 3/15"],
  "currentNight": "Night 77 - 3/1 - 3/15"
}
```

`currentNight` is `null` if no period is open.

---

## GET /api/meta/claim-reminder-targets

**Scope:** read | **Rate limit:** 20/min

Returns players who have not yet submitted an XP claim for the current open period.
Used by the bot to post claim reminders in character cubby channels.

No requester params needed.

**Response 200:**
```json
{
  "currentNight": "Night 77 - 3/1 - 3/15",
  "targets": [
    { "discordId": "111111111111111111", "characterName": "Bob" }
  ]
}
```

`targets` is empty and `currentNight` is `null` if no period is open.

---

## GET /api/characters/{name}/summary

**Scope:** read | **Rate limit:** 60/min

Returns XP totals for a character. Players can only access their own characters;
staff can access any.

**Path params:** `name` — character name (case-insensitive)

**Query params:** common requester params plus:

| Param | Type | Default | Description |
|-------|------|---------|-------------|
| `include_history` | `1`/omitted | omitted | Include `recentClaims` and `recentSpends` arrays (up to 10 each, approved only). |

**Response 200:**
```json
{
  "characterName": "Alice",
  "earnedXp": 12,
  "totalXp": 22,
  "totalSpends": 8,
  "availableXp": 14
}
```

**Response 404:** Character not found or not accessible to requester.

---

## GET /api/backgrounds/status

**Scope:** read | **Rate limit:** 60/min

Returns all tracked backgrounds and their blanking state for a character. Players can only access their own characters; staff can access any.

**Query params:** common requester params plus:

| Param | Type | Required | Description |
|-------|------|----------|-------------|
| `characterName` | string | Yes | Character name (case-insensitive) |

**Response 200:**
```json
{
  "characterName": "Alice",
  "currentNight": "Night 42",
  "currentNightNumber": 42,
  "backgrounds": [
    {
      "id": 1,
      "background_name": "Herd",
      "dots_total": 3,
      "dots_blanked": 1,
      "dots_available": 2,
      "blanked": true,
      "blanked_at_night_number": 41,
      "release_night_number": 42,
      "blanks": [
        { "dots": 1, "blanked_at_night_number": 41, "release_night_number": 42 }
      ],
      "updated_at": "20260421 18:00:00",
      "updated_by": "bot:StaffMember"
    }
  ]
}
```

`currentNight`/`currentNightNumber` are `null` if no open play period exists.

Each blank is tracked separately and returns on its own night. `blanks` lists every outstanding one, earliest release first. `dots_blanked` is their total, and `release_night_number` / `blanked_at_night_number` describe the earliest-releasing one ("when do dots next come back"), not every blank. The bot's schema does not read `blanks` (zod strips unknown keys); see `apps/bot/src/services/adapter.ts`.

**Response 400:** `characterName` missing. **Response 403:** Requester cannot access this character. **Response 404:** Character not found.

---

## POST /api/backgrounds/blank

**Scope:** write | **Rate limit:** 30/min | **Replay protection:** required

Blanks one or more dots of a tracked background for a character (e.g. hunting consequence). Records a new blank against the current open night, returning on the first night after the next downtime (`game_calendar.next_night_after_downtime`). Blanks already outstanding keep their own nights. Refused if this blank plus every outstanding one would exceed the rating; the bound is enforced inside the insert, so two simultaneous requests cannot both take the last dot. Requires an active open play period.

**Body:**
```json
{
  "characterName": "Alice",
  "backgroundName": "Herd",
  "dots": 1,
  "requesterDiscordId": "123456789",
  "requesterDiscordName": "StaffMember"
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `characterName` | string | Yes | Character name (case-insensitive) |
| `backgroundName` | string | Yes | Background name as it appears in the tracker |
| `dots` | int | No (default 1) | Number of dots to blank (must be > 0) |

**Response 200:**
```json
{
  "ok": true,
  "currentNight": "Night 42",
  "result": {
    "character_name": "Alice",
    "background_name": "Herd",
    "dots_blanked_now": 1,
    "dots_total": 3,
    "dots_blanked_total": 1,
    "dots_available": 2,
    "release_night_number": 43,
    "next_release_night_number": 43,
    "outstanding_lots": 1
  }
}
```

`release_night_number` is when *this* blank returns. `next_release_night_number` is the earliest return across every outstanding blank on the background, this one included, and `outstanding_lots` counts them.

**Response 400:** Missing/invalid fields, or background not tracked for this character. A lone UTF-16 surrogate in any field also returns 400 with `code: "unencodable_text"` and nothing is stored. **Response 403:** Requester cannot access this character. **Response 404:** Character not found. **Response 409:** No active open night found.

---

## POST /api/backgrounds/release-due

**Scope:** write | **Rate limit:** 30/min | **Replay protection:** required

Releases each outstanding blank whose `release_night_number` is ≤ the current open night number **and** whose releasing night has started on the game calendar (`game_calendar.night_has_started`). Staff often open a period days before its night begins, so the period condition alone would release early. A releasing night the calendar does not list is held, not released; staff can see those at `/roster/blanks`. Polled by the bot's `BackgroundBlankReleaseService` every two minutes, which tells each player in their cubby that the dots can be used now. Released blanks are kept with a `released_at` timestamp. `released` has one entry per background: two blanks returning in the same pass are added together into one entry. No body required.

If no open play period exists, returns `ok: true` with an empty `released` array.

**Response 200:**
```json
{
  "ok": true,
  "currentNight": "Night 43",
  "released": [
    {
      "character_name": "Alice",
      "background_name": "Herd",
      "dots_released": 1,
      "player_discord": "111222333444555666"
    }
  ]
}
```

---

## GET /api/submission-events

**Scope:** read | **Rate limit:** 30/min

Returns pending claims and spends submitted since a given timestamp.
Used by the bot's SubmissionNotifier to post alerts to a staff channel when new submissions arrive.

**Query params:**

| Param | Type | Default | Description |
|-------|------|---------|-------------|
| `sinceEpoch` | int | 0 | Unix timestamp; return events submitted at or after this time |
| `sinceEventKey` | string | — | Cursor from last page |
| `limit` | int | 100 | Max events per response (1–500) |

**Response 200:**
```json
{
  "events": [
    {
      "eventKey": "claim:42:pending:1741200000",
      "kind": "claim",
      "rowIndex": 42,
      "characterName": "Alice",
      "playerDiscordId": "111111111111111111",
      "submittedAt": "20260301 14:00:00",
      "submittedAtEpoch": 1741200000,
      "playPeriod": "Night 77 - 3/1 - 3/15",
      "requestedXp": 3
    },
    {
      "eventKey": "spend:22:pending:1741203600",
      "kind": "spend",
      "rowIndex": 22,
      "characterName": "Alice",
      "playerDiscordId": "111111111111111111",
      "submittedAt": "20260301 15:00:00",
      "submittedAtEpoch": 1741203600,
      "spendCategory": "Merit/Background",
      "traitName": "Status",
      "currentDots": 2,
      "newDots": 3,
      "requestedCost": 3
    }
  ],
  "hasMore": false
}
```

Only pending items are returned. Once a claim or spend is reviewed (approved/denied), it no longer appears here.

---

## GET /api/review-events

**Scope:** read | **Rate limit:** 30/min

Returns approved and denied claims and spends since a given timestamp.
Used by the bot to poll for completed reviews and send player notifications.

**Query params:**

| Param | Type | Default | Description |
|-------|------|---------|-------------|
| `sinceEpoch` | int | 0 | Unix timestamp; return events reviewed at or after this time |
| `sinceEventKey` | string | — | Cursor from last page; skip events ≤ this key at the same epoch |
| `limit` | int | 100 | Max events per response (1–500) |

**Response 200:**
```json
{
  "events": [
    {
      "eventKey": "claim:42:approved:1741200000",
      "kind": "claim",
      "rowIndex": 42,
      "characterName": "Alice",
      "playerDiscordId": "111111111111111111",
      "status": "approved",
      "reviewedBy": "Storyteller",
      "reviewDate": "20260301 14:00:00",
      "reviewedAtEpoch": 1741200000,
      "staffNotes": "Nice RP.",
      "playPeriod": "Night 77 - 3/1 - 3/15",
      "requestedXp": 3,
      "approvedXp": 2
    },
    {
      "eventKey": "spend:22:approved:1741203600",
      "kind": "spend",
      "rowIndex": 22,
      "characterName": "Alice",
      "playerDiscordId": "111111111111111111",
      "status": "approved",
      "reviewedBy": "Storyteller",
      "reviewDate": "20260301 15:00:00",
      "reviewedAtEpoch": 1741203600,
      "staffNotes": "",
      "spendCategory": "Merit/Background",
      "traitName": "Status",
      "currentDots": 2,
      "newDots": 3,
      "requestedCost": 3,
      "verifiedCost": 3
    }
  ],
  "hasMore": false
}
```

`hasMore: true` means more events exist; re-request with the last `eventKey` as `sinceEventKey`.

**Pagination pattern:**
```
GET /api/review-events?sinceEpoch=0&limit=100
  → hasMore: true, last eventKey: "claim:99:approved:1741200000"
GET /api/review-events?sinceEpoch=1741200000&sinceEventKey=claim:99:approved:1741200000&limit=100
  → hasMore: false
```

---

## POST /api/periods/auto-create

**Scope:** write | **Rate limit:** 10/min | **Replay protection required**

Creates the next play period if one is due, based on server configuration.
Returns `created: false` (not an error) if creation is disabled or not yet due.

**Body:** empty / no body required

**Response 201** (period created):
```json
{
  "created": true,
  "reason": "created",
  "periodLabel": "Night 7 - 4/5 - 4/19",
  "nightNumber": 7
}
```

**Response 200** (no period needed):
```json
{
  "created": false,
  "reason": "not_due_yet"
}
```

Returns `created: false, reason: "disabled"` if `AUTO_CREATE_PERIODS_ENABLED` is not `true`.

While a Server Time cutover is set (`packages/rules/server_calendar.json`), the
next period's night and dates come from the calendar: the night after the
highest-numbered period starting on or after the cutover (or `first_night` if
none), from its start date to the date the next night or downtime begins.
"Due" is `AUTO_CREATE_PERIODS_OPEN_LEAD_DAYS` before the night's start, in
Central dates. Other `reason` values: `not_due_yet`, `next_already_exists`,
`night_not_in_calendar`, `label_taken_run_archive` (an old period already has
the label; run the archive), and, with no cutover, `no_periods` and
`invalid_latest_dates`.

---

## POST /api/periods/auto-close

**Scope:** write | **Rate limit:** 10/min | **Replay protection required**

With a Server Time cutover set, closes submissions for the oldest open period that starts on or after the cutover and whose `end_date` has passed (from the day after it, in Central dates), one period per call; the old game's periods are ignored. Without a cutover, closes the most recent open period once its `end_date` has passed. Returns the list of players who had not submitted a claim, so the bot can send close notifications.

Returns `closed: false` (not an error) if close is disabled or not yet due.

**Body:** empty / no body required

**Response 200** (period closed):
```json
{
  "closed": true,
  "reason": "closed",
  "periodLabel": "Night 77 - 3/1 - 3/15",
  "nightNumber": 77,
  "reminderTargets": [
    { "discordId": "111111111111111111", "characterName": "Bob" }
  ]
}
```

**Response 200** (no action needed):
```json
{
  "closed": false,
  "reason": "not_due_yet"
}
```

Returns `closed: false, reason: "disabled"` unless the Auto-Close Periods toggle in Settings (the database setting `AUTO_CLOSE_PERIODS_ENABLED`) is on. There is no environment variable for it.

---

## POST /api/claims

**Scope:** write | **Rate limit:** 20/min | **Replay protection required**

Submits an XP claim on behalf of a player character.

**Body:**
```json
{
  "requesterDiscordId": "111111111111111111",
  "requesterDiscordName": "PlayerName",
  "characterName": "Alice",
  "playPeriod": "Night 77 - 3/1 - 3/15",
  "categories": {
    "posted_once": "https://discord.com/...",
    "scene_with_another": "https://discord.com/...",
    "wildcard": "https://discord.com/...",
    "wildcard_reason": "Attended a Conclave",
    "wildcard_amount": "2"
  }
}
```

**Category keys:**

| Key | Value | Notes |
|-----|-------|-------|
| `posted_once` | Discord post URL | 1 XP |
| `hunting_awakening` | Discord post URL | 1 XP |
| `scene_with_another` | Discord post URL | 1 XP |
| `conflict` | Discord post URL | 1 XP |
| `combat` | Discord post URL | 1 XP |
| `unmitigated_stain` | Discord post URL | 1 XP |
| `wildcard` | Discord post URL | Amount from `wildcard_amount` |
| `wildcard_reason` | String ≤500 chars | Optional API field; player portal requires it when wildcard is used |
| `wildcard_amount` | Integer string 1–10 | Optional API field; defaults to `1` if omitted/invalid |

**Response 201:**
```json
{ "ok": true, "message": "Claim submitted" }
```

**Response 400:** Validation error (character inactive, period closed, duplicate claim, etc.). A lone UTF-16 surrogate anywhere in the body also returns 400 with `code: "unencodable_text"` and nothing is stored.

---

## POST /api/spends

**Scope:** write | **Rate limit:** 20/min | **Replay protection required**

Submits an XP spend request on behalf of a player character.

**Body:**
```json
{
  "requesterDiscordId": "111111111111111111",
  "requesterDiscordName": "PlayerName",
  "characterName": "Alice",
  "spendCategory": "Merit/Background",
  "traitName": "Status",
  "currentDots": 2,
  "newDots": 3,
  "isInClan": false,
  "justification": "IC reason for the purchase."
}
```

**Spend categories** are defined in `packages/api-contract/spend_categories.json`.

**Dot ratings:** `currentDots` and `newDots` must be 0–10.

**Ingrained Discipline power (#530):** the `spendCategory`
`Ingrained Discipline power` is accepted only for a character whose approved
sheet holds exactly one Ingrained Discipline flaw naming a Discipline. Send
that Discipline as `traitName`, the power's name as `powerName` and its level
as `newDots` (1–3); `currentDots` is ignored and stored as 0. The cost is
`newDots` × 5. The power must exist in that Discipline at that level, the
levels bought and pending must total 3 or less, and the character must not
hold it already, otherwise the response is 400 with the reason in `error`.
Staff approval re-checks all of this before charging XP.

**Refused with 400 and the reason in `error`:** a loresheet dot the approved
sheet already holds, and Beautiful or Stunning at other dots than they have.
Beautiful is 0 to 2. Stunning is 0 to 4, or 2 to 4 (6 XP) for a character with
Beautiful, which it replaces.

**Response 201:**
```json
{
  "ok": true,
  "message": "Spend request submitted",
  "xpCost": 6
}
```

`xpCost` is calculated from category + dot transition using shared XP rules.

**Response 400:** Validation error (character not found, inactive, invalid category/dots, etc.). A lone UTF-16 surrogate in any field also returns 400 with `code: "unencodable_text"`, and nothing is stored.

---

## GET /api/reminder-prefs

**Scope:** read

Returns persisted claim-reminder preferences keyed by Discord user ID.

**Response 200:**
```json
{
  "preferences": {
    "111111111111111111": {
      "optOut": false,
      "snoozeUntilEpoch": 0
    }
  }
}
```

---

## PUT /api/reminder-prefs/{discord_id}

**Scope:** write

Upserts claim-reminder preference state for one Discord user.

**Path params:** `discord_id` — numeric Discord ID

**Body:**
```json
{
  "optOut": true,
  "snoozeUntilEpoch": 0
}
```

**Response 200:**
```json
{ "ok": true }
```

---

## POST /api/wiki/page

**Scope:** write | **Rate limit:** 120/min | **Replay protection:** exempt

Creates or updates a wiki page record. Used by the sync script.

**Body (minimum):**
```json
{
  "slug": "hara-s-club",
  "title": "Hara's Club"
}
```

Optional fields:
- `body_markdown`
- `category`
- `cover_image_url` (Discord CDN URLs are mirrored to GCS when configured)
- `published` (boolean)
- `source`
- `updated_by`

`null` for `body_markdown`, `category`, `cover_image_url` or `source` means the empty string, on create and on update alike (the column default). On update that clears the field; an absent key leaves it as it is. A `null` `source` on create is `''`, not the `api-sync` that an absent `source` gets. A `null` `updated_by` is treated as absent (`api-sync`). Because null is normalised before the comparison, repeating a request that contains nulls is a no-op.

**Response 201 (created):**
```json
{ "status": "created", "slug": "hara-s-club" }
```

**Response 200 (updated):**
```json
{ "status": "updated", "slug": "hara-s-club" }
```

**Response 423 (sync-locked):**
```json
{
  "status": "locked",
  "slug": "hara-s-club",
  "error": "wiki page is sync-locked"
}
```

An upsert that matches what is stored changes nothing: no audit entry, and `updated_by` and `updated_at` are left alone. A page that is created, or whose title, body, category, cover, status or source changes, gets one log-only audit entry (`bot_wiki_page_create` or `bot_wiki_page_update`) in the same commit. It names the slug, source, changed fields and previous `updated_by`, never the body text.

**Response 400:** `slug` or `title` missing. `slug`, `title`, `body_markdown`, `category`, `cover_image_url`, `source` and `updated_by` must each be a string (or `null`/absent); a number, boolean, list or object returns `{"error": "<field> must be a string", "code": "invalid_field"}` before anything is written or audited. (Earlier versions stored such values as text.) A lone UTF-16 surrogate in any field (for example `body_markdown: "bad\ud800"`) also returns 400 with `code: "unencodable_text"`, checked before the page is looked up or written, so nothing is stored.

---

## DELETE /api/wiki/page/{slug}

**Scope:** write | **Rate limit:** 120/min | **Replay protection:** exempt

Deletes a wiki page by slug.

**Response 200:**
```json
{ "status": "deleted", "slug": "hara-s-club" }
```

**Response 404:**
```json
{ "status": "not_found", "slug": "hara-s-club" }
```

**Response 423 (sync-locked):**
```json
{
  "status": "locked",
  "slug": "hara-s-club",
  "error": "wiki page is sync-locked"
}
```

---

## PUT /api/character/{name}/status

**Scope:** write | **Rate limit:** 120/min | **Replay protection:** exempt

Updates a character lifecycle status during sync (`active`, `deceased`, `retired`).
Also keeps `active` boolean aligned with status.
When the status transitions into `retired`, the web app also enqueues a retirement automation job for the bot.

**Body:**
```json
{ "status": "retired" }
```

`requesterDiscordName` is optional and is recorded as who queued the retirement job.

**Response 200:**
```json
{
  "status": "updated",
  "character": "Alice",
  "new_status": "retired"
}
```

**Response 400:** `status` is not one of the three values, or is not a string (a number, boolean, list, object or `null`), or `requesterDiscordName` is present, not `null`, and not a string (`false`, `0`, `[]` and `{}` are refused, not read as absent). `null`, absent, `''` and blank all mean `bot`. All are checked before anything is written. A lone UTF-16 surrogate in any field also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 404:** Character not found.

---

## GET /api/retirement-automation/pending

**Scope:** read | **Rate limit:** 120/min

Returns retirement automation jobs whose Discord-side work has not yet completed.

Failed jobs are retried with capped exponential backoff. This endpoint returns only jobs that are currently eligible to run again.

**Response 200:**
```json
{
  "jobs": [
    {
      "id": 14,
      "characterName": "Alice Voss",
      "cubbyChannelId": "123456789012345678",
      "requestedAt": "2026-06-25T14:00:00+00:00",
      "nextRetryAt": null
    }
  ]
}
```

---

## POST /api/retirement-automation/{id}/discord-complete

**Scope:** write | **Rate limit:** 120/min | **Replay protection:** exempt

Marks the Discord-side retirement work complete after the bot moves the cubby channel and handles the associated forum post.

**Body:**
```json
{
  "cubbyChannelId": "123456789012345678",
  "childrenSourceThreadId": "1168655581486252999",
  "childrenRetiredThreadId": "1168669113871257999"
}
```

**Response 200:**
```json
{ "ok": true }
```

**Response 400:** A lone UTF-16 surrogate in any field also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 404:** Retirement job not found.

---

## POST /api/retirement-automation/{id}/discord-failed

**Scope:** write | **Rate limit:** 120/min | **Replay protection:** exempt

Records a failed Discord-side retirement attempt after the bot has tried to roll back any partial channel or thread changes. The job stays pending for retry, and the error is visible in staff reports/settings.

Retry cadence is currently capped exponential backoff: 5 minutes, 10 minutes, 20 minutes, 40 minutes, and so on up to 6 hours.

**Body:**
```json
{
  "error": "completion endpoint failed"
}
```

A lone UTF-16 surrogate in `error` is replaced with U+FFFD and the failure is recorded as usual (attempt counted, `last_error` set). It is scrubbed rather than refused because this call is the failure record: a 400 would leave the job looking untried.

**Response 200:**
```json
{ "ok": true }
```

**Response 400:** `error` missing or empty.
**Response 404:** Retirement job not found.

---

## POST /api/retirement-automation/wiki-batch-request

**Scope:** write | **Rate limit:** 30/min | **Replay protection:** exempt

Requests a daily wiki sync batch if retirement jobs are waiting for wiki propagation and no wiki sync is already queued.

**Response 200:**
```json
{
  "ok": true,
  "requested": true,
  "pendingCount": 3
}
```

---

## GET /api/roster/character/{name}

**Scope:** read | **Rate limit:** 120/hour

Returns current details for a character. Used by `/lasombra edit` to pre-fill the form.

**Response 200:**
```json
{
  "character_name": "Astrid",
  "player_discord": "166346048049119233",
  "player_discord_name": "itsneeon",
  "clan": "Gangrel",
  "age_category": "Neonate",
  "sect": "Camarilla",
  "consent_level": "Level 1",
  "active": true
}
```

`consent_level` is `""` when none has been recorded.

**Response 404:** Character not found.

---

## PATCH /api/roster/character/{name}

**Scope:** write | **Rate limit:** 60/hour

Updates clan, age_category, sect, consent_level and/or ticket_channel_id for an existing character.

**Body:**
```json
{
  "clan": "Toreador",
  "age_category": "Ancilla",
  "sect": "Camarilla",
  "consent_level": "Level 2",
  "requesterDiscordId": "111111111111111111",
  "requesterDiscordName": "StaffMember"
}
```

All fields are optional. At least one of `clan`, `age_category`, `sect`, `consent_level`, `ticket_channel_id` is required. `consent_level` must be `Level 1` or `Level 2` (the `levels` in `packages/api-contract/consent_levels.json`), or `""` to clear it.

**Response 200:** `{ "ok": true, "character_name": "Astrid" }`
**Response 400:** No updatable fields or invalid value. A lone UTF-16 surrogate anywhere in the body also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 404:** Character not found.

---

## POST /api/roster/character/{name}/rename

**Scope:** write | **Rate limit:** 30/hour

Renames a character and migrates all claims, spends, ledger, and audit entries.

**Body:**
```json
{
  "new_name": "Astrid von Holt",
  "requesterDiscordId": "111111111111111111",
  "requesterDiscordName": "StaffMember"
}
```

**Response 200:** `{ "ok": true, "old_name": "Astrid", "new_name": "Astrid von Holt" }`
**Response 400:** `new_name` missing or same as current. A lone UTF-16 surrogate anywhere in the body also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 404:** Character not found.
**Response 409:** `new_name` already exists on the roster.

---

## POST /api/roster/character

**Scope:** write | **Rate limit:** 60/hour

Creates a new character roster entry. Called by the bot during `/lasombra approve`.

**Body:**
```json
{
  "character_name": "Astrid",
  "player_discord": "166346048049119233",
  "player_discord_name": "itsneeon",
  "clan": "Gangrel",
  "age_category": "Neonate",
  "sect": "Camarilla",
  "consent_level": "Level 1",
  "requesterDiscordId": "111111111111111111",
  "requesterDiscordName": "StaffMember"
}
```

| Field | Required | Notes |
|-------|----------|-------|
| `character_name` | Yes | Must be unique (case-insensitive) |
| `clan` | No | Must match CLANS list if provided |
| `age_category` | No | Fledgling / Neonate / Ancilla / Elder / Mortal / Ghoul |
| `sect` | No | Camarilla / Anarch / Hecata / Autarkis / NA |
| `consent_level` | No | PvP consent: Level 1 / Level 2 (`packages/api-contract/consent_levels.json`). "No Consent Required" is the baseline and is rejected here |
| `player_discord` | No | Discord snowflake |
| `player_discord_name` | No | Discord username |

**Response 201:**
```json
{ "ok": true, "character_name": "Astrid" }
```

**Response 400:** Missing or invalid fields. A lone UTF-16 surrogate anywhere in the body also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 409:** Character name already exists.

---

## POST /api/sheets/reconcile

**Scope:** write | **Rate limit:** 5/hour

Triggers a full Google Sheets reconciliation. Compares every DB record against
Sheets and appends missing rows or updates stale statuses. Called by the bot
once nightly via `SheetsReconcileService`. Returns 503 if Sheets is not
configured on the web side.

**Body:** empty / no body required

**Response 200:**
```json
{
  "started_at": "2026-04-10 03:00:00 UTC",
  "finished_at": "2026-04-10 03:00:12 UTC",
  "claims_appended": 0,
  "claims_status_updated": 1,
  "spends_appended": 0,
  "spends_status_updated": 0,
  "ledger_appended": 2,
  "characters_appended": 0,
  "errors": []
}
```

---

## POST /api/discord-activity/record

**Scope:** write | **Rate limit:** 120/min | **Replay protection:** exempt

Batched Discord post counts from the bot. Body: `entries` (up to 2000 of `{ discord_id, date, category: "ic"|"ooc"|"rolls"|"cubby", count }`), optional `mode` (`increment`, the default, or `replace`) and optional `names` (`{ discord_id: display_name }`). An entry that is invalid, or whose count is over 1000, is skipped. An element that is not a JSON object (`1`, `"x"`, `null`, a list) is skipped the same way and does not count toward `flushed` or `rejected`; the rest of the batch is kept.

A lone UTF-16 surrogate in a `names` value is replaced with U+FFFD. An entry, or a `names` key, with one in an id, date or category is skipped like any other invalid one. The batch is never refused, so its counts are kept.

**Response 200:** `{ "ok": true, "flushed": 12, "rejected": 0 }`
**Response 400:** `entries` is not a list, or has over 2000 items.

---

## POST /api/discord-member-events/record

**Scope:** write | **Rate limit:** 60/min | **Replay protection:** exempt

Batched server joins and first-time Kindred/Ghoul/Mortal role gains. Body: `events` (up to 500 of `{ discord_id, event_type: "join"|"role_gain", role: ""|"kindred"|"ghoul"|"mortal", date }`) and optional `names`. Duplicates are ignored. An element that is not a JSON object is skipped like any other invalid event; the rest of the batch is kept.

Lone surrogates are handled as in `POST /api/discord-activity/record`: scrubbed from display names, and an event or `names` key carrying one in an id is skipped.

**Response 200:** `{ "ok": true, "inserted": 3 }`
**Response 400:** `events` is not a list, or has over 500 items.

---

## POST /api/staff/sync

**Scope:** write | **Rate limit:** default

Syncs staff role membership from Discord. Body: `operations` (a list of `{ "action": "upsert", "discord_id", "display_name", "role": "system_helper"|"storyteller"|"moderator"|"administrator" }` or `{ "action": "remove", "discord_id" }`) and optional `full_sync` (`true` removes stored staff missing from the upserts).

A lone UTF-16 surrogate in `display_name` is replaced with U+FFFD, since refusing would block the whole role sync over a cosmetic field.

**Response 200:** `{ "ok": true, "processed": 4 }`
**Response 400:** `operations` is not a list, an operation has a missing `discord_id`, an unknown `action` or `role`, a `discord_id` holding a lone surrogate, or an operation that is not a JSON object (`Invalid operation: each operation must be an object`). Unlike the two counter routes above, one bad operation refuses the whole request, because the roster is applied as a unit (`full_sync` removes everyone not listed). Every operation is validated before any is applied, so a refusal writes nothing; a non-string `action` or `role` is a 400 too.

---

## Error response format

All error responses use this shape:

```json
{ "error": "Human-readable message" }
```

| Status | Meaning |
|--------|---------|
| 400 | Bad request / validation failure |
| 401 | Missing or invalid bearer token |
| 403 | Valid token but insufficient scope |
| 404 | Resource not found |
| 409 | Replay attack detected |
| 503 | Server-side config missing (token or DB not configured) |

---

## DELETE /api/roster/character/{name}

**Scope:** write | **Rate limit:** 60/hour

Hard-deletes a character roster entry with no history. Refuses with `409` if the character has any XP claims, spend requests, or ledger entries — use `PUT /api/character/{name}/status` with `retired` or `deceased` for those cases instead.

Called by the bot during `/lasombra delete` (staff-only, no-history characters only).

**Path params:** `name` — character name (case-insensitive)

**Body (optional):**
```json
{
  "requesterDiscordId": "111111111111111111",
  "requesterDiscordName": "StaffMember"
}
```

**Response 200:**
```json
{ "ok": true, "character_name": "Astrid" }
```

**Response 400:** The body is not a JSON object (`invalid_body`), or a lone UTF-16 surrogate in any field (`unencodable_text`). Both are checked after the 404, 409 and 422 below and before anything is deleted, so a missing or history-bearing character answers 404 or 409 whatever the body.
**Response 404:** Character not found.
**Response 409:** Character has existing history — retire or mark deceased instead.
**Response 422:** Character is in a coterie, named in `error`. Staff remove them on the coterie's Manage page first. Checked after the 409. (Not a 409 itself: the bot shows its own "existing history" text for those.)

---

## GET /api/coteries

**Scope:** read | **Rate limit:** 60/min

Returns all active coteries with their members. Used by wiki sync and the bot.

**Response 200:**
```json
{
  "coteries": [
    {
      "id": 1,
      "name": "The Dusk Compact",
      "slug": "the-dusk-compact",
      "description": "...",
      "discord_channel_id": "123456789012345678",
      "members": [
        { "character_name": "Alice", "clan": "Brujah", "player_discord_id": "111111111111111111" }
      ]
    }
  ]
}
```

---

## POST /api/coteries/activate

**Scope:** write | **Rate limit:** 30/min

Binds a signed-off coterie to a Discord channel. Called by the bot's staff-only
`/lasombra coterie-create`. It does **not** replace staff sign-off: a coterie
created through the site formation flow must be approved on the site first
(`approve-formation` sets `creation_state` and `status` to active). Legacy
coteries (`creation_state` null) and approved ones are accepted; status is set
to `active` and the channel is stored.

**Body:**
```json
{
  "name": "The Dusk Compact",
  "discord_channel_id": "123456789012345678"
}
```

**Response 200:**
```json
{
  "ok": true,
  "coterie": {
    "id": 1,
    "name": "The Dusk Compact",
    "slug": "the-dusk-compact",
    "members": [
      { "character_name": "Alice", "player_discord_id": "111111111111111111", "free_dots": 3 }
    ],
    "free_pool_total": 3
  }
}
```

**Response 400:** `name` missing. A lone UTF-16 surrogate in any field also returns 400 with `code: "unencodable_text"` and nothing is stored.

**Response 404:** No coterie found with that name.

**Response 409:** Three distinct cases, told apart by `error_code`:

```json
{
  "error": "The Dusk Compact has not been signed off: approve its formation on the site first",
  "error_code": "not_signed_off"
}
```

- `not_signed_off` — `creation_state` is `forming` or `submitted`. Nothing is
  changed.
- `ambiguous_name` — the name matches several coteries that differ only by
  case and none exactly. An exact (case-sensitive) match is used when there is
  one.
- `channel_already_bound` — a Discord channel is already stored for the coterie
  (an approved coterie with no channel yet is *not* refused). To move a
  coterie to another channel, enter the new channel ID on its manage page
  (the edit form overwrites the stored ID; it cannot clear it).

**Response 500:** `error_code: "activation_failed"`. The activation and its
`coterie_activated` audit entry are saved in one commit; if that commit fails
it is rolled back, nothing is changed, and a retry is safe.

---

## GET /api/coteries/by-character/{discord_id}

**Scope:** read | **Rate limit:** 60/min

Returns the active coterie for a player's character. Used by the bot's `/coterie status` command.

**Path params:** `discord_id` — Discord snowflake

**Query params:**

| Param | Required | Description |
|-------|----------|-------------|
| `character_name` | No | Character name filter — required for players with multiple active characters |

**Response 200:**
```json
{
  "character_name": "Alice",
  "coterie": {
    "id": 1,
    "name": "The Dusk Compact",
    "slug": "the-dusk-compact",
    "description": "...",
    "status": "active",
    "chasse": 2,
    "lien": 1,
    "portillon": 3
  },
  "members": [
    {
      "character_name": "Alice",
      "clan": "Brujah",
      "player_discord_id": "111111111111111111",
      "player_name": "playerhandle"
    }
  ]
}
```

`coterie` is `null` if the character is not in a coterie (still returns 200).

**Response 404:** No active character found for this Discord user (with optional `character_name` filter).

---

## POST /api/boons

**Scope:** write (replay-protected) | **Rate limit:** 20/min

Creates a boon: the creditor's player asserts the debtor owes them one. Called by the bot's `/prestation owe` command.

**Body:**
```json
{
  "creditorCharacterName": "Alice",
  "debtorCharacterName": "Marcus",
  "tier": "minor",
  "reason": "Covered for a missed elysium appearance",
  "requesterDiscordId": "111111111111111111",
  "requesterDiscordName": "playerhandle"
}
```

`tier` must be one of `trivial`, `minor`, `major`, `life`. The requester must control the creditor character (staff bypass allowed) — you can only assert a boon owed *to* your own character.

**Response 201:**
```json
{
  "ok": true,
  "boon": {
    "id": 12,
    "creditor_character_name": "Alice",
    "debtor_character_name": "Marcus",
    "tier": "minor",
    "reason": "Covered for a missed elysium appearance",
    "status": "owed",
    "created_at": "2026-07-03T20:00:00+00:00",
    "resolved_at": null
  }
}
```

**Response 400:** Missing/invalid fields, invalid `tier`, or `creditorCharacterName == debtorCharacterName`. A lone UTF-16 surrogate anywhere in the body also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 403:** Requester doesn't control the creditor character.
**Response 404:** Creditor or debtor character not found (or inactive).

---

## GET /api/boons/by-character/{discord_id}

**Scope:** read | **Rate limit:** 60/min

Lists boons where one of the requester's active characters is either creditor or debtor. Used by the bot's `/prestation status` command.

**Path params:** `discord_id` — Discord snowflake

**Query params:**

| Param | Required | Description |
|-------|----------|-------------|
| `character_name` | No | Character name filter — required for players with multiple active characters |
| `status` | No | Filter to one status: `owed`, `repayment_offered`, `repaid` |

**Response 200:**
```json
{
  "character_name": "Alice",
  "boons": [
    {
      "id": 12,
      "direction": "owed_to_me",
      "counterparty_name": "Marcus",
      "tier": "minor",
      "reason": "Covered for a missed elysium appearance",
      "status": "owed",
      "created_at": "2026-07-03T20:00:00+00:00"
    }
  ]
}
```

**Response 404:** No active character found for this Discord user.

---

## POST /api/boons/{boon_id}/repay-action

**Scope:** write (replay-protected) | **Rate limit:** 20/min

Two-step boon repayment. The debtor's player calls this to propose repayment (`owed` → `repayment_offered`); the creditor's player calls it again to confirm (`repayment_offered` → `repaid`). Staff may call it at either step regardless of role. Used by the bot's `/prestation repay` command — the bot doesn't need to know which step it is; the endpoint figures it out from the boon's current status and the requester's relationship to it.

**Body:**
```json
{
  "requesterDiscordId": "222222222222222222",
  "requesterDiscordName": "otherplayerhandle"
}
```

This route stores no text from the body (it only changes the boon's status), so it has no `unencodable_text` refusal.

**Response 200:** Same `boon` shape as `POST /api/boons`, with the updated `status`.
**Response 404:** Boon not found.
**Response 409:** Wrong role for the boon's current status (e.g. the creditor tries to propose, or the debtor tries to confirm their own proposal), or the boon is already `repaid`. The error message explains exactly which case.

---

## POST /api/scene-requests

**Scope:** write (replay-protected) | **Rate limit:** 20/min

Queues a player's request for a scene with an SPC (ST-played character). Called by the bot's `/scene request` command.

**Body:**
```json
{
  "characterName": "Alice",
  "spcName": "Prince Voss",
  "playPeriod": "Night 14",
  "justification": "Alice needs to answer for the elysium incident",
  "requesterDiscordId": "111111111111111111",
  "requesterDiscordName": "playerhandle"
}
```

The requester must control `characterName` (staff bypass allowed). `playPeriod` is a free-text label (matches `DbPlayPeriod.period_label`, not validated against the table).

**Response 201:**
```json
{
  "ok": true,
  "request": {
    "id": 7,
    "requester_character_name": "Alice",
    "requester_discord_id": "111111111111111111",
    "spc_name": "Prince Voss",
    "play_period": "Night 14",
    "justification": "Alice needs to answer for the elysium incident",
    "status": "pending",
    "claimed_by_discord_id": "",
    "claimed_by_name": "",
    "rejected_reason": "",
    "queue_channel_id": null,
    "queue_message_id": null,
    "created_at": "2026-07-10T20:00:00+00:00",
    "resolved_at": null
  }
}
```

**Response 400:** Missing `characterName`, `spcName`, or `justification`. A lone UTF-16 surrogate anywhere in the body also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 403:** Requester doesn't control `characterName`.
**Response 404:** Character not found (or inactive).

---

## POST /api/scene-requests/{request_id}/queue-message

**Scope:** write (replay-protected) | **Rate limit:** 20/min

Records where the bot posted the queue embed, so it can be edited in place on claim/reject. Best-effort — called by the bot right after posting; failure here doesn't fail the scene request itself.

**Body:**
```json
{ "channelId": "999999999999999999", "messageId": "888888888888888888" }
```

**Response 200:** `{ "ok": true }`
**Response 400:** A lone UTF-16 surrogate in any field also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 404:** Scene request not found.

---

## POST /api/scene-requests/{request_id}/claim-action

**Scope:** write (replay-protected) | **Rate limit:** 20/min

An ST claims a `pending` scene request. Called by the bot when a Storyteller clicks **Claim** on the queue embed — role-gating (Storyteller/staff) happens bot-side before this is called.

**Body:**
```json
{ "requesterDiscordId": "222222222222222222", "requesterDiscordName": "stormteller" }
```

**Response 200:** Same `request` shape as `POST /api/scene-requests`, with `status: "claimed"`, `claimed_by_discord_id`, and `claimed_by_name` set.
**Response 400:** Missing or non-snowflake `requesterDiscordId`. A lone UTF-16 surrogate in any field also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 404:** Scene request not found.
**Response 409:** Already `claimed` or `rejected` by someone else. Body includes the current `request` state so the caller can show who got there first.

---

## POST /api/scene-requests/{request_id}/reject-action

**Scope:** write (replay-protected) | **Rate limit:** 20/min

An ST rejects a `pending` scene request. Called by the bot when a Storyteller submits the reject-reason modal.

**Body:**
```json
{ "requesterDiscordId": "222222222222222222", "requesterDiscordName": "stormteller", "reason": "SPC is unavailable that night" }
```

`reason` is optional.

**Response 200:** Same `request` shape as `POST /api/scene-requests`, with `status: "rejected"` and `rejected_reason` set.
**Response 400:** Missing or non-snowflake `requesterDiscordId`. A lone UTF-16 surrogate in `reason` or any other field also returns 400 with `code: "unencodable_text"` and the request stays `pending`; the ST can retype the reason.
**Response 404:** Scene request not found.
**Response 409:** Already `claimed` or `rejected`. Body includes the current `request` state.

---

## POST /api/plot-scenes/start

**Scope:** write (replay-protected) | **Rate limit:** 20/min

Opens a plot scene in a channel or thread, or adds plots to the scene already open there. Called by the bot's staff-only `/scene start`; the requester must be staff, and the bot's role check is re-done server-side. A plot is a Discord role; the role ID is its identity and `name` is refreshed on every call, so a renamed role keeps its scenes.

**Body:**
```json
{
  "guildId": "100000000000000001",
  "channelId": "200000000000000001",
  "startMessageId": "400000000000000001",
  "plots": [{ "roleId": "300000000000000001", "name": "Plot: Drowned-Court" }],
  "requesterDiscordId": "222222222222222222",
  "requesterDiscordName": "stormteller"
}
```

`channelId` is the thread's ID when the scene is in a thread. `plots` takes 1–5 entries.

**Response 201:** A scene was created.
```json
{
  "ok": true,
  "created": true,
  "added_plots": ["Plot: Drowned-Court"],
  "scene": {
    "id": 3,
    "guild_id": "100000000000000001",
    "channel_id": "200000000000000001",
    "start_message_id": "400000000000000001",
    "end_message_id": null,
    "start_url": "https://discord.com/channels/100000000000000001/200000000000000001/400000000000000001",
    "end_url": null,
    "status": "open",
    "opened_by_discord_id": "222222222222222222",
    "opened_at": "2026-10-11T20:00:00+00:00",
    "closed_by_discord_id": "",
    "closed_at": null,
    "participants_truncated": false,
    "plots": [{ "role_id": "300000000000000001", "name": "Plot: Drowned-Court", "wiki_slug": null }],
    "participants": []
  }
}
```

`start_url` and `end_url` are derived from the stored IDs, not stored.

**Response 200:** The channel already had an open scene. Same shape with `created: false`; `added_plots` lists the plots this call added (empty when the scene was already under all of them) and `start_message_id` is the original scene's, not the one sent. Two simultaneous starts for one channel both succeed and converge on one scene.
**Response 400:** A missing or non-snowflake `guildId`, `channelId` or `startMessageId`; `plots` empty, over 5, or holding an entry without a snowflake `roleId` and a `name`. A lone UTF-16 surrogate anywhere in the body also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 403:** `requesterDiscordId` is not a staff member.

---

## POST /api/plot-scenes/end

**Scope:** write (replay-protected) | **Rate limit:** 20/min

Closes the open scene in a channel and records who took part. Called by the bot's staff-only `/scene end`, which reads the channel history once to build `participants`. The requester must be staff; the bot's role check is re-done server-side.

**Body:**
```json
{
  "sceneId": 12,
  "channelId": "200000000000000001",
  "endMessageId": "400000000000000099",
  "truncated": false,
  "participants": [
    { "discordId": "500000000000000001", "displayName": "Alice", "messageCount": 12 }
  ],
  "requesterDiscordId": "222222222222222222",
  "requesterDiscordName": "stormteller"
}
```

`truncated` is `true` when the bot stopped reading before the start of the scene. At most 500 participants are stored; more than that also sets `participants_truncated`. `sceneId` (optional) is the id the caller got from `GET /api/plot-scenes/open` before reading history; when it is given, the close is refused if a different scene is open in the channel by then.

**Response 200:** `{ "ok": true, "scene": { … } }` — the `scene` shape above with `status: "closed"`, `end_message_id`, `end_url`, `closed_at`, `closed_by_discord_id` and `participants` set.
**Response 400:** A missing or non-snowflake `channelId` or `endMessageId`, a non-integer `sceneId`, or a participant without a snowflake `discordId`. Also when `endMessageId` is older than the open scene's `start_message_id`; the scene stays open. A lone UTF-16 surrogate anywhere in the body also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 403:** `requesterDiscordId` is not a staff member.
**Response 404:** No scene is open in that channel.
**Response 409:** `sceneId` was given and the scene open in the channel is a different one (the caller's scene already closed). The body carries the currently open `scene`.

---

## GET /api/plot-scenes/open

**Scope:** read | **Rate limit:** 60/min

The scene open in a channel or thread, if any. `/scene end` calls this first: it needs the scene's `start_message_id` to read the history for participants.

**Query:** `channelId` (snowflake, required).

**Response 200:** `{ "scene": { … } }` in the `scene` shape above, or `{ "scene": null }` when nothing is open there.
**Response 400:** `channelId` is not a snowflake.

---

## GET /api/plots

**Scope:** read | **Rate limit:** 60/min

Every plot that has had a scene, with its scene counts. A plot role that has never had a scene is not listed; the bot merges this with the guild's roles for `/plot list`.

**Response 200:**
```json
{
  "plots": [
    {
      "role_id": "300000000000000001",
      "name": "Plot: Drowned-Court",
      "wiki_slug": "plot-scenes-drowned-court",
      "scene_count": 4,
      "open_scene_count": 1
    }
  ]
}
```

A scene under two plots counts once for each.

---

## GET /api/plots/{role_id}/scenes

**Scope:** read | **Rate limit:** 60/min

A plot's scenes, oldest first, each in the `scene` shape above with its participants. Used by `/plot timeline` and `/plot export`.

**Response 200:** `{ "plot": { "role_id": "…", "name": "…", "wiki_slug": null }, "scenes": [ … ] }`. A role with no scenes recorded returns `{ "plot": null, "scenes": [] }`, not a 404.
**Response 400:** `role_id` is not a snowflake.

---

## POST /api/plots/{role_id}/export

**Scope:** write (replay-protected) | **Rate limit:** 10/min

Creates or updates the plot's wiki page from Markdown the bot rendered. Called by `/plot export`.

**Body:**
```json
{
  "title": "Drowned-Court",
  "bodyMarkdown": "## Scene 1 …",
  "requesterDiscordId": "222222222222222222",
  "requesterDiscordName": "stormteller"
}
```

The first export creates the page as a **draft** (staff-only) in the `plotlines` category with `source: "plot-export"` and slug `plot-scenes-<title>`, and records the slug on the plot. Later exports go to that same page even if the role is renamed, replace its title and body, and leave its status as staff set it. Use this rather than `POST /api/wiki/page`, whose `published` flag would unpublish a page on re-export.

**Response 201:** `{ "status": "created", "slug": "plot-scenes-drowned-court", "page_status": "draft" }`
**Response 200:** `{ "status": "updated", "slug": "…", "page_status": "active" }`
**Response 400:** Missing `title` or `bodyMarkdown`, or `role_id` is not a snowflake. A lone UTF-16 surrogate anywhere in the body also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 403:** `requesterDiscordId` is not a staff member.
**Response 404:** No scenes have been recorded for this plot.
**Response 423:** The page is sync-locked; nothing was written. Body: `{ "status": "locked", "slug": "…", "error": "wiki page is sync-locked" }`.

---

## POST /api/contact-threads

**Scope:** write (replay-protected) | **Rate limit:** 20/min

Starts a new `#kindred-contact` conversation, possibly with multiple recipients (a group text). Called by the bot's `/contact send` command.

**Body:**
```json
{
  "senderCharacterName": "Alice",
  "recipientCharacterNames": ["Marcus", "Elena"],
  "body": "Meet me at the warehouse tonight.",
  "requesterDiscordId": "111111111111111111",
  "requesterDiscordName": "playerhandle"
}
```

The requester must control the sender character. Every name in `recipientCharacterNames` must resolve to a distinct, active character other than the sender.

**Response 201:**
```json
{
  "ok": true,
  "thread_id": 7,
  "participants": [
    { "character_name": "Alice", "discord_id": "111111111111111111" },
    { "character_name": "Marcus", "discord_id": "222222222222222222" },
    { "character_name": "Elena", "discord_id": "333333333333333333" }
  ]
}
```

**Response 400:** Missing fields, or no valid recipient other than the sender. A lone UTF-16 surrogate anywhere in the body also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 403:** Requester doesn't control the sender character.
**Response 404:** Sender not found, or one or more recipient names don't resolve to an active character (named in the error message).

---

## GET /api/contact-threads/by-character/{discord_id}

**Scope:** read | **Rate limit:** 60/min

Lists the open conversations (most recent 25 by last activity) one of the requester's active characters participates in. Used by the bot's `/contact reply` thread-picker autocomplete.

**Path params:** `discord_id` — Discord snowflake

**Query params:**

| Param | Required | Description |
|-------|----------|-------------|
| `character_name` | No | Character name filter — required for players with multiple active characters |

**Response 200:**
```json
{
  "character_name": "Alice",
  "threads": [
    {
      "id": 7,
      "participant_names": ["Alice", "Marcus", "Elena"],
      "last_message_at": "2026-07-03T20:05:00+00:00",
      "message_count": 3
    }
  ]
}
```

**Response 404:** No active character found for this Discord user.

---

## POST /api/contact-threads/{thread_id}/messages

**Scope:** write (replay-protected) | **Rate limit:** 20/min

Replies to an existing `#kindred-contact` conversation. Called by the bot's `/contact reply` command.

**Body:**
```json
{
  "senderCharacterName": "Marcus",
  "body": "On my way.",
  "requesterDiscordId": "222222222222222222",
  "requesterDiscordName": "otherplayerhandle"
}
```

**Response 201:**
```json
{
  "ok": true,
  "message": { "id": 21, "sender_character_name": "Marcus", "body": "On my way." },
  "other_participants": [
    { "character_name": "Alice", "discord_id": "111111111111111111" },
    { "character_name": "Elena", "discord_id": "333333333333333333" }
  ]
}
```

`other_participants` is every thread participant except the sender — the bot uses this to mention everyone who should be notified of the reply.

**Response 400:** Missing fields. A lone UTF-16 surrogate anywhere in the body also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 403:** Requester doesn't control the sender character, or the sender character is not a participant in this thread.
**Response 404:** Thread not found, or sender character not found.

---

## POST /api/rumors

**Scope:** write (replay-protected) | **Rate limit:** 20/min

Queues a player-submitted rumor for ST approval. Called by the bot's rumor command. The rumor starts `pending`.

**Body:**
```json
{
  "discovery": "Kindred",
  "rumorText": "The Prince was seen leaving the Elysium in a hurry.",
  "location": "Elysium",
  "pointOfContact": "DC 6",
  "roll": "Intelligence + Streetwise DC 6",
  "kind": "ephemeral",
  "icNightKey": "<key stamped by the bot>",
  "requesterCharacterName": "Alice",
  "requesterDiscordId": "111111111111111111",
  "requesterDiscordName": "playerhandle"
}
```

| Field | Required | Values | Notes |
|-------|----------|--------|-------|
| `discovery` | Yes | `Kindred`, `Underworld`, `High Society`, `Streets` | Exact, case-sensitive match |
| `rumorText` | Yes | string | The rumor itself |
| `roll` | Yes | string | The roll the player made, shown to the ST |
| `kind` | Yes | `permanent`, `ephemeral` | Lower-cased before checking. An `ephemeral` rumor expires when its IC night ends |
| `requesterCharacterName` | Yes | string | Not checked against the roster |
| `location` | No | string | |
| `pointOfContact` | No | string | |
| `icNightKey` | No | string | An opaque night key (up to 32 characters) that the bot stamps; the web app only stores it. Kept only when `kind` is `ephemeral`, stored empty otherwise. The bot's expiry worker compares it to the current night |
| `requesterDiscordId` | Yes | snowflake | See [common requester body fields](#common-requester-body-fields-write-endpoints) |

**Response 201:**
```json
{
  "ok": true,
  "rumor": {
    "id": 12,
    "discovery": "Kindred",
    "rumor_text": "The Prince was seen leaving the Elysium in a hurry.",
    "location": "Elysium",
    "point_of_contact": "DC 6",
    "roll": "Intelligence + Streetwise DC 6",
    "kind": "ephemeral",
    "ic_night_key": "<key stamped by the bot>",
    "status": "pending",
    "requester_discord_id": "111111111111111111",
    "requester_character_name": "Alice",
    "cubby_channel_id": null,
    "cubby_message_id": null,
    "posted_channel_id": null,
    "posted_message_id": null,
    "approved_by_discord_id": "",
    "approved_by_name": "",
    "rejected_by_discord_id": "",
    "rejected_by_name": "",
    "rejected_reason": "",
    "created_at": "2027-01-04T18:00:00+00:00",
    "resolved_at": null
  }
}
```

Every other rumor route returns this same `rumor` shape.

**Response 400:** `discovery` or `kind` not one of the values above, `rumorText`, `roll` or `requesterCharacterName` missing, or a missing or non-snowflake `requesterDiscordId`. A lone UTF-16 surrogate in any field also returns 400 with `code: "unencodable_text"` and nothing is stored.

---

## POST /api/rumors/{rumor_id}/cubby-message

**Scope:** write (replay-protected) | **Rate limit:** 20/min

Records where the bot posted the approval-request message in the staff cubby, so it can be edited in place once the rumor is approved or rejected. Best-effort, called right after posting.

**Body:**
```json
{ "channelId": "999999999999999999", "messageId": "888888888888888888" }
```

An empty or missing id is stored as `null`.

**Response 200:** `{ "ok": true }`
**Response 400:** A lone UTF-16 surrogate in any field also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 404:** Rumor not found.

---

## POST /api/rumors/{rumor_id}/approve-action

**Scope:** write (replay-protected) | **Rate limit:** 20/min

An ST approves a `pending` rumor. Called when a Storyteller clicks **Approve**; role-gating happens bot-side. The change is one `UPDATE ... WHERE status = 'pending'`, so two simultaneous clicks cannot both win.

**Body:**
```json
{ "requesterDiscordId": "222222222222222222", "requesterDiscordName": "stormteller" }
```

**Response 200:** `{ "ok": true, "rumor": { … } }` with `status: "approved"`, `approved_by_discord_id`, `approved_by_name` (falls back to the Discord ID when no name is sent) and `resolved_at` set.
**Response 400:** Missing or non-snowflake `requesterDiscordId`. A lone UTF-16 surrogate in any field also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 404:** Rumor not found.
**Response 409:** The rumor is no longer `pending`. The body carries the current `rumor`.

---

## POST /api/rumors/{rumor_id}/reject-action

**Scope:** write (replay-protected) | **Rate limit:** 20/min

An ST rejects a `pending` rumor. Called when a Storyteller submits the reject-reason modal.

**Body:**
```json
{ "requesterDiscordId": "222222222222222222", "requesterDiscordName": "stormteller", "reason": "Contradicts the current plot" }
```

`reason` is optional.

**Response 200:** `{ "ok": true, "rumor": { … } }` with `status: "rejected"`, `rejected_by_discord_id`, `rejected_by_name`, `rejected_reason` and `resolved_at` set.
**Response 400:** Missing or non-snowflake `requesterDiscordId`. A lone UTF-16 surrogate in `reason` or any other field also returns 400 with `code: "unencodable_text"` and the rumor stays `pending`; the ST can retype the reason.
**Response 404:** Rumor not found.
**Response 409:** The rumor is no longer `pending`. The body carries the current `rumor`.

---

## POST /api/rumors/{rumor_id}/posted-message

**Scope:** write (replay-protected) | **Rate limit:** 20/min

Records where an approved rumor was posted in `#rumors`, so an ephemeral rumor's message can be found and deleted once its IC night ends.

**Body:**
```json
{ "channelId": "999999999999999999", "messageId": "888888888888888888" }
```

An empty or missing id is stored as `null`.

**Response 200:** `{ "ok": true }`
**Response 400:** A lone UTF-16 surrogate in any field also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 404:** Rumor not found.

---

## GET /api/rumors/ephemeral-active

**Scope:** read | **Rate limit:** 60/min

Approved `ephemeral` rumors that have not expired yet, for the bot's expiry worker to compare each `ic_night_key` with the current night.

**Response 200:** `{ "rumors": [ { … } ] }`, each entry in the `rumor` shape above.

---

## POST /api/rumors/{rumor_id}/expire-action

**Scope:** write (replay-protected) | **Rate limit:** 60/min

The bot's expiry worker marks an `approved` rumor `expired` once its IC night has ended. Same body and error shape as `approve-action`, but the rumor must be `approved` (not `pending`) and only `status` and `resolved_at` change.

**Body:**
```json
{ "requesterDiscordId": "222222222222222222", "requesterDiscordName": "bot" }
```

**Response 200:** `{ "ok": true, "rumor": { … } }` with `status: "expired"`.
**Response 400:** Missing or non-snowflake `requesterDiscordId`. A lone UTF-16 surrogate in any field also returns 400 with `code: "unencodable_text"` and nothing is stored.
**Response 404:** Rumor not found.
**Response 409:** The rumor is not `approved`. The body carries the current `rumor`.
