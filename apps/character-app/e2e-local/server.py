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
     python-dotenv older than 1.2 ignores that switch, so main() refuses to start
     under one before the app is imported (refuse_unsafe_dotenv).
  3. Every setting that could reach a live service (Sheets, Turso, Discord,
     webhooks, bot tokens, GCS and its bucket, Google application-default
     credentials, the cloud-spend BigQuery table) is forced empty.
  4. The database is a fresh SQLite file under --scratch.
  5. After create_app() builds the app, the launcher checks the result and
     refuses to serve if any of that did not hold (check_isolation).
  6. It exits when its stdin closes, so a runner that dies cannot leave a
     server behind. It ignores SIGINT: Ctrl-C reaches it together with the
     runner, and its leftover-process sweep would otherwise SIGKILL Playwright
     before the runner's SIGTERM let Playwright save its trace. Only the runner's
     closing of stdin, SIGTERM or SIGHUP stop it. On the way out it also kills
     every process whose command line carries --title=e2e-local-<run token> (the
     Playwright runner and its worker, started with that Node option) and
     everything they started, such as Chromium. The token is random, given to this launcher before Playwright
     is started, and is the only thing matched: no file, pid or timestamp is
     trusted (see kill_tagged_processes).
  7. The app's global 120-requests-a-minute per-address limit is switched off
     (lift_request_rate_limit): every test reaches Flask from 127.0.0.1, so a long
     or repeated run would otherwise be refused with 429.
  8. --scratch must be empty, owned by the current user and not a symlink (or
     not exist yet); a database path that already exists is refused.

test_server_isolation.py and test_kill_tagged.py pin these; run.mjs runs
them before every start.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
from importlib import metadata
from importlib.util import find_spec
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parents[2] / 'web'

# A made-up Discord snowflake. It belongs to nobody; it only has to match the
# staff allow-list this launcher sets for itself.
STAFF_DISCORD_ID = '900000000000000001'
STAFF_NAME = 'E2E Local Staff'

# Three made-up players, for the specs that need a person who is not staff (#432, S2).
# None is on the staff allow-list. The first two are the creator's pilot list (the creator
# is in mode `staff`, so it is open to staff and to pilots, as on the real site): the
# second is the "someone else" a player-owned draft must stay closed to, and because the
# creator is open to them the refusal they meet is the ownership check, not the rollout
# gate. The third is on no list: it is the player the rollout gate itself turns away.
PLAYER_DISCORD_ID = '900000000000000002'
PLAYER_NAME = 'E2E Local Player'
OTHER_PLAYER_DISCORD_ID = '900000000000000003'
OTHER_PLAYER_NAME = 'E2E Local Other Player'
UNLISTED_PLAYER_DISCORD_ID = '900000000000000004'
UNLISTED_PLAYER_NAME = 'E2E Local Unlisted Player'
PILOT_DISCORD_IDS = frozenset({PLAYER_DISCORD_ID, OTHER_PLAYER_DISCORD_ID})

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


# PYTHON_DOTENV_DISABLED was added in python-dotenv 1.2; an older one loads .env anyway.
MIN_DOTENV_VERSION = (1, 2)


# What `installed_dotenv_version` returns for a python-dotenv that can be imported but whose
# version cannot be read: a vendored copy with no package metadata, or metadata with no Version.
UNREADABLE_DOTENV = ''


def dotenv_problem(version: str | None) -> str | None:
    """Why this python-dotenv version would still read a .env file, or None.

    `version` is None when python-dotenv is not installed, which is fine: config.py
    then has nothing to load a .env with. A version string this cannot read, and a
    copy whose version cannot be read at all (`UNREADABLE_DOTENV`), are refused
    rather than guessed at.
    """
    if version is None:
        return None
    needed = '.'.join(str(part) for part in MIN_DOTENV_VERSION)
    if version == UNREADABLE_DOTENV:
        return ('python-dotenv can be imported but its version cannot be read, so it may ignore '
                f'PYTHON_DOTENV_DISABLED and read a .env file (needs {needed} or newer)')
    match = re.match(r'(\d+)\.(\d+)', version)
    if match is None or tuple(int(part) for part in match.groups()) < MIN_DOTENV_VERSION:
        return (f'python-dotenv {version} may ignore PYTHON_DOTENV_DISABLED and read a .env '
                f'file (needs {needed} or newer)')
    return None


