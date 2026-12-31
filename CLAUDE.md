# CLAUDE.md — mcbn-xp-tracker

> **Database: Turso (libsql) is the primary production database — NOT Google Sheets.**
> Google Sheets is a best-effort backup mirror only. The app never reads from Sheets for primary data.
> See the [Database](#database) section for details.

## Project Overview

Monorepo: Flask web app (Cloud Run) + Discord bot (Node/TypeScript, local) for managing XP and spend workflows for a game community.

```
mcbn-xp-tracker/
  apps/
    web/          # Flask app (Python 3.12) — system of record
    bot/          # Discord bot (Node 20 / TypeScript)
    character-app/# React character-creator SPA, built into the web image at deploy time
  packages/
    api-contract/ # Shared request/response schemas and enums
    rules/        # Shared XP/spend formulas and fixtures
  infra/
    ursula/       # Former bot host (pre-2026-08): agents, dashboard, failover — historical
    bot-hosting/  # systemd / launchd unit templates for the bot
    web-hosting/  # launchd template for a local dev web instance
  docs/           # Runbooks, architecture, release notes
  scripts/        # Local bootstrap and ops scripts
  compose.web.yml   # Docker profile: web only
  compose.full.yml  # Docker profile: web + bot
```

## Local Development — Docker (preferred)

Bootstrap scripts handle env file creation, container naming conflicts, and startup.

### Web only

```bash
./scripts/bootstrap-local.sh web-only
```

### Web + bot (full stack)

```bash
./scripts/bootstrap-local.sh web+bot
```

### Other actions

```bash
./scripts/bootstrap-local.sh web-only logs
./scripts/bootstrap-local.sh web+bot down
./scripts/bootstrap-local.sh web+bot ps
```

Web runs at `http://127.0.0.1:5001`.
Container names: `mcbn-xp-tracker-web`, `lasombra-bot`.

## Local Development — Host (alternative)

- Web: `cd apps/web && python -m flask run --port 5001`
- Bot: `cd apps/bot && npm start`
- Host workflows remain valid; Docker profiles are additive.

## Environment / Secrets

| App | Local env file | Template |
|-----|---------------|----------|
| web | `apps/web/.env` | `apps/web/.env.example` |
| bot | `apps/bot/.env` | `apps/bot/.env.example` |
| web (prod creds) | `apps/web/credentials/service-account.json` | — |

- **Never commit `.env` files or service-account JSON.**
- In full-stack Docker, bot must use `WEB_APP_BASE_URL=http://web:5001` (not `127.0.0.1`). The bootstrap script patches this automatically.
- Bot control-loop cadence can be tuned via `CONFIG_SYNC_INTERVAL_MS` and `BOT_HEARTBEAT_INTERVAL_MS` (defaults: 120000 ms each).
- Retirement automation now queues web-side jobs when a character becomes `retired`; the bot moves cubby/forum Discord content immediately and leaves wiki updates to the next successful batch sync.
- Wiki sync manual run in Settings is capability-gated by bot heartbeat state (`BOT_LIVE_WIKI_SYNC_CAPABLE`) and requires the bot's `DISCORD_GUILD_ID` capability. The current runtime performs Discord-to-Chronicle-Wiki sync; older Notion references are historical.
- Details: `docs/ENV_AND_SECRETS.md`

## Production Deploy (Web)

```bash
cd apps/web
./setup-secrets.sh  # sync env values to GCP Secret Manager
./deploy.sh         # trigger prod deploy workflow (workflow_dispatch, needs gh)
./deploy.sh dev     # trigger dev deploy workflow from the current branch
```

`deploy.sh` no longer builds or deploys anything itself — it only triggers the
GitHub Actions workflow. The workflows are the single source of truth for image
build, Cloud Run resource flags, env vars, and secret bindings; do not add a
second `gcloud run deploy` invocation anywhere.

Deploys are normally automatic, not run by hand. GitHub Actions chains them:
CI passing on **any branch** deploys to dev (`deploy-web-dev.yml` has no branch
filter — dev is shared, and a successful CI run on a feature PR replaces what's
deployed there; deploys queue one at a time, and superseded commits and forks are
not deployed). A bare non-main branch push with no PR runs no CI and deploys
nothing; CI also accepts manual dispatch. A successful dev run **of `main`** then
queues prod, which ships that commit; feature-branch dev runs don't
([details](docs/DEV_ENVIRONMENT.md#skipped-runs-and-the-production-gate)).
Production then **waits for the owner's approval**: the deploy job uses the
`production` GitHub Environment, whose required reviewer approves the queued run
in the Actions UI before anything ships (admins can bypass it, and an older ref's
workflow copy lacks it; see the details link). Staff
testing requests use the `needs-staff-testing` label
([format](docs/DEV_ENVIRONMENT.md#staff-testing-requests)). The bot does
**not** auto-deploy: CI passing on `main` publishes a new image
(`build-bot-image.yml`), and shipping it is a deliberate second step. See
[CONTRIBUTING.md](CONTRIBUTING.md#deploy-paths).

Current deployment topology: production web runs on Cloud Run service
`mcbn-xp-tracker` at `mcbn.jkomg.us`; dev web runs on the separate Cloud Run service
`mcbn-xp-tracker-dev` at `dev.mcbn.jkomg.us`. Both use Turso, with separate production
and dev databases/credentials.

The Discord bot runs in Docker Compose (OrbStack) on **miniplex** (macOS,
10.42.0.42 since 2026-11-08), container `bots-lasombra-bot-1`, alongside the dev bot
`bots-zapathasura-1`. It is defined in the `home-automation` repo at
`compose/bots/compose.yaml` (non-secret env in `compose/bots/lasombra-bot.env`,
secrets in `~/.gitops/env/bots/lasombra-bot.secret.env` on the host, from
`secrets/lasombra-bot.sops.yaml`) and applied by that repo's pull-based
`scripts/reconcile.sh` via `stacks/stacks-miniplex.yaml`. Images are pinned there
by commit SHA, so `build-bot-image.yml` publishes `ghcr.io/jkomg/lasombra-bot:<sha7>`
and a commit bumping the tag in that compose file is what actually deploys it.
Nothing in this repo can restart the bot, deliberately: one mechanism owns what
runs, and it is the reconciler. Logs: `ssh jkomg@miniplex docker logs bots-lasombra-bot-1`.

History: Ursula until 2026-08-28, then k0s under Argo CD until 2026-10-25. The
k0s Deployment (`cluster/k0s/apps/lasombra-bot/`) is still synced but held at
`replicas: 0`; never scale it up — two copies of the token double-process every
command.

Stale references to watch for: `infra/ursula/` (including `failover/`, whose
little-mac launchd job is no longer installed) describes the pre-2026-08 host, and
Kubernetes manifests under `apps/*/k8s/` are not what anything runs.

## Bot Docker Audit Logs

```bash
cd apps/bot
npm run ops:docker:up          # start bot container
npm run ops:docker:logs        # tail logs
npm run ops:docker:usage-30d   # export 30-day usage audit
```

Log retention env vars: `BOT_LOG_MAX_SIZE` (default `25m`), `BOT_LOG_MAX_FILE` (default `120`).

## CI

`.github/workflows/ci.yml` runs path-filtered jobs:

| Job | Triggers on |
|-----|------------|
| `web-test-and-lint` | `apps/web/**`, `packages/**`, creator loresheet-catalogue sources (`apps/character-app/src/data/**` and others) |
| `bot-test-and-lint` | `apps/bot/**`, `packages/**` |
| `character-app-test-and-lint` | `apps/character-app/**`, `packages/**` |
| `contract-tests` | `packages/api-contract/**`, `packages/rules/**` |
| `docker-and-docs-hygiene` | character app, shared packages, web Dockerfile, compose and historical k8s files, bootstrap/parity scripts, `docs/**`, `README.md` |
| `deploy-workflow-tests` | `deploy-web*.yml`, `scripts/cloud-run-deploy-retry.sh`, `scripts/test-cloud-run-deploy-retry.sh`, `scripts/test-deploy-workflow-helper.rb`, `scripts/deploy_notifications.py`, `scripts/tests/**` |

Editing `ci.yml` triggers every job. The complete literal path filters and exact
web, bot and character-app commands are maintained in
[CONTRIBUTING.md](CONTRIBUTING.md#testing-and-lint); check the workflow before
changing them. `docker-and-docs-hygiene` validates compose files, smoke-starts the
web Docker profile and runs the docs parity script. A green aggregate check can
include skipped jobs; read which checks actually ran.

## Architecture Principles

- `apps/web` is the authority for validation, approvals, and persistence (Turso/libsql database).
- Google Sheets is a best-effort backup mirror — synced in the background after every write, never read for primary data.
- `apps/bot` calls web API endpoints via service token — never writes to Sheets or DB directly.
- Shared packages (`packages/`) prevent category/rule drift between clients.
- Web: Cloud Run (scale to zero). Bot: always-on local process.

## Database

- **Production**: Turso (libsql) — set `DATABASE_URL=libsql+https://...` + `TURSO_AUTH_TOKEN` in env/secrets.
- **Local dev**: SQLite — default when `DATABASE_URL` is omitted or `sqlite:///data/db.sqlite`.
- Schema is created automatically on startup (`db.create_all()`); no manual migration needed for new installs.
- Background blank state lives in `character_background_blanks`, one row per blank. `DbCharacterBackground.dots_blanked` / `release_night_number` / `blanked_at_night_number` are derived properties; the same-named table columns were dropped by migration `2b3c4d5e6f7a` (#446). Don't add them back or store a blanked total. See `AGENTS.md`.
- Match character names (and wiki titles) with `app.name_match.name_matches`, never SQL `lower()`/`ilike()`: the database folds ASCII only, so a non-ASCII capital (`Éva`) is missed (#602). `find_character` returning `None` means "not found OR ambiguous", never "free": `name_is_taken` is the test for creating or renaming (`app/name_match.py`); for a rename it must exclude the character being renamed (`name_is_taken('EVA')` counts `Eva` itself; `rename_character` already does). See `AGENTS.md`.
- A loresheet dot bought with XP is stored under the name as typed (`Theo Bell`), and `held_dots()`/`loresheet_grants()` match exact catalogue ids only; do not widen them (they feed what approval writes to the Backgrounds tracker, Discipline prices, bans and restrictions). Staff see what such a dot gives through `app/cc_loresheet_spend_gives.py`, display only (#648). See `AGENTS.md`.
- To migrate existing Sheets data: `cd apps/web && python scripts/migrate_sheets_to_db.py`
- **Schema changes**: edit `app/db.py`, then `cd apps/web && FLASK_APP=app:create_app flask db migrate -m "description"`, review the file in `migrations/versions/`, then `flask db upgrade`. Commit the migration with your code. See `apps/web/migrations/README` for details.

## Key Docs

- `AGENTS.md` — the same ground as this file, for agents that read `AGENTS.md`
  (Codex, Cursor). Keep the two in step: a trap worth recording belongs in both.
- `docs/CODEX_TASK_BRIEF.md` — template and rules for delegating a task to Codex
- `CONTRIBUTING.md` — **development rules and paths**: required toolchain versions, local setup, the exact test/lint commands CI gates on, migration workflow, branch/PR conventions, deploy paths per environment
- `docs/REGRESSION_HYGIENE_CHECKLIST.md` — pre/post-change checklist; every item traces to a real incident
- `docs/TESTING_CHARACTER_CREATION.md` — how to exercise the character-creation pipeline on dev, what to try to break, and where to look when it fails
- `docs/MANUAL_TEST_PLAN_CHARACTER_CREATION.md` — numbered end-to-end manual test sets (onboarding, neonate, staff approval, revision, In-Memoriam, normalisation, tampering, volume)
- `docs/API_ENDPOINTS.md` — bot-facing API reference (auth, all routes, request/response schemas)
- `docs/MONOREPO_ARCHITECTURE.md` — system boundaries and runtime model
- `docs/ENV_AND_SECRETS.md` — env and secrets flow
- `docs/RUN_WEB_DOCKER.md` — web Docker runbook
- `docs/RUN_LOCAL_FROM_BACKUP.md` — run the web app against last night's Turso dump (`scripts/restore-local-db.sh`), e.g. during a Turso outage
- `docs/ATLAS.md` / `docs/design/ATLAS.md` — the logged-in Nashville atlas: where its data comes from, and its design record (MapLibre + OpenFreeMap, no key)
- `docs/RUN_BOT_DOCKER.md` — bot Docker runbook with audit log instructions
- `docs/RUN_BOT_DEV.md` — running a second, dev-only bot against a test Discord server + dev web dashboard
- `docs/INSTALL_LITE.md` / `docs/INSTALL_REGULAR.md` — install guides
- `docs/RELEASE_2026-03-13_TURSO_DB_MIGRATION.md` — Turso DB migration release notes
- `docs/RELEASE_2026-03-16_BOT_HEALTH_AND_FIXES.md` — bot health monitoring, cubby monitor fix, sidebar pin, Docker ARM64 fixes
- `docs/RELEASE_2026-04-17_SYNC_CONTROL_PLANE_HARDENING.md` — source-aware sync acks, stale reset controls, and shared sync config constants
- `docs/RELEASE_2026-04-17_NOTION_SYNC_HISTORY.md` — persisted sync events with run-level settings summaries (started/finished/duration/final status)
- `docs/RELEASE_2026-04-07_BROADCAST_AND_SCHEDULER_FIX.md` — staff broadcast overhaul, passage-of-time scheduler fix, MONOREPO_ROOT Docker fix
- `docs/RELEASE_2026-04-21_BACKGROUNDS_GHOUL_DISCIPLINE_WIKI_OPS.md` — background blanking, Ghoul Discipline spend, error dismissal, wiki bulk delete + sync block tombstones, migration safety fixes
- `docs/RELEASE_2026-05-20_CHARACTER_APPROVAL_WORKFLOW.md` — character approval workflow: /lasombra approve, edit, update, delete; full roster API
- `docs/RELEASE_2026-06-18_COTERIE_SYSTEM.md` — full coterie lifecycle: player proposal/formation, background donation, XP spend donation, domain ratings, /coterie status bot command, CC schema v7 backgrounds field
- `docs/RELEASE_2026-07-10_SETTINGS_CONTROL_PANEL.md` — Settings page control-panel redesign: left sub-nav, cross-section search, grouped channel IDs with "used by" badges, Integrations values + why-change copy
- `docs/RELEASE_2026-07-10_SCENE_REQUESTS.md` — `/scene request` queue: player asks for a scene with an SPC, ST Claim/Reject buttons with atomic claim + cubby-channel outcome notification
- `docs/RELEASE_2026-10-11_PLOT_SCENES.md` — plot scene tracking: staff `/scene start`/`/scene end` and `/plot` timeline/export
- `docs/RELEASE_2027-01-04_SERVER_TIME.md` — Server Time: one web-owned schedule, a new game at Night 1 on 2027-01-04; go-live runbook
- `docs/RELEASE_2026-12-26_AGENT_FLEET.md` — **latest release notes** (agent fleet release: the CHANGELOG's former Unreleased section)


<!-- paddock-crew -->
Follow .paddock/RULES.md for Paddock coordination and evidence.
<!-- paddock-crew -->
