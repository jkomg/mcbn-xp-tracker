"""Pins the isolation promises server.py makes (#432). Standard library only.

    apps/web/venv/bin/python -m unittest discover -s apps/character-app/e2e-local

run.mjs runs this before it starts the server. Nothing here serves anything,
and the test process gets a poisoned environment on purpose: every variable
below is a live-service setting that must not survive into the built app.
"""

from __future__ import annotations

import importlib.util
import os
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