def installed_dotenv_version() -> str | None:
    """The python-dotenv version; None if it is absent; `UNREADABLE_DOTENV` if it is there unread.

    Absent means nothing called `dotenv` can be imported either. Package metadata
    alone does not prove that: a vendored copy with no dist-info, or a dist-info
    with no Version line, would still read a .env file and look missing.
    """
    try:
        version = metadata.version('python-dotenv')
    except metadata.PackageNotFoundError:
        version = None
    except KeyError:  # Python 3.12: a dist-info with no Version header
        version = UNREADABLE_DOTENV
    if version:
        return version
    try:
        importable = find_spec('dotenv') is not None
    except (ImportError, ValueError):  # an unusable entry in sys.modules is still a module that is there
        importable = True
    return UNREADABLE_DOTENV if importable or version == UNREADABLE_DOTENV else None


def refuse_unsafe_dotenv() -> None:
    """Refuse to start under a python-dotenv that would still read a .env file.

    config.py reads .env when it is imported, so this must run before the app is
    imported: a check after create_app() would come too late to keep .env out.
    """
    problem = dotenv_problem(installed_dotenv_version())
    if problem:
        raise RefusedToStart(problem)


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
    os.environ['CHARACTER_CREATION_PILOT_DISCORD_IDS'] = ','.join(sorted(PILOT_DISCORD_IDS))
    # Only the scheme and host are read for the cookie default; the real port
    # is whatever the OS gives us below.
    os.environ['DISCORD_REDIRECT_URI'] = 'http://127.0.0.1:5001/auth/callback'
    os.environ['MONOREPO_ROOT'] = str(WEB_DIR.parents[1])


def lift_request_rate_limit() -> None:
    """Turn off the app's global per-IP request limit for this local run.

    The app allows 120 requests a minute per remote address. Every Playwright
    worker and every forged player reaches the launcher from 127.0.0.1, so the
    whole suite shares one allowance and a long run (or --repeat-each) is refused
    with HTTP 429 part-way through. The limit is not what any spec asserts. This
    only switches the extension off on the already-built scratch app; nothing in
    apps/web changes.
    """
    import app as app_pkg  # noqa: PLC0415

    app_pkg.limiter.enabled = False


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
    # What the app will actually use (settings table first, then config), not just config.
    from app import cc_access  # noqa: PLC0415

    with app.app_context():
        if cc_access.character_creation_mode() != cc_access.MODE_STAFF:
            problems.append('CHARACTER_CREATION_MODE is not staff')
        if cc_access.pilot_discord_ids() != set(PILOT_DISCORD_IDS):
            problems.append('CHARACTER_CREATION_PILOT_DISCORD_IDS is not just the two made-up local pilot players')
    everyone = (STAFF_DISCORD_ID, *sorted(PILOT_DISCORD_IDS), UNLISTED_PLAYER_DISCORD_ID)
    if len(set(everyone)) != len(everyone):
        problems.append('the made-up staff and player ids are not four different ids')
    if config.get('ALLOWED_DISCORD_IDS', set()) & (set(PILOT_DISCORD_IDS) | {UNLISTED_PLAYER_DISCORD_ID}):
        problems.append('a made-up player id is on the staff allow-list')
    for name in ('GOOGLE_APPLICATION_CREDENTIALS', 'GOOGLE_CLOUD_PROJECT', 'GCLOUD_PROJECT'):
        if os.environ.get(name):
            problems.append(f'{name} is set in the environment')
    scratch_text = str(scratch)
    for name in ('HOME', 'CLOUDSDK_CONFIG'):
        if not os.environ.get(name, '').startswith(scratch_text + os.sep):
            problems.append(f'{name} is not inside the scratch directory')
    if problems:
        raise RefusedToStart('; '.join(problems))


def _session_cookie_state(app, host: str, session_data: dict) -> dict:
    """A Playwright storage state holding one session this app will accept.

    Signed with the app's own key by Flask's own serializer. The key exists for
    this run only, so the cookie is worthless against any other server.
    """
    serializer = app.session_interface.get_signing_serializer(app)
    return {
        'cookies': [{
            'name': app.config.get('SESSION_COOKIE_NAME', 'session'),
            'value': serializer.dumps(session_data),
            'domain': host,
            'path': '/',
            'expires': -1,
            'httpOnly': True,
            'secure': bool(app.config.get('SESSION_COOKIE_SECURE')),
            'sameSite': app.config.get('SESSION_COOKIE_SAMESITE') or 'Lax',
        }],
        'origins': [],
    }


def mint_staff_storage_state(app, host: str) -> dict:
    """A staff session: the same fields the Discord callback writes (dashboard.callback)."""
    return _session_cookie_state(app, host, {
        'discord_id': STAFF_DISCORD_ID,
        'discord_name': STAFF_NAME,
        '_permanent': True,
        'authenticated': True,
        'staff_user': STAFF_NAME,
    })


