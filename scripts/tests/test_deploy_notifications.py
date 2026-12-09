"""Tests for scripts/deploy_notifications.py through its entry point.

GitHub and the Discord webhook are one local HTTP server, so requests, errors
and the delivered JSON are the real ones. Nothing leaves the machine.
"""
import contextlib
import importlib.util
import io
import json
import os
import socketserver
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "deploy_notifications.py"
SPEC = importlib.util.spec_from_file_location("deploy_notifications", SCRIPT)
notifier = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(notifier)

REPO = "jkomg/mcbn-xp-tracker"
ROLE = "1168649373731790948"
TOKEN = "fixture-github-token"
SECRET_PATH = "/webhook/123/fixture-webhook-secret"
IMAGE = ("us-central1-docker.pkg.dev/mcbn-xp-tracker/mcbn-repo/mcbn-xp-tracker@sha256:"
         "f2c215c494a4c3b8bebd06d4f7a8e0744bd100d4fb2d5848a39abec3b134c1a7")


def sha(n):
    return "%040x" % n


# A history: 1 - 2 - 3 (main), with 4 branching off 2.
PARENTS = {sha(1): None, sha(2): sha(1), sha(3): sha(2), sha(4): sha(2)}
DEPLOYED = sha(2)


def ancestors(commit):
    while commit:
        yield commit
        commit = PARENTS[commit]


# The shape of the real plan on issue #486.
PLAN = """### Problem statement
Purchases can only be undone one at a time.

## Staff test plan

Environment: dev-web

**Where:** [Dev character creator](https://dev.mcbn.jkomg.us) → Starting XP.

**Steps:**
1. Make several purchases.
2. Click **Reset Starting XP**, then cancel.

**Expected:** Cancel preserves the draft.

**Report:** Comment on this issue with pass/fail.
"""


def plan(environment="dev-web", extra="", **overrides):
    fields = {"Where": "Starting XP", "Steps": "1. Click reset",
              "Expected": "XP returns", "Report": "Comment here"}
    fields.update(overrides)
    lines = ["## Staff test plan", "", "Environment: %s" % environment]
    lines += ["%s: %s" % item for item in fields.items()]
    return "\n".join(lines) + "\n" + extra


def pull(number, commit=sha(2), state="MERGED", repo=REPO, head_repo=REPO, head=None):
    return {"number": number, "state": state,
            "headRefOid": head or (commit if state != "MERGED" else sha(4)),
            "mergeCommit": {"oid": commit} if state == "MERGED" else None,
            "repository": {"nameWithOwner": repo},
            "headRepository": {"nameWithOwner": head_repo}}


def issue(number, body=PLAN, prs=None, title="Add a reset button"):
    return {"number": number, "title": title, "body": body,
            "prs": [pull(number + 10)] if prs is None else prs}


class World:
    def __init__(self):
        self.pages = [[]]
        self.extra_pulls = {}
        self.fail_issue_page = None
        self.graphql_errors = False
        self.fail_compare = set()
        self.webhook_status = 204
        self.requests = []
        self.messages = []
        self.pr_page_size = 20


