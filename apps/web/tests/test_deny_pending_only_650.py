"""Deny is refused unless the spend is Pending, decided in the same write (#650).

Before, ``spends.deny`` only stopped on a spend already Denied, and ``deny_spend`` set
Denied and a cost of 0 on whatever it found. Pressing Deny on an Approved spend (its page
showed the form whatever the status) gave the XP back (XP is derived from approved rows)
and left the dot on the sheet, because only Reverse takes the dot off.

Now ``deny_spend`` is one status-checked UPDATE (``WHERE status = 'pending'``): a refused
Deny changes nothing and writes no audit row or Sheets-mirror call, and an approval landing
between the route's read and the write cannot be denied. Driven through the real routes and
templates; the race runs on plain SQLite and on the fake Turso transport (tests/fake_turso.py).
"""
import os
import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from flask import Blueprint, Flask
from flask_wtf.csrf import CSRFProtect
from sqlalchemy.pool import NullPool

import app as app_module
from app.blueprints import player as player_module
from app.blueprints import spends as spends_module
from app.db import CharacterDraft, DbAuditLog, DbCharacter, DbSpendRequest, db
from app.db_service import DBService
from tests.fake_turso import FakeTurso

_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')
_STATIC_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'static')

NAME = 'Iron Ivan'
_SHEET = {'clan': 'Ventrue', 'skills': {'athletics': 1}}

_fake_dashboard_bp = Blueprint('dashboard', __name__)


@_fake_dashboard_bp.route('/login')
def login():
    return 'login', 200


@_fake_dashboard_bp.route('/')
def index():
    return 'home', 200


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


def _turso_app(server):
    return _build_app(SQLALCHEMY_DATABASE_URI='sqlite+pysqlite:///:memory:',
                      SQLALCHEMY_ENGINE_OPTIONS={'creator': server.connect, 'poolclass': NullPool})


def _app_for(backend, tmp_path, monkeypatch):
    if backend == 'sqlite':
        return _build_app()
    server = FakeTurso(tmp_path / 'deny.sqlite')
    server.install(monkeypatch)
    return _turso_app(server)


def _seed(app):
    with app.app_context():
        char = DbCharacter(character_name=NAME, player_discord='111', active=True, status='active',
                           creation_xp=100)
        db.session.add(char)
        db.session.flush()
        db.session.add(CharacterDraft(
            player_discord_id='111', character_name=NAME, status='approved',
            roster_character_id=char.id, character_data=_dump(_SHEET)))
        db.session.commit()


def _dump(data):
    import json
    return json.dumps(data)


def _client(app, **session):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess.update(session)
    return client


def _staff(app):
    return _client(app, authenticated=True, staff_user='Tester')


def _submit_skill(app, trait='Firearms'):
    """A New Skill request (0→1, 3 XP), through the player's own form."""
    resp = _client(app, discord_id='111').post(f'/player/{NAME}/spend', data={
        'spend_category': 'New Skill', 'trait_name': trait, 'justification': 'Range days',
        'current_dots': '0', 'new_dots': '1'}, follow_redirects=True)
    assert b'Spend request submitted' in resp.data


def _approve(app, row_id=1, cost=3):
    return _staff(app).post(f'/spends/{row_id}/approve', data={'verified_cost': str(cost)},
                            follow_redirects=True)


def _deny(app, row_id=1, notes='no thanks'):
    return _staff(app).post(f'/spends/{row_id}/deny', data={'notes': notes}, follow_redirects=True)


def _state(app, row_id=1):
    """Everything a deny writes, read back as a restarted process would find it."""
    with app.app_context():
        row = db.session.get(DbSpendRequest, row_id)
        db.session.refresh(row)
        return {
            'status': row.status, 'cost': row.verified_cost, 'reviewed_by': row.reviewed_by,
            'notes': row.st_notes,
            'spent': app_module.db_service.get_xp_totals(NAME)['total_spends'],
            'deny_audits': DbAuditLog.query.filter_by(action_type='deny_spend').count(),
            'sheet': CharacterDraft.query.filter_by(character_name=NAME).first().character_data,
        }


def _set_status(app, status, row_id=1):
    with app.app_context():
        db.session.get(DbSpendRequest, row_id).status = status
        db.session.commit()


def _no_deny_side_effects(mirror):
    mirror.sync_deny_spend.assert_not_called()
    mirror.sync_log_action.assert_not_called()


# ── Reproduction: an approved spend cannot be denied ─────────────────────────

