#!/usr/bin/env python3
"""Post the dev deploy outcome to Discord, with staff testing requests.

Run by the Notify Discord step of .github/workflows/deploy-web-dev.yml from a
copy taken from the workflow commit, never from the application checkout.
Everything it needs arrives in environment variables. GitHub access is read
only. Standard library only.

A testing request is made only after a verified rollout, for an issue that is
labelled needs-staff-testing, has a complete "Staff test plan" for dev-web and
has a linked pull request whose commit is contained in the deployed SHA. The
format is documented in docs/DEV_ENVIRONMENT.md.

When the deploy command succeeded but the serving image or the health check was
not verified, staff are asked to check the site instead. That message makes no
GitHub lookups and names no feature to test.

Exit status is 1 when Discord did not accept the message. The workflow step is
continue-on-error, so that is visible without failing the deployment.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

LABEL = "needs-staff-testing"
DEV_URL = "https://dev.mcbn.jkomg.us"
USER_AGENT = "mcbn-deploy-notifier"
TIMEOUT = 15
# All GitHub lookups together, so a slow API still leaves time to post within the
# workflow step's limit.
LOOKUP_SECONDS = 90
MAX_PAGES = 20

# Discord limits: content 2000, embed title 256, description 4096, 10 embeds
# and 6000 characters across all embeds. TOTAL_BUDGET leaves a margin.
MAX_EMBEDS = 10
MAX_TITLE = 256
MAX_DESCRIPTION = 4096
TOTAL_BUDGET = 5800
FIELD_LIMITS = (("where", 200), ("steps", 700), ("expected", 400), ("report", 300))
MAX_LISTED = 8

COLOR_OK = 3066993
COLOR_TEST = 3447003
COLOR_WARN = 15844367
COLOR_FAIL = 15158332
COLOR_SKIP = 9807270

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
IMAGE_RE = re.compile(r"[a-z0-9.-]+(?:/[a-z0-9._-]+)+@sha256:[0-9a-f]{64}")
ROLE_RE = re.compile(r"^[0-9]{15,25}$")


class MetadataError(Exception):
    """GitHub could not be read. The message is safe to show."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # A followed redirect would resend the token elsewhere, or turn the webhook
    # POST into a GET that "succeeds" without delivering anything.
    def redirect_request(self, *args, **kwargs):
        return None


def _open(url, data, headers, method):
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    opener = urllib.request.build_opener(_NoRedirect)
    with opener.open(request, timeout=TIMEOUT) as response:
        return response.getcode(), response.read()


# --- GitHub (read only) ------------------------------------------------------

PR_FIELDS = """
fragment pr on PullRequest {
  number state headRefOid
  mergeCommit { oid }
  repository { nameWithOwner }
  headRepository { nameWithOwner }
}
"""

ISSUES_QUERY = """
query($owner: String!, $name: String!, $labels: [String!], $cursor: String) {
  repository(owner: $owner, name: $name) {
    issues(first: 50, after: $cursor, labels: $labels, states: [OPEN, CLOSED],
           orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number title body
        closedByPullRequestsReferences(first: 20, includeClosedPrs: true) {
          pageInfo { hasNextPage endCursor }
          nodes { ...pr }
        }
      }
    }
  }
}
""" + PR_FIELDS

ISSUE_PRS_QUERY = """
query($owner: String!, $name: String!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      closedByPullRequestsReferences(first: 50, after: $cursor, includeClosedPrs: true) {
        pageInfo { hasNextPage endCursor }
        nodes { ...pr }
      }
    }
  }
}
""" + PR_FIELDS

