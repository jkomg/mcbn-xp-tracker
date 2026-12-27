"""Approving a spend is one commit: status, sheet patch and audit row together (#577).

Before, the status change was committed first and the sheet patch and audit entry
followed in separate commits, so a crash between them left the request Approved
(XP is derived from approved spend rows, so it was charged) with no patch. Now
a failure anywhere before the single commit leaves the request Pending, charges
nothing, leaves the sheet alone and writes no audit row or Sheets-mirror call.

Driven through the real routes (player submit, staff approve / bulk-approve);
failures are injected with monkeypatch at the seams the issue names: just before
the patch, inside it (after it has changed the draft), at the audit row. One test
runs on the fake Turso transport (tests/fake_turso.py, #587) to show that a
failure after the first write saves nothing on that adapter.
"""
import json
import os
from unittest.mock import MagicMock

import pytest
from flask import Blueprint, Flask
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import select
from sqlalchemy.pool import NullPool

import app as app_module
from app import cc_ingrained_powers as ingrained
from app import character_sheet
from app.blueprints import player as player_module
from app.blueprints import spends as spends_module
from app.db import (CharacterDraft, DbAuditLog, DbCharacter, DbSpendRequest, WikiPage, db)
from app.db_service import DBService
from tests.fake_turso import FakeTurso

_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')
_STATIC_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'static')

NAME = 'Iron Ivan'
_POWERS = [
    {'discipline': 'dominate', 'name': 'Compel', 'level': 1},
    {'discipline': 'dominate', 'name': 'Rationalize', 'level': 3},
]

_fake_dashboard_bp = Blueprint('dashboard', __name__)


@_fake_dashboard_bp.route('/login')
def login():
    return 'login', 200


@_fake_dashboard_bp.route('/')
def index():
    return 'home', 200


@pytest.fixture(autouse=True)
def _catalogue(tmp_path, monkeypatch):
    path = tmp_path / 'discipline-power-catalog.json'
    path.write_text(json.dumps(_POWERS), encoding='utf-8')
    monkeypatch.setattr(ingrained, '_CATALOG_JSON', str(path))
    ingrained._cached_catalog.cache_clear()
    yield
    ingrained._cached_catalog.cache_clear()


_MIRROR = []


@pytest.fixture()
def mirror():
    """A Sheets mirror whose calls are recorded (installed when the app is built)."""
    fake = MagicMock()
    _MIRROR[:] = [fake]
    yield fake
    _MIRROR.clear()


def _build_app(**config):
    app = Flask(__name__, template_folder=_TEMPLATES_DIR, static_folder=_STATIC_DIR)
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
                      SQLALCHEMY_TRACK_MODIFICATIONS=False, SECRET_KEY='test',
                      ALLOWED_DISCORD_IDS=set(), WTF_CSRF_ENABLED=False)
    app.config.update(config)
    db.init_app(app)
    CSRFProtect().init_app(app)
    service = DBService()
    app_module.db_service = service
    player_module.db_service = service
    player_module.sheets_sync = None
    spends_module.db_service = service
    spends_module.sheets_sync = _MIRROR[0] if _MIRROR else None
    app.register_blueprint(player_module.bp, url_prefix='/player')
    app.register_blueprint(spends_module.bp, url_prefix='/spends')
    app.register_blueprint(_fake_dashboard_bp)
    app.url_build_error_handlers.append(lambda error, endpoint, values: '#')
    with app.app_context():
        db.create_all()
    return app


def _app():
    return _build_app()


_SHEET = {
    'clan': 'Ventrue', 'skills': {'athletics': 1},
    'flaws': [{'name': 'Ingrained Discipline', 'level': 2, 'detail': 'Dominate'}],
    'disciplines': [{'name': f'Hold {i}', 'discipline': 'dominate', 'level': 1 + i // 2,
                     'summary': '', 'description': '', 'dicePool': '', 'rouseChecks': 0,
                     'amalgamPrerequisites': []} for i in range(4)],
}


def _seed(app, data=None, draft=True, wiki=False):
    with app.app_context():
        char = DbCharacter(character_name=NAME, player_discord='111', active=True, status='active',
                           creation_xp=100)
        db.session.add(char)
        db.session.flush()
        if draft:
            db.session.add(CharacterDraft(
                player_discord_id='111', character_name=NAME, status='approved',
                roster_character_id=char.id,
                character_data=json.dumps(_SHEET if data is None else data)))
        if wiki:
            db.session.add(WikiPage(slug='iron-ivan', title=NAME, category='characters',
                                    body_markdown='old'))
        db.session.commit()


def _client(app, **session):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess.update(session)
    return client


def _player(app):
    return _client(app, discord_id='111')


def _staff(app):
    return _client(app, authenticated=True, staff_user='Tester')


def _submit_skill(app):
    """A New Skill request (0→1, 3 XP), through the player's own form."""
    resp = _player(app).post(f'/player/{NAME}/spend', data={
        'spend_category': 'New Skill', 'trait_name': 'Firearms', 'justification': 'Range days',
        'current_dots': '0', 'new_dots': '1'}, follow_redirects=True)
    assert b'Spend request submitted' in resp.data


def _submit_ingrained(app, power='Compel', level='1'):
    resp = _player(app).post(f'/player/{NAME}/spend', data={
        'spend_category': 'Ingrained Discipline power', 'trait_name': 'Dominate',
        'power_name': power, 'justification': 'The book says so', 'current_dots': '0',
        'new_dots': level}, follow_redirects=True)
    assert b'Spend request submitted' in resp.data


def _approve(app, row_id=1, cost=3, **data):
    return _staff(app).post(f'/spends/{row_id}/approve',
                            data={'verified_cost': str(cost), **data}, follow_redirects=True)


