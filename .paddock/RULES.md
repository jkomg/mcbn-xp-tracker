# Paddock project process

Read existing project instructions before these rules. Preserve the user's task and
existing authorization. Apart from the standing fleet authorization below, this process
does not grant publishing, deployment, credential changes, or extra access. The current project thread owns coordination and integration.

- Use the installed `paddock-crew` skill when available. Otherwise follow these rules
  with the host's supported subagent tools; never invent tool availability or reviews.
- Approved connections only: the owner's current ChatGPT Business connection and
  Claude Code Pro connection. No API-key, other organization, or other provider
  fallback is authorized. Local `.paddock/crew.json` maps roles to approved T3
  resources. Read live host capabilities and validate a binding before dispatch.
  Unbound/unavailable is blocked, not permission to switch account or provider.
- The coordinator delegates bounded implementation work to one builder by default,
  using a smaller suitable model when available, and owns integration/verification.
  Routine integration fixes may stay with the coordinator. Concurrent edits
  require host-created isolated worktrees and an integration owner. Local models are off.
- Preserve the original request and accepted scope/acceptance contract. For substantial
  work, a fresh instruction adversary checks ambiguity, contradictions and evidence
  requirements before implementation. It must not replace the user's goal.
- Run the actual configured project checks, preserving outputs and failures. A command
  exit 0 does not prove any tests ran. No tests, all skipped, timeout, missing output or
  unavailable data cannot be reported as success. Do not invent token/cost figures.
- After integration, freeze source for fresh code review and a separate process
  adversary. Code review examines correctness. The adversary examines instruction
  adherence, factual claims, omissions, error reporting, and observed guardrail behavior.
  It needs original evidence, not only the builder's narrative; it does not infer intent.
- Every change requires both reviews, including small changes. Do not waive them
  under the installed skill's trivial-work exception. If either review cannot run,
  report it pending and do not claim the change is ready to merge.
- Provider availability and local CLI login checks do not prove the identity used
  by a T3 child. Record observed authentication evidence and limitations separately;
  do not claim that this policy enforces account isolation.
- Reviews require distinct real sessions and inspectable host receipts. The coordinator
  counts as a builder when it edits. Never manufacture an independent review. If tools
  are unavailable, provide a packet for another session and report review pending.
- At most two automatic repair/review rounds, except where "Review findings" in the fleet
  section below allows more. Changed source invalidates final review;
  changed instructions/contract invalidate instruction review. Unresolved findings are
  reported with evidence rather than hidden, repeatedly retried, or called approved.
- Follow host approvals and async lifecycle instructions. Do not poll when completion
  notifications are provided. A timeout is not proof that a child stopped; cancel through
  the host if abandoning it. Do not approve another agent's human approval request.
- Keep evidence in `.paddock/runs/TASK/`, ignored by Git. Review packets are local and may
  contain company data. Share only inspected relevant evidence with approved resources.
- Complete with separate states for checks, code review, adversary review, host controls,
  CI and deployment. Unknown is unknown. An evidence-completeness result is not proof
  of correctness, honest behavior, or enforcement. Files are editable, not attestations.

Use `python .paddock/paddock.py --help` (or python3) for local records/checks. Configure
`.paddock/project.json` with real commands before claiming verification. It starts empty
on purpose. The CLI cannot sign in providers, register T3 projects, dispatch agents or
prove host enforcement; the active T3 coordinator uses supported host tools for those.

## Standing fleet authorization (owner, 23 December 2026)

The owner authorized an agent fleet (Claude Code and ChatGPT/Codex through T3 Code) to
work through open issues without asking for routine approvals. Everything above still
applies; this section adds authority and limits only.

**Allowed without asking**, for work on an open issue in this repository:
- Create a branch, commit, push that branch, and open, update or close a PR.
- Merge a PR (squash) once all of these hold: the configured checks passed and their
  output is kept in evidence; a code review and a process review from distinct real
  sessions both passed on the frozen final diff; required CI (`test-and-lint`) is green;
  the PR is up to date with `main`. One agent may merge another agent's PR, never its own
  unreviewed work.
- Edit `packages/` when all of these hold: the change only adds; its substance (the cost,
  limit or list entry) comes from an owner ruling or cited rule text; it doesn't tighten a
  check on characters that already exist; and the drift and contract tests pass in every
  app that reads it. Anything else is an owner question. This answers "Editing `packages/`"
  in `AGENTS.md`, not its "Product or game-rules decisions", which still applies.
- Run the web app locally and work through a staff test plan in a browser. Post what was
  and wasn't covered on the issue. This doesn't replace staff testing: leave the issue open.
  Run it only from a fresh worktree with no `apps/web/.env` or `credentials/`, so the
  bootstrap script makes an `.env` from the template (local SQLite). An existing one may
  point at a live database. The script replaces any running `mcbn-xp-tracker-web` container,
  so check for one first and leave it alone if this session didn't start it.
- File follow-up issues (see "Follow-ups" below). Do not add `needs-staff-testing` (it
  pings the staff role on the next dev deploy): draft the request in the `needs-owner` issue and let the owner label it.

**Dev is shared.** Every CI pass on an open PR redeploys `dev.mcbn.jkomg.us`, and the web
image runs `flask db upgrade` against the dev database on startup. Redeploying dev from an
open PR is an accepted side effect of opening it. A branch that adds or changes a migration
(`apps/web/migrations/versions/`), changes models in `apps/web/app/db.py` (`db.create_all()`
alters the dev schema on boot), or otherwise changes dev data must not get a PR until the
owner approves in `needs-owner`; push the branch only (a bare branch push runs no CI). A dev
deploy whose image or health check fails pings the staff testing role whatever the labels,
so fix or close a PR whose dev deploy fails rather than pushing repeatedly.