PR_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) { ...pr }
  }
}
""" + PR_FIELDS


class GitHub:
    def __init__(self, env):
        self.repo = env["GITHUB_REPOSITORY"]
        self.owner, self.name = self.repo.split("/", 1)
        self.token = env.get("GH_TOKEN", "")
        self.api = env.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
        self.graphql_url = env.get("GITHUB_GRAPHQL_URL", "https://api.github.com/graphql")
        self._included = {}
        self._deadline = time.monotonic() + LOOKUP_SECONDS

    def _request(self, url, payload=None):
        if time.monotonic() >= self._deadline:
            raise MetadataError("GitHub lookups ran out of time")
        headers = {"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        data = None
        if payload is not None:
            data = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        try:
            _, body = _open(url, data, headers, "POST" if data else "GET")
            result = json.loads(body.decode("utf-8"))
        except urllib.error.HTTPError as error:
            raise MetadataError("GitHub API returned HTTP %d" % error.code)
        except Exception as error:  # network, timeout, malformed response
            raise MetadataError("GitHub API request failed (%s)" % type(error).__name__)
        if not isinstance(result, dict):
            raise MetadataError("GitHub API returned an unexpected response")
        return result

    def graphql(self, query, **variables):
        variables.update(owner=self.owner, name=self.name)
        result = self._request(self.graphql_url, {"query": query, "variables": variables})
        data = result.get("data")
        if result.get("errors") or not data or not data.get("repository"):
            raise MetadataError("GitHub GraphQL query returned errors")
        return data["repository"]

    def commit_title(self, sha):
        result = self._request("%s/repos/%s/commits/%s" % (self.api, self.repo, sha))
        lines = str((result.get("commit") or {}).get("message") or "").splitlines()
        return lines[0] if lines else ""

    def contains(self, deployed, commit):
        """True when `commit` is `deployed` or one of its ancestors."""
        if not SHA_RE.match(commit or ""):
            raise MetadataError("pull request has no readable commit")
        if commit == deployed:
            return True
        if commit not in self._included:
            result = self._request(
                "%s/repos/%s/compare/%s...%s?per_page=1" % (self.api, self.repo, commit, deployed)
            )
            base = (result.get("merge_base_commit") or {}).get("sha")
            if not base:
                raise MetadataError("GitHub compare returned no merge base")
            # The merge base of an ancestor and its descendant is the ancestor.
            self._included[commit] = base == commit
        return self._included[commit]


def _next_cursor(page_info, previous):
    if not page_info.get("hasNextPage"):
        return None
    cursor = page_info.get("endCursor")
    if not cursor or cursor == previous:
        raise MetadataError("GitHub pagination did not advance")
    return cursor


# --- Staff test plan ---------------------------------------------------------

HEADING_RE = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)[ \t#]*$")
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
FIELD_RE = re.compile(
    r"^(?:\*\*|__)?(environment|where|steps|expected|report|testing pr)"
    r"(?:\*\*|__)?[ \t]*:(?:\*\*|__)?[ \t]*(.*)$",
    re.IGNORECASE,
)


def _lines_outside_fences(lines):
    """Yield (line, inside_code_fence)."""
    fence = None
    for line in lines:
        match = FENCE_RE.match(line)
        if fence is None:
            if match:
                fence = match.group(1)
                yield line, True
                continue
            yield line, False
        else:
            if match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence):
                fence = None
            yield line, True


def _sections(body):
    """Return the text of every non-empty "Staff test plan" section."""
    body = re.sub(r"<!--.*?(-->|\Z)", "", body or "", flags=re.DOTALL)
    sections, current, level = [], None, 0
    for line, fenced in _lines_outside_fences(body.replace("\r\n", "\n").split("\n")):
        heading = None if fenced else HEADING_RE.match(line)
        if heading:
            depth = len(heading.group(1))
            title = heading.group(2).strip().strip("*_").rstrip(":").strip().lower()
            if current is not None and depth <= level:
                sections.append(current)
                current = None
            if title == "staff test plan":
                if current is not None:
                    sections.append(current)
                current, level = [], depth
                continue
        if current is not None:
            current.append(line)
    if current is not None:
        sections.append(current)
    texts = ["\n".join(section).strip() for section in sections]
    return [text for text in texts if text and text != "_No response_"]


def _has_content(value):
    value = re.sub(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]*", "", value, flags=re.MULTILINE)
    return value.strip() != "_No response_" and bool(re.search(r"[^\W\d_]", value))


def parse_plan(body):
    """Return (fields, testing_pr_numbers, plan_problem, directive_problem)."""
    sections = _sections(body)
    if not sections:
        return {}, [], "no Staff test plan", None
    if len(sections) > 1:
        return {}, [], "more than one Staff test plan section", None

    fields, numbers, current = {}, [], None
    duplicate, directive_problem = None, None
    for line, fenced in _lines_outside_fences(sections[0].split("\n")):
        match = None if fenced else FIELD_RE.match(line)
        if match:
            key, rest = match.group(1).lower(), match.group(2).strip()
            if key == "testing pr":
                number = re.match(r"^#([0-9]{1,9})$", rest)
                if number:
                    numbers.append(int(number.group(1)))
                elif "://" not in rest:
                    directive_problem = "unreadable Testing PR line (use `Testing PR: #123`)"
                else:
                    directive_problem = "Testing PR lines take `#123`, not a URL"
                continue
            if key in fields:
                duplicate = key
            current = key
            fields[key] = [rest]
        elif current:
            fields[current].append(line)
    fields = {key: "\n".join(value).strip() for key, value in fields.items()}

    problem = None
    environment = fields.get("environment", "").strip("`* ").lower()
    missing = [key.title() for key, _ in FIELD_LIMITS if not _has_content(fields.get(key, ""))]
    if duplicate:
        problem = "%s appears twice" % duplicate.title()
    elif not environment:
        problem = "no Environment (must be dev-web)"
    elif environment != "dev-web":
        problem = "unsupported Environment (this web-only deploy needs dev-web)"
    elif missing:
        problem = "empty or missing " + ", ".join(missing)
    return fields, numbers, problem, directive_problem


# --- Testing queue -----------------------------------------------------------

def _labelled_issues(github, errors):
    cursor = None
    for _ in range(MAX_PAGES):
        page = github.graphql(ISSUES_QUERY, labels=[LABEL], cursor=cursor)["issues"]
        for issue in page["nodes"]:
            yield issue
        cursor = _next_cursor(page["pageInfo"], cursor)
        if cursor is None:
            return
    errors.append("stopped after %d pages of labelled issues" % MAX_PAGES)


def _linked_prs(github, issue):
    connection = issue["closedByPullRequestsReferences"]
    prs = list(connection["nodes"])
    cursor = _next_cursor(connection["pageInfo"], None)
    for _ in range(MAX_PAGES):
        if cursor is None:
            return prs
        issue_node = github.graphql(ISSUE_PRS_QUERY, number=issue["number"], cursor=cursor)["issue"]
        connection = issue_node["closedByPullRequestsReferences"]
        prs.extend(connection["nodes"])
        cursor = _next_cursor(connection["pageInfo"], cursor)
    raise MetadataError("too many linked pull requests")


def _repo_name(pr, key):
    return str((pr.get(key) or {}).get("nameWithOwner") or "").lower()


def _implementation_commit(github, pr):
    """The commit that proves this repository's PR is in a build, or None if it cannot count."""
    if pr.get("state") == "MERGED":
        return (pr.get("mergeCommit") or {}).get("oid") or ""
    if pr.get("state") == "OPEN" and _repo_name(pr, "headRepository") == github.repo.lower():
        return pr.get("headRefOid") or ""
    return None


