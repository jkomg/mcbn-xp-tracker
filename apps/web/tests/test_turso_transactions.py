"""Multi-statement writes are one transaction on the Turso HTTP adapter (#533).

SQLAlchemy's pysqlite dialect never sends BEGIN, and the adapter used to send none
either, so on Turso every INSERT/UPDATE/DELETE committed as it ran: a route that
failed after its first write left the earlier writes saved. The adapter now
opens a transaction with the first write, as stdlib sqlite3 does.

These run against tests/fake_turso.py, which answers the pipeline API from real
SQLite with Turso's baton rules (writes invisible to other streams until COMMIT,
close or expiry discards them). No real Turso database is touched.
"""
import http.client
import json
import os
import sqlite3

import pytest
from flask import Blueprint, Flask, get_flashed_messages
from flask_wtf.csrf import CSRFProtect
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

import app as app_module
from app import turso_http
from app.blueprints import cc_admin as cc_admin_module
from app.blueprints import character_creator as character_creator_module
from app.blueprints import player as player_module
from app.blueprints import spends as spends_module
from app.db import CharacterDraft, DbAuditLog, DbCharacter, DbCharacterBackground, db
from app.db_service import DBService
from tests.approve_helpers import approve_post
from tests.fake_turso import FakeTurso

_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')
_STATIC_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'static')


@pytest.fixture()
def fake(tmp_path, monkeypatch):
    server = FakeTurso(tmp_path / 'turso.sqlite')
    server.install(monkeypatch)
    with server.sqlite() as seed:
        seed.execute('CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT)')
    return server


def _rows(fake, sql='SELECT id, x FROM t ORDER BY id'):
    """What has been committed, read on a connection of its own."""
    return fake.sqlite().execute(sql).fetchall()


# ── The adapter ──────────────────────────────────────────────────────────────

def test_first_write_opens_a_transaction_in_the_same_request(fake):
    conn = fake.connect()
    conn.cursor().execute('INSERT INTO t (x) VALUES (?)', ('a',))

    assert len(fake.calls) == 1, 'BEGIN must ride in the write\'s own request'
    (request,) = fake.calls[0]['requests']
    assert request['type'] == 'batch', 'no close request'
    steps = request['batch']['steps']
    assert [st['stmt']['sql'] for st in steps] == ['BEGIN IMMEDIATE', 'INSERT INTO t (x) VALUES (?)']
    assert 'condition' not in steps[0]
    assert steps[1]['condition'] == {'type': 'ok', 'step': 0}
    assert conn._baton is not None and fake.open_streams == 1
    assert _rows(fake) == [], 'a write is invisible to others until COMMIT'


def test_the_cursor_reports_the_write_not_the_begin(fake):
    cur = fake.connect().cursor().execute('INSERT INTO t (x) VALUES (?)', ('a',))
    assert cur.rowcount == 1 and cur.lastrowid == 1


def test_later_statements_ride_the_same_transaction_and_commit_saves_all(fake):
    conn = fake.connect()
    cur = conn.cursor()
    cur.execute('INSERT INTO t (x) VALUES (?)', ('a',))
    cur.execute('INSERT INTO t (x) VALUES (?)', ('b',))
    cur.execute('UPDATE t SET x = ? WHERE x = ?', ('c', 'a'))

    assert [r['type'] for body in fake.calls[1:] for r in body['requests']] == ['execute', 'execute']
    assert fake.sql_sent().count('BEGIN IMMEDIATE') == 1
    assert _rows(fake) == []

    conn.commit()
    assert _rows(fake) == [(1, 'c'), (2, 'b')]
    assert conn._baton is None and fake.open_streams == 0


def test_failure_after_the_first_write_then_rollback_leaves_nothing(fake):
    conn = fake.connect()
    cur = conn.cursor()
    cur.execute('INSERT INTO t (id, x) VALUES (1, ?)', ('a',))
    with pytest.raises(sqlite3.OperationalError):
        cur.execute('INSERT INTO t (id, x) VALUES (1, ?)', ('dup',))   # primary key clash
    conn.rollback()

    assert _rows(fake) == []
    assert conn._baton is None and fake.open_streams == 0


def test_closing_a_connection_with_a_transaction_open_discards_it(fake):
    conn = fake.connect()
    conn.cursor().execute('INSERT INTO t (x) VALUES (?)', ('a',))
    conn.close()
    assert _rows(fake) == [] and fake.open_streams == 0


@pytest.mark.parametrize('sql', [
    'INSERT INTO t (x) VALUES (?)',
    'REPLACE INTO t (id, x) VALUES (9, ?)',
    'UPDATE t SET x = ?',
    'DELETE FROM t WHERE x != ?',
    'insert into t (x) values (?)',
])
def test_every_kind_of_write_opens_a_transaction(fake, sql):
    conn = fake.connect()
    conn.cursor().execute(sql, ('a',))
    assert conn._baton is not None
    assert fake.sql_sent()[0] == 'BEGIN IMMEDIATE'