def page_of(items, cursor, size):
    start = int(cursor or 0)
    more = start + size < len(items)
    return items[start:start + size], {"hasNextPage": more,
                                       "endCursor": str(start + size) if more else None}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, payload=None, headers=()):
        body = b"" if payload is None else json.dumps(payload).encode()
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        world = self.server.world
        world.requests.append(("GET", self.path, dict(self.headers), None))
        prefix = "/repos/%s/" % REPO
        if self.path.startswith(prefix + "commits/"):
            return self.reply(200, {"commit": {"message": "Add a reset (#496)\n\nbody"}})
        if self.path.startswith(prefix + "compare/"):
            base, head = self.path[len(prefix + "compare/"):].split("?")[0].split("...")
            if base in world.fail_compare or base not in PARENTS:
                return self.reply(404, {"message": "Not Found"})
            head_line = list(ancestors(head))
            merge_base = next(c for c in ancestors(base) if c in head_line)
            status = ("identical" if base == head else "ahead" if merge_base == base
                      else "behind" if merge_base == head else "diverged")
            return self.reply(200, {"status": status, "merge_base_commit": {"sha": merge_base}})
        self.reply(404, {"message": "Not Found"})

    def do_POST(self):
        world = self.server.world
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        world.requests.append(("POST", self.path, dict(self.headers), payload))
        if self.path == SECRET_PATH:
            world.messages.append(payload)
            headers = [("Location", "/elsewhere")] if world.webhook_status == 302 else []
            return self.reply(world.webhook_status, headers=headers)
        if self.path != "/graphql":
            return self.reply(404)
        query, variables = payload["query"], payload["variables"]
        if world.graphql_errors:
            return self.reply(200, {"data": None, "errors": [{"message": "boom"}]})
        every = [i for page in world.pages for i in page]

        def connection(item, cursor):
            nodes, info = page_of(item["prs"], cursor, world.pr_page_size)
            return {"nodes": nodes, "pageInfo": info}

        if "issues(first" in query:
            index = int(variables.get("cursor") or 0)
            if index == world.fail_issue_page:
                return self.reply(502, {"message": "Bad Gateway"})
            more = index + 1 < len(world.pages)
            nodes = [dict(number=i["number"], title=i["title"], body=i["body"],
                          closedByPullRequestsReferences=connection(i, None))
                     for i in world.pages[index]]
            data = {"issues": {"nodes": nodes, "pageInfo": {
                "hasNextPage": more, "endCursor": str(index + 1) if more else None}}}
        elif "issue(number" in query:
            item = next(i for i in every if i["number"] == variables["number"])
            data = {"issue": {"closedByPullRequestsReferences":
                              connection(item, variables["cursor"])}}
        else:
            found = world.extra_pulls.get(variables["number"])
            if found is None:
                return self.reply(200, {"data": {"repository": {"pullRequest": None}},
                                        "errors": [{"message": "Could not resolve"}]})
            data = {"pullRequest": found}
        self.reply(200, {"data": {"repository": data}})


class Server(ThreadingHTTPServer):
    def server_bind(self):
        # HTTPServer also reverse-resolves its address, which takes ~35s on some
        # Macs and nothing here uses.
        socketserver.TCPServer.server_bind(self)


class NotifierTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = Server(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = "http://127.0.0.1:%d" % cls.server.server_address[1]
        cls.no_proxy = mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"})
        cls.no_proxy.start()

    @classmethod
    def tearDownClass(cls):
        cls.no_proxy.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.world = self.server.world = World()

    def env(self, **overrides):
        env = {
            "GITHUB_REPOSITORY": REPO,
            "GITHUB_RUN_ID": "42",
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_API_URL": self.base,
            "GITHUB_GRAPHQL_URL": self.base + "/graphql",
            "GH_TOKEN": TOKEN,
            "DISCORD_DEPLOY_WEBHOOK": self.base + SECRET_PATH,
            "STAFF_TESTING_ROLE_ID": ROLE,
            "JOB_STATUS": "success",
            "TRIGGER": "workflow_run",
            "PR_NUMBER": "496",
            "DEPLOY_SHA": DEPLOYED,
            "DEPLOY_BRANCH": "main",
            "CURRENT_TIP": DEPLOYED,
            "SUPERSEDED": "false",
            "DEPLOY_OUTCOME": "success",
            "VERIFY_OUTCOME": "success",
            "SMOKE_OUTCOME": "success",
            "EXPECTED_IMAGE": IMAGE,
        }
        env.update(overrides)
        return env

    def run_main(self, **overrides):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = notifier.main(self.env(**overrides))
        self.output = output.getvalue()
        return code

    def deliver(self, **overrides):
        self.assertEqual(self.run_main(**overrides), 0, self.output)
        self.assertEqual(len(self.world.messages), 1)
        message = self.world.messages.pop()
        self.assert_within_discord_limits(message)
        return message

    def assert_within_discord_limits(self, message):
        self.assertLessEqual(len(message.get("content", "")), 2000)
        self.assertLessEqual(len(message["embeds"]), 10)
        total = 0
        for embed in message["embeds"]:
            self.assertLessEqual(len(embed["title"]), 256)
            self.assertLessEqual(len(embed["description"]), 4096)
            total += len(embed["title"]) + len(embed["description"])
        self.assertLessEqual(total, 6000)

    def assert_unmentioned(self, message):
        self.assertNotIn("content", message)
        self.assertEqual(message["allowed_mentions"], {"parse": []})
        self.assertNotIn("<@", json.dumps(message))

    def text(self, message):
        return "\n".join([message.get("content", "")] + [
            e["title"] + "\n" + e["description"] for e in message["embeds"]])

    # --- Testing requests ----------------------------------------------------

    def test_included_labelled_issue_requests_testing_and_mentions_only_the_role(self):
        self.world.pages = [[issue(486, prs=[pull(496)])]]
        message = self.deliver()
        self.assertEqual(message["allowed_mentions"], {"parse": [], "roles": [ROLE]})
        self.assertIn("<@&%s>" % ROLE, message["content"])
        summary, request = message["embeds"]
        self.assertIn("Staff testing outstanding: 1", summary["description"])
        self.assertIn("CI workflow succeeded (path-filtered", summary["description"])
        self.assertIn("https://dev.mcbn.jkomg.us", summary["description"])
        self.assertIn("pull/496", summary["description"])
        self.assertIn("Add a reset", summary["description"])
        self.assertEqual(request["url"], "https://github.com/%s/issues/486" % REPO)
        for expected in ("Where:", "Starting XP", "Click **Reset Starting XP**",
                         "Cancel preserves", "pass/fail", "PR #496", "issues/486"):
            self.assertIn(expected, request["description"])

    def test_queue_asks_for_the_label_in_both_issue_states_and_only_reads(self):
        self.world.pages = [[issue(486)]]
        self.deliver()
        posts = [r for r in self.world.requests if r[1] == "/graphql"]
        self.assertEqual(posts[0][3]["variables"]["labels"], ["needs-staff-testing"])
        self.assertIn("states: [OPEN, CLOSED]", posts[0][3]["query"])
        self.assertIn("includeClosedPrs: true", posts[0][3]["query"])
        self.assertFalse([r for r in posts if "mutation" in r[3]["query"]])
        self.assertEqual({r[0] for r in self.world.requests if r[1].startswith("/repos/")}, {"GET"})

    def test_only_commits_contained_in_the_deployed_sha_are_requested(self):
        self.world.pages = [[
            issue(1, prs=[pull(11, sha(1))]),  # ancestor
            issue(2, prs=[pull(12, sha(2))]),  # the deployed commit
            issue(3, prs=[pull(13, sha(3))]),  # newer than the build
            issue(4, prs=[pull(14, sha(4))]),  # diverged branch
        ]]
        message = self.deliver()
        self.assertEqual([e["title"].split()[0] for e in message["embeds"][1:]], ["#1", "#2"])
        summary = message["embeds"][0]["description"]
        self.assertIn("not in this build", summary)
        self.assertIn("issues/3", summary)
        self.assertIn("issues/4", summary)

    def test_open_head_counts_but_closed_other_repo_and_fork_pull_requests_do_not(self):
        self.world.pages = [[
            issue(1, prs=[pull(11, sha(2), state="OPEN")]),
            issue(2, prs=[pull(12, sha(2), state="CLOSED")]),
            issue(3, prs=[pull(13, sha(2), repo="someone/else")]),
            issue(4, prs=[pull(14, sha(2), state="OPEN", head_repo="fork/mcbn-xp-tracker")]),
        ]]
        message = self.deliver(DEPLOY_BRANCH="feat/thing")
        self.assertEqual([e["title"].split()[0] for e in message["embeds"][1:]], ["#1"])
        lines = message["embeds"][0]["description"].split("\n")
        for number in (2, 3):
            entry = next(line for line in lines if "issues/%d)" % number in line)
            self.assertIn("no linked implementation PR", entry)
        fork_entry = next(line for line in lines if "issues/4)" in line)
        self.assertIn("unverifiable fork head", fork_entry)

    def test_another_repositorys_pull_request_does_not_hide_ours_with_the_same_number(self):
        self.world.pages = [[issue(1, plan(extra="Testing PR: #99\n"),
                                   prs=[pull(99, sha(3), repo="someone/else")])]]
        self.world.extra_pulls = {99: pull(99, sha(1))}
        self.assertIn("In this build: PR #99", self.deliver()["embeds"][1]["description"])

    def test_partly_included_issue_does_not_request_testing(self):
        self.world.pages = [[issue(1, prs=[pull(11, sha(2)), pull(12, sha(3))])]]
        message = self.deliver()
        self.assert_unmentioned(message)
        self.assertEqual(len(message["embeds"]), 1)
        self.assertIn("PR #12 is not in this build", self.text(message))

    def test_included_pr_does_not_hide_an_unverifiable_linked_pr(self):
        self.world.pages = [[issue(1, prs=[pull(11, sha(2)), pull(12, sha(3))])]]
        self.world.fail_compare = {sha(3)}
        message = self.deliver()
        self.assert_unmentioned(message)
        self.assertEqual(len(message["embeds"]), 1)
        self.assertIn("could not check whether PR #12", self.text(message))

    def test_included_pr_does_not_hide_an_open_fork_implementation(self):
        self.world.pages = [[issue(1, prs=[pull(11, sha(2)),
            pull(12, sha(3), state="OPEN", head_repo="fork/mcbn-xp-tracker")])]]
        message = self.deliver()
        self.assert_unmentioned(message)
        self.assertEqual(len(message["embeds"]), 1)
        self.assertIn("PR #12 has an unverifiable fork head", self.text(message))

    def test_testing_pr_directive_links_a_pull_request(self):
        self.world.pages = [[issue(1, plan(extra="Testing PR: #99\n"), prs=[])]]
        self.world.extra_pulls = {99: pull(99, sha(1))}
        message = self.deliver()
        self.assertIn("In this build: PR #99", message["embeds"][1]["description"])
        self.assertNotIn("Testing PR", message["embeds"][1]["description"])

    def test_directive_outside_the_plan_or_unreadable_or_missing_requests_nothing(self):
        self.world.extra_pulls = {99: pull(99, sha(1))}
        url = "https://github.com/someone/else/pull/99"
        self.world.pages = [[
            issue(1, "Testing PR: #99\n\n" + plan(), prs=[]),
            issue(2, plan(extra="Testing PR: %s\n" % url), prs=[]),
            issue(3, plan(extra="Testing PR: #12345\n"), prs=[]),
            issue(4, plan(extra="Testing PR: soon\n"), prs=[]),
        ]]
        message = self.deliver()
        self.assert_unmentioned(message)
        self.assertEqual(len(message["embeds"]), 1)
        summary = message["embeds"][0]["description"]
        for expected in ("no linked implementation PR", "not a URL",
                         "Testing PR #12345 could not be read", "unreadable Testing PR line"):
            self.assertIn(expected, summary)
        self.assertNotIn("someone/else", summary)

    def test_incomplete_metadata_is_reported_with_the_issue_link(self):
        cases = {
            1: ("Only a description", "no Staff test plan"),
            2: ("### Staff test plan\n\n_No response_\n", "no Staff test plan"),
            3: (plan(environment="dev-bot"), "unsupported Environment"),
            4: (plan(environment="dev-web and dev-bot"), "unsupported Environment"),
            5: (plan().replace("Environment: dev-web\n", ""), "no Environment"),
            6: (plan(Steps="1.", Expected=""), "empty or missing Steps, Expected"),
            7: ("```\n" + plan() + "```\n", "no Staff test plan"),
            8: ("<!--\n" + plan() + "-->\n", "no Staff test plan"),
        }
        for number, (body, reason) in cases.items():
            with self.subTest(number=number):
                self.world.pages = [[issue(number, body)]]
                message = self.deliver()
                self.assert_unmentioned(message)
                self.assertEqual(len(message["embeds"]), 1)
                summary = message["embeds"][0]["description"]
                self.assertIn("Incomplete testing metadata", summary)
                self.assertIn(reason, summary)
                self.assertIn("issues/%d" % number, summary)
                self.assertNotIn("No labelled staff-testing request", summary)

    def test_issue_form_heading_and_second_plan_handling(self):
        form = plan().replace("## Staff test plan", "### Staff test plan") + "\n### Other\n\nx\n"
        self.world.pages = [[issue(1, form)]]
        self.assertEqual(len(self.deliver()["embeds"]), 2)
        empty_form = "### Staff test plan\n\n_No response_\n\n" + plan()
        self.world.pages = [[issue(1, empty_form)]]
        self.assertEqual(len(self.deliver()["embeds"]), 2)
        self.world.pages = [[issue(1, plan() + "\n" + plan())]]
        self.assertIn("more than one", self.text(self.deliver()))

    def test_routine_success_is_unmentioned_and_says_nothing_is_included(self):
        message = self.deliver()
        self.assert_unmentioned(message)
        self.assertEqual(len(message["embeds"]), 1)
        self.assertIn("No labelled staff-testing request is included", self.text(message))

    def test_labelled_issues_and_linked_pull_requests_are_paginated(self):
        self.world.pr_page_size = 1
        self.world.pages = [
            [issue(1)],
            [issue(2, prs=[pull(20, sha(3), state="CLOSED"),
                           pull(21, sha(3), state="CLOSED"), pull(22, sha(2))])],
        ]
        message = self.deliver()
        self.assertEqual([e["title"].split()[0] for e in message["embeds"][1:]], ["#1", "#2"])
        self.assertIn("In this build: PR #22", message["embeds"][2]["description"])

    # --- Metadata failures ---------------------------------------------------

    def assert_incomplete_queue(self, message):
        text = self.text(message)
        self.assertIn("could not be fully read", text)
        self.assertIn("not an empty queue", text)
        self.assertNotIn("No labelled staff-testing request", text)
        self.assertIn("::warning::", self.output)

    def test_github_failure_never_reads_as_an_empty_queue(self):
        for setup in ({"fail_issue_page": 0}, {"graphql_errors": True}):
            with self.subTest(setup=setup):
                self.world.__dict__.update(World().__dict__)
                self.world.__dict__.update(setup)
                message = self.deliver()
                self.assert_unmentioned(message)
                self.assert_incomplete_queue(message)
        self.world.__dict__.update(World().__dict__)
        self.assert_incomplete_queue(self.deliver(GITHUB_GRAPHQL_URL=self.base + "/missing"))

    def test_later_page_failure_keeps_known_requests_and_warns(self):
        self.world.pages = [[issue(1)], [issue(2)]]
        self.world.fail_issue_page = 1
        message = self.deliver()
        self.assertEqual(len(message["embeds"]), 2)
        self.assertEqual(message["allowed_mentions"]["roles"], [ROLE])
        self.assert_incomplete_queue(message)

    def test_unverifiable_ancestry_is_not_requested_or_silently_dropped(self):
        self.world.pages = [[issue(1, prs=[pull(11, sha(1))])]]
        self.world.fail_compare = {sha(1)}
        message = self.deliver()
        self.assert_unmentioned(message)
        self.assertIn("could not check whether PR #11", self.text(message))
        self.assertNotIn("No labelled staff-testing request", self.text(message))

    def test_slow_github_still_posts_a_warning_instead_of_running_out_the_step(self):
        self.world.pages = [[issue(1)]]
        with mock.patch.object(notifier, "LOOKUP_SECONDS", 0):
            message = self.deliver()
        self.assert_unmentioned(message)
        self.assert_incomplete_queue(message)
        self.assertIn("ran out of time", self.text(message))
        self.assertEqual([r[1] for r in self.world.requests], [SECRET_PATH])

    # --- Outcomes ------------------------------------------------------------

    def assert_no_queue_lookup(self):
        self.assertFalse([r for r in self.world.requests if r[1] == "/graphql"])

    def test_failure_on_main_and_on_a_branch(self):
        self.world.pages = [[issue(1)]]
        failed = dict(JOB_STATUS="failure", DEPLOY_OUTCOME="failure",
                      VERIFY_OUTCOME="skipped", SMOKE_OUTCOME="skipped")
        main = self.deliver(**failed)
        self.assert_unmentioned(main)
        self.assertIn("already on `main`: investigate", self.text(main))
        self.assertIn("promotion from this run is blocked", self.text(main))
        self.assertNotIn("not merge", self.text(main))
        self.assertIn("actions/runs/42", self.text(main))
        branch = self.deliver(DEPLOY_BRANCH="feat/thing", **failed)
        self.assert_unmentioned(branch)
        self.assertIn("**Do not merge**", self.text(branch))
        self.assertNotIn("promotion", self.text(branch))
        self.assert_no_queue_lookup()

    def test_failure_says_how_far_the_rollout_got(self):
        cases = [
            (("skipped", "skipped", "skipped"), "before the Cloud Run deploy", "did not start"),
            (("", "", ""), "before the Cloud Run deploy", "did not start"),
            (("failure", "skipped", "skipped"), "Cloud Run deploy", "did not complete"),
        ]
        for outcomes, stage, state in cases:
            with self.subTest(outcomes=outcomes):
                message = self.deliver(JOB_STATUS="failure", **dict(zip(
                    ("DEPLOY_OUTCOME", "VERIFY_OUTCOME", "SMOKE_OUTCOME"), outcomes)))
                self.assertIn("Stopped at: " + stage, self.text(message))
                self.assertIn(state, self.text(message))
                self.assertIn("No testing is requested", self.text(message))

    def test_cancelled_is_not_reported_as_a_failed_check(self):
        for branch in ("main", "feat/thing"):
            message = self.deliver(JOB_STATUS="cancelled", DEPLOY_BRANCH=branch,
                                   DEPLOY_OUTCOME="cancelled", VERIFY_OUTCOME="skipped")
            self.assert_unmentioned(message)
            self.assertIn("cancelled or timed out", self.text(message))
            self.assertNotIn("failed", self.text(message))
            self.assertNotIn("not merge", self.text(message))

    def test_superseded_run_claims_no_deployment_and_requests_nothing(self):
        self.world.pages = [[issue(1)]]
        skipped = dict(JOB_STATUS="failure", SUPERSEDED="true", DEPLOY_OUTCOME="skipped",
                       VERIFY_OUTCOME="skipped", SMOKE_OUTCOME="skipped")
        message = self.deliver(CURRENT_TIP=sha(3), **skipped)
        self.assert_unmentioned(message)
        self.assertIn("superseded", self.text(message))
        self.assertIn("block production promotion", self.text(message))
        self.assertIn(sha(3)[:7], self.text(message))
        self.assertNotIn("dev.mcbn", self.text(message))
        self.assertIn("no longer exists", self.text(self.deliver(CURRENT_TIP="", **skipped)))
        self.assert_no_queue_lookup()

    def test_success_without_every_verified_step_is_not_ready_for_testing(self):
        self.world.pages = [[issue(1)]]
        for overrides in ({"DEPLOY_OUTCOME": "failure"}, {"SUPERSEDED": ""}):
            with self.subTest(overrides=overrides):
                message = self.deliver(**overrides)
                self.assert_unmentioned(message)
                self.assertIn("not confirmed", self.text(message))
        self.assert_no_queue_lookup()

    # --- Health check requests -----------------------------------------------

    def assert_health_request(self, message):
        self.assertEqual(message["allowed_mentions"], {"parse": [], "roles": [ROLE]})
        self.assertEqual(message["content"],
                         "<@&%s> please check dev web health: the latest deploy was not verified." % ROLE)
        self.assertEqual(len(message["embeds"]), 1)
        text = self.text(message)
        for phrase in ("https://dev.mcbn.jkomg.us", "actions/runs/42", "Expected: Branch",
                       DEPLOYED[:7], "`%s`" % IMAGE, "no version display",
                       "maintainer with Cloud Run access", "No feature testing is requested",
                       "sign in"):
            self.assertIn(phrase, text)
        self.assertNotIn("Add a reset button", text)
        self.assertNotIn("#502", text)
        self.assertNotIn("issues/502", text)
        # Nothing is read from GitHub: not the queue, not even the commit title.
        self.assertEqual([r[1] for r in self.world.requests], [SECRET_PATH])
        self.world.requests.clear()

    def health(self, verify, smoke, **overrides):
        overrides.setdefault("JOB_STATUS", "failure")
        message = self.deliver(VERIFY_OUTCOME=verify, SMOKE_OUTCOME=smoke, **overrides)
        self.assert_health_request(message)
        return self.text(message)

    def test_unconfirmed_image_after_a_successful_deploy_requests_a_health_check(self):
        self.world.pages = [[issue(1)]]
        for verify, smoke in (("failure", "skipped"), ("skipped", "skipped"), ("", "")):
            with self.subTest(verify=verify, smoke=smoke):
                text = self.health(verify, smoke)
                self.assertIn("serving image NOT confirmed", text)
                self.assertIn("Stopped at: serving revision check", text)
                self.assertIn("may be serving this commit or another build", text)
                self.assertNotIn("matched the expected image", text)
                self.assertNotIn("health check did not pass", text)

    def test_confirmed_image_with_unpassed_health_check_says_so(self):
        for smoke in ("failure", "skipped", ""):
            with self.subTest(smoke=smoke):
                text = self.health("success", smoke)
                self.assertIn("image confirmed, health check not passed", text)
                self.assertIn("Stopped at: health check", text)
                self.assertIn("matched the expected image", text)
                self.assertNotIn("NOT confirmed", text)
                self.assertNotIn("was not confirmed", text)

    def test_health_request_is_reported_on_the_pr_or_a_new_issue(self):
        text = self.health("failure", "skipped")
        self.assertIn("on [PR #496](https://github.com/%s/pull/496)" % REPO, text)
        self.assertNotIn("issues/new", text)
        for number in ("", "496; rm"):
            with self.subTest(number=number):
                text = self.health("failure", "skipped", PR_NUMBER=number)
                self.assertIn("in a [new issue](https://github.com/%s/issues/new) that links "
                              "[this workflow run](https://github.com/%s/actions/runs/42)" % (REPO, REPO),
                              text)
                self.assertNotIn("/pull/", text)

    def test_health_request_keeps_promotion_and_merge_advice(self):
        main = self.health("failure", "skipped")
        self.assertIn("promotion from this run is blocked", main)
        self.assertIn("already on `main`: investigate", main)
        branch = self.health("success", "failure", DEPLOY_BRANCH="feat/thing")
        self.assertIn("**Do not merge**", branch)
        self.assertNotIn("promotion", branch)
        # A run that claims success cannot also claim promotion was blocked.
        odd = self.health("skipped", "skipped", JOB_STATUS="success")
        self.assertIn("reported success without a verified rollout", odd)
        self.assertNotIn("blocked", odd)

    def test_health_request_shows_only_a_well_formed_expected_image(self):
        digest = "sha256:" + "a" * 64
        for image in ("", "@everyone", "registry/app:dev", "registry/app@sha256:abc",
                      "registry/app@%s\n@everyone" % digest, "[x](https://evil.example)@" + digest):
            with self.subTest(image=image):
                message = self.deliver(JOB_STATUS="failure", VERIFY_OUTCOME="failure",
                                       EXPECTED_IMAGE=image)
                text = self.text(message)
                self.assertIn("Expected image: not available", text)
                self.assertNotIn("@everyone", text)
                self.assertNotIn("evil.example", text)

    def test_health_request_without_a_usable_role_pings_nobody_and_says_so(self):
        for role in ("", "@everyone", "123"):
            with self.subTest(role=role):
                message = self.deliver(JOB_STATUS="failure", VERIFY_OUTCOME="failure",
                                       STAFF_TESTING_ROLE_ID=role)
                self.assert_unmentioned(message)
                self.assertIn("serving image NOT confirmed", self.text(message))
                self.assertIn("nobody was pinged", self.text(message))
                self.assertIn("::warning::", self.output)

    def test_no_health_request_when_cancelled_superseded_or_not_deployed(self):
        self.world.pages = [[issue(1)]]
        unverified = {"VERIFY_OUTCOME": "failure", "SMOKE_OUTCOME": "skipped"}
        cases = {
            "cancelled after the deploy": dict(unverified, JOB_STATUS="cancelled"),
            "cancelled during verification": dict(JOB_STATUS="cancelled", VERIFY_OUTCOME="cancelled",
                                                  SMOKE_OUTCOME="skipped"),
            "superseded": dict(unverified, JOB_STATUS="failure", SUPERSEDED="true"),
            "failed before resolving": dict(unverified, JOB_STATUS="failure", SUPERSEDED="",
                                            DEPLOY_OUTCOME=""),
            "failed before deploying": dict(unverified, JOB_STATUS="failure", DEPLOY_OUTCOME="skipped"),
            "deploy command failed": dict(unverified, JOB_STATUS="failure", DEPLOY_OUTCOME="failure"),
        }
        for label, overrides in cases.items():
            with self.subTest(label):
                message = self.deliver(**overrides)
                self.assert_unmentioned(message)
                self.assertNotIn("please check", self.text(message))
                self.assertNotIn("Check dev web", self.text(message))
        self.assert_no_queue_lookup()

    def test_undelivered_health_request_is_observable(self):
        self.world.webhook_status = 500
        self.assertEqual(self.run_main(JOB_STATUS="failure", VERIFY_OUTCOME="failure"), 1)
        self.assertIn("::error::", self.output)
        self.assert_no_secrets_logged()

    def test_manual_dispatch_does_not_claim_ci(self):
        text = self.text(self.deliver(TRIGGER="workflow_dispatch", PR_NUMBER=""))
        self.assertIn("CI not verified (manual dispatch)", text)
        self.assertNotIn("CI workflow succeeded", text)

    # --- Untrusted text, limits, delivery ------------------------------------

    def test_untrusted_text_cannot_mention_or_disguise_links(self):
        hostile = ('@everyone @here <@101109440702353408> <@&999999999999999999> '
                   '[login](https://evil.example) "quotes" \\ $(touch pwned)')
        self.world.pages = [[issue(1, plan(Where=hostile), title=hostile)]]
        message = self.deliver(DEPLOY_BRANCH='x`"@everyone\n[a](https://evil.example)')
        self.assertEqual(message["allowed_mentions"], {"parse": [], "roles": [ROLE]})
        self.assertEqual(message["content"],
                         "<@&%s> staff testing requested on dev web: 1 issue(s)." % ROLE)
        request = message["embeds"][1]
        for text in (request["title"], request["description"]):
            for forbidden in ("@everyone", "@here", "<@1", "<@&9", "](https://evil"):
                self.assertNotIn(forbidden, text)
        self.assertIn("[login] (https://evil.example)", request["description"])
        # The branch is inside a code span, which it cannot close.
        context = message["embeds"][0]["description"].split("\n")[0]
        self.assertEqual(context.split("`")[1], "x'\"@everyone [a](https://evil.example)")

    def test_many_long_requests_stay_within_limits_and_link_the_rest(self):
        long_plan = plan(Where="w" * 3000, Steps="```\n" + "s" * 9000,
                         Expected="e" * 3000, Report="r" * 3000)
        self.world.pages = [[issue(n, long_plan, title="t" * 300) for n in range(1, 41)]]
        message = self.deliver()  # limits are asserted in deliver()
        self.assertIn("40 issue(s)", message["content"])
        self.assertGreater(len(message["embeds"]), 1)
        summary = message["embeds"][0]["description"]
        self.assertIn("Also to test:", summary)
        self.assertIn("label%3Aneeds-staff-testing", summary)
        request = message["embeds"][1]
        self.assertIn("[Read the full plan](%s)" % request["url"], request["description"])
        self.assertEqual(request["description"].count("```") % 2, 0)

    def test_many_incomplete_and_waiting_issues_keep_the_read_warning(self):
        self.world.pages = [
            [issue(n, "no plan") for n in range(1, 31)]
            + [issue(n, prs=[pull(n, sha(3))]) for n in range(31, 61)]
            + [issue(n, plan(Steps="s" * 5000)) for n in range(61, 81)],
            [issue(99)],
        ]
        self.world.fail_issue_page = 1
        message = self.deliver()
        self.assert_incomplete_queue(message)
        self.assertIn("more", message["embeds"][0]["description"])

    def test_missing_or_invalid_role_pings_nobody_and_says_so(self):
        for role in ("", "@everyone", "123"):
            with self.subTest(role=role):
                self.world.pages = [[issue(1)]]
                message = self.deliver(STAFF_TESTING_ROLE_ID=role)
                self.assert_unmentioned(message)
                self.assertIn("nobody was pinged", self.text(message))
                self.assertEqual(len(message["embeds"]), 2)

    def assert_no_secrets_logged(self):
        for secret in ("fixture-webhook-secret", TOKEN):
            self.assertNotIn(secret, self.output)

    def test_webhook_failures_are_observable_without_logging_secrets(self):
        for status in (302, 400, 429, 500):
            with self.subTest(status=status):
                self.world.webhook_status = status
                self.assertEqual(self.run_main(), 1)
                self.assertIn("::error::", self.output)
                self.assertIn(str(status), self.output)
                self.assert_no_secrets_logged()
        for bad in ("fixture-webhook-secret", "http://127.0.0.1:1/fixture-webhook-secret",
                    "http://host:fixture-webhook-secret/"):
            with self.subTest(bad=bad):
                self.assertEqual(self.run_main(DISCORD_DEPLOY_WEBHOOK=bad), 1)
                self.assertIn("::error::", self.output)
                self.assert_no_secrets_logged()

    def test_github_token_goes_to_github_only(self):
        self.world.pages = [[issue(1)]]
        self.deliver()
        for method, path, headers, _ in self.world.requests:
            if path == SECRET_PATH:
                self.assertNotIn("Authorization", headers)
                self.assertEqual(headers["User-Agent"], "mcbn-deploy-notifier")
            else:
                self.assertEqual(headers["Authorization"], "Bearer " + TOKEN)

    def test_without_a_webhook_nothing_is_requested(self):
        self.assertEqual(self.run_main(DISCORD_DEPLOY_WEBHOOK=""), 0)
        self.assertEqual(self.world.requests, [])

    def test_script_runs_isolated_as_the_workflow_runs_it(self):
        self.world.pages = [[issue(1)]]
        env = dict(self.env(), PATH=os.environ.get("PATH", ""), no_proxy="127.0.0.1")
        result = subprocess.run([sys.executable, "-I", str(SCRIPT)], env=env,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.world.messages[0]["allowed_mentions"]["roles"], [ROLE])
        self.assertNotIn("fixture-webhook-secret", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
