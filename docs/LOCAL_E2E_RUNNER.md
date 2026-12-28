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
- Google Sheets mirroring and Turso. Neither is configured, and the launcher
  checks at start-up that neither is (see below).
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
2. Makes a scratch directory under the system temp directory.
3. Starts `server.py`, the launcher, with a short allow-list of environment
   variables (`PATH`, `HOME`, `LANG` and a few more), not your whole shell.
4. Waits for the launcher to report a port, then checks `/api/health`.
5. Runs Playwright with `playwright.local.config.ts`, which refuses any host but
   `127.0.0.1` or `localhost`.
6. Closes the launcher's stdin, which is its cue to shut down, and removes the
   scratch directory.

`server.py` (the launcher) does the following:

- Forces every setting that could reach a live service to empty: Sheets, Turso,
  Discord OAuth and webhook, the bot API tokens, the cloud-spend table. It sets
  `PYTHON_DOTENV_DISABLED=1`, so `config.py` never loads a `.env`.
- Invents a session-signing secret, keeps it in memory, and writes nothing that
  contains it except the session cookie below.
- Points `DATABASE_URL` at a fresh SQLite file in the scratch directory. Flask's
  own start-up builds the schema and stamps the migration head.
- Makes `CHARACTER_CREATION_MODE=staff` and puts one made-up Discord id on the
  staff and settings-admin allow-lists.
- After `create_app()`, checks the result and **refuses to serve** if the
  database is not the scratch file, a Turso URL or Sheets client exists, any of
  the blanked settings is non-empty, or the staff list is anything but the
  made-up id.
- Signs one session cookie, with the same fields the Discord callback writes, and
  saves it as a Playwright storage state in the scratch directory.
- Serves on `127.0.0.1` with an OS-chosen port, and shuts down when its stdin
  closes.

### Why the login is not in the app

There is no test login route, flag or environment variable in `apps/web`, and
this change adds none. The "login" is only a cookie signed with a secret that
exists for the length of one run, so it is worthless against any other server,
production included. The launcher lives under `apps/character-app/e2e-local/`,
which the web image does not copy (the Dockerfile takes only the built SPA from
the character app). Do not add a login shortcut to `apps/web`; if the cookie
approach stops being enough, ask the owner first.

### Cleanup

A normal run, a failed run, Ctrl-C and `SIGTERM` all stop the server and remove
the scratch directory. If the runner is killed with `SIGKILL`, the server still
exits (its stdin closes), but a small `mcbn-e2e-local-*` directory is left in the
system temp directory. Delete it by hand.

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
helpers.
