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
- At most two automatic repair/review rounds (one narrow exception: see "Repair rounds"
  in the fleet section below). Changed source invalidates final review;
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
- File follow-up issues. Do not add `needs-staff-testing` (it pings the staff role on the
  next dev deploy): draft the request in the `needs-owner` issue and let the owner label it.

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
- Repair rounds: the exception to the two-round limit above. The coordinator may allow
  one third round without the owner only when every remaining finding is wording or docs with no
  behaviour change, and must record that decision in the run's evidence. Anything else
  parks the PR and goes to `needs-owner`.

**Enforcement.** `.claude/settings.json` binds Claude Code sessions only, and only the
commands it pattern-matches; Codex children are bound by these rules and `AGENTS.md`
alone. GitHub's `main` ruleset enforces a PR, a passing up-to-date `test-and-lint` and
resolved threads, but 0 approvals: the two-review merge condition above is held by this
rule. Fleet Claude sessions must run in auto mode, not bypass-permissions mode: the deny
list applies in both, but in auto mode unlisted commands also go through Claude Code's
safety check instead of running unchecked. The owner sets the mode; check it before
starting fleet work. Treat every hard stop as binding whether or not a tool blocks it.

**Models and delegation.** Use the cheapest binding that fits the role in
`.paddock/crew.json` (local to the main checkout): a mid-size model for coordination and building, a small model for
mechanical edits, high effort reserved for code review and for ruling-heavy process
review. One builder at a time unless work is in separate host-created worktrees.

**Reporting.** Each merged PR's description states what changed, the checks run with
counts, both review receipts, and anything left open. Keep a daily digest in the
`needs-owner` issue or the coordinator thread: merged, in review, parked and why, open
owner questions, and prod deploys waiting for approval.
