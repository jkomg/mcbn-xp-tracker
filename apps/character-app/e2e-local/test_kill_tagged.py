"""Pins which processes server.py will kill on the way out, and what scratch it accepts (#432).

Standard library only; no Flask app is built. The tests that really kill start
their own throwaway processes and signal only those, and each test process draws
its own random tokens, so two copies of this file (two `e2e:local` runs, each of
which runs it first) can run at once without touching each other's processes.
"""

from __future__ import annotations

import importlib.util
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SERVER_PATH = Path(__file__).resolve().parent / 'server.py'

# Random per test process (32 lower-case hex characters). kill_tagged_processes
# scans the whole machine, so fixed tokens would let a concurrent run kill these.
TOKEN = secrets.token_hex(16)
OTHER_TOKEN = secrets.token_hex(16)


def _load_server():
    spec = importlib.util.spec_from_file_location('e2e_local_server_kill', SERVER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    # A zombie still answers kill(0); ps knows better.
    state = subprocess.run(['ps', '-o', 'stat=', '-p', str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(state) and not state.startswith('Z')


def _wait_gone(pid, seconds=10):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if not _alive(pid):
            return True
        time.sleep(0.1)
    return False


class KillTaggedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = _load_server()

    def setUp(self):
        self.procs = []

    def tearDown(self):
        for proc in self.procs:
            if proc.poll() is None:
                try:  # a bystander leads its own session; take its `sleep` with it
                    os.killpg(proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    proc.kill()
            proc.wait(timeout=10)
            if proc.stdout:
                proc.stdout.close()

    # -- helpers ---------------------------------------------------------

    def _spawn(self, token=None, grandchild=False, new_group=False):
        """A throwaway process, tagged the way run.mjs tags Playwright when given a token.

        Tagged means `node --title=e2e-local-<token> -e <script>`, the real shape.
        With grandchild=True it starts a child of its own in a process group of its
        own (a stand-in for Chromium) and prints that child's pid.
        """
        script = "setInterval(()=>{},1000);"
        if grandchild:
            script = ("const c=require('node:child_process').spawn('sleep',['120'],{detached:true,stdio:'ignore'});"
                      "console.log(c.pid);") + script
        else:
            script = "console.log(0);" + script
        argv = ['node', '-e', script]
        if token:
            argv.insert(1, f'--title=e2e-local-{token}')
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, text=True, start_new_session=new_group)
        self.procs.append(proc)
        child_pid = int(proc.stdout.readline()) if grandchild else None
        self._wait_listed(proc)
        return proc, child_pid

    def _wait_listed(self, proc):
        for _ in range(50):  # until ps can see the command line
            if any(p == proc.pid for p, _, _ in self.server.list_processes()):
                return
            time.sleep(0.1)

    def _bystanders(self, token):
        """Long-lived processes that mention the token in every way but the real one."""
        sleep_py = 'import time; time.sleep(120)'
        title = f'e2e-local-{token}'
        argvs = {
            'prefix': ['python3', '-c', sleep_py, f'x{title}'],
            'suffix': ['python3', '-c', sleep_py, f'{title}x'],
            'path': ['python3', '-c', sleep_py, f'/tmp/{title}'],
            'bare argument': ['python3', '-c', sleep_py, title],
            'title option after python code': ['python3', '-c', sleep_py, f'--title={title}'],
            'sh -c body': ['sh', '-c', f'sleep 120; : {title}'],
            'sh -c argument': ['sh', '-c', 'sleep 120', title],
            'python -c argument': ['python3', '-c', f'import time; time.sleep(120)  # {title}'],
            'node -e argument': ['node', '-e', 'setInterval(()=>{},1000)', title],
            'node -e body': ['node', '-e', f'setInterval(()=>{{}},1000);/*{title}*/'],
            'node, title not first': ['node', '-e', 'setInterval(()=>{},1000)', f'--title={title}x'],
        }
        out = {}
        for name, argv in argvs.items():
            proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL, start_new_session=True)
            self.procs.append(proc)
            out[name] = proc
            self._wait_listed(proc)
        return out

    def _run(self, token=TOKEN, **kwargs):
        return self.server.kill_tagged_processes(token, sleep=lambda _s: None, **kwargs)

    # -- what it kills -----------------------------------------------------

    def test_the_tagged_process_and_its_descendants_die_and_nothing_else(self):
        tagged, grandchild = self._spawn(TOKEN, grandchild=True, new_group=True)
        other_run, _ = self._spawn(OTHER_TOKEN)
        untagged, _ = self._spawn()
        result = self._run()
        self.assertIn('killed', result)
        self.assertTrue(_wait_gone(tagged.pid), 'the tagged process must die')
        self.assertTrue(_wait_gone(grandchild), 'its child, in a group of its own, must die too')
        self.assertIsNone(other_run.poll(), 'a different run token must be left alone')
        self.assertIsNone(untagged.poll(), 'an untagged process must be left alone')

    def test_bystanders_that_only_mention_the_token_survive(self):
        bystanders = self._bystanders(TOKEN)
        tagged, grandchild = self._spawn(TOKEN, grandchild=True, new_group=True)
        self.assertIn('killed', self._run())
        self.assertTrue(_wait_gone(tagged.pid))
        self.assertTrue(_wait_gone(grandchild))
        time.sleep(0.5)
        for name, proc in bystanders.items():
            self.assertIsNone(proc.poll(), f'bystander ({name}) must survive')

    @unittest.skipUnless(shutil.which('node'), 'node is needed to start a process the way run.mjs does')
    def test_a_node_process_started_the_way_run_mjs_does_it_is_found_after_node_renames_it(self):
        """`node --title=e2e-local-<token>`: ps shows the argument at exec and only the
        renamed title once Node is running. Both must be caught."""
        script = "const {spawn}=require('node:child_process');" \
                 "const c=spawn(process.execPath,['--title=e2e-local-" + TOKEN + "','-e','setInterval(()=>{},1000)'],{stdio:'ignore'});" \
                 "console.log(c.pid);setInterval(()=>{},1000)"
        parent = subprocess.Popen(['node', f'--title=e2e-local-{TOKEN}', '-e', script],
                                  stdout=subprocess.PIPE, text=True)
        self.procs.append(parent)
        child_pid = int(parent.stdout.readline())
        deadline = time.time() + 10
        shown = ''
        while time.time() < deadline:  # wait for Node to have set its title
            shown = {p: c for p, _, c in self.server.list_processes()}.get(parent.pid, '')
            if shown.strip() == f'e2e-local-{TOKEN}':
                break
            time.sleep(0.1)
        self.assertEqual(shown.strip(), f'e2e-local-{TOKEN}', 'expected ps to show only the renamed title')
        self._run()
        self.assertTrue(_wait_gone(parent.pid))
        self.assertTrue(_wait_gone(child_pid))

    def test_it_is_not_confused_by_timezone_or_locale(self):
        tagged, _ = self._spawn(TOKEN)
        saved = {k: os.environ.get(k) for k in ('TZ', 'LC_ALL', 'LC_TIME', 'LANG')}
        os.environ.update({'TZ': 'Pacific/Auckland', 'LC_TIME': 'de_DE.UTF-8', 'LC_ALL': 'C', 'LANG': 'de_DE.UTF-8'})
        try:
            self._run()
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        self.assertTrue(_wait_gone(tagged.pid))

    def test_a_process_that_appears_after_the_first_scan_is_still_caught(self):
        """The runner died while Playwright was still being started."""
        late, _ = self._spawn(TOKEN)
        real_list = self.server.list_processes
        calls = []

        def first_scan_sees_nothing():
            calls.append(1)
            return [] if len(calls) == 1 else real_list()

        result = self._run(processes=first_scan_sees_nothing)
        self.assertIn('killed', result)
        self.assertTrue(_wait_gone(late.pid))

    def test_it_never_signals_the_launcher_itself(self):
        recorded = []
        me = os.getpid()
        fake = [(me, 1, f'/usr/bin/node --title=e2e-local-{TOKEN} cli.js'), (999991, me, 'child')]
        self.server.kill_tagged_processes(
            TOKEN, processes=lambda: fake, kill=lambda pid, sig: recorded.append(pid), sleep=lambda _s: None)
        self.assertNotIn(me, recorded)

    def test_only_the_anchored_shapes_match(self):
        title = f'e2e-local-{TOKEN}'
        yes = [title, f'  {title}  ', f'node --title={title} cli.js test', f'/opt/homebrew/bin/node --title={title}',
               f'/usr/local/bin/node --title={title} /x/worker.js']
        no = [f'node notes about --title={title}x', f'node --note=--title={title}', f'node --TITLE={title.upper()}',
              f'sh -c sleep 1; : {title}', f'python3 -c x {title}', f'node -e x {title}', f'node -e x --title={title}',
              f'node --stack-size=1 --title={title} x', f'xnode --title={title}', f'/bin/nodejs --title={title}',
              f'{title}x', f'x{title}', f'/tmp/{title}', f'{title} extra', f'tail -f /var/log/{title}.log']
        for command in yes:
            with self.subTest(yes=command):
                self.assertTrue(self.server.is_tagged(command, TOKEN))
        for command in no:
            with self.subTest(no=command):
                self.assertFalse(self.server.is_tagged(command, TOKEN))

    # -- what it refuses -----------------------------------------------------

    def test_a_malformed_token_kills_nothing(self):
        recorded = []
        fake = [(500001, 1, f'node --title=e2e-local-{TOKEN}'), (500002, 1, 'e2e-local-')]
        for token in ('', 'abc', 'g' * 32, TOKEN[:-1], TOKEN + '0', TOKEN.upper(), None, 12345, ' ' + TOKEN):
            with self.subTest(token=token):
                result = self.server.kill_tagged_processes(
                    token, processes=lambda: fake, kill=lambda pid, sig: recorded.append(pid),
                    sleep=lambda _s: None)
                self.assertIn('refused', result)
        self.assertEqual(recorded, [])

    def test_errors_from_ps_or_kill_do_not_escape(self):
        def broken_ps():
            raise subprocess.SubprocessError('no ps')

        self.assertIn('could not list', self.server.kill_tagged_processes(
            TOKEN, processes=broken_ps, sleep=lambda _s: None))

        def boom(pid, sig):
            raise OverflowError('too big')

        fake = [(500001, 1, f'node --title=e2e-local-{TOKEN}')]
        self.server.kill_tagged_processes(TOKEN, processes=lambda: fake, kill=boom, sleep=lambda _s: None)


class LogQuietlyTest(unittest.TestCase):
    def test_a_closed_pipe_does_not_raise(self):
        server = _load_server()
        read_end, write_end = os.pipe()
        os.close(read_end)  # the reader (the runner) is gone
        stream = os.fdopen(write_end, 'w')
        saved = sys.stderr
        sys.stderr = stream
        try:
            server.log_quietly('hello')  # BrokenPipeError inside; must be swallowed
        finally:
            sys.stderr = saved
            try:
                stream.close()
            except OSError:
                pass


class PrepareScratchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = _load_server()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='mcbn-e2e-local-scratchtest-')
        self.base = Path(self._tmp.name).resolve()

    def tearDown(self):
        self._tmp.cleanup()

    def test_a_missing_directory_is_created_private(self):
        path = self.server.prepare_scratch(str(self.base / 'new'))
        self.assertTrue(path.is_dir())
        self.assertEqual(path.stat().st_mode & 0o777, 0o700)

    def test_an_existing_empty_directory_is_accepted(self):
        empty = self.base / 'empty'
        empty.mkdir()
        self.assertEqual(self.server.prepare_scratch(str(empty)), empty)

    def test_a_symlinked_scratch_directory_is_refused(self):
        real = self.base / 'real'
        real.mkdir()
        link = self.base / 'link'
        os.symlink(real, link)
        with self.assertRaises(self.server.RefusedToStart):
            self.server.prepare_scratch(str(link))

    def test_a_planted_database_symlink_is_refused(self):
        scratch = self.base / 'planted'
        scratch.mkdir()
        os.symlink(self.base / 'elsewhere.sqlite', scratch / 'db.sqlite')
        with self.assertRaises(self.server.RefusedToStart):
            self.server.prepare_scratch(str(scratch))
        self.assertFalse((self.base / 'elsewhere.sqlite').exists(), 'nothing was written through the link')

    def test_an_existing_database_or_any_content_is_refused(self):
        for name in ('db.sqlite', 'tests.pid', 'anything'):
            scratch = self.base / f'used-{name}'
            scratch.mkdir()
            (scratch / name).write_text('x')
            with self.subTest(name=name), self.assertRaises(self.server.RefusedToStart):
                self.server.prepare_scratch(str(scratch))

    def test_a_file_in_place_of_the_directory_is_refused(self):
        path = self.base / 'file'
        path.write_text('x')
        with self.assertRaises(self.server.RefusedToStart):
            self.server.prepare_scratch(str(path))

    def test_a_directory_owned_by_someone_else_is_refused(self):
        scratch = self.base / 'theirs'
        scratch.mkdir()
        real_uid = os.getuid
        try:
            os.getuid = lambda: real_uid() + 1
            with self.assertRaises(self.server.RefusedToStart):
                self.server.prepare_scratch(str(scratch))
        finally:
            os.getuid = real_uid


if __name__ == '__main__':
    unittest.main()
