"""Migration c4e8a1d7b3f5: the haven_pins table (#497).

Scratch databases only: SQLite files in a temp directory, and the fake Turso HTTP
server (tests/fake_turso.py) behind the real Turso adapter. Nothing here reads or
writes a real database.

The databases that matter already exist, so most of these build one "at the previous
revision" (b7d3f9a2c5e1) holding real rows, upgrade it, and compare. The five checks
in docs/design/ATLAS.md ("Sketch of the change") are the ones named in the tests:
fresh database, existing database at the old head, upgrade twice, the table-absent
branch run directly, and partial completion in both directions.
"""

import importlib.util
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from flask import Flask
from flask_migrate import Migrate, downgrade, stamp, upgrade
from sqlalchemy import inspect, text
from sqlalchemy.exc import DatabaseError, IntegrityError
from sqlalchemy.pool import NullPool

from app.db import Coterie, DbCharacter, DbHavenPin, db
from tests.fake_turso import FakeTurso

_MIGRATIONS = Path(__file__).resolve().parents[1] / 'migrations'
_FILE = _MIGRATIONS / 'versions' / 'c4e8a1d7b3f5_add_haven_pins_table.py'
_PREVIOUS = 'b7d3f9a2c5e1'
_THIS = 'c4e8a1d7b3f5'


