"""Pins the isolation promises server.py makes (#432). Standard library only.

    apps/web/venv/bin/python -m unittest discover -s apps/character-app/e2e-local

run.mjs runs this before it starts the server. Nothing here serves anything,
and the test process gets a poisoned environment on purpose: every variable
below is a live-service setting that must not survive into the built app.
"""

from __future__ import annotations

import importlib.util
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVER_PATH = HERE / 'server.py'

POISON = {
    'SPREADSHEET_ID': 'poison-sheet',
    'GOOGLE_CREDENTIALS_JSON': '{"poison": true}',
    'GOOGLE_CREDENTIALS_FILE': '/poison/service-account.json',
    'GOOGLE_APPLICATION_CREDENTIALS': '/poison/adc.json',
    'GOOGLE_CLOUD_PROJECT': 'poison-project',
    'GCLOUD_PROJECT': 'poison-project',
    'GCS_BUCKET_NAME': 'poison-bucket',
    'DATABASE_URL': 'libsql+https://poison.invalid',
    'TURSO_AUTH_TOKEN': 'poison',
    'DISCORD_CLIENT_ID': 'poison',
    'DISCORD_CLIENT_SECRET': 'poison',
    'DISCORD_WEBHOOK_URL': 'https://poison.invalid/hook',
    'WEB_APP_API_TOKEN': 'poison',
    'WEB_APP_API_READ_TOKEN': 'poison',
    'WEB_APP_API_WRITE_TOKEN': 'poison',
    'CLOUD_SPEND_ADMIN_DISCORD_IDS': '1,2',
    'CLOUD_SPEND_BILLING_TABLE': 'poison.dataset.table',
    'CARTO_BASEMAP_KEY': 'poison',
    'ALLOWED_DISCORD_IDS': '1,2',
    'FLASK_SECRET_KEY': 'poison',
    'AWS_ACCESS_KEY_ID': 'poison',
}


