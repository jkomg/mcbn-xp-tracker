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
     recorded in <scratch>/tests.pid, but only after checking that the file is
     ours and that the group's leader is still the same process the runner
     recorded (see kill_stray_tests), and, with --cleanup-scratch, deletes
     --scratch.
  7. --scratch must be empty, owned by the current user and not a symlink (or
     not exist yet); a database path that already exists is refused.

test_server_isolation.py and test_kill_stray_tests.py pin these; run.mjs runs
them before every start.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import signal
import stat
import subprocess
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


def log_quietly(message: str) -> None:
    """Print to stderr, ignoring a closed pipe."""
    try:
        print(message, file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass


def prepare_scratch(raw: str) -> Path:
    """Return the scratch directory, creating it, or refuse one we did not make.

    An existing directory must be a real directory (not a symlink), owned by the
    current user, and empty; nothing may already sit at the database path. The
    check is on the path as given, before it is resolved, so a symlink cannot be
    followed into somewhere else.
    """
    path = Path(raw)
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        path.mkdir(parents=True, mode=0o700)
        return path.resolve()
    if stat.S_ISLNK(info.st_mode):
        raise RefusedToStart(f'--scratch {raw!r} is a symlink')
    if not stat.S_ISDIR(info.st_mode):
        raise RefusedToStart(f'--scratch {raw!r} is not a directory')
    if hasattr(os, 'getuid') and info.st_uid != os.getuid():
        raise RefusedToStart(f'--scratch {raw!r} is not owned by the current user')
    if any(path.iterdir()):
        raise RefusedToStart(f'--scratch {raw!r} is not empty')
    db = path / 'db.sqlite'
    if os.path.lexists(db):  # unreachable while the directory is empty; kept explicit
        raise RefusedToStart(f'{db} already exists')
    return path.resolve()


def ps_field(pid: int, field: str) -> str:
    """One `ps -o <field>=` value for a pid, or '' if there is no such process."""
    try:
        result = subprocess.run(
            ['ps', '-o', f'{field}=', '-p', str(pid)],
            capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return ''
    return ' '.join(result.stdout.split())


def read_tests_record(scratch: Path, uid: int | None = None) -> dict | None:
    """Read <scratch>/tests.pid if it is a trustworthy regular file, else None.

    Opened with O_NOFOLLOW (a symlink fails), then fstat'd: it must be a regular
    file owned by us. The path is built from the scratch directory this process
    created or was given empty, never from the file's own content.
    """
    uid = os.getuid() if uid is None and hasattr(os, 'getuid') else uid
    path = scratch / 'tests.pid'
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            return None
        if uid is not None and info.st_uid != uid:
            return None
        if info.st_size > 4096:
            return None
        raw = os.read(fd, 4096).decode('utf-8')
    except (OSError, UnicodeDecodeError):
        return None
    finally:
        os.close(fd)
    try:
        record = json.loads(raw)
    except ValueError:
        return None
    return record if isinstance(record, dict) else None


def kill_stray_tests(
    scratch: Path,
    *,
    uid: int | None = None,
    protected_groups: frozenset[int] = frozenset(),
    ps=ps_field,
    killpg=None,
) -> str:
    """Kill the Playwright process group a dead runner left behind, if it is still ours.

    Returns a short reason string (printed by main). tests.pid holds
    {"pid", "lstart", "command"} as written by run.mjs for the Playwright runner,
    which leads its own group. The group is signalled only if every check holds:

      - the file is a regular file we own, opened without following symlinks;
      - pid is an int above 1 and below 2**31, is not this process's group or any
        group in `protected_groups` (the runner's, noted at start-up);
      - that pid is still alive, still leads its own group, started at the
        recorded time, and still has the recorded command line, which must be
        the Playwright runner (`@playwright/test/cli.js`).

    A reused pid fails the start-time or command check, so an unrelated process
    is not signalled. If the leader has already exited its workers cannot be
    verified and are left alone; they exit when their parent's pipe closes.
    """
    killpg = killpg or getattr(os, 'killpg', None)
    if killpg is None:
        return 'no killpg on this platform'
    record = read_tests_record(scratch, uid)
    if record is None:
        return 'no usable tests.pid'
    pid, lstart, command = record.get('pid'), record.get('lstart'), record.get('command')
    if type(pid) is not int or not isinstance(lstart, str) or not isinstance(command, str):
        return 'tests.pid has the wrong shape'
    if not lstart or not command or not 1 < pid < 2**31:
        return f'tests.pid names an unusable pid ({pid!r})'
    if pid == os.getpgrp() or pid in protected_groups:
        return f'pid {pid} is a protected process group'
    if '@playwright/test/cli.js' not in command:
        return 'recorded command is not the Playwright runner'
    try:
        if ps(pid, 'lstart') != lstart or ps(pid, 'command') != command:
            return f'pid {pid} no longer matches the recorded Playwright runner; not signalled'
        if ps(pid, 'pgid') != str(pid):
            return f'pid {pid} does not lead its own process group; not signalled'
        killpg(pid, signal.SIGKILL)
    except (OSError, ValueError, OverflowError) as exc:
        return f'could not signal group {pid}: {exc}'
    return f'killed Playwright process group {pid}'


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--scratch', required=True, help='empty directory for the database and outputs')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--cleanup-scratch', action='store_true',
                        help='delete --scratch on the way out')
    args = parser.parse_args()
    if args.host not in ('127.0.0.1', 'localhost'):
        raise SystemExit('This launcher only binds to loopback.')

    try:
        scratch = prepare_scratch(args.scratch)
    except RefusedToStart as exc:
        raise SystemExit(f'Refusing to start: {exc}') from exc
    # The runner's group, noted now while it is certainly alive, so nothing here
    # can ever signal it.
    protected = frozenset({os.getpgrp(), os.getpgid(os.getppid())}) if hasattr(os, 'getpgid') else frozenset()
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
        # Nothing in here may stop the scratch directory being removed: our
        # stdout and stderr are pipes to a runner that may already be dead, so
        # even logging can raise.
        try:
            outcome = kill_stray_tests(scratch, protected_groups=protected)
            if outcome.startswith(('killed', 'could not', 'pid')):
                log_quietly(f'e2e-local server: {outcome}')
        except Exception as exc:
            log_quietly(f'e2e-local server: stray-tests check failed: {exc}')
        try:
            server.shutdown()
            thread.join(timeout=10)
        except Exception as exc:
            log_quietly(f'e2e-local server: shutdown failed: {exc}')
        if args.cleanup_scratch:
            shutil.rmtree(scratch, ignore_errors=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