def test_denying_an_approved_spend_is_refused_and_changes_nothing(mirror):
    app = _build_app()
    _seed(app)
    _submit_skill(app)
    _approve(app)
    approved = _state(app)
    assert approved['status'] == 'Approved' and approved['spent'] == 3
    mirror.reset_mock()

    resp = _deny(app)

    after = _state(app)
    # On main this was Denied, cost 0, XP spent back to 0 with the dot still on the sheet.
    assert (after['status'], after['cost'], after['spent']) == ('Approved', 3, 3)
    assert after == approved, 'status, cost, reviewer, XP, sheet and audit rows are all as before'
    assert after['deny_audits'] == 0
    assert '"firearms": 1' in after['sheet'], 'the dot is still on the sheet'
    # No false success, and the message points staff to Reverse.
    assert b'Denied spend for' not in resp.data
    assert b'already been approved' in resp.data and b'Reverse' in resp.data
    _no_deny_side_effects(mirror)


def test_the_approved_spends_own_page_offers_reverse_and_no_deny_or_approve(mirror):
    app = _build_app()
    _seed(app)
    _submit_skill(app)
    _approve(app)

    html = _staff(app).get('/spends/1').get_data(as_text=True)

    assert '/spends/1/deny' not in html and '/spends/1/approve' not in html
    assert '/spends/1/reverse' in html and 'Reverse' in html


def test_a_pending_spends_own_page_offers_approve_and_deny_and_no_reverse(mirror):
    app = _build_app()
    _seed(app)
    _submit_skill(app)

    html = _staff(app).get('/spends/1').get_data(as_text=True)

    assert '/spends/1/deny' in html and '/spends/1/approve' in html
    assert '/spends/1/reverse' not in html


def test_a_denied_spends_own_page_offers_no_action(mirror):
    app = _build_app()
    _seed(app)
    _submit_skill(app)
    _deny(app)

    html = _staff(app).get('/spends/1').get_data(as_text=True)

    assert '/spends/1/deny' not in html and '/spends/1/approve' not in html
    assert '/spends/1/reverse' not in html
    assert 'Denied' in html


def test_an_unknown_status_offers_no_action_either(mirror):
    app = _build_app()
    _seed(app)
    _submit_skill(app)
    _set_status(app, 'Withdrawn')

    html = _staff(app).get('/spends/1').get_data(as_text=True)

    assert not re.search(r'/spends/1/(deny|approve|reverse)', html)
    assert 'Withdrawn' in html


def test_the_pending_queue_lists_deny_only_for_pending_spends(mirror):
    app = _build_app()
    _seed(app)
    _submit_skill(app, 'Firearms')
    _submit_skill(app, 'Medicine')
    _approve(app, row_id=2)

    html = _staff(app).get('/spends/').get_data(as_text=True)

    assert '/spends/1/deny' in html
    assert '/spends/2/deny' not in html and '/spends/2/approve' not in html


def test_the_history_page_offers_reverse_not_deny_for_an_approved_spend(mirror):
    app = _build_app()
    _seed(app)
    _submit_skill(app)
    _approve(app)

    html = _staff(app).get('/spends/history').get_data(as_text=True)

    assert '/spends/1/reverse' in html and '/spends/1/deny' not in html


# ── Every status other than Pending is refused ───────────────────────────────

@pytest.mark.parametrize('status', ['Denied', 'denied', 'Approved', 'APPROVED', 'Reversed',
                                    'Withdrawn', 'Cancelled', ''])
def test_deny_is_refused_for_every_status_but_pending(mirror, status):
    app = _build_app()
    _seed(app)
    _submit_skill(app)
    _set_status(app, status)
    before = _state(app)

    resp = _deny(app)

    assert b'Denied spend for' not in resp.data
    assert _state(app) == before
    _no_deny_side_effects(mirror)


def test_a_second_deny_says_it_was_already_denied_and_writes_nothing_more(mirror):
    app = _build_app()
    _seed(app)
    _submit_skill(app)
    assert b'Denied spend for' in _deny(app, notes='first').data
    denied = _state(app)
    assert denied['status'] == 'Denied' and denied['cost'] == 0 and denied['deny_audits'] == 1
    mirror.reset_mock()

    resp = _deny(app, notes='second')

    assert b'already been denied' in resp.data
    assert _state(app) == denied, 'the first reason and reviewer stand; no second audit row'
    _no_deny_side_effects(mirror)


def test_a_pending_spend_is_still_denied_with_audit_and_mirror(mirror):
    app = _build_app()
    _seed(app)
    _submit_skill(app)

    resp = _deny(app)

    assert b'Denied spend for' in resp.data
    state = _state(app)
    assert (state['status'], state['cost'], state['reviewed_by'], state['notes']) == (
        'Denied', 0, 'Tester', 'no thanks')
    assert state['deny_audits'] == 1 and state['spent'] == 0
    mirror.sync_deny_spend.assert_called_once()
    mirror.sync_log_action.assert_called_once()