def _load_server():
    spec = importlib.util.spec_from_file_location('e2e_local_server', SERVER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class IsolationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._saved_env = dict(os.environ)
        cls._saved_path = list(sys.path)
        cls._tmp = tempfile.TemporaryDirectory(prefix='mcbn-e2e-local-test-')
        cls.scratch = Path(cls._tmp.name).resolve()
        os.environ.update(POISON)
        cls.server = _load_server()
        cls.server.configure_environment(cls.scratch)
        sys.path.insert(0, str(cls.server.WEB_DIR))
        previous_cwd = os.getcwd()
        os.chdir(cls.server.WEB_DIR)  # flask-migrate looks for migrations/ here
        try:
            from app import create_app
            cls.app = create_app()
        finally:
            os.chdir(previous_cwd)

    @classmethod
    def tearDownClass(cls):
        os.environ.clear()
        os.environ.update(cls._saved_env)
        sys.path[:] = cls._saved_path
        cls._tmp.cleanup()

    def test_the_environment_is_rebuilt_not_inherited(self):
        self.assertNotIn('AWS_ACCESS_KEY_ID', os.environ)
        for name in self.server.BLANKED_SETTINGS:
            self.assertEqual(os.environ.get(name), '', name)
        self.assertEqual(os.environ['PYTHON_DOTENV_DISABLED'], '1')

    def test_home_and_gcloud_config_are_inside_the_scratch_directory(self):
        self.assertTrue(os.environ['HOME'].startswith(str(self.scratch) + os.sep))
        self.assertTrue(os.environ['CLOUDSDK_CONFIG'].startswith(str(self.scratch) + os.sep))
        self.assertEqual(os.environ['NO_GCE_CHECK'], 'True')

    def test_built_config_has_no_live_service_settings(self):
        config = self.app.config
        for key in self.server.MUST_BE_EMPTY_CONFIG:
            self.assertFalse(config.get(key), f'{key} = {config.get(key)!r}')
        # The two the review flagged by name.
        self.assertEqual(config['GCS_BUCKET_NAME'], '')
        self.assertEqual(config['TURSO_CONNECT_URL'], '')
        self.assertEqual(config['SQLALCHEMY_DATABASE_URI'], f'sqlite:///{self.scratch / "db.sqlite"}')
        self.assertEqual(config['ALLOWED_DISCORD_IDS'], {self.server.STAFF_DISCORD_ID})

    def test_there_are_no_application_default_credentials_to_find(self):
        import google.auth
        from google.auth.exceptions import DefaultCredentialsError

        with self.assertRaises(DefaultCredentialsError):
            google.auth.default()

    def test_a_discord_cover_url_is_left_alone_and_nothing_is_fetched(self):
        from unittest import mock

        from app import gcs

        url = 'https://cdn.discordapp.com/attachments/1/2/cover.png'
        with self.app.app_context(), mock.patch('requests.get') as fetch:
            result = gcs.resolve_cover_url(url, 'a-page', self.app.config)
        self.assertEqual(result, url)
        fetch.assert_not_called()

    def _statuses_for(self, remote_addr, count=130):
        client = self.app.test_client()
        return [client.get('/api/health', environ_overrides={'REMOTE_ADDR': remote_addr}).status_code
                for _ in range(count)]

    def test_the_app_refuses_requests_over_its_per_address_allowance_until_the_launcher_lifts_it(self):
        import app as app_pkg
        self.assertTrue(app_pkg.limiter.enabled, 'the app should start with its limit on')
        try:
            before = self._statuses_for('10.9.0.1')
            self.assertIn(429, before)  # control: without the lift the suite hits this part-way through
            self.assertEqual(before[0], 200)
            self.server.lift_request_rate_limit()
            after = self._statuses_for('10.9.0.2')
            self.assertEqual(set(after), {200})
        finally:
            app_pkg.limiter.enabled = True

    def test_the_guard_accepts_the_clean_app(self):
        self.server.check_isolation(self.app, self.scratch)

    def test_the_guard_refuses_when_gcs_bucket_name_is_set(self):
        self._assert_refused_with_config('GCS_BUCKET_NAME', 'mcbn-wiki-images')

    def test_the_guard_refuses_each_live_service_setting(self):
        for key in self.server.MUST_BE_EMPTY_CONFIG:
            if key == 'CLOUD_SPEND_ADMIN_DISCORD_IDS':
                self._assert_refused_with_config(key, {'1'})
            else:
                self._assert_refused_with_config(key, 'x')

    def test_the_guard_refuses_a_non_scratch_database(self):
        self._assert_refused_with_config('SQLALCHEMY_DATABASE_URI', 'sqlite:////tmp/other.sqlite')

    def test_the_guard_refuses_ambient_google_credentials(self):
        for name in ('GOOGLE_APPLICATION_CREDENTIALS', 'GOOGLE_CLOUD_PROJECT', 'GCLOUD_PROJECT'):
            with self.subTest(name), _env(name, '/somewhere'):
                with self.assertRaises(self.server.RefusedToStart) as caught:
                    self.server.check_isolation(self.app, self.scratch)
                self.assertIn(name, str(caught.exception))

    def test_the_guard_refuses_a_home_outside_the_scratch_directory(self):
        for name in ('HOME', 'CLOUDSDK_CONFIG'):
            with self.subTest(name), _env(name, '/Users/somebody'):
                with self.assertRaises(self.server.RefusedToStart) as caught:
                    self.server.check_isolation(self.app, self.scratch)
                self.assertIn(name, str(caught.exception))

    def test_the_launcher_refuses_a_python_dotenv_that_may_ignore_the_disable_switch(self):
        from unittest import mock

        for version in ('1.1.1', '1.0.0', '0.21.1', 'not-a-version'):
            with self.subTest(version), mock.patch.object(
                    self.server, 'installed_dotenv_version', return_value=version):
                with self.assertRaises(self.server.RefusedToStart) as caught:
                    self.server.refuse_unsafe_dotenv()
                self.assertIn('python-dotenv', str(caught.exception))

    def test_the_launcher_accepts_python_dotenv_1_2_and_newer_or_none_installed(self):
        from unittest import mock

        for version in ('1.2.0', '1.2.2', '1.10.0', '2.0', None):
            with self.subTest(version), mock.patch.object(
                    self.server, 'installed_dotenv_version', return_value=version):
                self.server.refuse_unsafe_dotenv()

    def test_the_installed_python_dotenv_is_new_enough(self):
        self.assertIsNone(self.server.dotenv_problem(self.server.installed_dotenv_version()))

    def test_a_python_dotenv_whose_version_cannot_be_read_is_refused(self):
        # The version is read from package metadata, which a vendored copy has none of and a
        # dist-info with no Version line cannot give. Both leave something importable that
        # would read a .env file, so "no metadata" must not read as "not installed".
        from unittest import mock

        server = self.server
        no_metadata = metadata_error = mock.Mock(side_effect=server.metadata.PackageNotFoundError('python-dotenv'))
        no_version = mock.Mock(side_effect=KeyError('Version'))  # Python 3.12 on a dist-info with no Version
        empty_version = mock.Mock(return_value=None)  # older Pythons return None there
        importable, absent = object(), None
        cases = (
            ('vendored copy, no metadata', no_metadata, importable, server.UNREADABLE_DOTENV),
            ('dist-info without Version (KeyError)', no_version, importable, server.UNREADABLE_DOTENV),
            ('dist-info without Version (None)', empty_version, importable, server.UNREADABLE_DOTENV),
            ('dist-info without Version, nothing importable', no_version, absent, server.UNREADABLE_DOTENV),
            ('not installed at all', metadata_error, absent, None),
            ('installed with a version', mock.Mock(return_value='1.2.2'), absent, '1.2.2'),
        )
        for label, version, spec, expected in cases:
            with self.subTest(label), mock.patch.object(server.metadata, 'version', version), \
                    mock.patch.object(server, 'find_spec', return_value=spec):
                self.assertEqual(server.installed_dotenv_version(), expected)
        # What the launcher then does with each answer.
        self.assertIsNone(server.dotenv_problem(None))
        self.assertIsNone(server.dotenv_problem('1.2.2'))
        self.assertIn('cannot be read', server.dotenv_problem(server.UNREADABLE_DOTENV))
        with mock.patch.object(server, 'installed_dotenv_version', return_value=server.UNREADABLE_DOTENV):
            with self.assertRaises(server.RefusedToStart):
                server.refuse_unsafe_dotenv()

    def test_an_unusable_module_entry_still_counts_as_an_importable_python_dotenv(self):
        # `find_spec` raises ValueError for a module in sys.modules whose __spec__ is None.
        from unittest import mock

        server = self.server
        with mock.patch.object(server.metadata, 'version', side_effect=server.metadata.PackageNotFoundError('x')), \
                mock.patch.object(server, 'find_spec', side_effect=ValueError('dotenv.__spec__ is None')):
            self.assertEqual(server.installed_dotenv_version(), server.UNREADABLE_DOTENV)

    def test_the_guard_refuses_a_creator_pilot_list_that_is_not_exactly_the_two_local_pilots(self):
        server = self.server
        both = f'{server.PLAYER_DISCORD_ID},{server.OTHER_PLAYER_DISCORD_ID}'
        for value in ('1,2', '', server.PLAYER_DISCORD_ID, server.OTHER_PLAYER_DISCORD_ID,
                      f'{both},{server.UNLISTED_PLAYER_DISCORD_ID}', f'{both},1'):
            with self.subTest(value):
                self._assert_refused_with_config('CHARACTER_CREATION_PILOT_DISCORD_IDS', value)
        # Order and spacing do not matter: what the app reads is the set.
        original = self.app.config['CHARACTER_CREATION_PILOT_DISCORD_IDS']
        self.app.config['CHARACTER_CREATION_PILOT_DISCORD_IDS'] = f' {server.OTHER_PLAYER_DISCORD_ID} , {server.PLAYER_DISCORD_ID}'
        try:
            server.check_isolation(self.app, self.scratch)
        finally:
            self.app.config['CHARACTER_CREATION_PILOT_DISCORD_IDS'] = original

    def test_the_guard_refuses_a_creation_mode_that_is_not_staff(self):
        for value in ('everyone', 'off', ''):
            with self.subTest(value):
                self._assert_refused_with_config('CHARACTER_CREATION_MODE', value)

    def test_the_guard_reads_the_settings_table_the_app_reads_not_only_config(self):
        from app.app_settings import set_app_setting
        from app.db import AppSetting, db

        with self.app.app_context():
            try:
                set_app_setting('CHARACTER_CREATION_PILOT_DISCORD_IDS', '1,2', 'test')
                with self.assertRaises(self.server.RefusedToStart) as caught:
                    self.server.check_isolation(self.app, self.scratch)
                self.assertIn('CHARACTER_CREATION_PILOT_DISCORD_IDS', str(caught.exception))
            finally:
                record = db.session.get(AppSetting, 'CHARACTER_CREATION_PILOT_DISCORD_IDS')
                if record is not None:
                    db.session.delete(record)
                    db.session.commit()
        self.server.check_isolation(self.app, self.scratch)

    def test_the_guard_refuses_a_player_id_on_the_staff_allow_list(self):
        server = self.server
        for player in (server.PLAYER_DISCORD_ID, server.OTHER_PLAYER_DISCORD_ID, server.UNLISTED_PLAYER_DISCORD_ID):
            with self.subTest(player):
                original = self.app.config['ALLOWED_DISCORD_IDS']
                self.app.config['ALLOWED_DISCORD_IDS'] = {server.STAFF_DISCORD_ID, player}
                try:
                    with self.assertRaises(server.RefusedToStart) as caught:
                        server.check_isolation(self.app, self.scratch)
                    self.assertIn('allow-list', str(caught.exception))
                finally:
                    self.app.config['ALLOWED_DISCORD_IDS'] = original

    def test_the_pilot_ids_are_exactly_the_two_listed_players(self):
        server = self.server
        self.assertEqual(server.PILOT_DISCORD_IDS, {server.PLAYER_DISCORD_ID, server.OTHER_PLAYER_DISCORD_ID})
        self.assertNotIn(server.UNLISTED_PLAYER_DISCORD_ID, server.PILOT_DISCORD_IDS)
        self.assertEqual(len({server.STAFF_DISCORD_ID, *server.PILOT_DISCORD_IDS, server.UNLISTED_PLAYER_DISCORD_ID}), 4)

    def test_the_player_sessions_are_not_staff_and_only_the_pilots_may_create(self):
        server = self.server
        host = '127.0.0.1'
        states = {
            'staff': server.mint_staff_storage_state(self.app, host),
            'player': server.mint_player_storage_state(
                self.app, host, server.PLAYER_DISCORD_ID, server.PLAYER_NAME),
            'other': server.mint_player_storage_state(
                self.app, host, server.OTHER_PLAYER_DISCORD_ID, server.OTHER_PLAYER_NAME),
            'unlisted': server.mint_player_storage_state(
                self.app, host, server.UNLISTED_PLAYER_DISCORD_ID, server.UNLISTED_PLAYER_NAME),
        }

        def fetch(who, path):
            client = self.app.test_client()
            cookie = states[who]['cookies'][0]
            client.set_cookie(cookie['name'], cookie['value'], domain=host)
            return client.get(path, base_url=f'http://{host}', follow_redirects=False)

        for who, is_staff in (('staff', True), ('player', False), ('other', False), ('unlisted', False)):
            with self.subTest(who):
                me = fetch(who, '/api/auth/me')
                self.assertEqual(me.status_code, 200)
                self.assertIs(me.get_json()['is_staff'], is_staff)
        # Staff and both pilot players may create; the unlisted player is turned away.
        self.assertEqual(fetch('player', '/api/cc/characters').status_code, 200)
        for who in ('staff', 'player', 'other'):
            with self.subTest(f'{who} may open the creator'):
                self.assertEqual(fetch(who, '/player/new').status_code, 200)
        self.assertEqual(fetch('unlisted', '/player/new').status_code, 302)
        # No staff page opens to a player.
        for who in ('player', 'other', 'unlisted'):
            with self.subTest(f'{who} on staff pages'):
                self.assertEqual(fetch(who, '/cc-admin/drafts').status_code, 302)

    def test_a_player_session_cannot_be_minted_for_a_staff_id(self):
        with self.assertRaises(self.server.RefusedToStart):
            self.server.mint_player_storage_state(
                self.app, '127.0.0.1', self.server.STAFF_DISCORD_ID, 'imposter')

    def _assert_refused_with_config(self, key, value):
        original = self.app.config[key] if key in self.app.config else None
        had = key in self.app.config
        self.app.config[key] = value
        try:
            with self.assertRaises(self.server.RefusedToStart) as caught:
                self.server.check_isolation(self.app, self.scratch)
            if key != 'SQLALCHEMY_DATABASE_URI':
                self.assertIn(key, str(caught.exception))
        finally:
            if had:
                self.app.config[key] = original
            else:
                del self.app.config[key]


class DotenvOrderTest(unittest.TestCase):
    """The python-dotenv check has to run before config.py can read a .env file.

    config.py reads the .env when the `app` package is imported, so the check must come before
    the import itself, not merely before `create_app()` is called. The stand-in below is found
    by an import hook that reports the moment anything asks for `app`; a pre-populated
    `sys.modules` entry would hide exactly that. `werkzeug.serving` is stood in for too, so the
    test needs no installed package (it also runs under `-I`, which hides a user site-packages).
    """

    def _run_main(self, setup, extra_path=None):
        # A real process with a stand-in `app` package, so nothing here builds the real app:
        # it only reports whether main() imported `app` and whether it got as far as create_app().
        with tempfile.TemporaryDirectory(prefix='mcbn-e2e-local-order-') as tmp:
            code = (
                'import importlib.abc, importlib.machinery, importlib.util, sys, types\n'
                f'spec = importlib.util.spec_from_file_location("s", {str(SERVER_PATH)!r})\n'
                'm = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n'
                + (f'sys.path.insert(0, {extra_path!r})\n' if extra_path else '')
                + setup +
                'def create_app():\n'
                '    print("REACHED create_app", flush=True)\n'
                '    raise SystemExit(0)\n'
                'class AppFinder(importlib.abc.MetaPathFinder, importlib.abc.Loader):\n'
                '    def find_spec(self, name, path, target=None):\n'
                '        if name != "app":\n'
                '            return None\n'
                '        print("IMPORTED app", flush=True)\n'
                '        return importlib.machinery.ModuleSpec(name, self)\n'
                '    def create_module(self, spec):\n'
                '        return None\n'
                '    def exec_module(self, module):\n'
                '        module.create_app = create_app\n'
                'sys.meta_path.insert(0, AppFinder())\n'
                'for name in ("werkzeug", "werkzeug.serving"):\n'
                '    sys.modules[name] = types.ModuleType(name)\n'
                'sys.modules["werkzeug.serving"].make_server = lambda *a, **k: None\n'
                f'sys.argv = ["server.py", "--scratch", {str(Path(tmp) / "scratch")!r}, "--run-token", "0" * 32]\n'
                'm.main()\n'
            )
            return subprocess.run(
                [sys.executable, '-I', '-c', code], capture_output=True, text=True, timeout=60)

    def _with_version(self, version):
        return f'm.installed_dotenv_version = lambda: {version!r}\n'

    def test_an_old_python_dotenv_stops_main_before_the_app_is_imported(self):
        result = self._run_main(self._with_version('1.1.1'))
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn('IMPORTED app', result.stdout)
        self.assertNotIn('REACHED create_app', result.stdout)
        self.assertIn('python-dotenv', result.stderr)

    def test_a_new_enough_python_dotenv_lets_main_import_the_app_and_reach_create_app(self):
        # The control for the test above: the same stand-in does report an import and a call.
        result = self._run_main(self._with_version('1.2.2'))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.split(), ['IMPORTED', 'app', 'REACHED', 'create_app'], result.stderr)

    def test_a_vendored_python_dotenv_with_no_metadata_stops_main_before_the_app_is_imported(self):
        # A real `dotenv` package on the path and no package metadata for python-dotenv at all.
        with tempfile.TemporaryDirectory(prefix='mcbn-e2e-local-vendored-') as vendor:
            (Path(vendor) / 'dotenv').mkdir()
            (Path(vendor) / 'dotenv' / '__init__.py').write_text('', encoding='utf-8')
            setup = (
                'def no_metadata(name):\n'
                '    raise m.metadata.PackageNotFoundError(name)\n'
                'm.metadata.version = no_metadata\n'
                'sys.modules.pop("dotenv", None)\n'
            )
            result = self._run_main(setup, extra_path=vendor)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn('IMPORTED app', result.stdout)
        self.assertIn('python-dotenv', result.stderr)
        self.assertIn('cannot be read', result.stderr)

    def test_a_python_dotenv_whose_metadata_has_no_version_stops_main_before_the_app_is_imported(self):
        # A real dist-info with no Version line, found first on the path.
        with tempfile.TemporaryDirectory(prefix='mcbn-e2e-local-noversion-') as vendor:
            info = Path(vendor) / 'python_dotenv-0.dist-info'
            info.mkdir()
            (info / 'METADATA').write_text('Metadata-Version: 2.1\nName: python-dotenv\n', encoding='utf-8')
            result = self._run_main('', extra_path=vendor)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn('IMPORTED app', result.stdout)
        self.assertIn('cannot be read', result.stderr)