def mint_player_storage_state(app, host: str, discord_id: str, name: str) -> dict:
    """A player session: what the Discord callback writes for an id that is not on the
    staff allow-list (no `authenticated`, no `staff_user`). Refused if the id is on it.
    """
    if discord_id in (app.config.get('ALLOWED_DISCORD_IDS') or ()):
        raise RefusedToStart('a player session would be a staff session')
    return _session_cookie_state(app, host, {
        'discord_id': discord_id,
        'discord_name': name,
        '_permanent': True,
    })


def install_signal_handlers() -> None:
    """SIGTERM and SIGHUP take the same orderly exit as EOF on stdin; SIGINT is ignored.

    Ctrl-C is delivered to the whole foreground process group, which holds this
    launcher and the runner but not Playwright (it leads its own group). If the
    launcher took it, its sweep would SIGKILL Playwright at once, before the
    runner's SIGTERM gave Playwright the chance to write its trace. The runner
    handles Ctrl-C itself and then closes our stdin.
    """
    for name in ('SIGTERM', 'SIGHUP'):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: sys.exit(0))
    signal.signal(signal.SIGINT, signal.SIG_IGN)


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


TOKEN_RE = re.compile(r'[0-9a-f]{32}')


def is_tagged(command: str, token: str) -> bool:
    """Is this `ps` command line one of the run's Node processes? Position-anchored.

    run.mjs starts Playwright as `node --title=e2e-local-<token> cli.js ...` (the
    option comes first) and Node hands it to the workers. Two shapes are real:
    at exec the line is `<path>/node --title=e2e-local-<token> ...`; once Node has
    set its process title, `ps` shows only `e2e-local-<token>`. Anything else that
    merely contains the token (an argument to sh, python or `node -e`, a prefix,
    suffix or path) is not the run's process and is left alone.

    `ps` flattens argv into one string, so it cannot tell a real
    `node --title=...` from someone typing the same words; the 128-bit token is
    what makes that a non-event. Residual risk: a person pastes the run's token
    into their own `node --title=e2e-local-<token>` command while the run is
    being cleaned up. A node under a path containing whitespace is not matched
    (run.mjs refuses to start with one).
    """
    title = f'e2e-local-{token}'
    command = command.strip()
    return command == title or re.fullmatch(
        rf'(?:\S*/)?node\s+--title={title}(?:\s.*)?', command, re.DOTALL) is not None


def list_processes() -> list[tuple[int, int, str]]:
    """Every process as (pid, ppid, command line), from one `ps` call."""
    result = subprocess.run(
        ['ps', '-axww', '-o', 'pid=,ppid=,command='],
        capture_output=True, text=True, timeout=15, check=True)
    processes = []
    for line in result.stdout.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            processes.append((int(parts[0]), int(parts[1]), parts[2]))
    return processes


def find_tagged(processes, token: str, never: frozenset[int]) -> set[int]:
    """The tagged processes plus everything descended from them, minus `never`.

    A process is tagged if `is_tagged` says so. Descendants are followed through
    the parent pids in this one listing, which is how Chromium and ffmpeg (children of the
    worker, in process groups of their own) are reached.
    """
    found = {pid for pid, _ppid, command in processes if is_tagged(command, token)}
    children: dict[int, list[int]] = {}
    for pid, ppid, _command in processes:
        children.setdefault(ppid, []).append(pid)
    queue = list(found)
    while queue:
        for child in children.get(queue.pop(), ()):
            if child not in found:
                found.add(child)
                queue.append(child)
    return found - never


def kill_tagged_processes(
    token: str,
    *,
    never: frozenset[int] = frozenset(),
    processes=list_processes,
    kill=os.kill,
    sleep=time.sleep,
    pause: float = 0.3,
    max_rounds: int = 6,
) -> str:
    """SIGKILL what the run with this token started, wherever it has got to.

    Returns a short description. Safe by construction: it only ever signals a
    process that carries a 128-bit random token no other program has, or a
    descendant of one, and a malformed token (empty, short, not hex) kills
    nothing. It scans at least twice, `pause` apart, so a Playwright that was
    only just being started when the runner died is still caught, and keeps
    going while it finds anything. Each pid is signalled within milliseconds of
    the scan that listed it; a pid recycled inside that gap is not a realistic
    case.
    """
    if not isinstance(token, str) or not TOKEN_RE.fullmatch(token):
        return 'refused: the run token is not 32 hex characters'
    never = never | {os.getpid()}
    killed: set[int] = set()
    for round_number in range(max_rounds):
        try:
            found = find_tagged(processes(), token, never)
        except (OSError, subprocess.SubprocessError) as exc:
            return f'could not list processes: {exc}'
        for pid in sorted(found):
            try:
                kill(pid, signal.SIGKILL)
                killed.add(pid)
            except (OSError, OverflowError):
                pass  # already gone, or not ours
        if round_number >= 1 and not found:
            break
        sleep(pause)
    return f'killed {len(killed)} leftover process(es)' if killed else 'no leftover processes'


