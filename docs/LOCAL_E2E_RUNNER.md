# Local full-stack e2e runner

One command starts the real Flask app on a throwaway SQLite database, signs a
made-up staff user in, and drives the real character creator and staff pages
with Playwright. Nothing is stubbed and nothing leaves your machine.

```bash
cd apps/character-app
npm ci                                  # first time
npx playwright install chromium         # first time
(cd ../web && python3.12 -m venv venv && ./venv/bin/pip install -r requirements.txt)   # first time
npm run e2e:local
```

It builds the SPA, starts Flask, runs the specs in `apps/character-app/e2e-local/`,
stops Flask and deletes its scratch directory. A run takes under a minute;
most of that is the SPA build. Part of #432.

## What it is for

The other two suites each leave a gap:

| Suite | Real Flask? | Needs | Runs in CI |
|-------|-------------|-------|------------|
| `npm run test:e2e` (`e2e/`) | No: every `/api/cc/*` call is stubbed | nothing | Yes |
| `npm run e2e:live` (`e2e-live/`) | Yes | a staff Discord session on dev | No |
| `npm run e2e:local` (`e2e-local/`) | Yes | nothing | **No** |

This runner is the one a fleet agent or a contributor can use to check a change
to the creator, the CC API or the staff review pages against the real backend,
with no Discord account, no `.env` and no shared environment. It does not replace
staff testing on dev, which stays the sign-off for anything a person has to look
at.

## What it runs, and what it does not

**Runs.** The smoke scenario in
`e2e-local/character-creation-local.spec.ts`: a neonate is built through the real
wizard (the same `e2e/wizard.ts` steps the other suites use, plus the Background
Stories step), autosaved and submitted to Flask, opened on the staff review page,
approved, and read back from the roster edit form and roster list. A second test
checks the login is real: with no cookie, `/api/auth/me` is 401 and
`/cc-admin/drafts` redirects to login.

**Does not run.**

- Discord sign-in, the bot, and anything that posts to Discord (Manual Test Plan
  Set 1 and the Discord round trips).
- Google Sheets mirroring, Turso and Cloud Storage. None is configured, and the
  launcher checks at start-up that none is (see below).
- The revision cycle, tampered drafts, normalisation and volume sets
  (`docs/MANUAL_TEST_PLAN_CHARACTER_CREATION.md` Sets 3 to 8). The existing live
  spec covers some of these against dev; moving them here is a later slice.
- Anything in CI. `ci.yml` does not call this runner.

## Flags

```bash
npm run e2e:local -- --skip-build   # reuse the SPA already in apps/web/app/static/character-app
npm run e2e:local -- --keep         # keep the scratch directory (database, storage state)
npm run e2e:local -- --headed       # any other flag goes to `playwright test`
npm run e2e:local -- --grep roster  # likewise
```

Use `--skip-build` only when you have not changed `apps/character-app` since the
last build: the server serves whatever is in `apps/web/app/static/character-app/`
(gitignored), so a stale build tests the old wizard. `E2E_LOCAL_PYTHON` points at
a specific interpreter; by default the runner uses `apps/web/venv/bin/python`,
then `python3.12`, and refuses to start if neither can import Flask.

Failure output (traces, screenshots, video) goes to
`apps/character-app/test-results/e2e-local/`, which is gitignored.

## How it works

`run.mjs` (the runner) does the following:

1. Builds the catalogues and the SPA, unless `--skip-build`.
2. Runs `e2e-local/test_server_isolation.py` (see below) and refuses to start a
   server if it fails.
3. Makes a scratch directory under the system temp directory.
4. Starts `server.py`, the launcher, handing it only `PATH`, `LANG`, `LC_ALL`,
   `TMPDIR` and `TERM`.
5. Waits for the launcher to report a port, then checks `/api/health`.
6. Runs Playwright with `playwright.local.config.ts`, which refuses any host but
   `127.0.0.1` or `localhost`. Playwright is started as the leader of its own
   process group, so one signal reaches its workers, Chromium and ffmpeg.