class SignalTest(unittest.TestCase):
    def test_the_launcher_survives_sigint_so_playwright_can_save_its_trace(self):
        # A real process: raise SIGINT on itself after the launcher installs its
        # handlers and report whether it is still running.
        code = (
            'import importlib.util, os, signal, sys\n'
            f'spec = importlib.util.spec_from_file_location("s", {str(SERVER_PATH)!r})\n'
            'm = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n'
            'm.install_signal_handlers()\n'
            'os.kill(os.getpid(), signal.SIGINT)\n'
            'print("alive")\n'
        )
        result = subprocess.run([sys.executable, '-I', '-c', code], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.stdout.strip(), 'alive', result.stderr)
        self.assertEqual(result.returncode, 0)

    def _run_cleanup_with_a_signal_in_the_middle(self, ignore_stop_signals=True):
        # A real process runs `shut_down` with the leftover sweep replaced by one that is hit
        # by SIGTERM and SIGHUP part-way, and says which steps ran and whether the scratch is gone.
        code = (
            'import importlib.util, os, signal, sys, tempfile\n'
            'from pathlib import Path\n'
            f'spec = importlib.util.spec_from_file_location("s", {str(SERVER_PATH)!r})\n'
            'm = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n'
            'm.install_signal_handlers()\n'
            + ('' if ignore_stop_signals else 'm.ignore_stop_signals = lambda: None\n') +
            'scratch = tempfile.mkdtemp(prefix="mcbn-e2e-local-cleanup-")\n'
            'calls = []\n'
            'class Server:\n'
            '    def shutdown(self):\n'
            '        calls.append("shutdown")\n'
            'class Thread:\n'
            '    def join(self, timeout=None):\n'
            '        calls.append("join")\n'
            'def sweep(token):\n'
            '    os.kill(os.getpid(), signal.SIGTERM)\n'
            '    os.kill(os.getpid(), signal.SIGHUP)\n'
            '    calls.append("sweep")\n'
            '    return "no leftover processes"\n'
            'm.kill_tagged_processes = sweep\n'
            'm.shut_down(Server(), Thread(), Path(scratch), "0" * 32, True)\n'
            'print(calls, os.path.exists(scratch))\n'
        )
        return subprocess.run([sys.executable, '-I', '-c', code], capture_output=True, text=True, timeout=30)

    def test_a_stop_signal_during_cleanup_does_not_skip_the_rest_of_it(self):
        result = self._run_cleanup_with_a_signal_in_the_middle()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "['sweep', 'shutdown', 'join'] False", result.stderr)

    def test_without_ignoring_them_that_signal_would_have_skipped_it(self):
        # The control: the same run with the protection removed ends early and leaves the scratch.
        result = self._run_cleanup_with_a_signal_in_the_middle(ignore_stop_signals=False)
        self.assertNotIn('False', result.stdout)
        self.assertNotIn("'shutdown'", result.stdout)

    def test_sigterm_and_sighup_still_stop_it(self):
        server = _load_server()
        saved = {name: signal.getsignal(getattr(signal, name)) for name in ('SIGTERM', 'SIGHUP', 'SIGINT')}
        try:
            server.install_signal_handlers()
            for name in ('SIGTERM', 'SIGHUP'):
                with self.subTest(name), self.assertRaises(SystemExit):
                    signal.getsignal(getattr(signal, name))(getattr(signal, name), None)
            self.assertEqual(signal.getsignal(signal.SIGINT), signal.SIG_IGN)
        finally:
            for name, handler in saved.items():
                signal.signal(getattr(signal, name), handler)


class _env:
    def __init__(self, name, value):
        self.name, self.value = name, value

    def __enter__(self):
        self.old = os.environ.get(self.name)
        os.environ[self.name] = self.value

    def __exit__(self, *exc):
        if self.old is None:
            os.environ.pop(self.name, None)
        else:
            os.environ[self.name] = self.old


if __name__ == '__main__':
    unittest.main()