def _state(app):
    """What a restarted process would find: every thing an approval writes."""
    with app.app_context():
        draft = CharacterDraft.query.filter_by(character_name=NAME).first()
        return {
            'statuses': [r.status for r in DbSpendRequest.query.order_by(DbSpendRequest.id)],
            'xp_spent': app_module.db_service.get_xp_totals(NAME)['total_spends'],
            'sheet': draft.character_data if draft else None,
            'audits': DbAuditLog.query.filter_by(action_type='approve_spend').count(),
        }


def _boom(*_a, **_k):
    raise RuntimeError('injected failure')


# ── Success: one commit ──────────────────────────────────────────────────────

def test_a_successful_approval_saves_status_sheet_and_audit_together(mirror):
    app = _app()
    _seed(app)
    _submit_skill(app)
    before = _state(app)
    assert before['statuses'] == ['Pending'] and before['xp_spent'] == 0

    resp = _approve(app)

    assert b'Approved Firearms spend' in resp.data
    after = _state(app)
    assert after['statuses'] == ['Approved'] and after['xp_spent'] == 3
    assert json.loads(after['sheet'])['skills'] == {'athletics': 1, 'firearms': 1}
    assert after['audits'] == 1
    mirror.sync_approve_spend.assert_called_once()
    mirror.sync_log_action.assert_called_once()


def test_the_whole_approval_is_a_single_commit(mirror, monkeypatch):
    app = _app()
    _seed(app)
    _submit_skill(app)
    commits = []
    real = db.session.commit

    def counting_commit():
        commits.append(None)
        return real()

    monkeypatch.setattr(db.session, 'commit', counting_commit)
    _approve(app)
    assert len(commits) == 1


# ── Failure: nothing is saved ────────────────────────────────────────────────

def _assert_nothing_approved(app, mirror, before):
    assert _state(app) == before
    assert before['statuses'] == ['Pending'] and before['xp_spent'] == 0 and before['audits'] == 0
    mirror.sync_approve_spend.assert_not_called()
    mirror.sync_log_action.assert_not_called()


def test_a_failure_just_before_the_patch_leaves_the_request_pending(mirror, monkeypatch):
    app = _app()
    _seed(app)
    _submit_skill(app)
    before = _state(app)
    monkeypatch.setattr(character_sheet, '_do_patch', _boom)

    resp = _approve(app)

    assert b'Not approved' in resp.data and b'no XP was charged' in resp.data
    _assert_nothing_approved(app, mirror, before)


def test_a_failure_inside_the_patch_after_it_changed_the_sheet_saves_nothing(mirror, monkeypatch):
    """The patch has already put the new JSON on the draft when the wiki update raises."""
    app = _app()
    _seed(app, wiki=True)
    _submit_skill(app)
    before = _state(app)
    monkeypatch.setattr(character_sheet, '_update_wiki_stats_section', _boom)

    resp = _approve(app)

    assert b'Not approved' in resp.data
    _assert_nothing_approved(app, mirror, before)
    with app.app_context():
        assert WikiPage.query.one().body_markdown == 'old'


def test_a_failure_writing_the_audit_row_undoes_the_status_and_the_patch(mirror, monkeypatch):
    app = _app()
    _seed(app)
    _submit_skill(app)
    before = _state(app)
    monkeypatch.setattr(app_module.db_service, 'stage_audit_row', _boom)

    _approve(app)

    _assert_nothing_approved(app, mirror, before)


def test_a_failure_of_the_commit_itself_saves_nothing(mirror, monkeypatch):
    app = _app()
    _seed(app)
    _submit_skill(app)
    before = _state(app)
    real = db.session.commit
    calls = []

    def failing_commit():
        calls.append(None)
        if len(calls) == 1:
            raise RuntimeError('commit refused')
        return real()

    monkeypatch.setattr(db.session, 'commit', failing_commit)
    _approve(app)
    monkeypatch.setattr(db.session, 'commit', real)

    _assert_nothing_approved(app, mirror, before)


def test_the_request_can_be_approved_again_after_an_aborted_approval(mirror, monkeypatch):
    app = _app()
    _seed(app)
    _submit_skill(app)
    with monkeypatch.context() as m:
        m.setattr(character_sheet, '_do_patch', _boom)
        _approve(app)
    assert _state(app)['statuses'] == ['Pending']

    assert b'Approved Firearms spend' in _approve(app).data
    assert _state(app)['statuses'] == ['Approved']


def test_bulk_approval_aborts_only_the_failing_request(mirror, monkeypatch):
    app = _app()
    _seed(app)
    _submit_skill(app)
    _submit_ingrained(app)
    real = character_sheet._do_patch

    def fail_for_the_skill(spend):
        if spend.spend_category == 'New Skill':
            raise RuntimeError('injected failure')
        return real(spend)

    monkeypatch.setattr(character_sheet, '_do_patch', fail_for_the_skill)
    resp = _staff(app).post('/spends/bulk-approve', data={'spend_ids': ['1', '2']},
                            follow_redirects=True)

    assert b'NOT approved' in resp.data and b'Iron Ivan / Firearms' in resp.data
    state = _state(app)
    assert state['statuses'] == ['Pending', 'Approved']
    assert state['xp_spent'] == 5 and state['audits'] == 1
    sheet = json.loads(state['sheet'])
    assert 'firearms' not in sheet['skills']
    assert [p['name'] for p in sheet['disciplines'] if p.get('source') == 'ingrained'] == ['Compel']
    mirror.sync_approve_spend.assert_called_once()


def test_bulk_approval_failure_charges_nothing(mirror, monkeypatch):
    app = _app()
    _seed(app)
    _submit_skill(app)
    before = _state(app)
    monkeypatch.setattr(character_sheet, '_do_patch', _boom)
    _staff(app).post('/spends/bulk-approve', data={'spend_ids': ['1']})
    _assert_nothing_approved(app, mirror, before)


# ── What stays the same ──────────────────────────────────────────────────────

