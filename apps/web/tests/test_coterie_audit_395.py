"""Coterie lifecycle and staff-decision routes write an audit row (#395).

Local testing of the #548/#549 work found that staff **Approve Formation** committed
with no audit entry, although activation (#549) already wrote ``coterie_activated``.
The same gap was in the rest of the formation lifecycle (propose, submit, send back,
delete, staff create) and in the staff decisions on donations (approve, deny).

Each route now stages its audit row on the session and commits it with the change
(``_commit_audited``), so the state change and its audit row persist together or not
at all. Everything is driven through the real routes. The failure cases make the audit
write fail and show the route changed nothing; one case runs on the fake Turso
transport (tests/fake_turso.py) because that adapter is where a half-committed write
would show.
"""
import threading

import pytest
from flask import Flask
from flask_wtf.csrf import CSRFProtect
from sqlalchemy.pool import NullPool

from app.blueprints import api as api_module
from app.blueprints import coteries as coteries_module
from app.db import (Coterie, CoterieMember, DbAuditLog, DbCharacter,
                    DbCharacterBackground, db)
from app.db_service import DBService
from tests.fake_turso import FakeTurso
from tests.test_coteries import (_STATIC_DIR, _STUBS, _TEMPLATES_DIR, BOT_TOKEN,
                                 STAFF_ID, _app, _client, _forming_coterie)

SLUG = 'midnight-accord'
NAME = 'The Midnight Accord'


def _rows(app, action_type=None):
    """(action_type, staff_user, target, details) for the audit rows, oldest first."""
    with app.app_context():
        query = DbAuditLog.query.order_by(DbAuditLog.id)
        if action_type:
            query = query.filter_by(action_type=action_type)
        return [(r.action_type, r.staff_user, r.target_character, r.details)
                for r in query]


def _flashes(client):
    with client.session_transaction() as sess:
        return [m for _, m in sess.get('_flashes', [])]


def _submitted(app, members=(('Fiora', '111'),)):
    """A coterie a player has taken through allocation and submitted, via the routes."""
    coterie_id = _forming_coterie(app, list(members))
    leader = _client(app, members[0][1])
    leader.post(f'/coteries/{SLUG}/creation/allocate',
                data={'target_kind': 'chasse', 'dots': 2 * len(members)})
    leader.post(f'/coteries/{SLUG}/submit-for-review')
    return coterie_id


def _state(app, coterie_id):
    with app.app_context():
        c = db.session.get(Coterie, coterie_id)
        return (c.creation_state, c.status, c.creation_notes) if c else None


def _failing_audit(monkeypatch):
    def boom(self, *a, **k):
        raise RuntimeError('injected audit failure')
    monkeypatch.setattr(DBService, 'stage_audit_row', boom)


# ---------------------------------------------------------------------------
# Formation sign-off: the reported gap
# ---------------------------------------------------------------------------

def test_approving_a_formation_writes_an_audit_entry():
    app = _app()
    coterie_id = _submitted(app)
    submitted = _rows(app)

    _client(app, STAFF_ID).post(f'/coteries/{SLUG}/approve-formation')

    assert _state(app, coterie_id) == ('active', 'active', None)
    assert _rows(app)[len(submitted):] == [
        ('coterie_formation_approved', 'Staff Tester', NAME,
         'Formation approved; coterie is active.')]


def test_a_refused_approval_writes_no_audit_entry():
    app = _app()
    _forming_coterie(app, [('Fiora', '111')])   # still forming: nothing to approve

    _client(app, STAFF_ID).post(f'/coteries/{SLUG}/approve-formation')

    assert _rows(app) == []


def test_approving_twice_writes_one_entry():
    app = _app()
    _submitted(app)
    staff = _client(app, STAFF_ID)

    staff.post(f'/coteries/{SLUG}/approve-formation')
    staff.post(f'/coteries/{SLUG}/approve-formation')

    assert len(_rows(app, 'coterie_formation_approved')) == 1


def test_an_audit_failure_leaves_the_formation_unapproved(monkeypatch):
    app = _app()
    coterie_id = _submitted(app)
    staff = _client(app, STAFF_ID)
    _failing_audit(monkeypatch)

    res = staff.post(f'/coteries/{SLUG}/approve-formation')
    monkeypatch.undo()

    assert res.status_code == 302
    assert any('Could not approve' in m for m in _flashes(staff))
    assert _state(app, coterie_id) == ('submitted', 'pending', None)
    assert _rows(app, 'coterie_formation_approved') == []
    # the retry works
    staff.post(f'/coteries/{SLUG}/approve-formation')
    assert _state(app, coterie_id) == ('active', 'active', None)
    assert len(_rows(app, 'coterie_formation_approved')) == 1


def test_a_failed_commit_leaves_the_formation_unapproved(monkeypatch):
    app = _app()
    coterie_id = _submitted(app)
    staff = _client(app, STAFF_ID)

    def boom():
        raise RuntimeError('injected commit failure')
    with app.app_context():
        monkeypatch.setattr(db.session, 'commit', boom)
        staff.post(f'/coteries/{SLUG}/approve-formation')
        monkeypatch.undo()

    assert _state(app, coterie_id) == ('submitted', 'pending', None)
    assert _rows(app, 'coterie_formation_approved') == []


# ---------------------------------------------------------------------------
# Send back (the rejection), submit, propose, create, delete
# ---------------------------------------------------------------------------

def test_sending_back_writes_an_entry_without_the_notes():
    app = _app()
    coterie_id = _submitted(app)
    note = 'Trim the Haven; it is too big for a new coterie.'

    _client(app, STAFF_ID).post(f'/coteries/{SLUG}/sendback-formation',
                                data={'notes': note})

    assert _state(app, coterie_id) == ('forming', 'pending', note)
    rows = _rows(app, 'coterie_formation_sent_back')
    assert rows == [('coterie_formation_sent_back', 'Staff Tester', NAME,
                     'Sent back to formation with notes.')]
    assert note not in rows[0][3], 'the audit row records that notes were given, not what they said'


def test_sending_back_without_notes_says_so():
    app = _app()
    _submitted(app)

    _client(app, STAFF_ID).post(f'/coteries/{SLUG}/sendback-formation', data={'notes': ' '})

    assert _rows(app, 'coterie_formation_sent_back')[0][3] == \
        'Sent back to formation without notes.'


def test_a_refused_send_back_writes_no_audit_entry():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    with app.app_context():
        c = db.session.get(Coterie, coterie_id)
        c.creation_state, c.status = 'active', 'active'
        db.session.commit()

    _client(app, STAFF_ID).post(f'/coteries/{SLUG}/sendback-formation', data={'notes': 'x'})

    assert _rows(app) == []


def test_an_audit_failure_leaves_the_coterie_submitted_on_send_back(monkeypatch):
    app = _app()
    coterie_id = _submitted(app)
    staff = _client(app, STAFF_ID)
    _failing_audit(monkeypatch)

    staff.post(f'/coteries/{SLUG}/sendback-formation', data={'notes': 'again'})
    monkeypatch.undo()

    assert any('Could not send' in m for m in _flashes(staff))
    assert _state(app, coterie_id) == ('submitted', 'pending', None)
    assert _rows(app, 'coterie_formation_sent_back') == []