def _assess(github, issue, deployed):
    """Classify one labelled issue as ready, incomplete or not in this build."""
    result = {"number": int(issue["number"]), "title": str(issue.get("title") or "")}
    fields, directives, problem, directive_problem = parse_plan(issue.get("body"))
    if problem:
        return dict(result, kind="incomplete", reason=problem)

    problems = [directive_problem] if directive_problem else []
    prs = {}
    try:
        for pr in _linked_prs(github, issue):
            # Another repository can close this issue; its PR numbers are not ours.
            if _repo_name(pr, "repository") == github.repo.lower():
                prs[pr["number"]] = pr
    except MetadataError as error:
        problems.append("linked pull requests could not all be read: %s" % error)
    for number in directives:
        if number in prs:
            continue
        try:
            pr = github.graphql(PR_QUERY, number=number)["pullRequest"]
            if not pr:
                raise MetadataError("not found")
            prs[number] = pr
        except MetadataError as error:
            problems.append("Testing PR #%d could not be read: %s" % (number, error))

    included, excluded, candidates = [], [], 0
    for number, pr in sorted(prs.items()):
        # An active implementation in a fork cannot be silently dropped when
        # another PR for the same issue is already included in this build.
        if pr.get("state") == "OPEN" and _repo_name(pr, "headRepository") != github.repo.lower():
            problems.append("PR #%d has an unverifiable fork head" % number)
            continue
        commit = _implementation_commit(github, pr)
        if commit is None:
            continue
        candidates += 1
        try:
            (included if github.contains(deployed, commit) else excluded).append(number)
        except MetadataError as error:
            problems.append("could not check whether PR #%d is in this build: %s" % (number, error))

    # A plan may depend on several PRs. An older included PR must not make
    # a newer missing or unverifiable implementation look ready for testing.
    if problems:
        return dict(result, kind="incomplete", reason="; ".join(problems))
    if included and excluded:
        return dict(result, kind="incomplete", reason="; ".join(
            "PR #%d is not in this build" % number for number in excluded))
    if included:
        return dict(result, kind="ready", fields=fields, included=included,
                    excluded=excluded, warnings=[])
    if not candidates:
        return dict(result, kind="incomplete",
                    reason="no linked implementation PR (use a closing keyword or `Testing PR: #123`)")
    return dict(result, kind="not_included")