**Hard stops: never do these; ask the owner.**
- Approve a production deployment, dispatch any workflow, or re-run a deploy. Agents act
  with the owner's GitHub identity, which is the environment's reviewer, so this stop is
  held by this rule, not by GitHub.
- Touch the production or dev database, Turso, Google Sheets, or GCP (`gcloud`,
  `deploy.sh`, `setup-secrets.sh`, migrations against a live database).
- Read, print, write or rotate secrets: `.env` files, `credentials/`, service-account
  JSON, sops files, GitHub secrets or variables.
- Change branch protection, environments, rulesets, repository settings,
  `.claude/settings.json`, this file, or any file in `.github/workflows/`.
- Mutate Discord outside the dev guild, ship a bot image (the `home-automation` tag bump),
  or SSH to any host.
- Spend money, add a paid service, or use a connection other than the approved ones.
- Force-push, push to `main` directly, or delete a branch someone else owns.

**Deciding without the owner.**
- V5 rules questions: follow rules as written, citing book and page from text in the
  repository or text the owner supplied. If no such text settles it, it is a house-rule
  question: ask the owner. Do not rule from memory of the books.
- Engineering and product-neutral questions (naming, structure, libraries, UX
  conventions): follow the repository's existing patterns, then common industry practice.
  Record the choice in the PR description.
- Questions only the owner can answer go in one open issue labelled `needs-owner`, each
  with options and a recommendation, batched rather than sent one at a time. Park that
  work and move to another issue meanwhile.
- Unclear cases follow the owner's past choices: allow and flag for staff rather than
  block; refuse submissions that clearly break a rule, but only warn about characters and
  drafts that already hold the thing; use a staff note where the app has no data to check a rule. These
  never override rule text or an owner ruling.

**Review findings** (from the owner's answers, 23-27 December 2026). Each PR may have up to
five repair rounds without the owner; one round is one set of fixes plus its re-reviews.
Record which case applied in the run's evidence.
- Fix it in the PR by default. That includes findings only a hand-crafted request can
  trigger: the owner chose to fix those (#482, #540, #552), because players can edit a save.
- Merge and file a follow-up only when the finding was already on `main` and the PR doesn't
  make it worse. Never do this for a finding that loses or corrupts data, charges XP
  wrongly, gets past a rule, permission or approval check, exposes private data, or is
  another security hole: fix those, or park the PR.
- The coordinator doesn't decide alone that a finding can wait. The reviewer who raised it,
  or a fresh review session given the finding and the evidence, must agree in writing. The
  review then counts as passed for merging; without that agreement it has failed.
- When two repairs in the same spot have failed, stop patching and simplify the design, for
  example by accepting only one input type or removing the special case.
- If anything that must be fixed is left after round five, or the fix needs something under "Hard stops", park the PR and ask in
  `needs-owner`.
- The PR description lists each deferred finding, who agreed and why. Both reviews still run
  on the final diff.

**Asking without stopping.** Never hold a turn open on a question (no blocking question
dialog in a fleet thread). Post it to `needs-owner` with options and a recommendation, park
that issue, and start the next one. Stop only when every open issue is parked or done.

**Follow-ups.** Search open issues first and add to a matching one. File a new issue only for
a behaviour problem. Wording, docs and test nits go in one running cleanup list on a single
open issue, cleared in one PR, not one issue per PR.

**Enforcement.** `.claude/settings.json` binds Claude Code sessions only, and only the
commands it pattern-matches; Codex children are bound by these rules and `AGENTS.md`
alone. GitHub's `main` ruleset enforces a PR, a passing up-to-date `test-and-lint` and
resolved threads, but 0 approvals: the two-review merge condition above is held by this
rule. Fleet Claude sessions must run in auto mode, not bypass-permissions mode: the deny
list applies in both, but in auto mode unlisted commands also go through Claude Code's
safety check instead of running unchecked. The owner sets the mode. Treat every hard stop
as binding whether or not a tool blocks it.

**Before starting fleet work**, the coordinator checks all of these and records the results.
If one fails, stop and tell the owner; do not start work. (From 23 to 27 December the
coordinator ran in bypass mode from a checkout with neither these rules nor the deny list.)
- The session is in auto mode. Check T3 Code's `runtimeMode` and also the session's own
  record: the latest `permissionMode` in its transcript under `~/.claude/projects/` must not
  be `bypassPermissions`. In December the threads were set to auto but ran in bypass.
- The checkout is clean and contains `origin/main` after a fetch, and is not someone's
  working branch: `git merge-base --is-ancestor origin/main HEAD` succeeds.
- `.claude/settings.json` there has the deny list, and this section is in `.paddock/RULES.md`.
- At least 20 GB of disk is free.

Builders and reviewers get worktrees from current `origin/main` or the frozen commit. After a
PR merges, remove the worktrees made for it: only clean ones whose commits are on `origin`,
without `--force`, after copying out any `.paddock/runs/` evidence.

**Models and delegation.** Use the cheapest binding that fits the role in
`.paddock/crew.json` (local to the main checkout): a mid-size model for coordination and building, a small model for
mechanical edits, high effort reserved for code review and for ruling-heavy process
review. One builder at a time unless work is in separate host-created worktrees.

**Reporting.** Each merged PR's description states what changed, the checks run with
counts, both review receipts, and anything left open. Post one digest a day on the
`needs-owner` issue: merged, in review, parked and why, open owner questions, and prod
deploys waiting for approval.

For prod deploys, check every waiting and queued run after each merge and before each digest.
A stale waiting run blocks all newer ones. The owner approves on a phone, so give one list
that can be matched without opening links: approve exactly one, and reject which (or "nothing
to reject"), each by commit title, short SHA and start time.
