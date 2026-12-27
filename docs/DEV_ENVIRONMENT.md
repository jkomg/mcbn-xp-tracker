# Dev Environment Setup

The dev Cloud Run service (`mcbn-xp-tracker-dev`) redeploys after **every successful CI
run, on any branch** — each push to an open PR and each push to `main`. A branch with no open
PR runs no CI and deploys nothing. Its isolated Turso DB means migration errors and startup
crashes surface in dev first.

> **Dev is shared.** Because there is no branch filter, a push to any open PR replaces
> whatever is currently deployed to `dev.mcbn.jkomg.us` and posts to Discord.
> Coordinate before pushing if someone else is testing there.

## One-time setup

### 1. Create the dev Turso database

```bash
turso db create mcbn-dev
turso db show mcbn-dev          # note the URL
turso db tokens create mcbn-dev # note the token
```

### 2. Add GCP secrets

```bash
echo "libsql+https://mcbn-dev-<your-org>.turso.io" | \
  gcloud secrets create mcbn-dev-database-url --data-file=- --project=mcbn-xp-tracker

echo "<token-from-step-1>" | \
  gcloud secrets create mcbn-dev-turso-auth-token --data-file=- --project=mcbn-xp-tracker
```

Grant the Cloud Run service account access to both secrets:

```bash
SA="$(gcloud run services describe mcbn-xp-tracker-dev \
  --region=us-central1 --project=mcbn-xp-tracker \
  --format='value(spec.template.spec.serviceAccountName)')"

for SECRET in mcbn-dev-database-url mcbn-dev-turso-auth-token; do
  gcloud secrets add-iam-policy-binding $SECRET \
    --member="serviceAccount:${SA}" \
    --role="roles/secretmanager.secretAccessor" \
    --project=mcbn-xp-tracker
done
```

### 3. Map the dev subdomain

Add a DNS CNAME record in your DNS provider:

```
dev.mcbn.jkomg.us  CNAME  ghs.googlehosted.com
```

Then create the Cloud Run domain mapping:

```bash
gcloud beta run domain-mappings create \
  --service=mcbn-xp-tracker-dev \
  --domain=dev.mcbn.jkomg.us \
  --region=us-central1 \
  --project=mcbn-xp-tracker
```

### 4. Add dev.mcbn.jkomg.us to Discord OAuth

In the Discord Developer Portal, add `https://dev.mcbn.jkomg.us/auth/callback` as an
allowed redirect URI for the bot's OAuth application.

## How it works

- `deploy-web-dev.yml` triggers after `CI` completes — on **any branch**, deliberately
  unfiltered so a PR can be tested on real infrastructure before it merges. CI for a fork is
  never deployed.
- **One deploy at a time.** All runs share one concurrency group. A running deploy is not
  cancelled; up to 100 runs wait their turn (`queue: max`). They start in the order they began
  waiting, which is not necessarily commit order.
- **Superseded commits are not deployed.** Once a run has its turn, it checks that its commit
  is still the head of its branch (a deleted branch counts as moved). A manual dispatch skips
  this check and always deploys the ref you chose.