def testing_queue(github, deployed):
    """Return (assessments, errors). Errors mean the queue may be incomplete."""
    assessments, errors = [], []
    try:
        if not SHA_RE.match(deployed):
            raise MetadataError("deployed SHA is not a full commit id")
        for issue in _labelled_issues(github, errors):
            assessments.append(_assess(github, issue, deployed))
    except MetadataError as error:
        errors.append(str(error))
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        errors.append("unexpected GitHub response (%s)" % type(error).__name__)
    return assessments, errors


# --- Message -----------------------------------------------------------------

def _truncate(text, limit):
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def safe_block(text):
    """Issue text kept readable, without mentions or disguised links."""
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text.replace("\r\n", "\n"))
    # "[label](url)" becomes "[label] (url)", so the real address is visible.
    return text.replace("](", "] (").replace("@", "@\u200b")


def safe_inline(text, limit):
    """A title or name on one line, with markdown escaped."""
    text = _truncate(" ".join(str(text).split()), limit)
    text = re.sub(r"([\\`*_~|\[\]()<>#])", r"\\\1", text)
    return text.replace("@", "@\u200b")


class Links:
    def __init__(self, env):
        server = env.get("GITHUB_SERVER_URL", "https://github.com").rstrip("/")
        self.repo = "%s/%s" % (server, env["GITHUB_REPOSITORY"])
        self.run = "%s/actions/runs/%s" % (self.repo, env.get("GITHUB_RUN_ID", ""))
        self.queue = "%s/issues?q=%s" % (
            self.repo, urllib.parse.quote("is:issue label:%s" % LABEL))

    def issue(self, number):
        return "%s/issues/%d" % (self.repo, number)

    def numbered(self, number):
        return "[#%d](%s)" % (number, self.issue(number))

    def commit(self, sha):
        return "[`%s`](%s/commit/%s)" % (sha[:7], self.repo, sha) if SHA_RE.match(sha) else "unknown commit"


def _context_line(env, links):
    branch = _truncate(" ".join(env.get("DEPLOY_BRANCH", "").split()), 100).replace("`", "'")
    parts = ["Branch `%s`" % (branch or "unknown"), links.commit(env.get("DEPLOY_SHA", ""))]
    number = env.get("PR_NUMBER", "")
    if number.isdigit():
        parts.append("[PR #%s](%s/pull/%s)" % (number, links.repo, number))
    return " · ".join(parts)


def _embed(title, description, color):
    return {"title": _truncate(title, MAX_TITLE),
            "description": _truncate(description, MAX_DESCRIPTION), "color": color}


def _message(embeds, role=None, content=None):
    message = {"allowed_mentions": {"parse": []}, "embeds": embeds}
    if role:
        message["allowed_mentions"]["roles"] = [role]
    if content:
        message["content"] = content
    return message


