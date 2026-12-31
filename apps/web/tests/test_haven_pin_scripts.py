"""Haven pins and the three operational scripts that delete or replace character rows (#497).

None of these scripts goes through the app, so the ORM cleanup in app/db.py does not
cover them: each writes raw SQL to a Turso or SQLite database. They are tested here
WITHOUT running them against a real database: each test swaps the one function that
makes the HTTP call for a stub over a scratch SQLite file (or, for seed-local-db.py,
points it at a scratch file), then checks what is left.

    scripts/generate-test-data.py   --cleanup
    scripts/seed-dev-turso.py       clears dev, then copies prod into it
    scripts/seed-local-db.py        INSERT OR REPLACE of characters with their prod ids
"""

import importlib.util
import sqlite3
from pathlib import Path

import pytest
from flask import Flask

from app.db import db

REPO = Path(__file__).resolve().parents[3]
SCRIPTS = REPO / 'scripts'


def _load(filename, name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# A character table and pin table small enough to read, with the real column names.
_SCHEMA = """
CREATE TABLE characters (id INTEGER PRIMARY KEY, character_name VARCHAR(200) NOT NULL UNIQUE);
CREATE TABLE haven_pins (
    id INTEGER PRIMARY KEY, character_id INTEGER NOT NULL UNIQUE REFERENCES characters (id),
    lat FLOAT, lng FLOAT, label VARCHAR(80));
"""


def _scratch(path, characters, pins, *, with_pins_table=True, extra_tables=()):
    conn = sqlite3.connect(path)
    conn.executescript(_SCHEMA if with_pins_table else _SCHEMA.split('CREATE TABLE haven_pins')[0])
    for table in extra_tables:
        conn.execute(f'CREATE TABLE {table} (id INTEGER PRIMARY KEY, character_name TEXT)')
    conn.executemany('INSERT INTO characters (id, character_name) VALUES (?, ?)', characters)
    for character_id in pins:
        conn.execute('INSERT INTO haven_pins (character_id, lat, lng, label) VALUES (?, 36.1, -86.7, ?)',
                     (character_id, f'pin of {character_id}'))
    conn.commit()
    return conn


def _pins(conn):
    return sorted(r[0] for r in conn.execute('SELECT character_id FROM haven_pins'))


def _names(conn):
    return sorted(r[0] for r in conn.execute('SELECT character_name FROM characters'))


# ── scripts/generate-test-data.py --cleanup ──────────────────────────────────

_CLEANUP_TABLES = ('character_drafts', 'xp_claims', 'spend_requests')


@pytest.fixture()
def gtd():
    return _load('generate-test-data.py', 'generate_test_data')


def _stub_turso_http(module, conn, *, fail_on=None):
    """module.turso_execute over a SQLite file: same arguments, same result shape, same error type."""
    seen = []

    def turso_execute(base_url, token, sql, args=None):
        seen.append(sql)
        if fail_on and fail_on in sql:
            raise RuntimeError('simulated failure')
        try:
            cur = conn.execute(sql, [a for a in (args or [])])
        except sqlite3.OperationalError as exc:
            raise RuntimeError(str(exc)) from exc
        conn.commit()
        return {'affected_row_count': cur.rowcount}

    module.turso_execute = turso_execute
    return seen


def _cleanup(gtd, monkeypatch, tmp_path, characters, pins, **kw):
    conn = _scratch(tmp_path / 'db.sqlite', characters, pins, extra_tables=_CLEANUP_TABLES,
                    with_pins_table=kw.pop('with_pins_table', True))
    seen = _stub_turso_http(gtd, conn, fail_on=kw.pop('fail_on', None))
    creds = {'DATABASE_URL': 'libsql+https://mcbn-dev-scratch.invalid', 'TURSO_AUTH_TOKEN': 'not-a-token'}
    return conn, seen, creds


def test_cleanup_deletes_the_pins_of_test_characters_and_only_those(gtd, monkeypatch, tmp_path):
    # The real character has the lowest id; the two test ones are the highest, so a
    # character created afterwards is handed an id a test character just freed.
    conn, seen, creds = _cleanup(gtd, monkeypatch, tmp_path,
                                 [(1, 'Real Person'), (2, 'ZZTest_alpha'), (3, 'ZZLive_beta')],
                                 pins=[1, 2, 3])
    gtd.cleanup_db(creds)
    assert _names(conn) == ['Real Person']
    assert _pins(conn) == [1], 'the real character keeps its pin; the test characters\' pins went'
    conn.execute("INSERT INTO characters (character_name) VALUES ('Newcomer')")
    new_id = conn.execute("SELECT id FROM characters WHERE character_name = 'Newcomer'").fetchone()[0]
    assert new_id in (2, 3), 'the new character was handed a freed id'
    assert new_id not in _pins(conn)
    # The pins step ran before the characters were deleted, for each prefix.
    first_pin = next(i for i, s in enumerate(seen) if 'haven_pins' in s)
    first_character = next(i for i, s in enumerate(seen) if s.startswith('DELETE FROM characters'))
    assert first_pin < first_character


def test_cleanup_with_no_pins_table_yet_still_cleans_the_characters(gtd, monkeypatch, tmp_path):
    conn, _, creds = _cleanup(gtd, monkeypatch, tmp_path, [(1, 'Real Person'), (2, 'ZZTest_alpha')],
                              pins=[], with_pins_table=False)
    gtd.cleanup_db(creds)
    assert _names(conn) == ['Real Person']


def test_cleanup_stops_before_the_characters_when_the_pin_delete_fails(gtd, monkeypatch, tmp_path):
    conn, seen, creds = _cleanup(gtd, monkeypatch, tmp_path, [(1, 'Real Person'), (2, 'ZZTest_alpha')],
                                 pins=[2], fail_on='haven_pins')
    with pytest.raises(RuntimeError, match='simulated failure'):
        gtd.cleanup_db(creds)
    assert _names(conn) == ['Real Person', 'ZZTest_alpha'], 'nothing was deleted'
    assert _pins(conn) == [2]
    assert not [s for s in seen if s.startswith('DELETE FROM characters')]


def test_the_dry_run_names_the_pins(gtd, capsys, monkeypatch):
    monkeypatch.setattr('sys.argv', ['generate-test-data.py', '--mode', 'db', '--cleanup'])
    gtd.main()
    assert 'haven_pins' in capsys.readouterr().out


# ── scripts/seed-dev-turso.py ────────────────────────────────────────────────

@pytest.fixture()
def seed_dev(monkeypatch):
    module = _load('seed-dev-turso.py', 'seed_dev_turso')
    for key, value in (('PROD_DATABASE_URL', 'libsql+https://prod.invalid'), ('PROD_TURSO_AUTH_TOKEN', 'x'),
                       ('DEV_DATABASE_URL', 'libsql+https://dev.invalid'), ('DEV_TURSO_AUTH_TOKEN', 'y')):
        monkeypatch.setenv(key, value)
    return module


def _stub_seed(module, prod, dev, *, pin_clear_error=None):
    """turso_execute / fetch_table / write_table over two SQLite files, prod and dev."""
    log = {'executed': [], 'written': []}
    dbs = {'https://prod.invalid': prod, 'https://dev.invalid': dev}

    def turso_execute(base_url, token, sql, args=None):
        log['executed'].append(sql)
        if pin_clear_error and sql == 'DELETE FROM haven_pins':
            return {'results': [{'type': 'error', 'error': {'message': pin_clear_error}}]}
        try:
            dbs[base_url].execute(sql)
            dbs[base_url].commit()
        except sqlite3.OperationalError as exc:
            return {'results': [{'type': 'error', 'error': {'message': str(exc)}}]}
        return {'results': [{'type': 'ok', 'response': {'type': 'execute'}}]}

    def fetch_table(base_url, token, table):
        if table != 'characters':
            return [], []
        cur = dbs[base_url].execute('SELECT id, character_name FROM characters')
        return ['id', 'character_name'], [list(r) for r in cur.fetchall()]

    def write_table(base_url, token, table, cols, rows):
        log['written'].append(table)
        if table == 'characters':
            dbs[base_url].executemany('INSERT OR REPLACE INTO characters (id, character_name) VALUES (?, ?)', rows)
            dbs[base_url].commit()

    module.turso_execute, module.fetch_table, module.write_table = turso_execute, fetch_table, write_table
    return log


def test_dev_pins_are_cleared_and_prod_pins_are_not_copied(seed_dev, tmp_path):
    prod = _scratch(tmp_path / 'prod.sqlite', [(1, 'Alpha'), (2, 'Beta')], pins=[1, 2])
    dev = _scratch(tmp_path / 'dev.sqlite', [(1, 'Old dev one'), (2, 'Old dev two'), (3, 'Dev only')],
                   pins=[1, 2, 3])
    log = _stub_seed(seed_dev, prod, dev)
    seed_dev.main()
    assert _names(dev) == ['Alpha', 'Beta'], 'dev now holds exactly the characters copied from prod'
    assert 'haven_pins' not in seed_dev.TABLES, 'never copied'
    assert 'haven_pins' not in log['written']
    assert _pins(dev) == [], 'no pin is left to attach to whichever character now has its id'
    # Cleared before the characters are touched.
    executed = log['executed']
    assert executed.index('DELETE FROM haven_pins') < executed.index('DELETE FROM characters')
    assert _pins(prod) == [1, 2], 'prod is only read'


def test_a_failed_pin_clear_stops_the_run_before_any_character_is_replaced(seed_dev, tmp_path, capsys):
    prod = _scratch(tmp_path / 'prod.sqlite', [(1, 'Alpha')], pins=[])
    dev = _scratch(tmp_path / 'dev.sqlite', [(1, 'Old dev one')], pins=[1])
    log = _stub_seed(seed_dev, prod, dev, pin_clear_error='database is locked')
    with pytest.raises(SystemExit) as stopped:
        seed_dev.main()
    assert stopped.value.code == 1
    assert 'database is locked' in capsys.readouterr().err
    assert _names(dev) == ['Old dev one'] and _pins(dev) == [1]
    assert log['written'] == []
    assert 'DELETE FROM characters' not in log['executed']


def test_dev_without_the_pins_table_yet_is_seeded_as_before(seed_dev, tmp_path):
    prod = _scratch(tmp_path / 'prod.sqlite', [(1, 'Alpha')], pins=[])
    dev = _scratch(tmp_path / 'dev.sqlite', [(1, 'Old dev one')], pins=[], with_pins_table=False)
    _stub_seed(seed_dev, prod, dev)
    seed_dev.main()
    assert _names(dev) == ['Alpha']


# ── scripts/seed-local-db.py ─────────────────────────────────────────────────

@pytest.fixture()
def seed_local():
    return _load('seed-local-db.py', 'seed_local_db')


def _local_database(tmp_path, characters, pins):
    """The real local schema (what the web container builds), with real rows."""
    path = tmp_path / 'db.sqlite'
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI=f'sqlite:///{path}', SQLALCHEMY_TRACK_MODIFICATIONS=False)
    db.init_app(app)
    with app.app_context():
        db.create_all()
        db.engine.dispose()
    conn = sqlite3.connect(path)
    for character_id, name in characters:
        conn.execute('INSERT INTO characters (id, character_name, status, active) VALUES (?, ?, ?, 1)',
                     (character_id, name, 'active'))
    for character_id in pins:
        conn.execute("INSERT INTO haven_pins (character_id, lat, lng, label, description, created_at, updated_at) "
                     "VALUES (?, 36.1, -86.7, 'Local pin', '', '2026-12-30', '2026-12-30')", (character_id,))
    conn.commit()
    conn.close()
    return path