- Builds the same Docker image and pushes it tagged with the commit SHA and `dev`
- Deploys to `mcbn-xp-tracker-dev` using `mcbn-dev-database-url` / `mcbn-dev-turso-auth-token`.
  It deploys by **digest**, not tag — see [Which image is deployed](#which-image-is-deployed)
- Checks, read-only, that one revision serves 100% of traffic with exactly that digest.
  The workflow no longer runs `update-traffic`, so **if someone pins traffic to an old
  revision by hand, dev deploys fail here** until it is put back:

  ```bash
  gcloud run services update-traffic mcbn-xp-tracker-dev --region us-central1 --to-latest
  ```

- Runs a 60s smoke test against `/api/health` — if the app crashes on startup (e.g. missing
  migration file), the smoke test fails
- Posts the outcome to Discord (`scripts/deploy_notifications.py`)

## Which image is deployed

What `docker push` reports is normally an *index*: a list holding the `linux/amd64` image
and BuildKit's build attestation. Cloud Run records the image inside it, so the two digests
differ (#502). The workflow therefore:

1. takes the digest from this run's own two push outputs, which must agree. The tags are
   never looked up afterwards, because another workflow can move them;
2. reads that digest from the registry and picks its one `linux/amd64` image;
3. deploys `…/mcbn-xp-tracker@sha256:<that image>` and later requires the serving revision
   to report exactly that (and the same `status.imageDigest`, when Cloud Run reports one).

Anything else — an unknown manifest type, no or several `linux/amd64` images, a platform
variant, a registry error — stops the run **before** the deploy. A push without an index is
accepted only when its config is the image just built. That comparison works on Docker's
classic image store only; with the containerd store such a push is refused. The build log of
the run that showed the problem points to the containerd store and an index.

The run's **Resolve runtime image** step logs `Commit <sha> runs as <image>`, which is how
to match an image on Cloud Run back to a commit. The site itself shows no version.

## Skipped runs and the production gate

| What you see | What happened |
|--------------|---------------|
| Run **Skipped**, no Discord message | CI failed or was for a fork, or the `main` commit had already been replaced when the run was created. Nothing was deployed and production was not triggered. |
| Run failed, "superseded" in the summary and Discord | The branch moved or was deleted while the run waited. Nothing was deployed. The resolver deliberately exits nonzero so this run cannot trigger production; Discord stays informational and unmentioned. |

Production (`deploy-web.yml`) is chained after this workflow. GitHub starts it after **every**
automatic dev run, because it records all of them against `main`, but its deploy job runs only
when the dev run succeeded and was for `main`. It tells by the dev run's title, which
`deploy-web-dev.yml` sets with `run-name`: `Dev deploy of main` (a manual dev dispatch from
`main` has the same title and also counts). After a feature-branch dev run the production run
shows as **Skipped** and never enters the `deploy-web-prod` queue. If the title changes in one
file only, production stops deploying automatically; the workflow test catches that.

It deploys the commit dev built (and skips if `main` has moved since). A failed or skipped dev
run promotes nothing, and a later feature-branch deploy no longer retries it: production waits
for the next successful dev run of `main`, or a manual dispatch by the owner.

Production runs from the current `deploy-web.yml` then wait on the `production` GitHub
Environment: its required reviewer (the owner) must approve the queued run in the Actions
UI before any step runs. A waiting run is not a failure. The superseded check runs after
approval, so an approved run can still skip if `main` moved while it waited. A waiting run holds the
`deploy-web-prod` concurrency group, so at most one newer run queues behind it (GitHub
replaces an older pending run with a newer one). If `main` moves while a run waits, approving
it only skips it, and the next run asks for approval again; reject a waiting run you know is
superseded instead.

Limits of the gate: repository admins can bypass it, and a manual dispatch from an older
branch or tag runs that ref's copy of the workflow, which has no `environment:` line. The
Cloud Run deploy key (`GCP_SA_KEY`) is a repository secret that the dev workflow also uses,
so that older copy can still deploy. Closing this needs a production-only key stored as a
`production` environment secret, with the dev key unable to deploy the prod service: a
credential change for the owner.

## Staff testing requests

A dev deploy asks staff to test specific issues. It is a request, not a record: nothing
marks a test as passed.

**To request a test**, give an issue:

1. the label `needs-staff-testing`;
2. a link to the implementation PR — a closing keyword in the PR (`Fixes #123`, which GitHub
   only links for PRs into `main`) or a `Testing PR: #456` line inside the plan, one PR per
   line, this repository only;
3. one section headed `Staff test plan` (any heading level), with every line below filled
   in. Labels start at the beginning of the line; bold is allowed.

```markdown
## Staff test plan

Environment: dev-web

**Where:** page or feature on https://dev.mcbn.jkomg.us

**Steps:**
1. First step
2. Second step

**Expected:** what should happen

**Report:** comment on this issue with pass/fail
```

`Environment` must be exactly `dev-web`. This deploy ships the web app only, so it cannot
ask for a bot test; the bot is deployed separately from `home-automation`.

**When a request is sent:** after a verified rollout, for each labelled issue, open or
closed, whose linked PR is in the deployed commit — the merge commit of a merged PR, or the
head of an open PR from this repository. PRs closed without merging do not count. If only
some of an issue's PRs are in the build, or any implementation link cannot be checked,
the issue is listed as incomplete and no test is requested for it.

**The label stays until staff accept the change**, so a request repeats on every later
deploy that includes it. Closing the issue is not a test result. Remove the label when
acceptance testing is done, and **also when the change is reverted**: the check is commit
ancestry, and a revert leaves the original commit in history. A cherry-picked or re-created
commit is, for the same reason, not recognised.

**Messages:** only the staff testing role is ever mentioned: when there is something to
test, or for a [health check](#health-check-requests). A labelled issue with a missing or
unusable plan or no linked PR is listed as incomplete. If GitHub cannot be read, the message says the queue is unknown
rather than empty. Issues beyond Discord's size limit are linked rather than quoted.

**Configuration:** the `DISCORD_DEPLOY_WEBHOOK` secret and the
`DISCORD_STAFF_TESTING_ROLE_ID` repository variable (see
[ENV_AND_SECRETS.md](ENV_AND_SECRETS.md)). Tests use a fake webhook, so check on the first
real request that role members were actually notified. A Discord error shows on the Notify
step but does not fail the deploy.

## Health check requests

If the deploy command succeeded but the serving image or the health check was not verified,
nothing shows that dev is right. Discord then asks the staff testing role to look at the
site. This applies to feature-branch deploys too.

- **Serving image NOT confirmed:** dev may be running the expected commit or another build.
- **Image confirmed, health check not passed:** the expected image was serving, and may be
  broken.

The message gives the expected commit, branch and image digest and links the workflow run.
Open the site, sign in, check that your usual pages load, and report on the PR the message
names, or in a new issue linking the run. The site has no version display: confirming which
image is running needs a maintainer with Cloud Run access.

The run still fails, so it promotes nothing to production, and no feature testing is
requested. Cancelled or superseded runs and failed deploy commands send no health check
request.

## Staff access on dev

Dev has its own allowlists, `mcbn-dev-discord-allowed-ids` and
`mcbn-dev-settings-admin-ids`, so someone who is staff in production can test as
an ordinary player. `setup-secrets.sh` and `update-staff-access.sh` only touch the
production ones. A change applies at the next dev deploy, and the person must log
out and back in. Staff added under Settings (`STAFF_MEMBER_*` rows, which
`seed-dev-turso.py` copies from production) count as well, so remove both.

## Local dev rule

**Never set `DATABASE_URL` to the production or dev Turso URL in your local `.env`.**
Local dev should use SQLite (the default when `DATABASE_URL` is unset).
Only Cloud Run services should connect to Turso.