def ignore_stop_signals() -> None:
    """Once the launcher is cleaning up, SIGTERM and SIGHUP no longer cut the cleanup short.

    Raising SystemExit in the middle of `shut_down` would skip whatever step was left (the
    server's shutdown, the scratch directory's removal). The runner's own escalation still ends a
    launcher that is stuck: it sends SIGKILL a few seconds after SIGTERM.
    """
    for name in ('SIGTERM', 'SIGHUP'):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), signal.SIG_IGN)


def shut_down(server, thread, scratch: Path, run_token: str, cleanup_scratch: bool) -> None:
    """The launcher's last act: sweep what this run left, stop the server, delete the scratch.

    Nothing in here may stop the scratch directory being removed: our stdout and
    stderr are pipes to a runner that may already be dead, so even logging can
    raise, and a stop signal must not interrupt it (`ignore_stop_signals`).
    """
    ignore_stop_signals()
    try:
        outcome = kill_tagged_processes(run_token)
        if not outcome.startswith('no leftover'):
            log_quietly(f'e2e-local server: {outcome}')
    except Exception as exc:
        log_quietly(f'e2e-local server: leftover-process check failed: {exc}')
    try:
        server.shutdown()
        thread.join(timeout=10)
    except Exception as exc:
        log_quietly(f'e2e-local server: shutdown failed: {exc}')
    if cleanup_scratch:
        shutil.rmtree(scratch, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--scratch', required=True, help='empty directory for the database and outputs')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--run-token', required=True,
                        help='32 hex characters naming this run; see kill_tagged_processes')
    parser.add_argument('--cleanup-scratch', action='store_true',
                        help='delete --scratch on the way out')
    args = parser.parse_args()
    if args.host not in ('127.0.0.1', 'localhost'):
        raise SystemExit('This launcher only binds to loopback.')

    try:
        scratch = prepare_scratch(args.scratch)
    except RefusedToStart as exc:
        raise SystemExit(f'Refusing to start: {exc}') from exc
    if not TOKEN_RE.fullmatch(args.run_token):
        raise SystemExit('Refusing to start: --run-token must be 32 hex characters.')
    try:
        refuse_unsafe_dotenv()
    except RefusedToStart as exc:
        raise SystemExit(f'Refusing to start: {exc}') from exc
    configure_environment(scratch)
    # flask-migrate finds migrations/ relative to the working directory.
    os.chdir(WEB_DIR)
    sys.path.insert(0, str(WEB_DIR))

    from app import create_app  # noqa: PLC0415
    from werkzeug.serving import make_server  # noqa: PLC0415

    app = create_app()
    lift_request_rate_limit()
    check_isolation(app, scratch)

    server = make_server(args.host, 0, app, threaded=True)
    port = server.server_port
    (scratch / 'storage-state.json').write_text(
        json.dumps(mint_staff_storage_state(app, args.host)), encoding='utf-8')
    (scratch / 'player-storage-state.json').write_text(
        json.dumps(mint_player_storage_state(app, args.host, PLAYER_DISCORD_ID, PLAYER_NAME)),
        encoding='utf-8')
    (scratch / 'other-player-storage-state.json').write_text(
        json.dumps(mint_player_storage_state(
            app, args.host, OTHER_PLAYER_DISCORD_ID, OTHER_PLAYER_NAME)),
        encoding='utf-8')
    (scratch / 'unlisted-player-storage-state.json').write_text(
        json.dumps(mint_player_storage_state(
            app, args.host, UNLISTED_PLAYER_DISCORD_ID, UNLISTED_PLAYER_NAME)),
        encoding='utf-8')
    # Written last, atomically: its existence is the runner's "ready" signal.
    ready = scratch / 'ready.json.tmp'
    ready.write_text(json.dumps({
        'port': port, 'pid': os.getpid(), 'staffDiscordId': STAFF_DISCORD_ID,
        'playerDiscordId': PLAYER_DISCORD_ID, 'otherPlayerDiscordId': OTHER_PLAYER_DISCORD_ID,
        'unlistedPlayerDiscordId': UNLISTED_PLAYER_DISCORD_ID,
    }), encoding='utf-8')
    ready.replace(scratch / 'ready.json')

    thread = threading.Thread(target=server.serve_forever, name='e2e-local-server', daemon=True)
    thread.start()
    print(f'e2e-local server on http://{args.host}:{port} (scratch {scratch})', flush=True)

    install_signal_handlers()
    try:
        # The runner holds our stdin open; EOF means it is gone or is done.
        sys.stdin.read()
    finally:
        shut_down(server, thread, scratch, args.run_token, args.cleanup_scratch)
    return 0


if __name__ == '__main__':
    sys.exit(main())