def _run_seed_local(module, monkeypatch, tmp_path, local_path, prod_characters):
    env = tmp_path / '.env'
    env.write_text('DATABASE_URL=libsql+https://prod.invalid\nTURSO_AUTH_TOKEN=x\n', encoding='utf-8')
    monkeypatch.setattr(module, 'ENV_FILE', env)
    monkeypatch.setattr(module, 'LOCAL_DB', local_path)

    def fetch_table(base_url, token, table):
        if table == 'characters':
            return ['id', 'character_name', 'status', 'active'], [[i, n, 'active', 1] for i, n in prod_characters]
        return [], []

    monkeypatch.setattr(module, 'fetch_table', fetch_table)
    module.main()


def _local(path):
    conn = sqlite3.connect(path)
    return conn


def test_a_local_pin_never_attaches_to_a_different_character_at_the_same_id(seed_local, monkeypatch, tmp_path):
    path = _local_database(tmp_path, [(1, 'Local one')], pins=[1])
    _run_seed_local(seed_local, monkeypatch, tmp_path, path, [(1, 'Prod one')])
    conn = _local(path)
    assert conn.execute('SELECT character_name FROM characters WHERE id = 1').fetchone() == ('Prod one',)
    assert _pins(conn) == []


def test_a_local_pin_is_gone_when_the_same_name_is_replaced_at_another_id(seed_local, monkeypatch, tmp_path):
    """characters.character_name is unique: the replace deletes the local row of that name."""
    path = _local_database(tmp_path, [(5, 'Alpha')], pins=[5])
    _run_seed_local(seed_local, monkeypatch, tmp_path, path, [(1, 'Alpha')])
    conn = _local(path)
    assert conn.execute('SELECT id, character_name FROM characters').fetchall() == [(1, 'Alpha')]
    assert _pins(conn) == [], 'the orphaned pin did not survive'