def test_a_reversed_spend_is_pending_again_and_can_be_denied(mirror):
    """Reverse puts the spend back in the queue as Pending: that one may be denied."""
    app = _build_app()
    _seed(app)
    _submit_skill(app)
    _approve(app)
    _staff(app).post('/spends/1/reverse', data={'notes': 'oops'})
    assert _state(app)['status'] == 'Pending'

    assert b'Denied spend for' in _deny(app).data
    assert _state(app)['status'] == 'Denied'


def test_deny_for_a_spend_that_does_not_exist_is_a_404(mirror):
    app = _build_app()
    _seed(app)
    assert _staff(app).post('/spends/99/deny', data={'notes': 'x'}).status_code == 404


# ── The write itself decides ─────────────────────────────────────────────────

def test_db_service_deny_spend_refuses_an_approved_spend(mirror):
    app = _build_app()
    _seed(app)
    _submit_skill(app)
    _approve(app)
    before = _state(app)
    from app.db_service import DenyRefused   # imported here so the rest still run on main
    with app.app_context():
        with pytest.raises(DenyRefused, match='already been approved') as caught:
            app_module.db_service.deny_spend(1, 'Tester', 'x')
        assert isinstance(caught.value, ValueError)
    assert _state(app) == before


def test_db_service_deny_spend_for_a_missing_row_raises_value_error(mirror):
    app = _build_app()
    with app.app_context():
        with pytest.raises(ValueError, match='not found'):
            app_module.db_service.deny_spend(99, 'Tester', 'x')


def _interleave_before_the_deny_write(monkeypatch, action):
    """Run `action()` once, inside the route, between its read and deny_spend's write."""
    service = spends_module.db_service
    original = service.deny_spend
    ran = []

    def interleaved(*args, **kwargs):
        if not ran:
            ran.append(True)
            action()
        return original(*args, **kwargs)

    monkeypatch.setattr(service, 'deny_spend', interleaved)


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
def test_an_approval_landing_between_the_read_and_the_write_cannot_be_denied(
        tmp_path, monkeypatch, mirror, backend):
    app = _app_for(backend, tmp_path, monkeypatch)
    _seed(app)
    _submit_skill(app)

    def approved_elsewhere():
        with app.app_context():
            assert b'Approved Firearms spend' in _approve(app).data
        mirror.reset_mock()           # only the stale deny's own calls are counted

    _interleave_before_the_deny_write(monkeypatch, approved_elsewhere)
    resp = _deny(app)

    assert b'Denied spend for' not in resp.data
    assert b'Reverse' in resp.data
    state = _state(app)
    assert state['status'] == 'Approved' and state['cost'] == 3 and state['spent'] == 3
    assert state['deny_audits'] == 0
    assert '"firearms": 1' in state['sheet']
    _no_deny_side_effects(mirror)


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
def test_a_deny_landing_between_the_read_and_an_approval_still_charges_nothing(
        tmp_path, monkeypatch, mirror, backend):
    """The other order: the deny wins, the later approval finds it no longer pending."""
    app = _app_for(backend, tmp_path, monkeypatch)
    _seed(app)
    _submit_skill(app)
    original = spends_module._approve_in_one_commit
    ran = []

    def deny_first(*args, **kwargs):
        if not ran:
            ran.append(True)
            with app.app_context():
                assert b'Denied spend for' in _deny(app).data
        return original(*args, **kwargs)

    monkeypatch.setattr(spends_module, '_approve_in_one_commit', deny_first)
    resp = _approve(app)

    assert b'no longer pending' in resp.data
    state = _state(app)
    assert state['status'] == 'Denied' and state['cost'] == 0 and state['spent'] == 0


# ── Callers ──────────────────────────────────────────────────────────────────

def test_the_deny_route_is_the_only_caller_of_deny_spend():
    """Survey guard (#650): a new caller of `deny_spend` must handle its refusal, so adding
    one means deciding that here. The route is the only one today (no API, bot endpoint,
    bulk action, script, roster clear or player-cancel path denies a spend)."""
    root = Path(__file__).resolve().parents[1]
    callers = set()
    for path in list((root / 'app').rglob('*.py')) + list((root / 'scripts').rglob('*.py')):
        text = path.read_text(encoding='utf-8')
        if re.search(r'\.deny_spend\(', text) and path.name not in {'sheets.py', 'sheets_sync.py'}:
            callers.add(str(path.relative_to(root)))
    # The route and the service's own definition are not callers elsewhere.
    assert callers == {'app/blueprints/spends.py'}