def test_submitting_for_sign_off_writes_an_entry_naming_the_player_character():
    app = _app()
    _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    fiora.post(f'/coteries/{SLUG}/creation/allocate',
               data={'target_kind': 'chasse', 'dots': 2})

    fiora.post(f'/coteries/{SLUG}/submit-for-review')

    assert _rows(app) == [(
        'coterie_formation_submitted', 'player:Fiora', NAME,
        'Submitted for staff sign-off by Fiora.')]


def test_a_blocked_submission_writes_no_audit_entry():
    app = _app()
    _forming_coterie(app, [('Fiora', '111')])   # nothing allocated

    _client(app, '111').post(f'/coteries/{SLUG}/submit-for-review')

    assert _rows(app) == []


def test_an_audit_failure_leaves_the_coterie_forming_on_submit(monkeypatch):
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    fiora.post(f'/coteries/{SLUG}/creation/allocate',
               data={'target_kind': 'chasse', 'dots': 2})
    _failing_audit(monkeypatch)

    fiora.post(f'/coteries/{SLUG}/submit-for-review')
    monkeypatch.undo()

    assert any('Could not submit' in m for m in _flashes(fiora))
    assert _state(app, coterie_id)[0] == 'forming'
    assert _rows(app) == []


def test_proposing_a_coterie_writes_an_entry():
    app = _app()
    with app.app_context():
        db.session.add_all([DbCharacter(character_name='Fiora', player_discord='111',
                                        active=True, status='active'),
                            DbCharacter(character_name='Kira', player_discord='222',
                                        active=True, status='active')])
        db.session.commit()
        kira_id = DbCharacter.query.filter_by(character_name='Kira').one().id

    _client(app, '111').post('/coteries/propose', data={
        'name': 'Lamplighters', 'description': 'x', 'invite_ids': [kira_id]})

    with app.app_context():
        assert Coterie.query.one().creation_state == 'forming'
    assert _rows(app) == [(
        'coterie_proposed', 'player:Fiora', 'Lamplighters',
        'Proposed by Fiora; 1 invitation(s) sent.')]


def test_an_audit_failure_does_not_create_the_proposed_coterie(monkeypatch):
    app = _app()
    with app.app_context():
        db.session.add(DbCharacter(character_name='Fiora', player_discord='111',
                                   active=True, status='active'))
        db.session.commit()
    fiora = _client(app, '111')
    _failing_audit(monkeypatch)

    res = fiora.post('/coteries/propose', data={'name': 'Lamplighters'})
    monkeypatch.undo()

    assert res.status_code == 200, 'the form is shown again'
    assert b'Could not propose' in res.data   # rendered, so not left in the session
    with app.app_context():
        assert Coterie.query.count() == 0
        assert CoterieMember.query.count() == 0


def test_staff_creating_a_coterie_writes_an_entry():
    app = _app()

    _client(app, STAFF_ID).post('/coteries/new', data={'name': 'Rose Court'})

    assert _rows(app) == [(
        'coterie_created', 'Staff Tester', 'Rose Court', 'Created by staff (pending).')]


def test_an_audit_failure_does_not_create_the_staff_coterie(monkeypatch):
    app = _app()
    _failing_audit(monkeypatch)

    res = _client(app, STAFF_ID).post('/coteries/new', data={'name': 'Rose Court'})
    monkeypatch.undo()

    assert b'Could not create' in res.data
    with app.app_context():
        assert Coterie.query.count() == 0


def test_deleting_a_coterie_writes_an_entry_naming_what_was_removed():
    app = _app()
    _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])

    _client(app, STAFF_ID).post(f'/coteries/{SLUG}/delete')

    with app.app_context():
        assert Coterie.query.count() == 0
    assert _rows(app) == [(
        'coterie_deleted', 'Staff Tester', NAME,
        'Deleted (status pending, creation state forming, 2 member(s)).')]


def test_an_audit_failure_leaves_the_coterie_in_place_on_delete(monkeypatch):
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    staff = _client(app, STAFF_ID)
    _failing_audit(monkeypatch)

    staff.post(f'/coteries/{SLUG}/delete')
    monkeypatch.undo()

    assert any('Could not delete' in m for m in _flashes(staff))
    assert _state(app, coterie_id) is not None
    with app.app_context():
        assert CoterieMember.query.count() == 1
    assert _rows(app) == []


# ---------------------------------------------------------------------------
# Staff decisions on background donations
# ---------------------------------------------------------------------------

def _pending_donation(app, coterie_name=NAME):
    """Fiora's 3-dot Haven, offered to the coterie through the player route."""
    coterie_id = _forming_coterie(app, [('Fiora', '111')], name=coterie_name)
    with app.app_context():
        DBService().set_character_background('Fiora', 'Haven', 3, 'test')
        bg_id = DbCharacterBackground.query.one().id
    _client(app, '111').post(f'/coteries/{SLUG}/donate/{bg_id}')
    return coterie_id, bg_id


def _donation(app, bg_id):
    with app.app_context():
        bg = db.session.get(DbCharacterBackground, bg_id)
        return bg.donated_coterie_id, bg.donation_pending_coterie_id


def test_approving_a_donation_writes_an_entry_naming_the_character():
    app = _app()
    coterie_id, bg_id = _pending_donation(app)

    _client(app, STAFF_ID).post(f'/coteries/{SLUG}/donate/{bg_id}/approve',
                                data={'flaw_notes': 'Haunted: a private detail'})

    assert _donation(app, bg_id) == (coterie_id, None)
    rows = _rows(app, 'coterie_donation_approved')
    assert rows == [('coterie_donation_approved', 'Staff Tester', 'Fiora',
                     f'Haven donated to {NAME}. Flaw notes recorded on the coterie.')]
    assert 'private detail' not in rows[0][3]


def test_denying_a_donation_writes_an_entry_naming_the_character():
    app = _app()
    _, bg_id = _pending_donation(app)

    _client(app, STAFF_ID).post(f'/coteries/{SLUG}/donate/{bg_id}/deny')

    assert _donation(app, bg_id) == (None, None)
    assert _rows(app, 'coterie_donation_denied') == [(
        'coterie_donation_denied', 'Staff Tester', 'Fiora',
        f'Haven donation to {NAME} denied.')]


@pytest.mark.parametrize('decision, action', [
    ('approve', 'coterie_donation_approved'), ('deny', 'coterie_donation_denied')])
def test_an_audit_failure_leaves_the_donation_pending(monkeypatch, decision, action):
    app = _app()
    coterie_id, bg_id = _pending_donation(app)
    staff = _client(app, STAFF_ID)
    _failing_audit(monkeypatch)

    staff.post(f'/coteries/{SLUG}/donate/{bg_id}/{decision}')
    monkeypatch.undo()

    assert any('Could not' in m for m in _flashes(staff))
    assert _donation(app, bg_id) == (None, coterie_id)
    assert _rows(app, action) == []


def test_a_rename_carries_the_donation_decisions_with_the_character():
    """They target a character name, so rename_character must move them. The
    coterie-keyed entries target a coterie name and must stay put, even when the
    coterie's name is exactly the renamed character's name."""
    app = _app()
    _, bg_id = _pending_donation(app, coterie_name='Fiora')
    staff = _client(app, STAFF_ID)
    staff.post(f'/coteries/{SLUG}/donate/{bg_id}/approve')
    staff.post(f'/coteries/{SLUG}/delete')
    before = {r[0]: r[2] for r in _rows(app)}
    assert before == {'coterie_donation_approved': 'Fiora', 'coterie_background_undonated': 'Fiora',
                      'coterie_deleted': 'Fiora'}

    with app.app_context():
        DBService().rename_character('Fiora', 'Fiora Vance')

    assert {r[0]: r[2] for r in _rows(app)} == {
        'coterie_donation_approved': 'Fiora Vance', 'coterie_background_undonated': 'Fiora Vance',
        'coterie_deleted': 'Fiora'}