7. When Playwright finishes, or the runner is told to stop: sends the Playwright
   group `SIGTERM`, then `SIGKILL` after 5 seconds if it has not exited, and a
   final `SIGKILL` to whatever is left in the group. Then it closes the
   launcher's stdin, its cue to shut down, and waits for it; only a launcher
   that has not stopped after 5 seconds gets `SIGTERM`, and only one that
   ignores that for 3 more gets `SIGKILL`. Then it removes the scratch directory.

`server.py` (the launcher) does the following:

- Empties its own environment, keeping only `PATH`, `LANG`, `LC_ALL`, `TMPDIR`
  and `TERM`, even if it is started by hand with a full shell environment.
- Points `HOME` and `CLOUDSDK_CONFIG` inside the scratch directory, so the app
  cannot read `~/.config/gcloud` or any other credential store of the person
  running it. `NO_GCE_CHECK` is set and `GCE_METADATA_HOST` points at a closed
  loopback port, so nothing asks the GCE metadata server for credentials.
- Forces every setting that could reach a live service to empty (the table
  below). It sets `PYTHON_DOTENV_DISABLED=1`, so `config.py` never loads a `.env`.
- Invents a session-signing secret, keeps it in memory, and writes nothing that
  contains it except the session cookie below.
- Points `DATABASE_URL` at a fresh SQLite file in the scratch directory. Flask's
  own start-up builds the schema and stamps the migration head.
- Sets `CHARACTER_CREATION_MODE=staff` and puts one made-up Discord id on the
  staff and settings-admin allow-lists.
- After `create_app()`, checks the result and **refuses to serve** if the
  database is not the scratch file, any live-service setting is non-empty, a
  Sheets client exists, the Google credential variables are set, `HOME` or
  `CLOUDSDK_CONFIG` is outside the scratch directory, or the staff list is
  anything but the made-up id.
- Signs one session cookie, with the same fields the Discord callback writes, and
  saves it as a Playwright storage state in the scratch directory.
- Serves on `127.0.0.1` with an OS-chosen port, and shuts down when its stdin
  closes or it gets `SIGTERM` or `SIGHUP`. On the way out it kills the Playwright
  process group named in `<scratch>/tests.pid` (the runner deletes that file once
  it has stopped the group itself, so this only acts when the runner died first)
  and deletes the scratch directory.

`test_server_isolation.py` runs the launcher's environment setup and the real
`create_app()` in a process whose environment is deliberately poisoned (a bucket
name, a spreadsheet id, a Turso URL, a webhook, `GOOGLE_APPLICATION_CREDENTIALS`
and the rest). It asserts that the built app holds none of it, that
`google.auth.default()` finds no credentials, that a Discord cover URL is not
fetched or mirrored, and that the guard refuses each live setting, a
non-scratch database, ambient Google credentials and a `HOME` outside the
scratch directory. Run it by hand with
`cd apps/web && ./venv/bin/python -m unittest discover -s ../character-app/e2e-local`.

### Outbound integrations in `apps/web/app`, and how each is shut

Swept by searching `apps/web/app` and `apps/web/config.py` for environment reads,
config keys, and HTTP, Google and Turso client use.