def test_executemany_uses_one_transaction(fake):
    conn = fake.connect()
    conn.cursor().executemany('INSERT INTO t (x) VALUES (?)', [('a',), ('b',), ('c',)])
    assert fake.sql_sent().count('BEGIN IMMEDIATE') == 1
    assert _rows(fake) == []
    conn.commit()
    assert [r[1] for r in _rows(fake)] == ['a', 'b', 'c']


def test_reads_before_the_first_write_stay_autocommit(fake):
    conn = fake.connect()
    conn.cursor().execute('SELECT id, x FROM t')

    assert [r['type'] for r in fake.calls[0]['requests']] == ['execute', 'close']
    assert fake.sql_sent() == ['SELECT id, x FROM t']
    assert conn._baton is None and fake.open_streams == 0


def test_reads_after_the_first_write_run_in_the_transaction(fake):
    conn = fake.connect()
    cur = conn.cursor()
    cur.execute('INSERT INTO t (x) VALUES (?)', ('a',))
    cur.execute('SELECT x FROM t')

    assert cur.fetchall() == [('a',)], 'a transaction reads its own uncommitted write'
    assert [r['type'] for r in fake.calls[1]['requests']] == ['execute'], 'baton kept'
    assert _rows(fake) == []


@pytest.mark.parametrize('sql', [
    'CREATE TABLE u (id INTEGER)',
    'CREATE INDEX ix ON t (x)',
    'PRAGMA table_info(t)',
])
def test_ddl_and_pragmas_stay_autocommit(fake, sql):
    conn = fake.connect()
    conn.cursor().execute(sql)

    assert [r['type'] for r in fake.calls[0]['requests']] == ['execute', 'close']
    assert conn._baton is None and fake.open_streams == 0
    assert 'BEGIN IMMEDIATE' not in fake.sql_sent()


def test_an_explicit_begin_still_works_and_its_writes_do_not_begin_again(fake):
    conn = fake.connect()
    cur = conn.cursor()
    cur.execute('BEGIN')
    cur.execute('INSERT INTO t (x) VALUES (?)', ('a',))
    conn.commit()
    assert fake.sql_sent() == ['BEGIN', 'INSERT INTO t (x) VALUES (?)', 'COMMIT']
    assert _rows(fake) == [(1, 'a')]


def test_commit_and_rollback_without_a_transaction_send_nothing(fake):
    conn = fake.connect()
    conn.commit()
    conn.rollback()
    assert fake.calls == []


def test_a_write_never_runs_when_its_begin_fails(fake):
    """BEGIN IMMEDIATE can fail (the database is busy). The write is a conditioned
    batch step, so Turso skips it instead of running it outside a transaction."""
    fake.fail_on = lambda sql: 'database is locked' if sql == 'BEGIN IMMEDIATE' else None
    conn = fake.connect()
    with pytest.raises(sqlite3.OperationalError, match='BEGIN failed: database is locked'):
        conn.cursor().execute('INSERT INTO t (x) VALUES (?)', ('a',))

    assert _rows(fake) == [], 'the write must not have run'
    assert conn._baton is None, 'no transaction is open, so no baton is kept'
    assert 'INSERT INTO t (x) VALUES (?)' not in fake.sql_ran


def test_after_a_failed_begin_the_next_write_starts_its_own_transaction(fake):
    failures = iter(['database is locked'])
    fake.fail_on = lambda sql: next(failures, None) if sql == 'BEGIN IMMEDIATE' else None
    conn = fake.connect()
    with pytest.raises(sqlite3.OperationalError):
        conn.cursor().execute('INSERT INTO t (x) VALUES (?)', ('a',))
    conn.cursor().execute('INSERT INTO t (x) VALUES (?)', ('b',))
    assert _rows(fake) == [], 'inside a transaction, not autocommitted'
    conn.commit()
    assert _rows(fake) == [(1, 'b')]


def test_the_fake_skips_a_step_whose_condition_fails(fake):
    """Guards the fake itself: conditions are evaluated, not ignored."""
    conn = fake.connect()
    fake.fail_on = lambda sql: 'nope' if sql == 'BEGIN IMMEDIATE' else None
    with pytest.raises(sqlite3.OperationalError):
        conn.cursor().execute('INSERT INTO t (x) VALUES (?)', ('a',))
    assert fake.sql_ran == ['BEGIN IMMEDIATE'], 'only BEGIN ran; the conditioned write was skipped'


def test_begin_and_write_both_failing_raises_the_begin_error(fake):
    fake.fail_on = lambda sql: 'database is locked'
    conn = fake.connect()
    with pytest.raises(sqlite3.OperationalError, match='database is locked'):
        conn.cursor().execute('INSERT INTO t (x) VALUES (?)', ('a',))