def _issue_embed(item, links):
    url = links.issue(item["number"])
    lines, truncated = [], False
    for key, limit in FIELD_LIMITS:
        value = safe_block(item["fields"][key])
        if len(value) > limit:
            value, truncated = _truncate(value, limit), True
        if value.count("```") % 2:
            value += "\n```"
        lines.append("**%s:**%s%s" % (key.title(), "\n" if "\n" in value else " ", value))
    if truncated:
        lines.append("_Plan shortened._ [Read the full plan](%s)" % url)
    lines.append("In this build: %s" % ", ".join("PR #%d" % n for n in item["included"]))
    if item["excluded"]:
        lines.append("⚠️ Linked but NOT in this build: %s"
                     % ", ".join("PR #%d" % n for n in item["excluded"]))
    if item["warnings"]:
        lines.append("⚠️ " + _truncate("; ".join(item["warnings"]), 300))
    lines.append("[Report results on the issue](%s)" % url)
    embed = _embed("#%d %s" % (item["number"], safe_inline(item["title"], 150)),
                   "\n".join(lines), COLOR_TEST)
    embed["url"] = url
    return embed


def _listed(entries, links):
    shown = entries[:MAX_LISTED]
    if len(entries) > MAX_LISTED:
        shown.append("…and %d more: [labelled issues](%s)" % (len(entries) - MAX_LISTED, links.queue))
    return "\n".join(shown)


def success_message(env, links, github, role):
    sha = env["DEPLOY_SHA"]
    try:
        title = github.commit_title(sha)
    except MetadataError as error:
        print("::warning::Commit title unavailable: %s" % error)
        title = ""
    assessments, errors = testing_queue(github, sha)
    ready = [a for a in assessments if a["kind"] == "ready"]
    incomplete = [a for a in assessments if a["kind"] == "incomplete"]
    waiting = [a for a in assessments if a["kind"] == "not_included"]
    print("Testing queue: ready=%d incomplete=%d not_in_build=%d errors=%d"
          % (len(ready), len(incomplete), len(waiting), len(errors)))

    lines = [_context_line(env, links)]
    if title:
        lines.append(safe_inline(title, 200))
    lines.append("[Open the dev site](%s) · web only, the Discord bot is not deployed" % DEV_URL)
    if env.get("TRIGGER") == "workflow_run":
        lines.append("Automated: CI workflow succeeded (path-filtered, some jobs may have been "
                     "skipped). Serving image and health check verified.")
    else:
        lines.append("Automated: CI not verified (manual dispatch). Serving image and health "
                     "check verified.")

    mention = role if ready and ROLE_RE.match(role or "") else None
    if ready:
        lines.append("\n**Staff testing outstanding: %d issue(s).** Report on each issue; keep "
                     "`%s` until acceptance is complete." % (len(ready), LABEL))
        if not mention:
            print("::warning::DISCORD_STAFF_TESTING_ROLE_ID is missing or invalid; nobody was pinged.")
            lines.append("⚠️ The staff testing role is not configured, so nobody was pinged.")
    elif not errors and not incomplete:
        lines.append("No labelled staff-testing request is included in this build.")
    # Before the issue lists, so that shortening the message cannot drop it.
    if errors:
        print("::warning::Staff testing queue incomplete: %s" % "; ".join(errors))
        lines.append("\n⚠️ **The testing queue could not be fully read** (%s). This is not an "
                     "empty queue: check [labelled issues](%s)."
                     % (_truncate("; ".join(errors[:3]), 300), links.queue))
    if waiting:
        lines.append("Labelled but not in this build: %s"
                     % _truncate(", ".join(links.numbered(a["number"]) for a in waiting[:MAX_LISTED]), 700)
                     + (" and %d more" % (len(waiting) - MAX_LISTED) if len(waiting) > MAX_LISTED else ""))
    if incomplete:
        entries = ["%s: %s" % (links.numbered(a["number"]), _truncate(a["reason"], 160))
                   for a in incomplete]
        lines.append("\n⚠️ **Incomplete testing metadata, no test requested:**\n"
                     + _listed(entries, links))

    if ready:
        heading, color = "🧪 Dev web deployed: staff testing requested", COLOR_TEST
    elif incomplete or errors:
        heading, color = "⚠️ Dev web deployed: check the testing queue", COLOR_WARN
    else:
        heading, color = "🔧 Dev web deployed", COLOR_OK
    summary = _embed(heading, "\n".join(lines), color)

    # Add whole plans while they fit; link the rest.
    embeds, used = [summary], len(summary["title"]) + len(summary["description"])
    overflow = []
    reserve = 700
    for item in ready:
        embed = _issue_embed(item, links)
        size = len(embed["title"]) + len(embed["description"])
        if len(embeds) < MAX_EMBEDS and used + size + reserve <= TOTAL_BUDGET:
            embeds.append(embed)
            used += size
        else:
            overflow.append(item["number"])
    if overflow:
        more = "\n**Also to test:** " + ", ".join(links.numbered(n) for n in overflow[:MAX_LISTED])
        if len(overflow) > MAX_LISTED:
            more += " and %d more" % (len(overflow) - MAX_LISTED)
        more += " ([all labelled issues](%s))" % links.queue
        room = min(MAX_DESCRIPTION, TOTAL_BUDGET - (used - len(summary["description"])))
        summary["description"] = _truncate(summary["description"], room - len(more)) + more

    content = None
    if mention:
        content = "<@&%s> staff testing requested on dev web: %d issue(s)." % (mention, len(ready))
    return _message(embeds, mention, content)


