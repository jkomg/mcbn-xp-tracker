"""Local-only launcher for the full-stack e2e runner (#432).

Starts the real Flask app (apps/web) on a throwaway SQLite database and writes a
Playwright storage state holding a signed-in staff session. Nothing here is
imported by, or reachable from, the production app: this file lives outside
apps/web, is not copied into the web image, and adds no route. The "login" is a
session cookie signed with a secret this process invents and never writes down,
so it is worthless against any other server.

It is a launcher, not a library. Run it through run.mjs:

    npm run e2e:local            (from apps/character-app)

Isolation, in the order it matters:

  1. Starts from an empty environment: only PATH, LANG, LC_ALL, TMPDIR and TERM
     survive from the parent. HOME points inside --scratch, and so does
     CLOUDSDK_CONFIG, so neither ~/.config/gcloud nor any other user-level
     credential store is readable by the app.
  2. Never reads .env: PYTHON_DOTENV_DISABLED=1 stops config.py's load_dotenv().
  3. Every setting that could reach a live service (Sheets, Turso, Discord,
     webhooks, bot tokens, GCS and its bucket, Google application-default
     credentials, the cloud-spend BigQuery table) is forced empty.
  4. The database is a fresh SQLite file under --scratch.
  5. After create_app() builds the app, the launcher checks the result and
     refuses to serve if any of that did not hold (check_isolation).
  6. It exits when its stdin closes, so a runner that dies cannot leave a
     server behind. On the way out it also kills the Playwright process group
     named in <scratch>/tests.pid (the runner removes that file once it has
     stopped the group itself) and, with --cleanup-scratch, deletes --scratch.

test_server_isolation.py pins 1-5; run.mjs runs it before every start.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import signal
import sys
import threading
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parents[2] / 'web'

# A made-up Discord snowflake. It belongs to nobody; it only has to match the
# staff allow-list this launcher sets for itself.
STAFF_DISCORD_ID = '900000000000000001'
STAFF_NAME = 'E2E Local Staff'

# Forced to empty so a value in the parent environment cannot leak in.
BLANKED_SETTINGS = (
    'SPREADSHEET_ID',
    'GOOGLE_CREDENTIALS_FILE',
    'GOOGLE_CREDENTIALS_JSON',
    'GOOGLE_APPLICATION_CREDENTIALS',
    'GOOGLE_CLOUD_PROJECT',
    'GCLOUD_PROJECT',
    'GCS_BUCKET_NAME',
    'TURSO_AUTH_TOKEN',
    'DISCORD_CLIENT_ID',
    'DISCORD_CLIENT_SECRET',
    'DISCORD_WEBHOOK_URL',
    'WEB_APP_API_TOKEN',
    'WEB_APP_API_READ_TOKEN',
    'WEB_APP_API_WRITE_TOKEN',
    'CLOUD_SPEND_ADMIN_DISCORD_IDS',
    'CLOUD_SPEND_BILLING_TABLE',
    'CARTO_BASEMAP_KEY',
    'WEB_LOG_DIR',
)

# The only variables carried over from the parent environment.
KEPT_PARENT_ENV = ('PATH', 'LANG', 'LC_ALL', 'TMPDIR', 'TERM')

# Config keys that must be empty on the built app (all strings or sets).
MUST_BE_EMPTY_CONFIG = (
    'SPREADSHEET_ID',
    'GOOGLE_CREDENTIALS_FILE',
    'GOOGLE_CREDENTIALS_JSON',
    'GCS_BUCKET_NAME',
    'TURSO_AUTH_TOKEN',
    'TURSO_CONNECT_URL',
    'DISCORD_CLIENT_ID',
    'DISCORD_CLIENT_SECRET',
    'DISCORD_WEBHOOK_URL',
    'WEB_APP_API_TOKEN',
    'WEB_APP_API_READ_TOKEN',
    'WEB_APP_API_WRITE_TOKEN',
    'CLOUD_SPEND_ADMIN_DISCORD_IDS',
    'CLOUD_SPEND_BILLING_TABLE',
    'CARTO_BASEMAP_KEY',
)


class RefusedToStart(RuntimeError):
    pass


def configure_environment(scratch: Path) -> None:
    """Rebuild the process environment before config.py is imported."""
    kept = {name: os.environ[name] for name in KEPT_PARENT_ENV if name in os.environ}
    os.environ.clear()
    os.environ.update(kept)

    # Keep user-level credential stores out of reach: Google's client libraries
    # look in $HOME/.config/gcloud for application-default credentials.
    home = scratch / 'home'
    gcloud = scratch / 'gcloud'
    home.mkdir(parents=True, exist_ok=True)
    gcloud.mkdir(parents=True, exist_ok=True)
    os.environ['HOME'] = str(home)
    os.environ['CLOUDSDK_CONFIG'] = str(gcloud)
    # No probe of the GCE metadata server either; if anything asks, it gets a
    # closed loopback port.
    os.environ['NO_GCE_CHECK'] = 'True'
    os.environ['GCE_METADATA_HOST'] = '127.0.0.1:1'

    for name in BLANKED_SETTINGS:
        os.environ[name] = ''
    os.environ['PYTHON_DOTENV_DISABLED'] = '1'
    os.environ['FLASK_SECRET_KEY'] = secrets.token_hex(32)
    os.environ['DATABASE_URL'] = f'sqlite:///{scratch / "db.sqlite"}'
    os.environ['ALLOWED_DISCORD_IDS'] = STAFF_DISCORD_ID
    os.environ['SETTINGS_ADMIN_DISCORD_IDS'] = STAFF_DISCORD_ID
    os.environ['CHARACTER_CREATION_MODE'] = 'staff'
    # Only the scheme and host are read for the cookie default; the real port
    # is whatever the OS gives us below.
    os.environ['DISCORD_REDIRECT_URI'] = 'http://127.0.0.1:5001/auth/callback'
    os.environ['MONOREPO_ROOT'] = str(WEB_DIR.parents[1])


def check_isolation(app, scratch: Path) -> None:
    """Refuse to serve unless the app really is the throwaway local one."""
    import app as app_pkg  # noqa: PLC0415

    config = app.config
    expected_db = f'sqlite:///{scratch / "db.sqlite"}'
    problems = []
    if config.get('SQLALCHEMY_DATABASE_URI') != expected_db:
        problems.append('database is not the scratch SQLite file')
    for key in MUST_BE_EMPTY_CONFIG:
        if config.get(key):
            problems.append(f'{key} is not empty')
    if getattr(app_pkg, 'sheets_client', None) is not None:
        problems.append('a Google Sheets client was created')
    if getattr(app_pkg, 'sheets_sync', None) is not None:
        problems.append('a Sheets sync worker was created')
    if config.get('ALLOWED_DISCORD_IDS') != {STAFF_DISCORD_ID}:
        problems.append('the staff allow-list is not just the made-up local id')
    for name in ('GOOGLE_APPLICATION_CREDENTIALS', 'GOOGLE_CLOUD_PROJECT', 'GCLOUD_PROJECT'):
        if os.environ.get(name):
            problems.append(f'{name} is set in the environment')
    scratch_text = str(scratch)
    for name in ('HOME', 'CLOUDSDK_CONFIG'):
        if not os.environ.get(name, '').startswith(scratch_text + os.sep):
            problems.append(f'{name} is not inside the scratch directory')
    if problems:
        raise RefusedToStart('; '.join(problems))


def mint_staff_storage_state(app, host: str) -> dict:
    """A Playwright storage state holding a staff session this app will accept.

    Same shape as the session the Discord callback writes (dashboard.callback),
    signed with the app's own key by Flask's own serializer.
    """
    serializer = app.session_interface.get_signing_serializer(app)
    value = serializer.dumps({
        'discord_id': STAFF_DISCORD_ID,
        'discord_name': STAFF_NAME,
        '_permanent': True,
        'authenticated': True,
        'staff_user': STAFF_NAME,
    })
    return {
        'cookies': [{
            'name': app.config.get('SESSION_COOKIE_NAME', 'session'),
            'value': value,
            'domain': host,
            'path': '/',
            'expires': -1,
            'httpOnly': True,
            'secure': bool(app.config.get('SESSION_COOKIE_SECURE')),
            'sameSite': app.config.get('SESSION_COOKIE_SAMESITE') or 'Lax',
        }],
        'origins': [],
    }


def kill_stray_tests(scratch: Path) -> None:
    """Kill the Playwright process group a dead runner left behind, if any."""
    try:
        pgid = int((scratch / 'tests.pid').read_text(encoding='utf-8').strip())
        if pgid > 1 and hasattr(os, 'killpg'):
            os.killpg(pgid, signal.SIGKILL)
    except (OSError, ValueError):
        pass  # no file, already gone, or not ours to signal


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--scratch', required=True, help='empty directory for the database and outputs')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--cleanup-scratch', action='store_true',
                        help='delete --scratch on the way out')
    args = parser.parse_args()
    if args.host not in ('127.0.0.1', 'localhost'):
        raise SystemExit('This launcher only binds to loopback.')

    scratch = Path(args.scratch).resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    configure_environment(scratch)
    # flask-migrate finds migrations/ relative to the working directory.
    os.chdir(WEB_DIR)
    sys.path.insert(0, str(WEB_DIR))

    from app import create_app  # noqa: PLC0415
    from werkzeug.serving import make_server  # noqa: PLC0415

    app = create_app()
    check_isolation(app, scratch)

    server = make_server(args.host, 0, app, threaded=True)
    port = server.server_port
    (scratch / 'storage-state.json').write_text(
        json.dumps(mint_staff_storage_state(app, args.host)), encoding='utf-8')
    # Written last, atomically: its existence is the runner's "ready" signal.
    ready = scratch / 'ready.json.tmp'
    ready.write_text(json.dumps({
        'port': port, 'pid': os.getpid(), 'staffDiscordId': STAFF_DISCORD_ID,
    }), encoding='utf-8')
    ready.replace(scratch / 'ready.json')

    thread = threading.Thread(target=server.serve_forever, name='e2e-local-server', daemon=True)
    thread.start()
    print(f'e2e-local server on http://{args.host}:{port} (scratch {scratch})', flush=True)

    # SIGTERM and SIGHUP take the same orderly exit as EOF on stdin.
    for name in ('SIGTERM', 'SIGHUP'):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: sys.exit(0))
    try:
        # The runner holds our stdin open; EOF means it is gone or is done.
        sys.stdin.read()
    except KeyboardInterrupt:
        pass
    finally:
        kill_stray_tests(scratch)
        server.shutdown()
        thread.join(timeout=10)
        if args.cleanup_scratch:
            shutil.rmtree(scratch, ignore_errors=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