def test_a_failing_first_write_raises_its_own_error(fake):
    conn = fake.connect()
    with pytest.raises(sqlite3.OperationalError, match='no such table'):
        conn.cursor().execute('INSERT INTO missing (x) VALUES (?)', ('a',))
    conn.rollback()
    assert fake.open_streams == 0


# ── An expired baton: a clear error, never a silent success ──────────────────

def test_commit_after_the_baton_expired_raises_and_saves_nothing(fake):
    conn = fake.connect()
    conn.cursor().execute('INSERT INTO t (x) VALUES (?)', ('a',))
    fake.expire_streams()          # e.g. a slow Sheets call between the write and the commit

    with pytest.raises(turso_http.TursoTransactionLostError, match='Nothing written'):
        conn.commit()
    assert _rows(fake) == []
    assert conn._baton is None
    conn.rollback()                # the caller's rollback after the failure is harmless
    conn.close()


def test_a_statement_after_the_baton_expired_raises(fake):
    conn = fake.connect()
    cur = conn.cursor()
    cur.execute('INSERT INTO t (x) VALUES (?)', ('a',))
    fake.expire_streams()
    with pytest.raises(turso_http.TursoTransactionLostError):
        cur.execute('INSERT INTO t (x) VALUES (?)', ('b',))
    assert _rows(fake) == []


def test_a_lost_transaction_is_not_an_outage_the_app_would_answer_503_to():
    # Nothing was applied and a retry is safe, but staff must hear about a route
    # that outlives its baton, so it takes the alerting 500 path.
    assert issubclass(turso_http.TursoTransactionLostError, sqlite3.OperationalError)
    assert not issubclass(turso_http.TursoTransactionLostError, turso_http.TursoUnavailableError)


def test_a_commit_the_server_refuses_is_raised(fake):
    fake.fail_on = lambda sql: 'disk I/O error' if sql == 'COMMIT' else None
    conn = fake.connect()
    conn.cursor().execute('INSERT INTO t (x) VALUES (?)', ('a',))
    with pytest.raises(sqlite3.OperationalError, match='COMMIT failed: disk I/O error'):
        conn.commit()
    assert _rows(fake) == []
    conn.rollback()
    assert fake.open_streams == 0


def test_the_write_that_opens_a_transaction_is_never_retried(fake, monkeypatch):
    attempts = []

    def dropped(req, timeout=None):
        attempts.append(json.loads(req.data))
        raise http.client.RemoteDisconnected('Remote end closed connection without response')

    monkeypatch.setattr(turso_http.urllib.request, 'urlopen', dropped)
    with pytest.raises(turso_http.TursoUnavailableError) as info:
        fake.connect().cursor().execute('INSERT INTO t (x) VALUES (?)', ('a',))
    assert len(attempts) == 1
    assert info.value.may_have_applied is True


# ── The real routes, on the adapter ──────────────────────────────────────────

_fake_dashboard_bp = Blueprint('dashboard', __name__)


@_fake_dashboard_bp.route('/login')
def _login():
    return 'login', 200


@_fake_dashboard_bp.route('/')
def _index():
    return 'home', 200


def _turso_app(server):
    """The routes' app with its database behind the Turso adapter, as in production."""
    app = Flask(__name__, template_folder=_TEMPLATES_DIR, static_folder=_STATIC_DIR)
    app.config.update(
        TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite+pysqlite:///:memory:',
        SQLALCHEMY_ENGINE_OPTIONS={'creator': server.connect, 'poolclass': NullPool},
        SQLALCHEMY_TRACK_MODIFICATIONS=False, SECRET_KEY='test', ALLOWED_DISCORD_IDS=set(),
        WTF_CSRF_ENABLED=False, CHARACTER_CREATION_MODE='everyone')
    db.init_app(app)
    CSRFProtect().init_app(app)
    service = DBService()
    app_module.db_service = service
    player_module.db_service = service
    player_module.sheets_sync = None
    spends_module.db_service = service
    spends_module.sheets_sync = None
    cc_admin_module.db_service = service
    app.register_blueprint(player_module.bp, url_prefix='/player')
    app.register_blueprint(spends_module.bp, url_prefix='/spends')
    app.register_blueprint(cc_admin_module.bp)
    app.register_blueprint(character_creator_module.bp)
    app.register_blueprint(_fake_dashboard_bp)
    app.url_build_error_handlers.append(lambda error, endpoint, values: '#')
    with app.app_context():
        db.create_all()
    return app


def _staff(app):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['staff_user'] = 'Tester'
    return client