def superseded_message(env, links):
    tip = env.get("CURRENT_TIP", "")
    moved = ("the branch now points at %s" % links.commit(tip)) if SHA_RE.match(tip) \
        else "the branch no longer exists"
    return _message([_embed(
        "⏭️ Dev deploy skipped: superseded",
        "%s\nNot deployed because %s. This run concludes with failure to block production promotion. No testing is requested for this commit."
        % (_context_line(env, links), moved),
        COLOR_SKIP)])


def _dev_state(env):
    deploy = env.get("DEPLOY_OUTCOME")
    verify = env.get("VERIFY_OUTCOME")
    smoke = env.get("SMOKE_OUTCOME")
    if verify == "success" and smoke != "success":
        return ("health check",
                "Dev was serving this commit, but its health check did not pass.")
    if verify == "success":
        return ("after the health check", "Dev may be serving this commit.")
    if deploy == "success":
        return ("serving revision check",
                "The deploy command succeeded, so dev may be serving this commit; it was not confirmed.")
    if deploy in ("failure", "cancelled"):
        return ("Cloud Run deploy",
                "The rollout did not complete. What dev is serving was not checked.")
    return ("before the Cloud Run deploy", "This run did not start a rollout.")


def _advice(env, cancelled):
    if env.get("DEPLOY_BRANCH") == "main":
        # Only "from this run": any other successful dev run still triggers the
        # production workflow, which takes main's tip.
        advice = "Production promotion from this run is blocked; other successful dev runs " \
                 "can still redeploy `main`."
        if not cancelled:
            advice = "This commit is already on `main`: investigate. " + advice
        return advice
    return "This commit was not validated on dev." if cancelled \
        else "**Do not merge** until this is resolved."


def failure_message(env, links, cancelled):
    stage, state = _dev_state(env)
    advice = _advice(env, cancelled)
    heading = "🚫 Dev deploy cancelled or timed out" if cancelled else "❌ Dev deploy failed"
    body = "%s\nStopped at: %s. %s\n%s\nNo testing is requested. [Workflow logs](%s)" % (
        _context_line(env, links), stage, state, advice, links.run)
    return _message([_embed(heading, body, COLOR_SKIP if cancelled else COLOR_FAIL)])