def test_a_patch_that_finds_nothing_to_change_leaves_the_approval_standing(mirror):
    """No approved sheet to patch: XP is charged, the audit row is written, staff are warned."""
    app = _app()
    _seed(app, draft=False)
    _submit_skill(app)

    resp = _approve(app)

    assert b'Approved Firearms spend' in resp.data
    assert b'sheet' in resp.data.lower() and b'not' in resp.data.lower()
    state = _state(app)
    assert state['statuses'] == ['Approved'] and state['xp_spent'] == 3 and state['audits'] == 1
    mirror.sync_approve_spend.assert_called_once()


def test_bulk_approval_with_nothing_to_patch_still_approves_and_warns(mirror):
    app = _app()
    _seed(app, draft=False)
    _submit_skill(app)
    resp = _staff(app).post('/spends/bulk-approve', data={'spend_ids': ['1']}, follow_redirects=True)
    assert b'character sheet was not updated' in resp.data
    assert _state(app)['statuses'] == ['Approved']


def _race_rows(app, levels_and_names):
    """Rows as simultaneous submits leave them (the form refuses a fourth level)."""
    with app.app_context():
        for level, name in levels_and_names:
            db.session.add(DbSpendRequest(
                timestamp='20261226 12:00:00', character_name=NAME,
                spend_category='Ingrained Discipline power', trait_name='Dominate', power_name=name,
                current_dots=0, new_dots=level, xp_cost=level * 5, justification='x', status='Pending',
                verified_cost=0, reviewed_by='', review_date='', st_notes=''))
        db.session.commit()


def test_the_ingrained_race_is_still_decided_by_the_conditional_update(mirror, monkeypatch):
    """The route's own check has passed (stubbed) but another approval took the levels: the
    status-checked UPDATE refuses, so nothing of this approval is saved."""
    app = _app()
    _seed(app)
    _race_rows(app, [(3, 'Rationalize'), (1, 'Compel')])
    assert b'Approved' in _approve(app, row_id=1, cost=15).data
    before = _state(app)
    monkeypatch.setattr(spends_module, '_ingrained_blocker', lambda spend: None)
    mirror.reset_mock()

    resp = _approve(app, row_id=2, cost=5)

    assert b'past 3 levels' in resp.data
    assert _state(app) == before
    assert before['statuses'] == ['Approved', 'Pending'] and before['audits'] == 1
    mirror.sync_approve_spend.assert_not_called()
    mirror.sync_log_action.assert_not_called()


def test_a_failure_inside_an_ingrained_approval_saves_nothing(mirror, monkeypatch):
    app = _app()
    _seed(app)
    _submit_ingrained(app)
    before = _state(app)
    monkeypatch.setattr(character_sheet, '_do_patch', _boom)

    resp = _approve(app, cost=5)

    assert b'Not approved' in resp.data
    _assert_nothing_approved(app, mirror, before)


def test_an_ingrained_approval_commits_status_power_and_audit_together(mirror):
    app = _app()
    _seed(app)
    _submit_ingrained(app)
    _approve(app, cost=5)
    state = _state(app)
    assert state['statuses'] == ['Approved'] and state['xp_spent'] == 5 and state['audits'] == 1
    sheet = json.loads(state['sheet'])
    assert [p['name'] for p in sheet['disciplines'] if p.get('source') == 'ingrained'] == ['Compel']


# ── The Turso adapter ────────────────────────────────────────────────────────

def _turso_app(server):
    return _build_app(SQLALCHEMY_DATABASE_URI='sqlite+pysqlite:///:memory:',
                      SQLALCHEMY_ENGINE_OPTIONS={'creator': server.connect, 'poolclass': NullPool})


def _committed(server):
    """What is saved on the fake server, read on a connection of its own."""
    conn = server.sqlite()
    return {
        'statuses': [r[0] for r in conn.execute('SELECT status FROM spend_requests ORDER BY id')],
        'audits': conn.execute(
            "SELECT count(*) FROM audit_log WHERE action_type = 'approve_spend'").fetchone()[0],
        'sheet': conn.execute('SELECT character_data FROM character_drafts').fetchone()[0],
    }


