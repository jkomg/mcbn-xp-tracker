"""Pins which processes server.py will kill on the way out, and what scratch it accepts (#432).

Standard library only; no Flask app is built. The one test that really kills a
processes start their own throwaway children and signal only those.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SERVER_PATH = Path(__file__).resolve().parent / 'server.py'

TOKEN = 'a1b2c3d4' * 4  # 32 hex characters
OTHER_TOKEN = 'f0e1d2c3' * 4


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
                proc.kill()
            proc.wait(timeout=10)
            proc.stdout.close()

    # -- helpers ---------------------------------------------------------

    def _spawn(self, token=None, grandchild=False, new_group=False):
        """A throwaway python process, optionally tagged the way run.mjs tags Playwright.

        With grandchild=True it starts a child of its own (a stand-in for Chromium) and
        prints that child's pid, so the test can check it too.
        """
        code = 'import subprocess, sys, time\n'
        if grandchild:
            code += ("c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], start_new_session=True)\n"
                     "print(c.pid, flush=True)\n")
        code += 'time.sleep(120)'
        argv = [sys.executable, '-c', code]
        if token:
            argv.append(f'--title=e2e-local-{token}')
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, text=True, start_new_session=new_group)
        self.procs.append(proc)
        child_pid = int(proc.stdout.readline()) if grandchild else None
        for _ in range(50):  # until ps can see the command line
            if any(p == proc.pid for p, _, _ in self.server.list_processes()):
                break
            time.sleep(0.1)
        return proc, child_pid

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
        fake = [(me, 1, f'python server.py {f'--title=e2e-local-{TOKEN}'}'), (999991, me, 'child')]
        self.server.kill_tagged_processes(
            TOKEN, processes=lambda: fake, kill=lambda pid, sig: recorded.append(pid), sleep=lambda _s: None)
        self.assertNotIn(me, recorded)

    def test_the_token_must_be_an_exact_argument_not_a_substring(self):
        recorded = []
        marker = f'--title=e2e-local-{TOKEN}'
        fake = [(500001, 1, f'node notes about {marker}x'), (500002, 1, f'node --note={marker}'),
                (500003, 1, f'node {marker.upper()}')]
        self.server.kill_tagged_processes(
            TOKEN, processes=lambda: fake, kill=lambda pid, sig: recorded.append(pid), sleep=lambda _s: None)
        self.assertEqual(recorded, [])

    # -- what it refuses -----------------------------------------------------

    def test_a_malformed_token_kills_nothing(self):
        recorded = []
        fake = [(500001, 1, 'node --title=e2e-local- x'), (500002, 1, 'node --title=e2e-local-')]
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

        fake = [(500001, 1, f'node {f'--title=e2e-local-{TOKEN}'}')]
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