| Integration | Where | How it is shut |
|-------------|-------|----------------|
| Google Sheets mirror | `sheets.py`, `sheets_sync.py` | `SPREADSHEET_ID`, `GOOGLE_CREDENTIALS_JSON` and `GOOGLE_CREDENTIALS_FILE` are empty, so no client or worker is created; the guard checks both |
| Turso | `turso_http.py` | `DATABASE_URL` is the scratch SQLite file, `TURSO_AUTH_TOKEN` is empty; the guard checks `TURSO_CONNECT_URL` |
| Google Cloud Storage (wiki cover and image mirroring) | `gcs.py`, `wiki.py`, `blueprints/api.py` | `GCS_BUCKET_NAME` is empty, application-default credentials are unreachable (`HOME`, `CLOUDSDK_CONFIG`, `GOOGLE_APPLICATION_CREDENTIALS`, metadata server). An empty bucket does not stop `mirror_to_gcs` from running: it still builds a storage client, and stops at `google.auth.default()` finding no credentials because `HOME` and `CLOUDSDK_CONFIG` are redirected. The proper guard (refusing to mirror with an empty bucket) belongs in `apps/web`, which this runner does not change. The test shows `google.auth.default()` finds nothing and a Discord cover URL is returned unchanged with no download |
| Cloud spend (BigQuery) | `cloud_spend.py`, settings | `CLOUD_SPEND_BILLING_TABLE` and `CLOUD_SPEND_ADMIN_DISCORD_IDS` are empty, so the page is closed and the code stops before it asks for credentials |
| Discord alerts | `discord_alert.py` | `DISCORD_WEBHOOK_URL` is empty |
| Discord sign-in | `blueprints/dashboard.py` | `DISCORD_CLIENT_ID` and `DISCORD_CLIENT_SECRET` are empty. `/auth/discord` would send a person's own browser to discord.com with no client id; the server calls Discord only in the callback, which needs a Discord code the run never has |
| Bot-facing API tokens | `blueprints/api.py` | the three `WEB_APP_API_*TOKEN` values are empty |
| Atlas basemap | `blueprints/atlas.py` | `CARTO_BASEMAP_KEY` is empty, so the page draws no tiles |
| Log files | `WEB_LOG_DIR` | empty |

Two things are not blocked, because neither is an integration of this app: the
pages the browser itself loads (for example web fonts or images that templates
link to), and a person who types a real URL into a form. Neither sends the
server's data anywhere or uses a credential.

### Why the login is not in the app

There is no test login route, flag or environment variable in `apps/web`, and
this change adds none. The "login" is only a cookie signed with a secret that
exists for the length of one run, so it is worthless against any other server,
production included. The launcher lives under `apps/character-app/e2e-local/`,
which the web image does not copy (the Dockerfile takes only the built SPA from
the character app). Do not add a login shortcut to `apps/web`; if the cookie
approach stops being enough, ask the owner first.

### Cleanup

A normal run, a failed run, `SIGINT`, `SIGTERM` and `SIGHUP` sent to the runner
alone (not to its process group, which is what a harness or `timeout` does) all
stop the Playwright run with its workers and browsers, stop the server, and
remove the scratch directory. A second signal while it is stopping ends it at
once, and the exit handler still kills what is left.

`SIGKILL` of the runner cannot be handled, so the launcher covers it: its stdin
closes, and it kills the Playwright group named in `tests.pid`, stops, and deletes
the scratch directory. That relies on the launcher itself surviving; if
something kills both, a small `mcbn-e2e-local-*` directory stays in the system
temp directory and any browser it started may run until it times out. Delete the
directory by hand. The group id comes from a file, so in principle it could
name a recycled process group if the runner and launcher both died long before
the launcher read it; the launcher only reads it within moments of the runner
going away.

To re-check it by hand, start `node e2e-local/run.mjs --skip-build --repeat-each=60`
(a run long enough that the signal lands mid-test), send `kill -TERM <pid>` to that
node pid only, and look with `ps -axo pid,ppid,pgid,command` for a leftover
`@playwright/test/cli.js`, `chrome-headless-shell`, `ffmpeg` or `e2e-local/server.py`.
Do not search with a `pgrep -f` pattern typed into the same shell line: it matches
that line.

## Safe for agents on a fresh worktree

The runner never reads, writes or needs `apps/web/.env`, `apps/web/credentials/`
or any secret. It does not call `bootstrap-local.sh`, so it does not stop or
replace the `mcbn-xp-tracker-web` container and does not need Docker.

## Adding a scenario

Put a `*.spec.ts` file in `apps/character-app/e2e-local/`. The base URL and the
staff session come from the config, so use relative URLs (`page.goto("/player/new")`)
and `page.request`. Reuse `e2e/wizard.ts` for the wizard steps so a changed test id
breaks every suite at once. Each run starts with an empty database, and the
server is shared by all specs in the run, so give characters unique names.

Note for anyone moving the live specs here: `e2e-live/character-creation-live.spec.ts`
takes the same steps as `e2e/wizard.ts` and does not fill in the Background Stories
step the wizard now requires after Starting XP (#494). Run against this server,
the same steps never reach Review & Submit. Check that spec before reusing its
helpers; it needs its own fix, which this runner does not make.
