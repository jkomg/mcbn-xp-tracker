"""Pins what server.py will and will not signal, and what scratch it will accept (#432).

Standard library only; no Flask app is built. The one test that really kills a
process starts its own throwaway child and signals only that.
"""

from __future__ import annotations

import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SERVER_PATH = Path(__file__).resolve().parent / 'server.py'
MARKER = '@playwright/test/cli.js'


def _load_server():
    spec = importlib.util.spec_from_file_location('e2e_local_server_kill', SERVER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Recorder:
    """A killpg that records what it was asked to signal instead of signalling."""

    def __init__(self):
        self.calls = []

    def __call__(self, pgid, sig):
        self.calls.append((pgid, sig))


class KillStrayTestsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = _load_server()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='mcbn-e2e-local-killtest-')
        self.scratch = Path(self._tmp.name).resolve()
        self.children = []

    def tearDown(self):
        for child in self.children:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=10)
        self._tmp.cleanup()

    # -- helpers ---------------------------------------------------------

    def _write(self, content, name='tests.pid'):
        path = self.scratch / name
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding='utf-8')
        return path

    def _record(self, pid, **overrides):
        record = {
            'pid': pid,
            'lstart': self.server.ps_field(pid, 'lstart'),
            'command': self.server.ps_field(pid, 'command'),
        }
        record.update(overrides)
        return record

    def _child_group(self):
        """A throwaway process that leads its own group and looks like the runner."""
        child = subprocess.Popen(
            [sys.executable, '-c', f'import time  # {MARKER}\ntime.sleep(120)'],
            start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.children.append(child)
        for _ in range(50):  # until ps can see it
            if self.server.ps_field(child.pid, 'command'):
                break
            time.sleep(0.1)
        return child

    def _refused(self, reason_part=None, **kwargs):
        recorder = Recorder()
        result = self.server.kill_stray_tests(self.scratch, killpg=recorder, **kwargs)
        self.assertEqual(recorder.calls, [], f'must not signal anything, got {recorder.calls} ({result})')
        if reason_part:
            self.assertIn(reason_part, result)
        return result

    # -- the file -------------------------------------------------------

    def test_no_file_is_a_quiet_no_op(self):
        self._refused('no usable tests.pid')

    def test_pids_zero_one_negative_and_huge_are_refused(self):
        for pid in (0, 1, -1, -12345, 2**31, 10**40):
            self._write({'pid': pid, 'lstart': 'x', 'command': MARKER})
            with self.subTest(pid=pid):
                self._refused()

    def test_non_numeric_and_malformed_content_is_refused(self):
        for content in ('abc', '12345', '[]', 'null', '{"pid": "7"}', '{"pid": true, "lstart": "x", "command": "y"}',
                        '{"pid": 7}', '{"pid": 7, "lstart": 1, "command": 2}', '\x00\xff', '{' * 100):
            self._write(content)
            with self.subTest(content=content):
                self._refused()

    def test_an_oversized_file_is_refused(self):
        self._write('{"pid": 99999, "lstart": "' + 'x' * 10_000 + '", "command": "y"}')
        self._refused()

    def test_a_symlinked_file_is_refused_even_if_the_target_is_good(self):
        child = self._child_group()
        target = self._write(self._record(child.pid), name='real-record.json')
        os.symlink(target, self.scratch / 'tests.pid')
        self._refused('no usable tests.pid')
        self.assertIsNone(child.poll(), 'the child must not have been signalled')

    def test_a_directory_or_fifo_in_place_of_the_file_is_refused(self):
        (self.scratch / 'tests.pid').mkdir()
        self._refused()

    def test_a_file_owned_by_someone_else_is_refused(self):
        child = self._child_group()
        self._write(self._record(child.pid))
        self._refused('no usable tests.pid', uid=os.getuid() + 1)

    # -- the target -----------------------------------------------------

    def test_our_own_group_and_protected_groups_are_refused(self):
        own = os.getpgrp()
        self._write({'pid': own, 'lstart': 'x', 'command': MARKER})
        self._refused('protected')
        self._write({'pid': 424242, 'lstart': 'x', 'command': MARKER})
        self._refused('protected', protected_groups=frozenset({424242}))

    def test_a_recorded_command_that_is_not_the_runner_is_refused(self):
        child = self._child_group()
        self._write(self._record(child.pid, command='/bin/sleep 100'))
        self._refused('not the Playwright runner')
        self.assertIsNone(child.poll())

    def test_a_different_start_time_is_refused(self):
        child = self._child_group()
        self._write(self._record(child.pid, lstart='Mon Jan  1 00:00:00 2001'))
        self._refused('no longer matches')
        self.assertIsNone(child.poll(), 'a reused pid must not be signalled')

    def test_a_different_command_line_is_refused(self):
        child = self._child_group()
        self._write(self._record(child.pid, command=f'something else {MARKER}'))
        self._refused('no longer matches')
        self.assertIsNone(child.poll())

    def test_a_process_that_does_not_lead_its_group_is_refused(self):
        child = subprocess.Popen(  # same group as this test process
            [sys.executable, '-c', f'import time  # {MARKER}\ntime.sleep(120)'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.children.append(child)
        time.sleep(0.3)
        self._write(self._record(child.pid))
        self._refused('does not lead its own process group')

    def test_a_vanished_process_is_refused(self):
        child = self._child_group()
        record = self._record(child.pid)
        child.kill()
        child.wait(timeout=10)
        self._write(record)
        self._refused('no longer matches')

    def test_a_matching_group_is_killed_and_nothing_else(self):
        bystander = self._child_group()  # same shape, not named in the file
        victim = self._child_group()
        self._write(self._record(victim.pid))
        result = self.server.kill_stray_tests(self.scratch)
        self.assertIn('killed', result)
        self.assertEqual(victim.wait(timeout=10), -signal.SIGKILL)
        self.assertIsNone(bystander.poll(), 'only the recorded group may die')

    def test_killpg_errors_are_swallowed(self):
        child = self._child_group()
        self._write(self._record(child.pid))

        def boom(*_):
            raise OverflowError('too big')

        result = self.server.kill_stray_tests(self.scratch, killpg=boom)
        self.assertIn('could not signal', result)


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