# ---------------------------------------------------------------------------
# The Turso adapter
# ---------------------------------------------------------------------------

def _turso_app(server):
    app = Flask(__name__, template_folder=_TEMPLATES_DIR, static_folder=_STATIC_DIR)
    app.config.update(
        TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite+pysqlite:///:memory:',
        SQLALCHEMY_ENGINE_OPTIONS={'creator': server.connect, 'poolclass': NullPool},
        SQLALCHEMY_TRACK_MODIFICATIONS=False, SECRET_KEY='test',
        WTF_CSRF_ENABLED=False, ALLOWED_DISCORD_IDS={STAFF_ID},
        WEB_APP_API_WRITE_TOKEN=BOT_TOKEN)
    db.init_app(app)
    CSRFProtect().init_app(app)
    app.register_blueprint(coteries_module.bp, url_prefix='/coteries')
    app.register_blueprint(api_module.bp, url_prefix='/api')
    for bp in _STUBS:
        app.register_blueprint(bp)
    with app.app_context():
        db.create_all()
    return app


def _saved(server):
    """What is committed on the fake server, read on a connection of its own."""
    conn = server.sqlite()
    return {
        'state': conn.execute(
            'SELECT creation_state, status FROM coteries').fetchall(),
        'audits': [r[0] for r in conn.execute(
            "SELECT action_type FROM audit_log WHERE action_type LIKE 'coterie_formation_%' "
            'ORDER BY id')],
    }