def health_check_message(env, links, role):
    """The deploy command succeeded but the rollout was not verified."""
    verify = env.get("VERIFY_OUTCOME") or "not run"
    smoke = env.get("SMOKE_OUTCOME") or "not run"
    if verify == "success":
        heading = "🩺 Check dev web: image confirmed, health check not passed"
        stage = "health check"
        warning = ("⚠️ **The health check did not pass.** The serving revision matched the "
                   "expected image when it was checked, so this build may be broken.")
    else:
        heading = "🩺 Check dev web: serving image NOT confirmed"
        stage = "serving revision check"
        warning = ("⚠️ **The serving image was not confirmed.** The deploy command succeeded, "
                   "but dev may be serving this commit or another build.")

    image = env.get("EXPECTED_IMAGE", "")
    number = env.get("PR_NUMBER", "")
    if number.isdigit():
        report = "on [PR #%s](%s/pull/%s)" % (number, links.repo, number)
    else:
        report = "in a [new issue](%s/issues/new) that links [this workflow run](%s)" % (
            links.repo, links.run)
    # A run that claims success was not blocked from promoting anything.
    advice = "The run reported success without a verified rollout." \
        if env.get("JOB_STATUS") == "success" else _advice(env, cancelled=False)

    lines = [
        "Expected: " + _context_line(env, links),
        "Stopped at: %s (serving revision check: %s, health check: %s)" % (stage, verify, smoke),
        warning,
        "Expected image: " + ("`%s`" % image if IMAGE_RE.fullmatch(image) else "not available"),
        "\n**Please check:**",
        "1. Open [the dev site](%s) and sign in." % DEV_URL,
        "2. Check that your usual pages load and basic actions work.",
        "3. Read the [workflow logs](%s) for what the checks saw." % links.run,
        "The site has no version display, so it cannot show which build is running. "
        "Confirming the exact image needs a maintainer with Cloud Run access.",
        "**Report** what you find %s." % report,
        "\n%s No feature testing is requested." % advice,
    ]
    mention = role if ROLE_RE.match(role) else None
    content = None
    if mention:
        content = "<@&%s> please check dev web health: the latest deploy was not verified." % mention
    else:
        print("::warning::DISCORD_STAFF_TESTING_ROLE_ID is missing or invalid; nobody was pinged.")
        lines.append("⚠️ The staff testing role is not configured, so nobody was pinged.")
    return _message([_embed(heading, "\n".join(lines), COLOR_FAIL)], mention, content)


def build_message(env, github):
    links = Links(env)
    status = env.get("JOB_STATUS", "")
    if status == "cancelled":
        return failure_message(env, links, cancelled=True)
    if env.get("SUPERSEDED") == "true":
        return superseded_message(env, links)
    role = env.get("STAFF_TESTING_ROLE_ID", "").strip()
    outcomes = [env.get(k) for k in ("DEPLOY_OUTCOME", "VERIFY_OUTCOME", "SMOKE_OUTCOME")]
    # The deploy went through, but nothing shows dev is right: ask someone to look.
    if env.get("SUPERSEDED") == "false" and outcomes[0] == "success" \
            and outcomes[1:] != ["success"] * 2:
        return health_check_message(env, links, role)
    if status != "success":
        return failure_message(env, links, cancelled=False)
    if env.get("SUPERSEDED") != "false" or outcomes != ["success"] * 3:
        return _message([_embed(
            "⚠️ Dev deploy outcome not confirmed",
            "%s\nThe run reported success without a verified rollout. No testing is requested. "
            "[Workflow logs](%s)" % (_context_line(env, links), links.run),
            COLOR_WARN)])
    return success_message(env, links, github, role)


def send(webhook, message):
    """Deliver once. Never prints the webhook address."""
    try:
        status, _ = _open(webhook, json.dumps(message).encode(),
                          {"Content-Type": "application/json", "User-Agent": USER_AGENT}, "POST")
    except urllib.error.HTTPError as error:
        print("::error::Discord rejected the deploy notification (HTTP %d)." % error.code)
        return False
    except Exception as error:  # the message of some of these includes the URL
        print("::error::Deploy notification was not delivered (%s)." % type(error).__name__)
        return False
    print("Deploy notification delivered (HTTP %d)." % status)
    return True


def main(env=None):
    env = dict(os.environ if env is None else env)
    webhook = env.get("DISCORD_DEPLOY_WEBHOOK", "")
    if not webhook:
        print("DISCORD_DEPLOY_WEBHOOK is not set; no notification sent.")
        return 0
    message = build_message(env, GitHub(env))
    return 0 if send(webhook, message) else 1


if __name__ == "__main__":
    sys.exit(main())