def test_on_turso_a_failure_after_the_first_write_leaves_nothing_saved(tmp_path, monkeypatch, mirror):
    server = FakeTurso(tmp_path / 'turso.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _seed(app, wiki=True)
    _submit_skill(app)
    before = _committed(server)
    assert before['statuses'] == ['Pending'] and before['audits'] == 0
    monkeypatch.setattr(character_sheet, '_update_wiki_stats_section', _boom)
    server.calls.clear()

    resp = _approve(app)

    assert b'Not approved' in resp.data
    sent = server.sql_sent()
    assert any(sql.startswith('UPDATE spend_requests') for sql in sent), 'the status write did happen'
    assert _committed(server) == before
    assert server.open_streams == 0
    mirror.sync_approve_spend.assert_not_called()


def test_on_turso_the_approval_is_saved_together_on_success(tmp_path, monkeypatch, mirror):
    server = FakeTurso(tmp_path / 'turso.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _seed(app)
    _submit_skill(app)

    _approve(app)

    saved = _committed(server)
    assert saved['statuses'] == ['Approved'] and saved['audits'] == 1
    assert json.loads(saved['sheet'])['skills']['firearms'] == 1


# ── Repair round 1: what the code review reproduced ──────────────────────────
#
# Each of these interleaves a second request (its own app context and session, over the
# same fake Turso file) at the point the review paused: after the route's own prechecks,
# before the approval's first write.

import urllib.error  # noqa: E402

from sqlalchemy.exc import OperationalError  # noqa: E402

from app import turso_http  # noqa: E402


def _interleave_before_the_write(monkeypatch, action):
    """Run `action()` once, inside the route, just before the approval's own writes."""
    original = spends_module._approve_in_one_commit
    ran = []

    def interleaved(*args, **kwargs):
        if not ran:
            ran.append(True)
            action()
        return original(*args, **kwargs)

    monkeypatch.setattr(spends_module, '_approve_in_one_commit', interleaved)


def _submit_other_skill(app, trait='Medicine'):
    resp = _player(app).post(f'/player/{NAME}/spend', data={
        'spend_category': 'New Skill', 'trait_name': trait, 'justification': 'Study',
        'current_dots': '0', 'new_dots': '1'}, follow_redirects=True)
    assert b'Spend request submitted' in resp.data


def _set_creation_xp(app, xp):
    with app.app_context():
        DbCharacter.query.one().creation_xp = xp
        db.session.commit()


def test_a_commit_whose_reply_is_lost_is_not_reported_as_nothing_charged(tmp_path, monkeypatch, mirror):
    """COMMIT reached Turso, the answer did not come back: the approval IS saved."""
    server = FakeTurso(tmp_path / 'lost.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    app.config['PROPAGATE_EXCEPTIONS'] = False
    _seed(app)
    _submit_skill(app)
    delivered = server._urlopen
    dropped = []

    def lose_the_commit_reply(req, timeout=None):
        body = json.loads(req.data)
        response = delivered(req, timeout)
        if not dropped and any(r.get('stmt', {}).get('sql') == 'COMMIT' for r in body['requests']):
            dropped.append(True)
            raise ConnectionResetError('COMMIT applied but the response was lost')
        return response

    monkeypatch.setattr(turso_http.urllib.request, 'urlopen', lose_the_commit_reply)
    client = _staff(app)
    resp = client.post('/spends/1/approve', data={'verified_cost': '3'})

    assert dropped
    assert resp.status_code == 500, 'it must reach the app\'s error handler (alerting), not be hidden'
    assert _committed(server)['statuses'] == ['Approved'], 'the approval really was saved'
    with client.session_transaction() as sess:
        flashed = [msg for _cat, msg in sess.get('_flashes', [])]
    assert any('may have been saved' in m for m in flashed)
    assert not any('no XP was charged' in m or 'Nothing was charged' in m for m in flashed)
    mirror.sync_approve_spend.assert_not_called()
    mirror.sync_log_action.assert_not_called()


def test_the_commit_error_handler_classifies_a_may_have_applied_error():
    plain = OperationalError('stmt', {}, RuntimeError('plain'))
    lost = OperationalError('stmt', {}, turso_http.TursoUnavailableError('lost'))
    lost.orig.may_have_applied = True
    assert spends_module._commit_may_have_applied(lost) is True
    assert spends_module._commit_may_have_applied(plain) is False
    assert spends_module._commit_may_have_applied(ValueError('x')) is False
    assert urllib.error.URLError  # (module used by the adapter's classification)


def test_two_approvals_cannot_both_spend_the_same_xp(tmp_path, monkeypatch, mirror):
    server = FakeTurso(tmp_path / 'xp.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _seed(app)
    _submit_skill(app)
    _submit_other_skill(app)
    _set_creation_xp(app, 3)           # enough for one of the two, not both

    def other_staff_approves_the_second():
        with app.app_context():
            assert b'Approved Medicine spend' in _approve(app, row_id=2).data

    _interleave_before_the_write(monkeypatch, other_staff_approves_the_second)
    resp = _approve(app, row_id=1)

    assert b'no longer has enough XP' in resp.data
    state = _state(app)
    assert state['statuses'] == ['Pending', 'Approved']
    assert state['xp_spent'] == 3 and state['audits'] == 1
    assert 'firearms' not in json.loads(state['sheet'])['skills']
    with app.app_context():
        assert app_module.db_service.get_xp_totals(NAME)['available_xp'] == 0


def test_bulk_approval_also_rechecks_xp_under_the_write_lock(tmp_path, monkeypatch, mirror):
    server = FakeTurso(tmp_path / 'xpbulk.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _seed(app)
    _submit_skill(app)
    _submit_other_skill(app)
    _set_creation_xp(app, 3)

    def other_staff_approves_the_second():
        with app.app_context():
            _approve(app, row_id=2)

    _interleave_before_the_write(monkeypatch, other_staff_approves_the_second)
    resp = _staff(app).post('/spends/bulk-approve', data={'spend_ids': ['1']}, follow_redirects=True)

    assert b'no longer has enough XP' in resp.data
    state = _state(app)
    assert state['statuses'] == ['Pending', 'Approved'] and state['xp_spent'] == 3


def test_an_ingrained_approval_rechecks_xp_under_the_write_lock(tmp_path, monkeypatch, mirror):
    server = FakeTurso(tmp_path / 'xping.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _seed(app)
    _submit_skill(app)                 # 3 XP
    _submit_ingrained(app)             # 5 XP
    _set_creation_xp(app, 5)

    def other_staff_approves_the_skill():
        with app.app_context():
            _approve(app, row_id=1)

    _interleave_before_the_write(monkeypatch, other_staff_approves_the_skill)
    resp = _approve(app, row_id=2, cost=5)

    assert b'no longer has enough XP' in resp.data
    state = _state(app)
    assert state['statuses'] == ['Approved', 'Pending'] and state['xp_spent'] == 3 and state['audits'] == 1
    assert not [p for p in json.loads(state['sheet'])['disciplines'] if p.get('source') == 'ingrained']


def test_a_request_someone_else_just_approved_is_not_patched_or_logged_again(tmp_path, monkeypatch, mirror):
    """A stale second approval must not re-apply an old snapshot over a later raise."""
    server = FakeTurso(tmp_path / 'same.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _seed(app)
    _submit_skill(app)

    def approved_elsewhere_then_raised():
        with app.app_context():
            assert b'Approved Firearms spend' in _approve(app).data
            resp = _player(app).post(f'/player/{NAME}/spend', data={
                'spend_category': 'Skill', 'trait_name': 'Firearms', 'justification': 'More',
                'current_dots': '1', 'new_dots': '2'}, follow_redirects=True)
            assert b'Spend request submitted' in resp.data
            assert b'Approved Firearms spend' in _approve(app, row_id=2, cost=6).data
        mirror.reset_mock()           # only the stale request's own calls are counted

    _interleave_before_the_write(monkeypatch, approved_elsewhere_then_raised)
    resp = _approve(app, row_id=1)

    assert b'no longer pending' in resp.data
    state = _state(app)
    assert state['statuses'] == ['Approved', 'Approved']
    assert json.loads(state['sheet'])['skills']['firearms'] == 2, 'the later raise was not overwritten'
    assert state['xp_spent'] == 9 and state['audits'] == 2, 'no third audit row, no extra charge'
    mirror.sync_approve_spend.assert_not_called()


def test_approving_an_already_approved_request_directly_is_refused(mirror):
    app = _app()
    _seed(app)
    _submit_skill(app)
    _approve(app)
    with app.app_context():
        with pytest.raises(ValueError, match='no longer pending'):
            app_module.db_service.approve_spend(1, 3, 'Tester')


def test_a_purchase_whose_background_can_no_longer_be_claimed_is_not_approved(monkeypatch):
    """The donor is back in play after the route's prechecks: no transfer is possible."""
    from tests import test_coterie_orphaned_backgrounds as c

    app = c._spends_app()
    cid = c._coterie(app, [('Fiora', '111'), ('Kira', '222')], creation_xp=100)
    bg_id = c._donate(app, cid, 'Fiora')
    with app.app_context():
        DBService().set_character_status('Fiora', 'retired')
    c._client(app, '222').post(f'/coteries/midnight-accord/orphaned/{bg_id}/buy')

    def donor_returns():
        with app.app_context():
            DBService().set_character_status('Fiora', 'active')

    _interleave_before_the_write(monkeypatch, donor_returns)
    staff = c._client(app, c.STAFF_ID)
    staff.post('/spends/1/approve', data={'verified_cost': '9'})

    with staff.session_transaction() as sess:
        assert any('no longer unclaimed' in msg for _cat, msg in sess.get('_flashes', []))
    with app.app_context():
        assert c.DbSpendRequest.query.one().status == 'Pending'
        assert DBService().get_xp_totals('Kira')['total_spends'] == 0
        assert db.session.get(c.DbCharacterBackground, bg_id).character_name == 'Fiora'
        assert DbAuditLog.query.filter_by(action_type='approve_spend').count() == 0


def test_a_spend_with_no_purchased_background_may_claim_nothing(mirror):
    """claim_purchased_background returning None is fine when nothing was purchased."""
    app = _app()
    _seed(app)
    _submit_skill(app)
    assert b'Approved Firearms spend' in _approve(app).data


# ── Repair round 2: every precondition is re-run under the write lock ────────

def _submit_specialty(app):
    resp = _player(app).post(f'/player/{NAME}/spend', data={
        'spend_category': 'Skill Specialty', 'trait_name': 'Athletics', 'power_name': 'Running',
        'justification': 'Track', 'current_dots': '0', 'new_dots': '1'}, follow_redirects=True)
    assert b'Spend request submitted' in resp.data


@pytest.mark.parametrize('bulk', [False, True])
def test_two_requests_for_one_specialty_cannot_both_charge(tmp_path, monkeypatch, mirror, bulk):
    server = FakeTurso(tmp_path / 'spec.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _seed(app)
    _submit_specialty(app)
    _submit_specialty(app)

    def other_staff_approves_the_twin():
        with app.app_context():
            _approve(app, row_id=2)

    _interleave_before_the_write(monkeypatch, other_staff_approves_the_twin)
    if bulk:
        resp = _staff(app).post('/spends/bulk-approve', data={'spend_ids': ['1']}, follow_redirects=True)
    else:
        resp = _approve(app, row_id=1)

    assert b'specialty' in resp.data and b'already' in resp.data
    state = _state(app)
    assert state['statuses'] == ['Pending', 'Approved']
    assert state['xp_spent'] == 3 and state['audits'] == 1
    assert json.loads(state['sheet'])['skill_specialties'] == {'athletics': ['Running']}


def test_a_background_re_rated_after_the_prechecks_is_not_transferred_at_the_old_price(monkeypatch):
    from tests import test_coterie_orphaned_backgrounds as c

    app = c._spends_app()
    cid = c._coterie(app, [('Fiora', '111'), ('Kira', '222')], creation_xp=100)
    bg_id = c._donate(app, cid, 'Fiora')               # Haven, 3 dots
    with app.app_context():
        DBService().set_character_status('Fiora', 'retired')
    c._client(app, '222').post(f'/coteries/midnight-accord/orphaned/{bg_id}/buy')

    def staff_re_rate_it():
        with app.app_context():
            DBService().set_character_background('Fiora', 'Haven', 1, 'Staff')

    _interleave_before_the_write(monkeypatch, staff_re_rate_it)
    staff = c._client(app, c.STAFF_ID)
    staff.post('/spends/1/approve', data={'verified_cost': '9'})

    with staff.session_transaction() as sess:
        assert any('now rated 1 dot' in msg for _cat, msg in sess.get('_flashes', []))
    with app.app_context():
        assert c.DbSpendRequest.query.one().status == 'Pending'
        assert DBService().get_xp_totals('Kira')['total_spends'] == 0
        assert db.session.get(c.DbCharacterBackground, bg_id).character_name == 'Fiora'
        assert DbAuditLog.query.filter_by(action_type='approve_spend').count() == 0


def _remove_the_flaw(app):
    with app.app_context():
        draft = CharacterDraft.query.filter_by(character_name=NAME).one()
        data = json.loads(draft.character_data)
        data['flaws'] = []
        draft.character_data = json.dumps(data)
        db.session.commit()


def _reverse_the_parent(app):
    with app.app_context():
        assert _staff(app).post('/spends/1/reverse', data={'notes': 'x'}).status_code == 302


def _child_of_an_approved_parent(app):
    _submit_skill(app)
    _approve(app)
    resp = _player(app).post(f'/player/{NAME}/spend', data={
        'spend_category': 'Skill', 'trait_name': 'Firearms', 'justification': 'More',
        'current_dots': '1', 'new_dots': '2', 'depends_on': '1'}, follow_redirects=True)
    assert b'Spend request submitted' in resp.data


# (name, setup, target row, cost, the state change between the precheck and the lock,
#  what the refusal says)
_GUARDS = [
    ('the request was decided elsewhere', _submit_skill, 1, 3,
     lambda app: _approve(app, row_id=1), b'no longer pending'),
    ('the XP was spent elsewhere', lambda app: (_submit_skill(app), _submit_other_skill(app),
                                               _set_creation_xp(app, 3)), 1, 3,
     lambda app: _approve(app, row_id=2), b'no longer has enough XP'),
    ('a twin specialty was approved elsewhere', lambda app: (_submit_specialty(app),
                                                           _submit_specialty(app)), 1, 3,
     lambda app: _approve(app, row_id=2), b'specialty'),
    ('the Ingrained Discipline flaw is gone', _submit_ingrained, 1, 5,
     _remove_the_flaw, b'exactly one Ingrained Discipline flaw'),
    ('the parent it depends on was reversed', _child_of_an_approved_parent, 2, 6,
     _reverse_the_parent, b'depends on another'),
]


_APPROVES_ANOTHER = ('the request was decided elsewhere', 'the XP was spent elsewhere',
                    'a twin specialty was approved elsewhere')


@pytest.mark.parametrize('bulk', [False, True])
@pytest.mark.parametrize('label,setup,row_id,cost,change,says', _GUARDS, ids=[g[0] for g in _GUARDS])
def test_every_guard_is_re_run_under_the_write_lock(tmp_path, monkeypatch, mirror, label, setup,
                                                     row_id, cost, change, says, bulk):
    server = FakeTurso(tmp_path / 'guards.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _seed(app)
    setup(app)
    before = _committed(server)

    def between_the_precheck_and_the_lock():
        with app.app_context():
            change(app)

    _interleave_before_the_write(monkeypatch, between_the_precheck_and_the_lock)
    mirror.reset_mock()
    if bulk:
        resp = _staff(app).post('/spends/bulk-approve', data={'spend_ids': [str(row_id)]},
                                follow_redirects=True)
    else:
        resp = _approve(app, row_id=row_id, cost=cost)

    # Whatever the other request did, THIS request was refused: it was not approved,
    # patched or logged by this call (the bulk list words the reason its own way).
    others = 1 if label in _APPROVES_ANOTHER else 0
    assert _committed(server)['audits'] == before['audits'] + others
    assert mirror.sync_approve_spend.call_count == others
    with app.app_context():
        decided_elsewhere = label == 'the request was decided elsewhere'
        assert db.session.get(DbSpendRequest, row_id).status == ('Approved' if decided_elsewhere else 'Pending')
    if not bulk:
        assert says in resp.data


@pytest.mark.parametrize('bulk', [False, True])
def test_the_whole_precheck_runs_twice_and_the_second_time_is_inside_the_transaction(
        monkeypatch, mirror, bulk):
    app = _app()
    _seed(app)
    _submit_skill(app)
    calls = []
    real = spends_module._approval_problem

    def spy(spend, verified_cost, **kw):
        status = db.session.execute(select(DbSpendRequest.status)).scalar()
        calls.append(dict(kw, in_transaction=(status == 'Approved')))
        return real(spend, verified_cost, **kw)

    monkeypatch.setattr(spends_module, '_approval_problem', spy)
    if bulk:
        _staff(app).post('/spends/bulk-approve', data={'spend_ids': ['1']})
    else:
        _approve(app)

    assert [bool(c.get('locked')) for c in calls] == [False, True]
    assert [c['in_transaction'] for c in calls] == [False, True], 'the second run sees its own approval'


def test_bulk_names_the_reason_a_request_was_refused_under_the_lock(tmp_path, monkeypatch, mirror):
    server = FakeTurso(tmp_path / 'reason.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _seed(app)
    _submit_specialty(app)
    _submit_specialty(app)
    _interleave_before_the_write(
        monkeypatch, lambda: _approve(app, row_id=2))
    resp = _staff(app).post('/spends/bulk-approve', data={'spend_ids': ['1']}, follow_redirects=True)
    assert b'Iron Ivan / Athletics (duplicate &#34;Running&#34; specialty' in resp.data


# ── Repair round 3: nothing loaded before the lock is used after it ──────────

from sqlalchemy import event  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402
from sqlalchemy.sql.dml import Update  # noqa: E402


def _interleave_at_the_lock(monkeypatch, action):
    """Run `action()` once, in the middle of the approval: after approve_spend has loaded its
    row, immediately before the status-checked UPDATE that takes the write lock."""
    state = {'armed': False, 'done': False}
    original = spends_module._approve_in_one_commit

    def arm(*args, **kwargs):
        state['armed'] = True
        return original(*args, **kwargs)

    def before_update(orm_execute_state):
        stmt = orm_execute_state.statement
        if (state['armed'] and not state['done'] and isinstance(stmt, Update)
                and stmt.table.name == 'spend_requests'):
            state['done'] = True
            action()

    monkeypatch.setattr(spends_module, '_approve_in_one_commit', arm)
    event.listen(Session, 'do_orm_execute', before_update)
    return lambda: event.remove(Session, 'do_orm_execute', before_update)


def _rename(app, new='Renamed Ivan'):
    with app.app_context():
        app_module.db_service.rename_character(NAME, new)


def _backend_app(backend, tmp_path, monkeypatch):
    if backend == 'sqlite':
        return _app()
    server = FakeTurso(tmp_path / 'rename.sqlite')
    server.install(monkeypatch)
    return _turso_app(server)


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
@pytest.mark.parametrize('bulk', [False, True])
@pytest.mark.parametrize('first', ['ordinary', 'ingrained'])
def test_a_rename_between_the_load_and_the_lock_cannot_hide_an_overspend(
        tmp_path, monkeypatch, mirror, backend, bulk, first):
    app = _backend_app(backend, tmp_path, monkeypatch)
    _seed(app)
    if first == 'ordinary':
        _submit_skill(app)                       # row 1: 3 XP
        _submit_other_skill(app)                 # row 2: 3 XP
        _set_creation_xp(app, 3)
        first_cost = 3
    else:
        _submit_ingrained(app)                   # row 1: 5 XP
        _submit_other_skill(app)                 # row 2: 3 XP
        _set_creation_xp(app, 5)
        first_cost = 5

    def renamed_and_the_other_spend_approved():
        _rename(app)
        with app.app_context():
            assert b'Approved Medicine spend' in _staff(app).post(
                '/spends/2/approve', data={'verified_cost': '3'}, follow_redirects=True).data

    remove = _interleave_at_the_lock(monkeypatch, renamed_and_the_other_spend_approved)
    try:
        if bulk:
            _staff(app).post('/spends/bulk-approve', data={'spend_ids': ['1']})
        else:
            _approve(app, row_id=1, cost=first_cost)
    finally:
        remove()

    with app.app_context():
        statuses = [r.status for r in DbSpendRequest.query.order_by(DbSpendRequest.id)]
        available = app_module.db_service.get_xp_totals('Renamed Ivan')['available_xp']
        audits = DbAuditLog.query.filter_by(action_type='approve_spend').count()
    assert statuses == ['Pending', 'Approved']
    assert available >= 0
    assert audits == 1


def test_everything_loaded_before_the_lock_is_expired_before_the_first_read_under_it(monkeypatch, mirror):
    """The session's objects are expired right after the status UPDATE and before the first XP
    read, so no attribute loaded before the lock (a name, say) can be used after it."""
    app = _app()
    _seed(app)
    _submit_skill(app)
    order = []
    real_xp = app_module.db_service.get_xp_totals
    real_expire = Session.expire_all
    original = spends_module._approve_in_one_commit
    in_lock = []

    def flag(*args, **kwargs):
        in_lock.append(True)
        try:
            return original(*args, **kwargs)
        finally:
            in_lock.clear()

    def expire_all(self):
        if in_lock:
            order.append('expire')
        return real_expire(self)

    def xp(name):
        if in_lock:
            order.append('xp')
        return real_xp(name)

    monkeypatch.setattr(spends_module, '_approve_in_one_commit', flag)
    monkeypatch.setattr(Session, 'expire_all', expire_all)
    monkeypatch.setattr(app_module.db_service, 'get_xp_totals', xp)
    _approve(app)
    assert order[:2] == ['expire', 'xp'] and 'xp' in order[2:], order


# ── Repair round 3: the corrected-name guard looks at the entry the patch will overwrite ──

def test_correcting_a_typo_cannot_lower_a_status_with_a_subcategory(mirror):
    sheet = dict(_SHEET, backgrounds=[{'name': 'Status (Tremere)', 'level': 3, 'type': 'merit'}])
    app = _app()
    _seed(app, sheet)
    resp = _player(app).post(f'/player/{NAME}/spend', data={
        'spend_category': 'Advantage (Merit/Background)', 'trait_name': 'Stauts',
        'power_name': 'Tremere', 'justification': 'Rank', 'current_dots': '1', 'new_dots': '2'},
        follow_redirects=True)
    assert b'Spend request submitted' in resp.data
    with app.app_context():
        cost = DbSpendRequest.query.one().xp_cost

    resp = _staff(app).post('/spends/1/approve', data={'verified_cost': str(cost), 'trait_name': 'Status'},
                            follow_redirects=True)

    assert b'is currently at 3 dots on the sheet, not 1' in resp.data
    state = _state(app)
    assert state['statuses'] == ['Pending'] and state['xp_spent'] == 0 and state['audits'] == 0
    assert json.loads(state['sheet'])['backgrounds'][0]['level'] == 3


def test_the_guard_and_the_patch_resolve_the_same_sheet_entry():
    from app.character_sheet import spend_advantage_sheet_level

    class Spend:
        character_name = NAME
        trait_name = 'Status'
        power_name = '  Tremere '

    app = _app()
    _seed(app, dict(_SHEET, merits=[{'name': 'Status (Tremere)', 'level': 3, 'type': 'merit'}]))
    with app.app_context():
        assert spend_advantage_sheet_level(Spend) == 3


# ── Repair round 4: a request made from a rating the sheet no longer holds ───

def _submit_firearms(app, current, new, category='Skill'):
    resp = _player(app).post(f'/player/{NAME}/spend', data={
        'spend_category': category, 'trait_name': 'Firearms', 'justification': 'Range days',
        'current_dots': str(current), 'new_dots': str(new)}, follow_redirects=True)
    assert b'Spend request submitted' in resp.data


def _firearms(app):
    return json.loads(_state(app)['sheet'])['skills'].get('firearms')


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
@pytest.mark.parametrize('bulk', [False, True])
def test_a_delayed_request_cannot_overwrite_later_progress(tmp_path, monkeypatch, mirror, backend, bulk):
    """Two pending 0→1 requests for one skill. Other staff approve the second and then a 1→2
    upgrade while the first is being approved: the first must not take Firearms back to 1."""
    app = _backend_app(backend, tmp_path, monkeypatch)
    _seed(app)
    _submit_firearms(app, 0, 1, 'New Skill')         # row 1: the delayed one
    _submit_firearms(app, 0, 1, 'New Skill')         # row 2

    def approved_then_upgraded_elsewhere():
        with app.app_context():
            assert b'Approved Firearms spend' in _approve(app, row_id=2).data
            _submit_firearms(app, 1, 2)
            assert b'Approved Firearms spend' in _approve(app, row_id=3, cost=6).data
        mirror.reset_mock()

    _interleave_before_the_write(monkeypatch, approved_then_upgraded_elsewhere)
    if bulk:
        resp = _staff(app).post('/spends/bulk-approve', data={'spend_ids': ['1']}, follow_redirects=True)
        assert b'out of date' in resp.data
    else:
        resp = _approve(app, row_id=1)
        assert b'out of date' in resp.data and b'ask the player to' in resp.data

    state = _state(app)
    assert state['statuses'] == ['Pending', 'Approved', 'Approved']
    assert _firearms(app) == 2, 'the later progress was not overwritten'
    assert state['xp_spent'] == 9 and state['audits'] == 2
    mirror.sync_approve_spend.assert_not_called()


@pytest.mark.parametrize('bulk', [False, True])
def test_the_second_of_two_identical_skill_requests_is_refused_as_out_of_date(mirror, bulk):
    app = _app()
    _seed(app)
    _submit_firearms(app, 0, 1, 'New Skill')
    _submit_firearms(app, 0, 1, 'New Skill')
    assert b'Approved Firearms spend' in _approve(app, row_id=1).data

    if bulk:
        resp = _staff(app).post('/spends/bulk-approve', data={'spend_ids': ['2']}, follow_redirects=True)
    else:
        resp = _approve(app, row_id=2)

    assert b'out of date' in resp.data
    state = _state(app)
    assert state['statuses'] == ['Approved', 'Pending'] and state['xp_spent'] == 3
    assert _firearms(app) == 1


def test_a_first_purchase_and_an_in_order_upgrade_are_still_approved(mirror):
    app = _app()
    _seed(app)
    _submit_firearms(app, 0, 1, 'New Skill')         # the sheet holds no Firearms yet
    assert b'Approved Firearms spend' in _approve(app, row_id=1).data
    _submit_firearms(app, 1, 2)
    assert b'Approved Firearms spend' in _approve(app, row_id=2, cost=6).data
    assert _firearms(app) == 2


class _Spend:
    def __init__(self, category, trait, current, new, power=''):
        self.character_name, self.spend_category, self.trait_name = NAME, category, trait
        self.current_dots, self.new_dots, self.power_name = current, new, power


_SHEET_R4 = dict(_SHEET, attributes={'strength': 3}, humanity=7, bloodPotency=1,
                 skills={'athletics': 2},
                 merits=[{'name': 'Allies', 'level': 2, 'type': 'merit'}],
                 backgrounds=[{'name': 'Status (Tremere)', 'level': 3, 'type': 'merit'}])


@pytest.mark.parametrize('spend,stale', [
    (_Spend('Attribute', 'Strength', 2, 3), True),
    (_Spend('Attribute', 'Strength', 3, 4), False),
    (_Spend('Attribute', 'Wits', 1, 2), False),                          # not on the sheet
    (_Spend('Skill', 'Athletics', 1, 2), True),
    (_Spend('Skill', 'Athletics', 2, 3), False),
    (_Spend('New Skill', 'Brawl', 0, 1), False),                         # first purchase
    (_Spend('Advantage (Merit/Background)', 'Allies', 1, 2), True),
    (_Spend('Advantage (Merit/Background)', 'Allies', 2, 3), False),
    (_Spend('Advantage (Merit/Background)', 'Status', 1, 2, 'Tremere'), True),
    (_Spend('Advantage (Merit/Background)', 'Status', 3, 4, 'Tremere'), False),
    (_Spend('Advantage (Merit/Background)', 'Haven', 0, 1), False),      # new entry
    (_Spend('Humanity', 'Humanity', 6, 7), True),
    (_Spend('Humanity', 'Humanity', 7, 8), False),
    (_Spend('Blood Potency', 'Blood Potency', 0, 1), True),
    (_Spend('Discipline (In-Clan)', 'Dominate', 0, 1, 'Compel'), False),   # no sheet rating to compare
    (_Spend('Ingrained Discipline power', 'Dominate', 0, 1, 'Compel'), False),
    (_Spend('Blood Sorcery Ritual', 'Ward', 1, 1), False),
    (_Spend('Loresheet', 'The Mawla', 0, 1), False),
    (_Spend('Skill Specialty', 'Athletics', 0, 1, 'Running'), False),
])
def test_which_categories_the_staleness_guard_checks(spend, stale):
    from app.character_sheet import spend_staleness_problem

    app = _app()
    _seed(app, _SHEET_R4)
    with app.app_context():
        assert bool(spend_staleness_problem(spend)) is stale


def test_the_patch_never_lowers_or_rewrites_a_rating_the_sheet_holds():
    from app.character_sheet import _apply_patch

    data = json.loads(json.dumps(_SHEET_R4))
    assert _apply_patch(data, 'Skill', 'Athletics', '', 1) is False
    assert _apply_patch(data, 'Skill', 'Athletics', '', 2) is False
    assert _apply_patch(data, 'Humanity', 'Humanity', '', 6) is False
    assert _apply_patch(data, 'Advantage (Merit/Background)', 'Status', 'Tremere', 2) is False
    assert data['skills']['athletics'] == 2 and data['humanity'] == 7
    assert data['backgrounds'][0]['level'] == 3
    assert _apply_patch(data, 'Skill', 'Athletics', '', 3) is True and data['skills']['athletics'] == 3
