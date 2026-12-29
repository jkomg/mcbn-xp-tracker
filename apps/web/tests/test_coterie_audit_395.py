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

def _pending_donation(app):
    """Fiora's 3-dot Haven, offered to the coterie through the player route."""
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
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
    """They target a character name, so rename_character must move them; the
    coterie-keyed entries target a coterie name and must stay put."""
    app = _app()
    _, bg_id = _pending_donation(app)
    staff = _client(app, STAFF_ID)
    staff.post(f'/coteries/{SLUG}/donate/{bg_id}/approve')
    staff.post(f'/coteries/{SLUG}/delete')
    before = {r[0]: r[2] for r in _rows(app)}
    assert before == {'coterie_donation_approved': 'Fiora', 'coterie_deleted': NAME}

    with app.app_context():
        DBService().rename_character('Fiora', 'Fiora Vance')

    assert {r[0]: r[2] for r in _rows(app)} == {
        'coterie_donation_approved': 'Fiora Vance', 'coterie_deleted': NAME}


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