def test_on_turso_the_approval_and_its_audit_row_are_saved_together(tmp_path, monkeypatch):
    server = FakeTurso(tmp_path / 'turso.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _submitted(app)
    assert _saved(server) == {'state': [('submitted', 'pending')],
                              'audits': ['coterie_formation_submitted']}

    _client(app, STAFF_ID).post(f'/coteries/{SLUG}/approve-formation')

    assert _saved(server) == {
        'state': [('active', 'active')],
        'audits': ['coterie_formation_submitted', 'coterie_formation_approved']}
    assert server.open_streams == 0


def test_on_turso_an_audit_failure_saves_nothing(tmp_path, monkeypatch):
    server = FakeTurso(tmp_path / 'turso.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _submitted(app)
    before = _saved(server)

    with monkeypatch.context() as patched:   # keeps the fake-Turso patch in place
        _failing_audit(patched)
        _client(app, STAFF_ID).post(f'/coteries/{SLUG}/approve-formation')

    assert _saved(server) == before
    assert server.open_streams == 0


# ---------------------------------------------------------------------------
# Repair round 1: two staff acting at once (P1)
# ---------------------------------------------------------------------------
#
# Each route checks the coterie's state on a read nothing has locked, then writes.
# These interleave a second, complete request (its own session) at the instant the
# first request is about to issue its first write, so the state it checked has gone
# stale. Where the first write is a conditional UPDATE the loser matches no row and
# is refused with no audit row; before, it wrote regardless (an approval over a
# send-back left a signed-off coterie 'forming', and two approvals wrote two rows).
# The seam is the SQL itself, so the same test runs against the old and new code.

from sqlalchemy import event  # noqa: E402


def _file_app(path):
    """The coterie app on a SQLite FILE: every request gets its own connection, so a
    second request really is a second writer (the in-memory app shares one)."""
    app = Flask(__name__, template_folder=_TEMPLATES_DIR, static_folder=_STATIC_DIR)
    app.config.update(
        TESTING=True, SQLALCHEMY_DATABASE_URI=f'sqlite:///{path}',
        SQLALCHEMY_TRACK_MODIFICATIONS=False, SECRET_KEY='test',
        WTF_CSRF_ENABLED=False, ALLOWED_DISCORD_IDS={STAFF_ID},
        WEB_APP_API_WRITE_TOKEN=BOT_TOKEN)
    db.init_app(app)
    CSRFProtect().init_app(app)
    app.register_blueprint(coteries_module.bp, url_prefix='/coteries')
    app.register_blueprint(api_module.bp, url_prefix='/api')
    for bp in _STUBS:
        app.register_blueprint(bp)
    with app.app_context():
        db.create_all()
    return app


@pytest.fixture(params=['sqlite-file', 'turso'])
def make_app(request, tmp_path, monkeypatch):
    def build():
        if request.param == 'sqlite-file':
            return _file_app(tmp_path / 'race-file.sqlite')
        server = FakeTurso(tmp_path / 'race.sqlite')
        server.install(monkeypatch)
        return _turso_app(server)
    return build


def _before_the_first_write(app, action):
    """Run `action()` once, just before the first write the request under test issues.

    Returns a function that removes the hook.
    """
    ran = []

    def hook(conn, cursor, statement, parameters, context, executemany):
        if ran or not statement.lstrip().upper().startswith(('UPDATE', 'INSERT', 'DELETE')):
            return
        ran.append(True)       # set first: the other request's own writes must not re-enter
        # On a thread of its own: Flask scopes the session to the app context, and a
        # nested test-client call on this thread would reuse the paused request's
        # session. A second thread is a genuinely independent session and connection,
        # as a second gunicorn request is.
        errors = []

        def run():
            try:
                action()
            except BaseException as exc:      # surfaced below, not lost with the thread
                errors.append(exc)
        worker = threading.Thread(target=run)
        worker.start()
        worker.join()
        if errors:
            raise errors[0]

    with app.app_context():
        engine = db.engine
    event.listen(engine, 'before_cursor_execute', hook)
    return lambda: event.remove(engine, 'before_cursor_execute', hook)


def test_approve_against_a_simultaneous_send_back_writes_one_outcome(make_app):
    app = make_app()
    coterie_id = _submitted(app)
    staff, other = _client(app, STAFF_ID), _client(app, STAFF_ID)
    stop = _before_the_first_write(
        app, lambda: other.post(f'/coteries/{SLUG}/sendback-formation', data={'notes': 'Trim it.'}))

    staff.post(f'/coteries/{SLUG}/approve-formation')
    stop()

    # The send-back got there first; the approval is refused and writes nothing.
    assert _state(app, coterie_id) == ('forming', 'pending', 'Trim it.')
    assert _rows(app, 'coterie_formation_approved') == []
    assert len(_rows(app, 'coterie_formation_sent_back')) == 1
    assert any('no longer awaiting sign-off' in m for m in _flashes(staff))


def test_send_back_against_a_simultaneous_approval_leaves_the_coterie_signed_off(make_app):
    app = make_app()
    coterie_id = _submitted(app)
    staff, other = _client(app, STAFF_ID), _client(app, STAFF_ID)
    stop = _before_the_first_write(
        app, lambda: other.post(f'/coteries/{SLUG}/approve-formation'))

    staff.post(f'/coteries/{SLUG}/sendback-formation', data={'notes': 'Too late.'})
    stop()

    # Never ('forming', 'active', ...): players could edit a signed-off coterie again.
    assert _state(app, coterie_id) == ('active', 'active', None)
    assert len(_rows(app, 'coterie_formation_approved')) == 1
    assert _rows(app, 'coterie_formation_sent_back') == []
    assert any('no longer awaiting sign-off' in m for m in _flashes(staff))


def test_two_simultaneous_approvals_write_one_audit_row(make_app):
    app = make_app()
    coterie_id = _submitted(app)
    staff, other = _client(app, STAFF_ID), _client(app, STAFF_ID)
    stop = _before_the_first_write(
        app, lambda: other.post(f'/coteries/{SLUG}/approve-formation'))

    staff.post(f'/coteries/{SLUG}/approve-formation')
    stop()

    assert _state(app, coterie_id) == ('active', 'active', None)
    assert len(_rows(app, 'coterie_formation_approved')) == 1
    assert any('no longer awaiting sign-off' in m for m in _flashes(staff))


def test_two_simultaneous_submissions_write_one_audit_row(make_app):
    app = make_app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora, again = _client(app, '111'), _client(app, '111')
    fiora.post(f'/coteries/{SLUG}/creation/allocate',
               data={'target_kind': 'chasse', 'dots': 2})
    stop = _before_the_first_write(
        app, lambda: again.post(f'/coteries/{SLUG}/submit-for-review'))

    fiora.post(f'/coteries/{SLUG}/submit-for-review')
    stop()

    assert _state(app, coterie_id)[0] == 'submitted'
    assert len(_rows(app, 'coterie_formation_submitted')) == 1
    assert any('not in the formation phase' in m for m in _flashes(fiora))


def test_two_simultaneous_deletes_write_one_audit_row(make_app):
    app = make_app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    staff, other = _client(app, STAFF_ID), _client(app, STAFF_ID)
    stop = _before_the_first_write(app, lambda: other.post(f'/coteries/{SLUG}/delete'))

    staff.post(f'/coteries/{SLUG}/delete')
    stop()

    assert _state(app, coterie_id) is None
    assert len(_rows(app, 'coterie_deleted')) == 1
    assert any('no longer exists' in m for m in _flashes(staff))


def test_an_approval_against_a_simultaneous_denial_writes_one_outcome(make_app):
    app = make_app()
    coterie_id, bg_id = _pending_donation(app)
    staff, other = _client(app, STAFF_ID), _client(app, STAFF_ID)
    stop = _before_the_first_write(
        app, lambda: other.post(f'/coteries/{SLUG}/donate/{bg_id}/deny'))

    staff.post(f'/coteries/{SLUG}/donate/{bg_id}/approve',
               data={'flaw_notes': 'Haunted'})
    stop()

    assert _donation(app, bg_id) == (None, None), 'the denial stands'
    assert len(_rows(app, 'coterie_donation_denied')) == 1
    assert _rows(app, 'coterie_donation_approved') == []
    with app.app_context():
        from app.db import CoterieAdvantage
        assert CoterieAdvantage.query.filter_by(coterie_id=coterie_id).count() == 0, \
            'the loser added no flaw advantage'
    assert any('no longer pending' in m for m in _flashes(staff))


def test_two_simultaneous_donation_approvals_write_one_audit_row(make_app):
    app = make_app()
    coterie_id, bg_id = _pending_donation(app)
    staff, other = _client(app, STAFF_ID), _client(app, STAFF_ID)
    stop = _before_the_first_write(
        app, lambda: other.post(f'/coteries/{SLUG}/donate/{bg_id}/approve',
                                data={'flaw_notes': 'Haunted'}))

    staff.post(f'/coteries/{SLUG}/donate/{bg_id}/approve', data={'flaw_notes': 'Haunted'})
    stop()

    assert _donation(app, bg_id) == (coterie_id, None)
    assert len(_rows(app, 'coterie_donation_approved')) == 1
    with app.app_context():
        from app.db import CoterieAdvantage
        assert CoterieAdvantage.query.filter_by(coterie_id=coterie_id).count() == 1


def test_a_denial_against_a_simultaneous_denial_writes_one_audit_row(make_app):
    app = make_app()
    _, bg_id = _pending_donation(app)
    staff, other = _client(app, STAFF_ID), _client(app, STAFF_ID)
    stop = _before_the_first_write(
        app, lambda: other.post(f'/coteries/{SLUG}/donate/{bg_id}/deny'))

    staff.post(f'/coteries/{SLUG}/donate/{bg_id}/deny')
    stop()

    assert len(_rows(app, 'coterie_donation_denied')) == 1


# ---------------------------------------------------------------------------
# Repair round 1: a COMMIT whose answer is lost (P2)
# ---------------------------------------------------------------------------

import json  # noqa: E402

from app import turso_http  # noqa: E402
from app.db_errors import commit_may_have_applied  # noqa: E402


def _lose_the_commit_reply(monkeypatch):
    """The first COMMIT reaches Turso and is applied; the answer never comes back."""
    delivered = turso_http.urllib.request.urlopen
    dropped = []

    def lossy(req, timeout=None):
        body = json.loads(req.data)
        response = delivered(req, timeout)
        if not dropped and any(r.get('stmt', {}).get('sql') == 'COMMIT'
                               for r in body['requests']):
            dropped.append(True)
            raise ConnectionResetError('COMMIT applied but the response was lost')
        return response

    monkeypatch.setattr(turso_http.urllib.request, 'urlopen', lossy)
    return dropped


def test_a_lost_commit_reply_is_not_reported_as_nothing_changed(tmp_path, monkeypatch):
    server = FakeTurso(tmp_path / 'lost.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _submitted(app)
    staff = _client(app, STAFF_ID)
    dropped = _lose_the_commit_reply(monkeypatch)

    res = staff.post(f'/coteries/{SLUG}/approve-formation')

    assert dropped, 'the COMMIT was applied and its reply dropped'
    assert res.status_code == 302
    # The approval and its audit row really were saved ...
    assert _saved(server) == {
        'state': [('active', 'active')],
        'audits': ['coterie_formation_submitted', 'coterie_formation_approved']}
    # ... so the user is not told "nothing was changed" or to retry blindly.
    flashed = _flashes(staff)
    assert any('Could not confirm' in m and 'check the audit log' in m for m in flashed)
    assert not any('nothing was changed' in m for m in flashed)
    assert not any('now active' in m for m in flashed), 'success is not claimed either'


def test_a_lost_commit_reply_on_a_player_route_is_reported_the_same_way(tmp_path, monkeypatch):
    server = FakeTurso(tmp_path / 'lost2.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    fiora.post(f'/coteries/{SLUG}/creation/allocate',
               data={'target_kind': 'chasse', 'dots': 2})
    dropped = _lose_the_commit_reply(monkeypatch)

    fiora.post(f'/coteries/{SLUG}/submit-for-review')

    assert dropped
    assert any('Could not confirm' in m for m in _flashes(fiora))
    assert not any('nothing was changed' in m for m in _flashes(fiora))


def test_the_shared_classifier_tells_a_lost_reply_from_a_plain_failure():
    from sqlalchemy.exc import OperationalError
    plain = OperationalError('stmt', {}, RuntimeError('plain'))
    lost = OperationalError('stmt', {}, turso_http.TursoUnavailableError('lost'))
    lost.orig.may_have_applied = True
    assert commit_may_have_applied(lost) is True
    assert commit_may_have_applied(plain) is False


# ---------------------------------------------------------------------------
# Repair round 1: the audit page links only real characters
# ---------------------------------------------------------------------------

def _audit_page_app():
    """The real audit blueprint and template, with the rest of the nav stubbed."""
    from app.blueprints import audit as audit_module
    from tests.test_coteries import _stub
    app = Flask(__name__, template_folder=_TEMPLATES_DIR, static_folder=_STATIC_DIR)
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
                      SQLALCHEMY_TRACK_MODIFICATIONS=False, SECRET_KEY='test',
                      WTF_CSRF_ENABLED=False, ALLOWED_DISCORD_IDS={STAFF_ID})
    db.init_app(app)
    CSRFProtect().init_app(app)
    app.register_blueprint(audit_module.bp, url_prefix='/audit')
    app.register_blueprint(coteries_module.bp, url_prefix='/coteries')   # nav links to it
    for bp in _STUBS:
        if bp.name == 'audit':
            continue
        if bp.name == 'roster':
            bp = _stub('roster', [('/roster/', 'list_characters'), ('/roster/blanks', 'blanks'),
                                  ('/roster/<name>', 'detail')])
        app.register_blueprint(bp)
    with app.app_context():
        db.create_all()
    return app


def test_the_audit_page_links_a_character_target_but_not_a_coterie_target(monkeypatch):
    from app.blueprints import audit as audit_module
    monkeypatch.setattr(audit_module, 'db_service', DBService())
    app = _audit_page_app()
    with app.app_context():
        db.session.add(DbCharacter(character_name='Fiora Vance', player_discord='111',
                                   active=True, status='active'))
        db.session.commit()
        service = DBService()
        service.log_action('Staff Tester', 'coterie_donation_approved', 'Fiora Vance',
                           'Haven donated to The Midnight Accord.')
        service.log_action('Staff Tester', 'coterie_formation_approved', NAME,
                           'Formation approved; coterie is active.')

    res = _client(app, STAFF_ID).get('/audit/')

    body = res.get_data(as_text=True)
    assert res.status_code == 200
    assert '/roster/Fiora%20Vance' in body or '/roster/Fiora Vance' in body
    assert f'/roster/{NAME}' not in body and '/roster/The%20Midnight%20Accord' not in body
    assert NAME in body, 'the coterie name is still shown, as plain text'


# ---------------------------------------------------------------------------
# Repair round 2: creation edits against submission and sign-off (P1)
# ---------------------------------------------------------------------------
#
# Submission validates the pool (every dot spent, nothing pending) and sign-off
# freezes it, but the routes that edit the pool (allocate, flaw, remove, an
# invitation answer, a member's pool advantage) checked 'forming' on an unlocked
# read and wrote later. Each case pauses one such request just before its first
# write, runs the other requests to completion, then lets it resume. The final
# state must be coherent: never an approved or submitted coterie with unspent dots,
# an allocation added after sign-off, or an allocation gone after sign-off.

from app.db import CoterieAdvantage, CoterieInvitation  # noqa: E402
from tests.test_coteries import _pool  # noqa: E402


def _advantages(app, coterie_id):
    with app.app_context():
        return sorted((a.name, a.dots, a.advantage_type)
                      for a in CoterieAdvantage.query.filter_by(coterie_id=coterie_id))


def _domain(app, coterie_id):
    with app.app_context():
        return db.session.get(Coterie, coterie_id).chasse


def _spend_and_submit(app):
    """What another member does while the paused request waits: spend the pool, submit."""
    leader = _client(app, '111')
    leader.post(f'/coteries/{SLUG}/creation/allocate',
                data={'target_kind': 'chasse', 'dots': 2})
    leader.post(f'/coteries/{SLUG}/submit-for-review')


def _approve(app):
    _client(app, STAFF_ID).post(f'/coteries/{SLUG}/approve-formation')


def test_an_allocation_cannot_land_after_sign_off(make_app):
    app = make_app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    late = _client(app, '111')
    stop = _before_the_first_write(app, lambda: (_spend_and_submit(app), _approve(app)))

    late.post(f'/coteries/{SLUG}/creation/allocate',
              data={'target_kind': 'background', 'target_name': 'Haven', 'dots': 2})
    stop()

    assert _state(app, coterie_id) == ('active', 'active', None)
    assert _advantages(app, coterie_id) == [], 'no unreviewed background after approval'
    assert _domain(app, coterie_id) == 2
    assert _pool(app, coterie_id) == 0
    assert any('not in the formation phase' in m for m in _flashes(late))


def test_an_allocation_cannot_overspend_a_pool_a_submission_just_counted(make_app):
    app = make_app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    late = _client(app, '111')
    stop = _before_the_first_write(app, lambda: _spend_and_submit(app))

    late.post(f'/coteries/{SLUG}/creation/allocate',
              data={'target_kind': 'background', 'target_name': 'Haven', 'dots': 2})
    stop()

    assert _state(app, coterie_id)[0] == 'submitted'
    assert _advantages(app, coterie_id) == []
    assert _domain(app, coterie_id) == 2
    assert _pool(app, coterie_id) == 0


def test_a_removal_cannot_slip_between_submission_validating_and_submitting(make_app):
    app = make_app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    fiora.post(f'/coteries/{SLUG}/creation/allocate',
               data={'target_kind': 'background', 'target_name': 'Haven', 'dots': 2})
    with app.app_context():
        haven_id = CoterieAdvantage.query.filter_by(coterie_id=coterie_id).one().id
    remover = _client(app, '111')
    stop = _before_the_first_write(
        app, lambda: remover.post(f'/coteries/{SLUG}/creation/remove/{haven_id}'))

    fiora.post(f'/coteries/{SLUG}/submit-for-review')
    stop()

    # The removal returned the two dots, so the submission must be refused: it may
    # never leave a submitted coterie with zero allocations and two unspent dots.
    assert _state(app, coterie_id)[0] == 'forming'
    assert _advantages(app, coterie_id) == []
    assert _pool(app, coterie_id) == 2
    assert any('Allocate your creation dots' in m for m in _flashes(fiora))
    assert _rows(app, 'coterie_formation_submitted') == []


def test_a_flaw_cannot_land_after_sign_off(make_app):
    app = make_app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    late = _client(app, '111')
    stop = _before_the_first_write(app, lambda: (_spend_and_submit(app), _approve(app)))

    late.post(f'/coteries/{SLUG}/creation/flaw', data={'flaw_name': 'Adversary', 'dots': 1})
    stop()

    assert _state(app, coterie_id) == ('active', 'active', None)
    assert _advantages(app, coterie_id) == [], 'no flaw added after approval'
    assert _pool(app, coterie_id) == 0, 'and no bonus dot credited to the signed-off pool'
    assert any('not in the formation phase' in m for m in _flashes(late))


def test_a_removal_cannot_land_after_sign_off(make_app):
    app = make_app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    fiora.post(f'/coteries/{SLUG}/creation/allocate',
               data={'target_kind': 'background', 'target_name': 'Haven', 'dots': 2})
    with app.app_context():
        haven_id = CoterieAdvantage.query.filter_by(coterie_id=coterie_id).one().id
    remover = _client(app, '111')

    def submit_and_approve():
        _client(app, '111').post(f'/coteries/{SLUG}/submit-for-review')
        _approve(app)
    stop = _before_the_first_write(app, submit_and_approve)

    remover.post(f'/coteries/{SLUG}/creation/remove/{haven_id}')
    stop()

    assert _state(app, coterie_id) == ('active', 'active', None)
    assert _advantages(app, coterie_id) == [('Haven', 2, 'background')], \
        'the approved allocation is still there'
    assert _pool(app, coterie_id) == 0, 'not an approved coterie with two unspent dots'
    assert any('after sign-off' in m for m in _flashes(remover))


def test_an_invitation_answered_after_submission_adds_no_dots(make_app):
    app = make_app()
    with app.app_context():
        db.session.add(DbCharacter(character_name='Kira', player_discord='222',
                                   active=True, status='active'))
        db.session.add(DbCharacter(character_name='Fiora', player_discord='111',
                                   active=True, status='active'))
        db.session.commit()
        kira_id = DbCharacter.query.filter_by(character_name='Kira').one().id
    fiora, kira = _client(app, '111'), _client(app, '222')
    fiora.post('/coteries/propose', data={'name': 'Lamplighters', 'invite_ids': [kira_id]})
    with app.app_context():
        invite_id = CoterieInvitation.query.one().id
        coterie_id = Coterie.query.one().id
    fiora.post('/coteries/lamplighters/creation/allocate',
               data={'target_kind': 'chasse', 'dots': 2})

    def withdraw_and_submit():
        fiora.post(f'/coteries/lamplighters/invite/{invite_id}/revoke')
        fiora.post('/coteries/lamplighters/submit-for-review')
    stop = _before_the_first_write(app, withdraw_and_submit)

    kira.post(f'/coteries/lamplighters/invite/{invite_id}/accept')
    stop()

    assert _state(app, coterie_id)[0] == 'submitted'
    with app.app_context():
        assert [m.character.character_name for m in Coterie.query.one().members] == ['Fiora']
        assert CoterieInvitation.query.one().status == 'revoked'
    assert _pool(app, coterie_id) == 0, 'no two unspent dots added to a counted pool'


def test_a_members_pool_advantage_cannot_spend_dots_a_submission_counted(make_app):
    app = make_app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    late = _client(app, '111')
    stop = _before_the_first_write(app, lambda: _spend_and_submit(app))

    late.post(f'/coteries/{SLUG}/advantages',
              data={'name': 'Contacts', 'dots': 2, 'advantage_type': 'background'})
    stop()

    assert _state(app, coterie_id)[0] == 'submitted'
    assert _advantages(app, coterie_id) == [], 'the pool was already empty'
    assert _pool(app, coterie_id) == 0
    assert any('free dot(s) remaining' in m for m in _flashes(late))


# ---------------------------------------------------------------------------
# Repair round 3: the reserved marker, invitation answers, member removal
# ---------------------------------------------------------------------------

_MARKER = '__creation__'


def _forming_with_member(app):
    return _forming_coterie(app, [('Fiora', '111')])


@pytest.mark.parametrize('field, value', [
    ('notes', _MARKER), ('notes', f'see {_MARKER} here'), ('name', f'Boon {_MARKER}')])
def test_the_formation_marker_cannot_be_written_through_the_generic_advantages_route(field, value):
    """notes == the marker made a five-dot 'flaw' count as a creation flaw, past the
    four-dot formation limit and without the formation path's checks."""
    app = _app()
    coterie_id = _forming_with_member(app)
    fiora = _client(app, '111')
    data = {'name': 'Adversary', 'dots': 5, 'advantage_type': 'flaw', 'notes': 'x'}
    data[field] = value

    fiora.post(f'/coteries/{SLUG}/advantages', data=data)

    assert _advantages(app, coterie_id) == []
    assert any('reserved' in m for m in _flashes(fiora))
    with app.app_context():
        from app.blueprints.coteries import _creation_budget
        assert _creation_budget(db.session.get(Coterie, coterie_id))['bonus'] == 0


def test_a_marker_tagged_flaw_cannot_be_added_after_sign_off():
    app = _app()
    coterie_id = _submitted(app)
    _approve(app)
    fiora = _client(app, '111')

    fiora.post(f'/coteries/{SLUG}/advantages',
               data={'name': 'Adversary', 'dots': 5, 'advantage_type': 'flaw', 'notes': _MARKER})

    assert _advantages(app, coterie_id) == []
    assert _state(app, coterie_id) == ('active', 'active', None)


def test_ordinary_notes_on_a_pool_advantage_still_work():
    app = _app()
    coterie_id = _forming_with_member(app)

    _client(app, '111').post(f'/coteries/{SLUG}/advantages', data={
        'name': 'Scar', 'dots': 1, 'advantage_type': 'flaw', 'notes': 'a perfectly ordinary note'})

    assert _advantages(app, coterie_id) == [('Scar', 1, 'flaw')]


def test_staff_flaw_notes_on_a_donation_cannot_carry_the_marker():
    app = _app()
    coterie_id, bg_id = _pending_donation(app)

    _client(app, STAFF_ID).post(f'/coteries/{SLUG}/donate/{bg_id}/approve',
                                data={'flaw_notes': _MARKER})

    assert _donation(app, bg_id) == (None, coterie_id), 'still pending'
    assert _advantages(app, coterie_id) == []
    assert _rows(app, 'coterie_donation_approved') == []


# -- invitation answers ----------------------------------------------------

def _characters(app, *rows):
    ids = {}
    with app.app_context():
        for name, discord in rows:
            db.session.add(DbCharacter(character_name=name, player_discord=discord,
                                       active=True, status='active'))
        db.session.commit()
        for name, _ in rows:
            ids[name] = DbCharacter.query.filter_by(character_name=name).one().id
    return ids


def _invite_ids(app):
    with app.app_context():
        return {i.character.character_name: i.id
                for i in CoterieInvitation.query.order_by(CoterieInvitation.id)}


def _members(app):
    with app.app_context():
        return sorted((m.coterie.slug, m.character.character_name)
                      for m in CoterieMember.query.all())


def test_two_of_one_players_characters_cannot_both_join_at_once(make_app):
    app = make_app()
    ids = _characters(app, ('Fiora', '111'), ('Kira', '222'), ('Nadia', '222'))
    _client(app, '111').post('/coteries/propose', data={
        'name': 'Lamplighters', 'invite_ids': [ids['Kira'], ids['Nadia']]})
    invites = _invite_ids(app)
    one, two = _client(app, '222'), _client(app, '222')
    stop = _before_the_first_write(
        app, lambda: two.post(f"/coteries/lamplighters/invite/{invites['Nadia']}/accept"))

    one.post(f"/coteries/lamplighters/invite/{invites['Kira']}/accept")
    stop()

    members = _members(app)
    assert len(members) == 2, 'Fiora plus exactly one of the two characters'
    with app.app_context():
        coterie = Coterie.query.one()
        assert sum(m.free_dots_remaining for m in coterie.members) == 4, \
            'two members, not three, so no stranded two dots'
    assert any('already your character' in m for m in _flashes(one))


def test_one_character_cannot_join_two_coteries_at_once(make_app):
    app = make_app()
    ids = _characters(app, ('Fiora', '111'), ('Marcus', '333'), ('Kira', '222'))
    _client(app, '111').post('/coteries/propose', data={
        'name': 'Lamplighters', 'invite_ids': [ids['Kira']]})
    _client(app, '333').post('/coteries/propose', data={
        'name': 'Night Court', 'invite_ids': [ids['Kira']]})
    with app.app_context():
        invites = {i.coterie.slug: i.id for i in CoterieInvitation.query.all()}
    one, two = _client(app, '222'), _client(app, '222')
    stop = _before_the_first_write(
        app, lambda: two.post(f"/coteries/night-court/invite/{invites['night-court']}/accept"))

    one.post(f"/coteries/lamplighters/invite/{invites['lamplighters']}/accept")
    stop()

    with app.app_context():
        assert CoterieMember.query.filter(
            CoterieMember.roster_character_id == ids['Kira']).count() == 1
    assert any('already in a coterie' in m for m in _flashes(one))


@pytest.mark.parametrize('route', ['revoke', 'decline'])
def test_withdrawing_or_declining_cannot_overwrite_an_accepted_invitation(make_app, route):
    app = make_app()
    ids = _characters(app, ('Fiora', '111'), ('Kira', '222'))
    fiora, kira = _client(app, '111'), _client(app, '222')
    fiora.post('/coteries/propose', data={'name': 'Lamplighters', 'invite_ids': [ids['Kira']]})
    invite_id = _invite_ids(app)['Kira']
    actor = fiora if route == 'revoke' else _client(app, '222')
    stop = _before_the_first_write(
        app, lambda: kira.post(f'/coteries/lamplighters/invite/{invite_id}/accept'))

    actor.post(f'/coteries/lamplighters/invite/{invite_id}/{route}')
    stop()

    with app.app_context():
        assert db.session.get(CoterieInvitation, invite_id).status == 'accepted'
    assert ('lamplighters', 'Kira') in _members(app)
    assert any('already been answered' in m for m in _flashes(actor))


# -- the acting member is removed between the check and the lock ---------------

@pytest.mark.parametrize('route, data', [
    ('creation/allocate', {'target_kind': 'chasse', 'dots': 1}),
    ('creation/flaw', {'flaw_name': 'Adversary', 'dots': 1}),
    ('submit-for-review', {}),
])
def test_a_member_removed_by_staff_mid_request_is_refused_not_an_error(make_app, route, data):
    app = make_app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    with app.app_context():
        marcus_member = CoterieMember.query.join(DbCharacter).filter(
            DbCharacter.character_name == 'Marcus').one().id
    marcus = _client(app, '222')
    stop = _before_the_first_write(
        app, lambda: _client(app, STAFF_ID).post(
            f'/coteries/{SLUG}/members/{marcus_member}/remove'))

    res = marcus.post(f'/coteries/{SLUG}/{route}', data=data)   # raised before the fix
    stop()

    assert res.status_code == 302
    assert any('no longer a member' in m for m in _flashes(marcus))
    assert _state(app, coterie_id)[0] == 'forming'


# ---------------------------------------------------------------------------
# Repair round 4: proposing, the rating guards, and two refusals that raised
# ---------------------------------------------------------------------------

def _coteries(app):
    with app.app_context():
        return sorted(c.name for c in Coterie.query.all())


def test_one_character_cannot_propose_two_coteries_at_once(make_app):
    app = make_app()
    _characters(app, ('Fiora', '111'))
    one, two = _client(app, '111'), _client(app, '111')
    stop = _before_the_first_write(
        app, lambda: two.post('/coteries/propose', data={'name': 'Beta'}))

    one.post('/coteries/propose', data={'name': 'Alpha'})
    stop()

    assert _coteries(app) == ['Beta'], 'the second proposal got there first; Alpha was refused'
    assert [m[1] for m in _members(app)] == ['Fiora'], 'one membership, not two'
    assert [r[2] for r in _rows(app, 'coterie_proposed')] == ['Beta'], 'no audit row for the loser'
    assert any('already in a coterie' in m for m in _flashes(one))


def test_a_character_cannot_propose_while_an_invitation_to_another_is_accepted(make_app):
    app = make_app()
    ids = _characters(app, ('Fiora', '111'), ('Marcus', '333'))
    proposing = _client(app, '111')

    def invited_and_accepted_elsewhere():
        _client(app, '333').post('/coteries/propose', data={
            'name': 'Theirs', 'invite_ids': [ids['Fiora']]})
        with app.app_context():
            invite_id = CoterieInvitation.query.one().id
        _client(app, '111').post(f'/coteries/theirs/invite/{invite_id}/accept')
    stop = _before_the_first_write(app, invited_and_accepted_elsewhere)

    proposing.post('/coteries/propose', data={'name': 'Mine'})
    stop()

    assert _coteries(app) == ['Theirs']
    assert _members(app) == [('theirs', 'Fiora'), ('theirs', 'Marcus')]
    assert [r[2] for r in _rows(app, 'coterie_proposed')] == ['Theirs']


@pytest.mark.parametrize('dots', ['0', '-3', '-1', 'abc', '1.5', '5', '99999999999999999999', '²', 'True', ' '])
def test_a_creation_flaw_needs_a_rating_from_one_to_the_maximum(dots):
    app = _app()
    coterie_id = _forming_with_member(app)
    fiora = _client(app, '111')

    fiora.post(f'/coteries/{SLUG}/creation/flaw', data={'flaw_name': 'Adversary', 'dots': dots})

    assert _advantages(app, coterie_id) == []
    assert _pool(app, coterie_id) == 2, 'the pool is unchanged'
    assert any('A flaw is 1 to 4 dots' in m for m in _flashes(fiora))


@pytest.mark.parametrize('dots', ['0', '-2', 'abc', '1.5', '999999999999999999999999', '²', 'True'])
def test_a_creation_allocation_needs_a_whole_number_of_dots(dots):
    app = _app()
    coterie_id = _forming_with_member(app)

    _client(app, '111').post(f'/coteries/{SLUG}/creation/allocate',
                             data={'target_kind': 'chasse', 'dots': dots})

    assert _domain(app, coterie_id) == 0
    assert _pool(app, coterie_id) == 2


@pytest.mark.parametrize('kind', ['flaw', 'background'])
@pytest.mark.parametrize('dots', ['0', '-1', 'abc', '1.5', '6', '99999999999999999999', '²', 'True'])
def test_a_pool_advantage_needs_a_rating_from_one_to_five(kind, dots):
    app = _app()
    coterie_id = _forming_with_member(app)
    fiora = _client(app, '111')

    res = fiora.post(f'/coteries/{SLUG}/advantages',
                     data={'name': 'Thing', 'dots': dots, 'advantage_type': kind})

    assert res.status_code == 302
    assert _advantages(app, coterie_id) == []
    assert _pool(app, coterie_id) == 2
    assert any('whole number from 1 to 5' in m for m in _flashes(fiora))


def test_a_valid_rating_is_still_accepted_on_each_route():
    app = _app()
    coterie_id = _forming_with_member(app)
    fiora = _client(app, '111')

    fiora.post(f'/coteries/{SLUG}/creation/flaw', data={'flaw_name': 'Adversary', 'dots': '4'})
    fiora.post(f'/coteries/{SLUG}/creation/allocate', data={'target_kind': 'chasse', 'dots': '3'})
    fiora.post(f'/coteries/{SLUG}/advantages',
               data={'name': 'Contacts', 'dots': '2', 'advantage_type': 'background'})

    assert _advantages(app, coterie_id) == [('Adversary', 4, 'flaw'), ('Contacts', 2, 'background')]
    assert _domain(app, coterie_id) == 3


def test_a_member_removed_by_staff_before_a_pool_spend_is_refused_not_an_error(make_app):
    app = make_app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    with app.app_context():
        marcus_member = CoterieMember.query.join(DbCharacter).filter(
            DbCharacter.character_name == 'Marcus').one().id
    marcus = _client(app, '222')
    stop = _before_the_first_write(
        app, lambda: _client(app, STAFF_ID).post(
            f'/coteries/{SLUG}/members/{marcus_member}/remove'))

    res = marcus.post(f'/coteries/{SLUG}/advantages',
                      data={'name': 'Contacts', 'dots': '1', 'advantage_type': 'background'})
    stop()

    assert res.status_code == 302
    assert any('no longer a member' in m for m in _flashes(marcus))
    assert _advantages(app, coterie_id) == []


def test_answering_an_invitation_to_a_coterie_staff_deleted_is_refused_not_an_error(make_app):
    app = make_app()
    ids = _characters(app, ('Fiora', '111'), ('Kira', '222'))
    _client(app, '111').post('/coteries/propose', data={
        'name': 'Lamplighters', 'invite_ids': [ids['Kira']]})
    invite_id = _invite_ids(app)['Kira']
    kira = _client(app, '222')
    stop = _before_the_first_write(
        app, lambda: _client(app, STAFF_ID).post('/coteries/lamplighters/delete'))

    res = kira.post(f'/coteries/lamplighters/invite/{invite_id}/accept')   # raised before
    stop()

    assert res.status_code == 302
    assert any('no longer' in m for m in _flashes(kira))
    assert _coteries(app) == []
    assert _members(app) == []


# ---------------------------------------------------------------------------
# Repair round 5: oversized ratings, and a character retired or handed over
# between a route's unlocked check and its write lock
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('dots', [str(10 ** 30), str(2 ** 63), str(2 ** 63 - 1), '9' * 19,
                                  '9' * 4301, '9' * 20000])
@pytest.mark.parametrize('route, data', [
    ('creation/allocate', {'target_kind': 'chasse'}),
    ('creation/flaw', {'flaw_name': 'Adversary'}),
    ('advantages', {'name': 'Contacts', 'advantage_type': 'background'}),
    ('advantages', {'name': 'Rival', 'advantage_type': 'flaw'}),
])
def test_an_oversized_rating_is_refused_plainly_not_with_an_error(route, data, dots):
    """int() raises on more than 4300 digits, and a huge integer is not a rating."""
    app = _app()
    coterie_id = _forming_with_member(app)
    fiora = _client(app, '111')

    res = fiora.post(f'/coteries/{SLUG}/{route}', data={**data, 'dots': dots})

    assert res.status_code == 302
    assert _advantages(app, coterie_id) == []
    assert _domain(app, coterie_id) == 0
    assert _pool(app, coterie_id) == 2


def _retire(app, name):
    def act():
        with app.app_context():
            DbCharacter.query.filter_by(character_name=name).one().active = False
            db.session.commit()
    return act


def _hand_over(app, name, new_owner='999'):
    def act():
        with app.app_context():
            DbCharacter.query.filter_by(character_name=name).one().player_discord = new_owner
            db.session.commit()
    return act


def _everything(app, coterie_id):
    return (_state(app, coterie_id), _advantages(app, coterie_id), _pool(app, coterie_id),
            _domain(app, coterie_id), len(_rows(app)))


_CHANGES = [('retired', _retire), ('handed over', _hand_over)]


@pytest.mark.parametrize('change', [c[0] for c in _CHANGES])
@pytest.mark.parametrize('route', ['allocate', 'flaw', 'advantage', 'remove', 'submit'])
def test_a_character_retired_or_handed_over_before_the_lock_cannot_act(make_app, route, change):
    app = make_app()
    coterie_id = _forming_with_member(app)
    fiora = _client(app, '111')
    if route == 'submit':
        fiora.post(f'/coteries/{SLUG}/creation/allocate',
                   data={'target_kind': 'chasse', 'dots': '2'})
    if route == 'remove':
        fiora.post(f'/coteries/{SLUG}/creation/allocate',
                   data={'target_kind': 'background', 'target_name': 'Contacts', 'dots': '1'})
    before = _everything(app, coterie_id)
    with app.app_context():
        adv = CoterieAdvantage.query.first()
        adv_id = adv.id if adv else 0
    request = {
        'allocate': (f'/coteries/{SLUG}/creation/allocate', {'target_kind': 'chasse', 'dots': '1'}),
        'flaw': (f'/coteries/{SLUG}/creation/flaw', {'flaw_name': 'Adversary', 'dots': '1'}),
        'advantage': (f'/coteries/{SLUG}/advantages',
                      {'name': 'Contacts', 'dots': '1', 'advantage_type': 'background'}),
        'remove': (f'/coteries/{SLUG}/creation/remove/{adv_id}', {}),
        'submit': (f'/coteries/{SLUG}/submit-for-review', {}),
    }[route]
    stop = _before_the_first_write(app, dict(_CHANGES)[change](app, 'Fiora'))

    res = fiora.post(request[0], data=request[1])
    stop()

    assert res.status_code == 302
    assert any('no longer active or no longer yours' in m for m in _flashes(fiora))
    assert _everything(app, coterie_id) == before, 'nothing written, no audit row'


@pytest.mark.parametrize('change', [c[0] for c in _CHANGES])
def test_a_character_changed_before_the_lock_cannot_propose(make_app, change):
    app = make_app()
    _characters(app, ('Fiora', '111'))
    fiora = _client(app, '111')
    stop = _before_the_first_write(app, dict(_CHANGES)[change](app, 'Fiora'))

    fiora.post('/coteries/propose', data={'name': 'Alpha'})
    stop()

    assert _coteries(app) == []
    assert _members(app) == []
    assert _rows(app, 'coterie_proposed') == []
    assert any('is no longer active' in m for m in _flashes(fiora))


@pytest.mark.parametrize('change', [c[0] for c in _CHANGES])
@pytest.mark.parametrize('answer', ['accept', 'decline'])
def test_a_character_changed_before_the_lock_cannot_answer_an_invitation(make_app, change, answer):
    app = make_app()
    ids = _characters(app, ('Fiora', '111'), ('Kira', '222'))
    _client(app, '111').post('/coteries/propose', data={
        'name': 'Lamplighters', 'invite_ids': [ids['Kira']]})
    invite_id = _invite_ids(app)['Kira']
    kira = _client(app, '222')
    stop = _before_the_first_write(app, dict(_CHANGES)[change](app, 'Kira'))

    res = kira.post(f'/coteries/lamplighters/invite/{invite_id}/{answer}')
    stop()

    assert res.status_code == 302
    assert _members(app) == [('lamplighters', 'Fiora')]
    with app.app_context():
        assert CoterieInvitation.query.one().status == 'pending'


@pytest.mark.parametrize('change', [c[0] for c in _CHANGES])
def test_a_member_changed_before_the_lock_cannot_withdraw_an_invitation(make_app, change):
    app = make_app()
    ids = _characters(app, ('Fiora', '111'), ('Kira', '222'))
    fiora = _client(app, '111')
    fiora.post('/coteries/propose', data={'name': 'Lamplighters', 'invite_ids': [ids['Kira']]})
    invite_id = _invite_ids(app)['Kira']
    stop = _before_the_first_write(app, dict(_CHANGES)[change](app, 'Fiora'))

    fiora.post(f'/coteries/lamplighters/invite/{invite_id}/revoke')
    stop()

    with app.app_context():
        assert CoterieInvitation.query.one().status == 'pending'