def _migration_module():
    spec = importlib.util.spec_from_file_location('c4e8a1d7b3f5', _FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _make_app(db_path=None, *, engine_options=None):
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI=f'sqlite:///{db_path}' if db_path else 'sqlite+pysqlite:///:memory:',
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    if engine_options:
        app.config['SQLALCHEMY_ENGINE_OPTIONS'] = engine_options
    db.init_app(app)
    Migrate(app, db, directory=str(_MIGRATIONS))
    return app


def _rows(statement, **params):
    with db.engine.connect() as conn:
        return [tuple(r) for r in conn.execute(text(statement), params)]


def _sql(statement, **params):
    with db.engine.begin() as conn:
        conn.execute(text(statement), params)


def _has_table():
    return bool(_rows("SELECT name FROM sqlite_master WHERE type='table' AND name='haven_pins'"))


def _revision():
    return _rows('SELECT version_num FROM alembic_version')


def _shape():
    """Everything about the table the model and the migration must agree on."""
    insp = inspect(db.engine)
    columns = {c['name']: (str(c['type']).upper(), c['nullable'], c['primary_key'])
               for c in insp.get_columns('haven_pins')}
    uniques = sorted(tuple(u['column_names']) for u in insp.get_unique_constraints('haven_pins'))
    fks = sorted((tuple(f['constrained_columns']), f['referred_table'], tuple(f['referred_columns']))
                 for f in insp.get_foreign_keys('haven_pins'))
    return columns, uniques, fks


EXPECTED_COLUMNS = {
    'id': ('INTEGER', False, 1),
    'character_id': ('INTEGER', False, 0),
    'lat': ('FLOAT', False, 0),
    'lng': ('FLOAT', False, 0),
    'label': ('VARCHAR(80)', False, 0),
    'description': ('VARCHAR(300)', False, 0),
    'created_at': ('DATETIME', False, 0),
    'updated_at': ('DATETIME', False, 0),
}
EXPECTED_SHAPE = (EXPECTED_COLUMNS, [('character_id',)], [(('character_id',), 'characters', ('id',))])


def _old_head_database(app, *, with_table):
    """The schema as the previous revision left it, holding real rows, stamped there.

    The current schema comes from create_all (which is what boot runs before Alembic).
    The new table is then taken away, since a database at the old head never had it.
    """
    with app.app_context():
        db.create_all()
        if not with_table:
            _sql('DROP TABLE haven_pins')
        db.session.add_all([
            DbCharacter(character_name='Aludra', player_discord='111', status='active', active=True),
            DbCharacter(character_name='Bastet', player_discord='222', status='retired', active=False),
            Coterie(name='The Accord', slug='the-accord', status='active'),
        ])
        db.session.commit()
        stamp(revision=_PREVIOUS)


def _everything_but_pins():
    tables = [r[0] for r in _rows(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT IN ('haven_pins', 'alembic_version') ORDER BY name")]
    return {t: _rows(f'SELECT * FROM "{t}" ORDER BY 1') for t in tables}


@pytest.fixture()
def app(tmp_path):
    return _make_app(tmp_path / 'db.sqlite')


# ── the chain ────────────────────────────────────────────────────────────────

def test_there_is_one_head_and_this_follows_the_previous_head(app):
    with app.app_context():
        config = app.extensions['migrate'].migrate.get_config(str(_MIGRATIONS))
        script = ScriptDirectory.from_config(config)
        assert len(script.get_heads()) == 1, 'two heads would stop every deploy at flask db upgrade'
        revision = script.get_revision(_THIS)
        assert revision.down_revision == _PREVIOUS
        assert script.get_revision(_PREVIOUS).down_revision != _THIS


def test_the_migration_is_additive_only():
    source = _FILE.read_text(encoding='utf-8')
    for forbidden in ('add_column', 'drop_column', 'alter_column', 'batch_alter_table', 'drop_index',
                      'create_index', 'bulk_insert', 'INSERT', 'DROP', 'DELETE', 'UPDATE', 'ALTER'):
        assert forbidden not in source.split('def downgrade')[0], forbidden
    assert source.count('op.create_table') == 1


# ── 1. fresh database ────────────────────────────────────────────────────────

def test_a_fresh_database_gets_the_table_from_create_all_matching_the_migration(app):
    with app.app_context():
        db.create_all()
        assert _has_table()
        assert _shape() == EXPECTED_SHAPE
        # Startup then stamps the head; the migration never runs on a fresh database.
        stamp(revision='head')
        assert _revision() == [(_THIS,)]
        upgrade()
        assert _revision() == [(_THIS,)]
        assert _shape() == EXPECTED_SHAPE


def test_the_model_and_the_migration_build_the_same_table(tmp_path):
    from_model = _make_app(tmp_path / 'model.sqlite')
    with from_model.app_context():
        db.create_all()
        model_shape = _shape()
        model_sql = _rows("SELECT sql FROM sqlite_master WHERE name='haven_pins'")[0][0]
    from_migration = _make_app(tmp_path / 'migration.sqlite')
    _old_head_database(from_migration, with_table=False)
    with from_migration.app_context():
        upgrade(revision=_THIS)
        migration_shape = _shape()
        migration_sql = _rows("SELECT sql FROM sqlite_master WHERE name='haven_pins'")[0][0]
    assert model_shape == migration_shape == EXPECTED_SHAPE
    # Same constraints, named the same: a later autogenerate sees no difference.
    for sql in (model_sql, migration_sql):
        assert 'uq_haven_pins_character_id' in sql
        assert 'FOREIGN KEY(character_id) REFERENCES characters (id)' in sql


# ── 2. existing database at the old head ─────────────────────────────────────

def test_an_existing_database_at_the_old_head_gets_the_revision_and_keeps_its_data(app):
    """Boot order: create_all builds the table first, then upgrade finds it and only records."""
    _old_head_database(app, with_table=True)
    with app.app_context():
        assert _revision() == [(_PREVIOUS,)]
        before = _everything_but_pins()
        upgrade()
        assert _revision() == [(_THIS,)]
        assert _everything_but_pins() == before
        assert _rows('SELECT COUNT(*) FROM haven_pins') == [(0,)]
        assert _shape() == EXPECTED_SHAPE


def test_an_old_database_without_the_table_gets_it_and_no_row_changes(app):
    _old_head_database(app, with_table=False)
    with app.app_context():
        assert not _has_table()
        before = _everything_but_pins()
        upgrade()
        assert _has_table() and _revision() == [(_THIS,)]
        assert _everything_but_pins() == before
        assert _shape() == EXPECTED_SHAPE


# ── 3. upgrade twice ─────────────────────────────────────────────────────────

def test_upgrading_twice_changes_nothing_and_does_not_error(app):
    _old_head_database(app, with_table=False)
    with app.app_context():
        upgrade()
        _sql("INSERT INTO haven_pins (character_id, lat, lng, label, description, created_at, updated_at) "
             "VALUES (1, 36.1, -86.7, 'Kept', '', '2026-12-30', '2026-12-30')")
        snapshot = (_everything_but_pins(), _rows('SELECT * FROM haven_pins'))
        upgrade()
        stamp(revision=_PREVIOUS)
        upgrade()                                  # the migration itself, run again
        assert (_everything_but_pins(), _rows('SELECT * FROM haven_pins')) == snapshot
        assert _revision() == [(_THIS,)]


# ── 4. the table-absent branch, run directly ─────────────────────────────────

def test_the_migrations_own_upgrade_builds_the_table_when_create_all_never_did(app):
    """Normal startup runs create_all first, so the checks above can pass with a broken
    op.create_table. Here nothing builds the table but upgrade() itself."""
    _old_head_database(app, with_table=False)
    module = _migration_module()
    with app.app_context():
        assert not _has_table()
        with db.engine.begin() as conn:
            with Operations.context(MigrationContext.configure(conn)):
                module.upgrade()
        assert _has_table()
        assert _shape() == EXPECTED_SHAPE
        # Its unique key and its foreign key really are there, and they work.
        _sql("INSERT INTO haven_pins (character_id, lat, lng, label, description, created_at, updated_at) "
             "VALUES (1, 36.1, -86.7, 'One', '', '2026-12-30', '2026-12-30')")
        with pytest.raises(IntegrityError):
            _sql("INSERT INTO haven_pins (character_id, lat, lng, label, description, created_at, updated_at) "
                 "VALUES (1, 36.2, -86.6, 'Two', '', '2026-12-30', '2026-12-30')")
        with pytest.raises(IntegrityError):
            _sql("INSERT INTO haven_pins (character_id, lat, lng, label, created_at, updated_at) "
                 "VALUES (2, NULL, -86.6, 'Null lat', '2026-12-30', '2026-12-30')")
        # description has a server default, so a pin may be inserted without one.
        _sql("INSERT INTO haven_pins (character_id, lat, lng, label, created_at, updated_at) "
             "VALUES (2, 36.2, -86.6, 'No note', '2026-12-30', '2026-12-30')")
        assert _rows("SELECT description FROM haven_pins WHERE character_id = 2") == [('',)]


def test_running_the_migrations_upgrade_directly_twice_is_a_no_op(app):
    _old_head_database(app, with_table=False)
    module = _migration_module()
    with app.app_context():
        for _ in range(2):
            with db.engine.begin() as conn:
                with Operations.context(MigrationContext.configure(conn)):
                    module.upgrade()
        assert _shape() == EXPECTED_SHAPE


# ── 5. partial completion (Turso DDL is not transactional) ───────────────────

def test_the_table_exists_but_the_revision_was_not_recorded(app):
    """create_all built it, then the process died before alembic_version was written."""
    _old_head_database(app, with_table=True)
    with app.app_context():
        assert _revision() == [(_PREVIOUS,)] and _has_table()
        upgrade()
        assert _revision() == [(_THIS,)]


def test_the_revision_was_recorded_but_the_table_is_missing(app):
    """The revision row landed and the CREATE TABLE did not: the next boot's create_all
    builds the table, and upgrade has nothing left to do."""
    _old_head_database(app, with_table=False)
    with app.app_context():
        stamp(revision=_THIS)
        assert _revision() == [(_THIS,)] and not _has_table()
        db.create_all()
        assert _has_table() and _shape() == EXPECTED_SHAPE
        upgrade()
        assert _revision() == [(_THIS,)]


# ── downgrade ────────────────────────────────────────────────────────────────

def test_downgrade_drops_only_the_table_and_a_round_trip_works(app):
    _old_head_database(app, with_table=False)
    with app.app_context():
        upgrade()
        _sql("INSERT INTO haven_pins (character_id, lat, lng, label, description, created_at, updated_at) "
             "VALUES (1, 36.1, -86.7, 'Gone', '', '2026-12-30', '2026-12-30')")
        before = _everything_but_pins()
        downgrade(revision=_PREVIOUS)
        assert not _has_table() and _revision() == [(_PREVIOUS,)]
        assert _everything_but_pins() == before
        downgrade(revision=_PREVIOUS)               # again: nothing to do
        upgrade()
        assert _has_table() and _revision() == [(_THIS,)]
        assert _rows('SELECT COUNT(*) FROM haven_pins') == [(0,)]


def test_downgrading_a_database_that_never_had_the_table_does_not_error(app):
    _old_head_database(app, with_table=False)
    with app.app_context():
        stamp(revision=_THIS)
        downgrade(revision=_PREVIOUS)
        assert _revision() == [(_PREVIOUS,)]


# ── the model, once the table is there ───────────────────────────────────────

def test_the_orm_reads_and_writes_the_migrated_table(app):
    _old_head_database(app, with_table=False)
    with app.app_context():
        upgrade()
        row = DbCharacter.query.filter_by(character_name='Aludra').one()
        db.session.add(DbHavenPin(character_id=row.id, lat=36.1, lng=-86.7, label='Cellar'))
        db.session.commit()
        pin = DbHavenPin.query.one()
        assert (pin.label, pin.description, pin.character_id) == ('Cellar', '', row.id)
        assert pin.created_at is not None and pin.updated_at is not None


# ── through the Turso adapter ────────────────────────────────────────────────

@pytest.fixture()
def turso_app(tmp_path, monkeypatch):
    fake = FakeTurso(tmp_path / 'turso.sqlite')
    fake.install(monkeypatch)
    monkeypatch.setenv('DATABASE_URL', 'libsql+https://fake.turso')
    monkeypatch.setenv('TURSO_AUTH_TOKEN', 't')
    return _make_app(engine_options={'creator': fake.connect, 'poolclass': NullPool}), fake


def test_the_upgrade_runs_through_the_turso_adapter(turso_app):
    app, fake = turso_app
    _old_head_database(app, with_table=False)
    with app.app_context():
        assert not _has_table()
        upgrade()
        assert _has_table() and _revision() == [(_THIS,)]
        assert _shape() == EXPECTED_SHAPE
        upgrade()                                   # twice
        assert _revision() == [(_THIS,)]
        before = _everything_but_pins()
        downgrade(revision=_PREVIOUS)
        assert not _has_table() and _revision() == [(_PREVIOUS,)]
        assert _everything_but_pins() == before


def test_through_the_turso_adapter_with_foreign_keys_on_and_a_pin(turso_app):
    app, fake = turso_app
    fake.foreign_keys = True
    _old_head_database(app, with_table=False)
    with app.app_context():
        upgrade()
        row = DbCharacter.query.filter_by(character_name='Aludra').one()
        db.session.add(DbHavenPin(character_id=row.id, lat=36.1, lng=-86.7, label='Cellar'))
        db.session.commit()
        # Deleting the character takes its pin first, so the enforced key is never in the way.
        db.session.delete(row)
        db.session.commit()
        assert DbHavenPin.query.count() == 0
        # A pin for a character that is not there is refused where keys are enforced.
        with pytest.raises(DatabaseError, match='FOREIGN KEY'):     # the adapter's own error type
            _sql("INSERT INTO haven_pins (character_id, lat, lng, label, description, created_at, updated_at) "
                 "VALUES (999, 36.1, -86.7, 'Orphan', '', '2026-12-30', '2026-12-30')")


def test_the_revision_recorded_but_table_missing_state_through_the_turso_adapter(turso_app):
    app, _ = turso_app
    _old_head_database(app, with_table=False)
    with app.app_context():
        stamp(revision=_THIS)
        assert not _has_table()
        db.create_all()
        assert _has_table() and _shape() == EXPECTED_SHAPE