_DRAFT_DATA = {'sect': 'Camarilla', 'clan': 'Toreador', 'age_category': 'neonate',
               'cc_xp_budget': 60, 'backgrounds': [{'name': 'Mawla', 'level': 1}]}


def _seed_draft(app, status='submitted', name='Fiona Vale'):
    with app.app_context():
        draft = CharacterDraft(player_discord_id='111', character_name=name, status=status,
                               character_data=json.dumps(_DRAFT_DATA))
        db.session.add(draft)
        db.session.commit()
        return draft.id


def _approval_state(app, draft_id):
    """Everything an approval writes, as committed."""
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        return {
            'status': draft.status, 'roster_id': draft.roster_character_id,
            'roster_rows': DbCharacter.query.count(),
            'backgrounds': DbCharacterBackground.query.count(),
            'approve_audits': DbAuditLog.query.filter_by(action_type='cc_draft_approve').count(),
        }


_UNAPPROVED = {'status': 'submitted', 'roster_id': None, 'roster_rows': 0,
               'backgrounds': 0, 'approve_audits': 0}


def test_draft_approval_commits_everything_together(fake):
    app = _turso_app(fake)
    draft_id = _seed_draft(app)
    res = approve_post(_staff(app), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code == 302
    state = _approval_state(app, draft_id)
    assert (state['status'], state['roster_rows'], state['backgrounds'], state['approve_audits']) == \
        ('approved', 1, 1, 1)
    assert fake.open_streams == 0


def test_a_failure_partway_through_draft_approval_leaves_nothing(fake):
    """The roster row is written first and the background after it. A Turso
    failure on the second used to leave the roster row saved on its own."""
    app = _turso_app(fake)
    draft_id = _seed_draft(app)
    fake.fail_on = lambda sql: 'turso fell over' if sql.startswith('INSERT INTO character_backgrounds') else None

    with pytest.raises(OperationalError, match='turso fell over'):
        approve_post(_staff(app), f'/cc-admin/drafts/{draft_id}/approve')

    assert 'BEGIN IMMEDIATE' in fake.sql_sent()
    assert _approval_state(app, draft_id) == _UNAPPROVED
    assert fake.open_streams == 0


def test_a_transaction_that_expires_during_draft_approval_saves_nothing_and_says_so(fake):
    """A slow call between the first write and the commit outlives the baton."""
    app = _turso_app(fake)
    draft_id = _seed_draft(app)
    original = cc_admin_module.db_service.add_character

    def add_then_stall(*args, **kwargs):
        row = original(*args, **kwargs)
        fake.expire_streams()
        return row

    cc_admin_module.db_service.add_character = add_then_stall
    try:
        with pytest.raises(OperationalError) as info:
            approve_post(_staff(app), f'/cc-admin/drafts/{draft_id}/approve')
    finally:
        cc_admin_module.db_service.add_character = original

    assert isinstance(info.value.orig, turso_http.TursoTransactionLostError)
    assert _approval_state(app, draft_id) == _UNAPPROVED


def _sheet_import(app):
    from tests.test_ingrained_powers import _seed
    from tests.test_rod_import_detail import _import
    _seed(app)
    return _import(app)


def _detail_state(app, draft_id):
    from tests.test_rod_import_detail import _audit, _stored
    return _stored(app, draft_id), _audit(app)


def test_sheet_import_detail_and_its_audit_row_are_saved_together(fake):
    from tests.test_rod_import_detail import _set
    app = _turso_app(fake)
    draft_id = _sheet_import(app)
    before, _ = _detail_state(app, draft_id)

    assert _set(app, draft_id, {'detail_flaws_0': 'Potence'}).status_code == 302

    stored, audit = _detail_state(app, draft_id)
    assert stored != before and stored['flaws'][0]['detail'] == 'Potence'
    assert len(audit) == 1


def test_sheet_import_detail_failing_on_its_audit_row_saves_neither(fake):
    """The conditional UPDATE runs first and the audit row second. The UPDATE
    used to stay saved when the audit write failed."""
    from tests.test_rod_import_detail import _set
    app = _turso_app(fake)
    draft_id = _sheet_import(app)
    before, _ = _detail_state(app, draft_id)
    fake.fail_on = lambda sql: 'turso fell over' if sql.startswith('INSERT INTO audit_log') else None

    with pytest.raises(OperationalError, match='turso fell over'):
        _set(app, draft_id, {'detail_flaws_0': 'Potence'})

    fake.fail_on = None
    stored, audit = _detail_state(app, draft_id)
    assert stored == before and audit == []
    assert fake.open_streams == 0


# ── draft_request_revision ───────────────────────────────────────────────────

def _request_revision(app, draft_id, notes='Please rework the clan.'):
    client = _staff(app)
    with client:
        res = client.post(f'/cc-admin/drafts/{draft_id}/request-revision',
                          data={'revision_notes': notes})
        return res, get_flashed_messages(with_categories=True)


def _draft(app, draft_id):
    with app.app_context():
        d = db.session.get(CharacterDraft, draft_id)
        return d.status, d.revision_notes


def _revision_audits(app):
    with app.app_context():
        return DbAuditLog.query.filter_by(action_type='cc_draft_request_revision').count()


def test_request_revision_on_a_submitted_draft_saves_status_notes_and_audit(fake):
    app = _turso_app(fake)
    draft_id = _seed_draft(app)
    res, messages = _request_revision(app, draft_id)
    assert res.status_code == 302 and [c for c, _ in messages] == ['info']
    assert _draft(app, draft_id) == ('revision_requested', 'Please rework the clan.')
    assert _revision_audits(app) == 1


def test_request_revision_again_updates_the_notes(fake):
    app = _turso_app(fake)
    draft_id = _seed_draft(app, status='revision_requested')
    _request_revision(app, draft_id, notes='Second thoughts.')
    assert _draft(app, draft_id) == ('revision_requested', 'Second thoughts.')


def test_request_revision_never_overwrites_an_approved_draft(fake):
    app = _turso_app(fake)
    draft_id = _seed_draft(app, status='approved')
    res, messages = _request_revision(app, draft_id)
    assert res.status_code == 302
    assert res.headers['Location'].endswith(f'/cc-admin/drafts/{draft_id}')
    assert [c for c, _ in messages] == ['danger']
    assert _draft(app, draft_id) == ('approved', None)
    assert _revision_audits(app) == 0


def test_an_approval_landing_after_the_checks_beats_the_revision_request(fake):
    """The draft is submitted when the route loads it and approved by the time its
    UPDATE runs. Only the UPDATE's own WHERE clause can catch that."""
    from sqlalchemy import event
    app = _turso_app(fake)
    draft_id = _seed_draft(app)
    fired = []

    def approve_elsewhere(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith('UPDATE CHARACTER_DRAFTS') and not fired:
            fired.append(statement)
            with fake.sqlite() as other:
                other.execute("UPDATE character_drafts SET status = 'approved' WHERE id = ?", (draft_id,))

    with app.app_context():
        engine = db.engine
    event.listen(engine, 'before_cursor_execute', approve_elsewhere)
    try:
        res, messages = _request_revision(app, draft_id)
    finally:
        event.remove(engine, 'before_cursor_execute', approve_elsewhere)

    assert fired, 'the route never issued its UPDATE'
    assert res.status_code == 302 and [c for c, _ in messages] == ['danger']
    assert _draft(app, draft_id) == ('approved', None)
    assert _revision_audits(app) == 0
    assert fake.open_streams == 0


# ── Streams that name a node (HTTP v2 `base_url`) ────────────────────────────

NODE = 'https://node.fake'


def test_requests_on_an_open_stream_go_to_the_base_url_turso_named(fake):
    fake.node_url = NODE
    conn = fake.connect()
    cur = conn.cursor()
    cur.execute('INSERT INTO t (x) VALUES (?)', ('a',))      # opens the stream
    cur.execute('SELECT x FROM t')
    cur.execute('INSERT INTO t (x) VALUES (?)', ('b',))
    conn.commit()

    assert fake.urls[0] == 'https://fake.turso/v2/pipeline'
    assert fake.urls[1:] == [f'{NODE}/v2/pipeline'] * 3, 'SELECT, INSERT and COMMIT follow the stream'
    assert [r[1] for r in _rows(fake)] == ['a', 'b']
    assert fake.open_streams == 0


def test_the_base_url_is_forgotten_when_the_stream_closes(fake):
    fake.node_url = NODE
    conn = fake.connect()
    conn.cursor().execute('INSERT INTO t (x) VALUES (?)', ('a',))
    conn.commit()
    fake.node_url = None
    conn.cursor().execute('SELECT x FROM t')
    assert fake.urls[-1] == 'https://fake.turso/v2/pipeline'


def test_rollback_goes_to_the_base_url_too(fake):
    fake.node_url = NODE
    conn = fake.connect()
    conn.cursor().execute('INSERT INTO t (x) VALUES (?)', ('a',))
    conn.rollback()
    assert fake.urls[-1] == f'{NODE}/v2/pipeline'
    assert _rows(fake) == [] and fake.open_streams == 0


def test_each_request_uses_the_baton_the_last_response_returned(fake):
    conn = fake.connect()
    cur = conn.cursor()
    cur.execute('INSERT INTO t (x) VALUES (?)', ('a',))
    cur.execute('INSERT INTO t (x) VALUES (?)', ('b',))
    conn.commit()
    batons = [c.get('baton') for c in fake.calls]
    assert batons[0] is None and len(set(batons)) == 3, 'a fresh baton on every request'
    conn.close()


# ── A failed BEGIN does not leave its stream open ────────────────────────────

def test_a_failed_begin_closes_its_stream(fake):
    fake.fail_on = lambda sql: 'database is locked' if sql == 'BEGIN IMMEDIATE' else None
    conn = fake.connect()
    for _ in range(3):
        with pytest.raises(sqlite3.OperationalError, match='BEGIN failed'):
            conn.cursor().execute('INSERT INTO t (x) VALUES (?)', ('a',))
        conn.rollback()
        conn.close()
    assert fake.open_streams == 0
    assert conn._baton is None


def test_a_failed_begin_closes_the_stream_at_the_node_that_holds_it(fake):
    fake.node_url = NODE
    fake.fail_on = lambda sql: 'database is locked' if sql == 'BEGIN IMMEDIATE' else None
    with pytest.raises(sqlite3.OperationalError):
        fake.connect().cursor().execute('INSERT INTO t (x) VALUES (?)', ('a',))
    assert fake.open_streams == 0
    assert fake.urls[-1] == f'{NODE}/v2/pipeline'


def test_a_failing_cleanup_does_not_replace_the_begin_error(fake, monkeypatch):
    fake.fail_on = lambda sql: 'database is locked' if sql == 'BEGIN IMMEDIATE' else None
    real = turso_http.urllib.request.urlopen

    def refuse_close(req, timeout=None):
        if [r['type'] for r in json.loads(req.data)['requests']] == ['close']:
            raise TimeoutError('The read operation timed out')
        return real(req, timeout)

    monkeypatch.setattr(turso_http.urllib.request, 'urlopen', refuse_close)
    conn = fake.connect()
    with pytest.raises(sqlite3.OperationalError, match='BEGIN failed: database is locked'):
        conn.cursor().execute('INSERT INTO t (x) VALUES (?)', ('a',))
    assert conn._baton is None


# ── What counts as a write ───────────────────────────────────────────────────

@pytest.mark.parametrize('sql,word', [
    ('INSERT INTO t VALUES (1)', 'INSERT'),
    ('  \n update t set x = 1', 'UPDATE'),
    ('-- audit\nINSERT INTO t VALUES (1)', 'INSERT'),
    ('/* a */ /* b */ DELETE FROM t', 'DELETE'),
    ('/* a */ -- b\n  select 1', 'SELECT'),
    ('/* unterminated', ''),
    ('(SELECT 1)', ''),
    ('WITH c AS (SELECT 1) SELECT * FROM c', 'WITH'),
    ('PRAGMA table_info(t)', 'PRAGMA'),
    ('', ''),
])
def test_statement_word(sql, word):
    assert turso_http._statement_word(sql) == word


@pytest.mark.parametrize('sql', [
    '-- note\nINSERT INTO t (x) VALUES (?)',
    '/* note */ UPDATE t SET x = ?',
    'WITH c AS (SELECT ? AS v) INSERT INTO t (x) SELECT v FROM c',
    'WITH c AS (SELECT ? AS v) SELECT v FROM c',                    # a read, treated as a write
    'with [select] as (select ? as v) insert into t (x) select v from [select]',
    'WITH select1 AS (SELECT ? AS v) UPDATE t SET x = (SELECT v FROM select1)',
    'WITH "délete" AS (SELECT ? AS v), é AS (SELECT 2) DELETE FROM t WHERE x = (SELECT v FROM "délete")',
    'VALUES (?) UNION ALL VALUES (1)',                              # not recognisable: a write
    'VALUES (?)',
])
def test_a_write_or_anything_unrecognised_opens_a_transaction(fake, sql):
    conn = fake.connect()
    conn.cursor().execute(sql, ('a',))
    assert conn._baton is not None
    assert fake.sql_sent()[0] == 'BEGIN IMMEDIATE'
    conn.rollback()
    assert _rows(fake) == []


@pytest.mark.parametrize('sql', [
    'WITH c AS (SELECT ? AS v) INSERT INTO t (x) SELECT v FROM c',
    'WITH c AS (SELECT ? AS v) SELECT v FROM c',
    'with [select] as (select ? as v) insert into t (x) select v from [select]',
    'WITH select1 AS (SELECT ? AS v) INSERT INTO t (x) SELECT v FROM select1',
    'WITH é AS (SELECT ? AS v) INSERT INTO t (x) SELECT v FROM é',
    '/* c */ WITH c AS (SELECT ? AS v) INSERT INTO t (x) SELECT v FROM c',
])
def test_a_with_statement_is_never_retried_after_a_lost_response(fake, monkeypatch, sql):
    """A lost answer to a write must not send it again: the row would be added twice."""
    attempts = []

    def dropped(req, timeout=None):
        attempts.append(json.loads(req.data))
        raise http.client.RemoteDisconnected('Remote end closed connection without response')

    monkeypatch.setattr(turso_http.urllib.request, 'urlopen', dropped)
    with pytest.raises(turso_http.TursoUnavailableError) as info:
        fake.connect().cursor().execute(sql, ('a',))
    assert len(attempts) == 1
    assert info.value.may_have_applied is True


def test_a_plain_select_after_comments_is_still_a_retryable_autocommit_read(fake, monkeypatch):
    conn = fake.connect()
    conn.cursor().execute('-- who\n/* what */ select x FROM t')
    assert [r['type'] for r in fake.calls[0]['requests']] == ['execute', 'close']
    assert conn._baton is None

    attempts = []
    real = turso_http.urllib.request.urlopen

    def flaky(req, timeout=None):
        attempts.append(1)
        if len(attempts) == 1:
            raise http.client.RemoteDisconnected('Remote end closed connection without response')
        return real(req, timeout)

    monkeypatch.setattr(turso_http.urllib.request, 'urlopen', flaky)
    conn.cursor().execute('/* c */ SELECT x FROM t')
    assert len(attempts) == 2


@pytest.mark.parametrize('sql', ['EXPLAIN SELECT 1', 'ALTER TABLE t ADD COLUMN y TEXT',
                                 'DROP TABLE IF EXISTS gone', 'VACUUM'])
def test_ddl_and_maintenance_stay_autocommit(fake, sql):
    conn = fake.connect()
    conn.cursor().execute(sql)
    assert [r['type'] for r in fake.calls[0]['requests']] == ['execute', 'close']
    assert conn._baton is None


# ── The application's own exception handler ─────────────────────────────────

@pytest.fixture
def handler_app(fake, monkeypatch):
    """create_app() against the fake transport, with its real unhandled-exception handler."""
    import importlib
    from unittest.mock import patch

    monkeypatch.setenv('FLASK_SECRET_KEY', 'test-key-for-create-app')
    monkeypatch.setenv('RUN_DB_MIGRATIONS_ON_STARTUP', 'false')
    monkeypatch.setenv('DATABASE_URL', 'libsql://fake.turso')
    monkeypatch.setenv('TURSO_AUTH_TOKEN', 't')
    import config

    importlib.reload(config)
    import app as app_pkg

    importlib.reload(app_pkg)
    with patch.object(app_pkg.db, 'create_all'), \
         patch('flask_migrate.upgrade'), patch('flask_migrate.stamp'):
        application = app_pkg.create_app()
    application.config['PROPAGATE_EXCEPTIONS'] = False
    application.testing = False
    with application.app_context():
        app_pkg.db.create_all()

    @application.route('/_partial_then_crash')
    def _partial_then_crash():
        from app.db import AppSetting
        db.session.add(AppSetting(key='partial', value='write', updated_by='test'))
        db.session.flush()           # written inside the transaction, never committed
        raise RuntimeError('crashed after the first write')

    yield application
    importlib.reload(config)


def _business_and_log(app):
    with app.app_context():
        from app.db import AppLogEntry, AppSetting
        return (AppSetting.query.filter_by(key='partial').count(),
                AppLogEntry.query.filter_by(event='unhandled_exception').count())


def test_the_exception_handler_does_not_commit_the_failed_requests_writes(handler_app, fake):
    res = handler_app.test_client().get('/_partial_then_crash')
    assert res.status_code == 500
    assert _business_and_log(handler_app) == (0, 1), 'partial write gone, error still logged'
    assert fake.open_streams == 0


def test_the_exception_handler_saves_nothing_when_the_rollback_itself_fails(
        handler_app, fake, monkeypatch):
    def boom():
        raise sqlite3.OperationalError('rollback failed')

    with monkeypatch.context() as patched:
        patched.setattr(db.session, 'rollback', boom)
        res = handler_app.test_client().get('/_partial_then_crash')
    assert res.status_code == 500
    assert _business_and_log(handler_app) == (0, 0)
    assert fake.open_streams == 0


# ── Savepoints: only COMMIT, END and a plain ROLLBACK end the transaction ────

def _in_a_transaction(fake):
    conn = fake.connect()
    cur = conn.cursor()
    cur.execute('INSERT INTO t (x) VALUES (?)', ('outer',))
    return conn, cur


@pytest.mark.parametrize('sql', [
    'SAVEPOINT sp',
    'RELEASE sp',
    'ROLLBACK\n  TO sp',
    'ROLLBACK\t\tTO SAVEPOINT sp',
    'ROLLBACK' + ' ' * 200 + 'TO sp',
    'ROLLBACK /* undo */ TO sp',
    'ROLLBACK -- undo\n TO sp',
    '/* c */ ROLLBACK /* d */ TRANSACTION /* e */ TO SAVEPOINT sp',
    'ROLLBACK TO sp;',
    'Rollback To Savepoint sp',
    'RELEASE SAVEPOINT sp',
    'ROLLBACK TO sp',
    'ROLLBACK TO SAVEPOINT sp',
    'rollback transaction to savepoint sp',
    '/* c */ ROLLBACK TO sp',
])
def test_savepoint_statements_run_inside_the_transaction_and_keep_it_open(fake, sql):
    conn, cur = _in_a_transaction(fake)
    cur.execute('SAVEPOINT sp')
    before = len(fake.calls)
    cur.execute(sql)

    (request,) = fake.calls[before]['requests']
    assert request['type'] == 'execute', 'no close: the stream stays open'
    assert conn._baton is not None and fake.open_streams == 1
    conn.commit()
    assert _rows(fake) == [(1, 'outer')]


@pytest.mark.parametrize('sql', [
    'COMMIT', 'END', 'end transaction', 'ROLLBACK', 'ROLLBACK TRANSACTION', '  rollback;  ',
    'COMMIT TRANSACTION;',
])
def test_exactly_commit_end_and_rollback_end_the_transaction(fake, sql):
    conn, cur = _in_a_transaction(fake)
    cur.execute(sql)
    assert [r['type'] for r in fake.calls[-1]['requests']] == ['execute', 'close']
    assert conn._baton is None and fake.open_streams == 0
    committed = _rows(fake)
    assert committed == ([] if sql.lower().strip().startswith('rollback') else [(1, 'outer')])


@pytest.mark.parametrize('sql', [
    '/* c */ ROLLBACK', 'ROLLBACK -- done', 'ROLLBACK  TRANSACTION', 'ROLLBACK\nTRANSACTION',
])
def test_a_plain_rollback_with_comments_or_odd_whitespace_is_not_recognised_and_fails_loudly(fake, sql):
    """Not recognised as an end, so it runs in the transaction with no close. The
    outer writes are rolled back by the statement itself, and the commit that
    follows raises instead of reporting a save that never happened."""
    conn, cur = _in_a_transaction(fake)
    cur.execute(sql)
    assert [r['type'] for r in fake.calls[-1]['requests']] == ['execute']
    assert conn._baton is not None
    with pytest.raises(sqlite3.OperationalError, match='COMMIT failed'):
        conn.commit()
    assert _rows(fake) == []
    conn.rollback()
    assert fake.open_streams == 0


@pytest.mark.parametrize('sql', ['SAVEPOINT sp', 'RELEASE sp', 'ROLLBACK TO sp'])
def test_savepoint_statements_with_no_transaction_open_stay_autocommit(fake, sql):
    """No transaction to join: sent as before, one request that closes its stream
    (the server may refuse RELEASE and ROLLBACK TO, having no such savepoint)."""
    conn = fake.connect()
    try:
        conn.cursor().execute(sql)
    except sqlite3.OperationalError:
        pass
    assert [r['type'] for r in fake.calls[0]['requests']] == ['execute', 'close']
    assert 'BEGIN IMMEDIATE' not in fake.sql_sent()
    assert conn._baton is None and fake.open_streams == 0


def _settings(app):
    with app.app_context():
        from app.db import AppSetting
        return sorted(r.key for r in AppSetting.query.all())


def _add(key):
    from app.db import AppSetting
    db.session.add(AppSetting(key=key, value='v', updated_by='t'))


def test_a_rolled_back_savepoint_leaves_the_outer_write_to_be_committed(fake):
    app = _turso_app(fake)
    with app.app_context():
        _add('outer')
        nested = db.session.begin_nested()
        _add('inner')
        db.session.flush()
        nested.rollback()
        db.session.commit()
    assert _settings(app) == ['outer']
    assert fake.open_streams == 0


def test_a_released_savepoint_is_committed_with_the_outer_transaction(fake):
    app = _turso_app(fake)
    with app.app_context():
        _add('outer')
        with db.session.begin_nested():
            _add('inner')
        db.session.commit()
    assert _settings(app) == ['inner', 'outer']


def test_rolling_back_the_outer_transaction_after_a_released_savepoint_discards_everything(fake):
    app = _turso_app(fake)
    with app.app_context():
        _add('outer')
        with db.session.begin_nested():
            _add('inner')
        db.session.rollback()
    assert _settings(app) == []
    assert fake.open_streams == 0


def test_a_failed_savepoint_does_not_end_the_outer_transaction_early(fake):
    """After ROLLBACK TO the stream must still be open, or the outer commit would
    run on a closed stream and report success while the outer write is gone."""
    app = _turso_app(fake)
    with app.app_context():
        _add('outer')
        nested = db.session.begin_nested()
        _add('inner')
        db.session.flush()
        nested.rollback()
        _add('after')
        db.session.commit()
    assert _settings(app) == ['after', 'outer']