def test_a_failed_pin_clear_stops_before_any_character_is_replaced(seed_local, monkeypatch, tmp_path, capsys):
    path = _local_database(tmp_path, [(1, 'Local one')], pins=[1])
    conn = _local(path)
    conn.execute("CREATE TRIGGER no_clear BEFORE DELETE ON haven_pins "
                 "BEGIN SELECT RAISE(ABORT, 'pins are locked'); END")
    conn.commit()
    conn.close()
    with pytest.raises(SystemExit) as stopped:
        _run_seed_local(seed_local, monkeypatch, tmp_path, path, [(1, 'Prod one')])
    assert stopped.value.code == 1
    assert 'pins are locked' in capsys.readouterr().err
    conn = _local(path)
    assert conn.execute('SELECT character_name FROM characters WHERE id = 1').fetchone() == ('Local one',)
    assert _pins(conn) == [1]


def test_an_older_local_database_without_the_table_is_seeded_as_before(seed_local, monkeypatch, tmp_path):
    path = _local_database(tmp_path, [(1, 'Local one')], pins=[])
    conn = _local(path)
    conn.execute('DROP TABLE haven_pins')
    conn.commit()
    conn.close()
    _run_seed_local(seed_local, monkeypatch, tmp_path, path, [(1, 'Prod one')])
    conn = _local(path)
    assert conn.execute('SELECT character_name FROM characters WHERE id = 1').fetchone() == ('Prod one',)


# ── the roster-clearing go-live script is the same kind of path ──────────────

def test_the_clear_roster_script_deletes_pins_before_characters():
    spec = importlib.util.spec_from_file_location(
        'clear_roster', REPO / 'apps' / 'web' / 'scripts' / 'clear_roster.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    order = module.DELETE_TABLES
    assert 'haven_pins' in order and order.index('haven_pins') < order.index('characters')
