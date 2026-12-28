"""A damaged character draft must not 500 the staff review page (#598).

``CharacterDraft.character_data`` is a client-authored blob and the draft save route stores it
without a structural check, so a player (or a bad client) can save a draft whose ``attributes``,
``disciplines``, ``merits``, ``flaws``, ``skillSpecialties``, ``touchstones``... have the wrong
type. Text that is not JSON, and JSON that is not an object, were already read as an empty draft;
wrong-typed *fields* raised in the template and in the helpers that feed it.

The contract is the one #603 set for sheet imports: **a draft is damaged if and only if building
its review page raises a data-shaped error** (``_is_data_damage``). There is no second description
of what the page can draw to drift from it. The page and the Approve route call the same build, so
whatever the page draws can be approved and whatever it cannot is refused, with nothing written.
Infrastructure errors (the database, the template loader) and a bug in the page itself are never
reported as damaged data.
"""
import json
import os
from datetime import datetime, timezone

import pytest
from flask import Blueprint, Flask
from jinja2 import ChoiceLoader, DictLoader, FileSystemLoader, TemplateNotFound
from sqlalchemy.exc import OperationalError

import app.blueprints.cc_admin as cc_admin_module
from app.blueprints.cc_admin import bp as cc_admin_bp
from app.blueprints.character_creator import bp as character_creator_bp
from app.db import CharacterDraft, DbAuditLog, DbCharacter, db
from tests.approve_helpers import approve_post

_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')

_fake_dashboard_bp = Blueprint('dashboard', __name__)


@_fake_dashboard_bp.route('/login')
def login():
    return 'login', 200


DAMAGED = 'data-testid="draft-data-damaged"'

_HEALTHY = {'clan': 'Toreador', 'age_category': 'neonate', 'sect': 'Camarilla', 'cc_xp_budget': 60}


@pytest.fixture
def app():
    app = Flask(__name__)
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SECRET_KEY'] = 'test'
    app.config['CHARACTER_CREATION_MODE'] = 'everyone'
    app.jinja_loader = ChoiceLoader([
        # Like the real base.html, the shell asks for the flashed messages (which takes them out of the session).
        DictLoader({'base.html': '{% for _c, _m in get_flashed_messages(with_categories=true) %}{{ _m }}{% endfor %}'
                                 '{% block content %}{% endblock %}'}),
        FileSystemLoader(_TEMPLATES_DIR),
    ])
    app.jinja_env.globals['csrf_token'] = lambda: 'token'
    db.init_app(app)
    app.register_blueprint(cc_admin_bp)
    app.register_blueprint(character_creator_bp)
    app.register_blueprint(_fake_dashboard_bp)
    with app.app_context():
        db.create_all()
        from app.db_service import DBService
        cc_admin_module.db_service = DBService()
    return app


def _staff(app):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['discord_name'] = 'teststaff'
    return client


def _seed(app, extra=None, *, raw=None, status='submitted', name='Fiona Vale'):
    data = dict(_HEALTHY, **(extra or {}))
    with app.app_context():
        draft = CharacterDraft(
            player_discord_id='111',
            character_name=name,
            status=status,
            character_data=raw if raw is not None else json.dumps(data),
            submitted_at=datetime.now(timezone.utc),
        )
        db.session.add(draft)
        db.session.commit()
        return draft.id


def _page(app, draft_id):
    return _staff(app).get(f'/cc-admin/drafts/{draft_id}')


def _approve(app, draft_id, client=None):
    return approve_post(client or _staff(app), f'/cc-admin/drafts/{draft_id}/approve')


def _snapshot(app):
    with app.app_context():
        return (
            [(d.id, d.status, d.character_name, d.character_data, d.revision_notes, d.roster_character_id)
             for d in CharacterDraft.query.order_by(CharacterDraft.id).all()],
            DbCharacter.query.count(),
            DbAuditLog.query.count(),
        )


def _status(app, draft_id):
    with app.app_context():
        return db.session.get(CharacterDraft, draft_id).status


# A valid JSON object whose fields have a type the page cannot draw. Each of these 500'd.
_WRONG_TYPED = [
    pytest.param({'attributes': 'strong'}, id='attributes-string'),
    pytest.param({'attributes': 7}, id='attributes-number'),
    pytest.param({'attributes': ['strength']}, id='attributes-list'),
    pytest.param({'attributes': True}, id='attributes-true'),
    pytest.param({'disciplines': 'dominate'}, id='disciplines-string'),
    pytest.param({'disciplines': 7}, id='disciplines-number'),
    pytest.param({'disciplines': {'a': 1}}, id='disciplines-object'),
    pytest.param({'disciplines': [None]}, id='disciplines-null-entry'),
    pytest.param({'disciplines': [1, 'a']}, id='disciplines-non-object-entries'),
    pytest.param({'merits': 'x'}, id='merits-string'),
    pytest.param({'merits': 7}, id='merits-number'),
    pytest.param({'merits': {'a': 1}}, id='merits-object'),
    pytest.param({'merits': [None]}, id='merits-null-entry'),
    pytest.param({'merits': [1, 'two']}, id='merits-non-object-entries'),
    pytest.param({'flaws': 'x'}, id='flaws-string'),
    pytest.param({'flaws': 7}, id='flaws-number'),
    pytest.param({'flaws': {'a': 1}}, id='flaws-object'),
    pytest.param({'flaws': [None]}, id='flaws-null-entry'),
    pytest.param({'skillSpecialties': 'x'}, id='specialties-string'),
    pytest.param({'skillSpecialties': 7}, id='specialties-number'),
    pytest.param({'skillSpecialties': {'a': 1}}, id='specialties-object'),
    pytest.param({'skillSpecialties': [None]}, id='specialties-null-entry'),
    pytest.param({'touchstones': 7}, id='touchstones-number'),
    pytest.param({'touchstones': True}, id='touchstones-true'),
    pytest.param({'touchstones': [None]}, id='touchstones-null-entry'),
    pytest.param({'touchstones': [1, 'a']}, id='touchstones-non-object-entries'),
    pytest.param({'rituals': 'x'}, id='rituals-string'),
    pytest.param({'rituals': [None]}, id='rituals-null-entry'),
    pytest.param({'ceremonies': 7}, id='ceremonies-number'),
    pytest.param({'ceremonies': [1, 'a']}, id='ceremonies-non-object-entries'),
    pytest.param({'loresheet_purchases': 'x'}, id='loresheet-purchases-string'),
    pytest.param({'loresheet_purchases': [None]}, id='loresheet-purchases-null-entry'),
    pytest.param({'loresheet_purchases': {'a': 1}}, id='loresheet-purchases-object'),
]

# Odd, but the page drew them before this change, so they are not reported as damage.
_TOLERATED = [
    pytest.param({}, id='nothing-extra'),
    pytest.param({'attributes': {}}, id='attributes-empty'),
    pytest.param({'attributes': None, 'disciplines': None, 'merits': None, 'flaws': None}, id='null-sections'),
    pytest.param({'touchstones': 'x'}, id='touchstones-string'),
    pytest.param({'attributes': {'strength': 3, 'dexterity': 'x'}}, id='attribute-value-text'),
    pytest.param({'merits': [{'name': 'Linguistics', 'level': 1}], 'flaws': [{'name': 'Enemy', 'level': 1}]},
                 id='ordinary-merits-and-flaws'),
]


@pytest.mark.parametrize('extra', _WRONG_TYPED)
def test_a_wrong_typed_draft_shows_the_damaged_notice_instead_of_a_500(app, extra):
    draft_id = _seed(app, extra)
    before = _snapshot(app)
    resp = _page(app, draft_id)
    body = resp.data.decode()
    assert resp.status_code == 200
    assert DAMAGED in body
    # Nothing here writes; the Approve form is not offered, Request revision and Delete are.
    assert _snapshot(app) == before
    assert f'/cc-admin/drafts/{draft_id}/approve' not in body
    assert f'/cc-admin/drafts/{draft_id}/request-revision' in body
    assert f'/cc-admin/drafts/{draft_id}/delete' in body


@pytest.mark.parametrize('extra', _TOLERATED)
def test_a_draft_the_page_can_draw_is_not_reported_as_damaged(app, extra):
    draft_id = _seed(app, extra)
    resp = _page(app, draft_id)
    body = resp.data.decode()
    assert resp.status_code == 200 and DAMAGED not in body
    assert f'/cc-admin/drafts/{draft_id}/approve' in body


@pytest.mark.parametrize('extra', _WRONG_TYPED)
def test_approving_a_damaged_draft_is_refused_and_writes_nothing(app, extra):
    draft_id = _seed(app, extra)
    before = _snapshot(app)
    client = _staff(app)
    resp = _approve(app, draft_id, client)
    assert resp.status_code == 302
    assert _snapshot(app) == before            # not approved, no roster row, no audit entry
    assert _status(app, draft_id) == 'submitted'
    with client.session_transaction() as sess:
        flashed = ' '.join(message for _, message in sess.get('_flashes', []))
    assert 'Approval aborted' in flashed and 'damaged' in flashed


def test_a_damaged_draft_can_still_be_sent_back_and_deleted(app):
    draft_id = _seed(app, {'attributes': 'strong'})
    client = _staff(app)
    assert client.post(f'/cc-admin/drafts/{draft_id}/request-revision',
                       data={'revision_notes': 'your attributes did not save'}).status_code == 302
    assert _status(app, draft_id) == 'revision_requested'
    # Still damaged, still readable, and still not approvable.
    assert DAMAGED in _page(app, draft_id).data.decode()
    assert _approve(app, draft_id).status_code == 302
    assert _status(app, draft_id) == 'revision_requested'
    assert client.post(f'/cc-admin/drafts/{draft_id}/delete').status_code == 302
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id) is None


def test_a_damaged_draft_of_every_status_reads_as_damaged(app):
    for status in ('submitted', 'revision_requested', 'approved', 'draft'):
        draft_id = _seed(app, {'merits': 'x'}, status=status)
        resp = _page(app, draft_id)
        assert resp.status_code == 200 and DAMAGED in resp.data.decode(), status


def test_the_damaged_notice_names_the_draft_and_its_player(app):
    draft_id = _seed(app, {'merits': 'x'})
    body = _page(app, draft_id).data.decode()
    assert 'Fiona Vale' in body and '111' in body
    assert 'Request Revision' in body


def test_unreadable_text_and_non_object_json_still_read_as_an_empty_draft(app):
    """Handled before this change (``_safe_char_data``): not damage, and the page is unchanged."""
    for raw in ('{not json', '[1, 2]', '"text"', 'null', ''):
        draft_id = _seed(app, raw=raw)
        resp = _page(app, draft_id)
        assert resp.status_code == 200 and DAMAGED not in resp.data.decode(), raw


# ── what is not the data's fault is never "damaged" ──────────────────────────

def test_a_database_outage_is_an_ordinary_error_not_damage(app, monkeypatch):
    draft_id = _seed(app)
    client = _staff(app)
    before = _snapshot(app)

    def down(*_a, **_k):
        raise OperationalError('SELECT 1', {}, Exception('database is locked'))

    with monkeypatch.context() as m:
        m.setattr(cc_admin_module, 'ban_problems', down)
        with pytest.raises(OperationalError):
            client.get(f'/cc-admin/drafts/{draft_id}')
        with pytest.raises(OperationalError):
            _approve(app, draft_id, client)
    assert _snapshot(app) == before
    # Once it is over, the same untouched draft shows its page and approves.
    body = client.get(f'/cc-admin/drafts/{draft_id}').data.decode()
    assert DAMAGED not in body and f'/cc-admin/drafts/{draft_id}/approve' in body
    assert _approve(app, draft_id, client).status_code == 302
    assert _status(app, draft_id) == 'approved'


def test_a_missing_template_is_an_ordinary_error_not_damage(app, monkeypatch):
    draft_id = _seed(app)
    real = cc_admin_module.render_template

    def missing(name, **ctx):
        if name.startswith('cc_admin/') and 'draft_review' in name:   # the page, and the probe Approve builds
            raise TemplateNotFound(name)
        return real(name, **ctx)

    monkeypatch.setattr(cc_admin_module, 'render_template', missing)
    client = _staff(app)
    with pytest.raises(TemplateNotFound):
        client.get(f'/cc-admin/drafts/{draft_id}')
    with pytest.raises(TemplateNotFound):
        _approve(app, draft_id, client)
    assert _status(app, draft_id) == 'submitted'


def test_a_bug_in_the_page_is_not_reported_as_damaged_data(app, monkeypatch):
    """The page fails on an empty draft too, so the data is not to blame: the error stays loud."""
    draft_id = _seed(app, {'merits': 'x'})      # damaged as well, to prove the page bug wins

    def broken(_char_data):
        raise TypeError('a bug in the page, not in the data')

    monkeypatch.setattr(cc_admin_module, 'compute_budget', broken)
    client = _staff(app)
    with pytest.raises(TypeError, match='a bug in the page'):
        client.get(f'/cc-admin/drafts/{draft_id}')
    with pytest.raises(TypeError, match='a bug in the page'):
        _approve(app, draft_id, client)
    assert _status(app, draft_id) == 'submitted'


def test_the_damage_is_logged_with_its_traceback(app):
    from unittest.mock import patch
    draft_id = _seed(app, {'merits': 'x'})
    with patch.object(cc_admin_module.logger, 'error') as logged:
        _page(app, draft_id)
    assert logged.called
    assert 'cannot be built' in logged.call_args.args[0] and logged.call_args.args[1] == draft_id
    assert isinstance(logged.call_args.kwargs['exc_info'], Exception)    # the traceback of what the data did


# ── Approve keeps its other behaviour ────────────────────────────────────────

def test_a_healthy_draft_still_approves(app):
    draft_id = _seed(app)
    assert _approve(app, draft_id).status_code == 302
    assert _status(app, draft_id) == 'approved'
    with app.app_context():
        assert DbCharacter.query.filter_by(character_name='Fiona Vale').count() == 1


def test_the_approve_check_does_not_swallow_flashes_waiting_for_the_next_page(app):
    """Approve builds the whole page to judge it; the page asks for the flashed messages, which
    must stay queued for the page staff land on."""
    draft_id = _seed(app)
    client = _staff(app)
    with client.session_transaction() as sess:
        sess['_flashes'] = [('info', 'a message waiting from an earlier request')]
    assert _approve(app, draft_id, client).status_code == 302
    with client.session_transaction() as sess:
        messages = [message for _, message in sess.get('_flashes', [])]
    assert 'a message waiting from an earlier request' in messages
    assert any('approved' in m for m in messages)


def test_a_stale_review_is_still_refused_before_the_damage_check(app):
    draft_id = _seed(app)
    resp = _staff(app).post(f'/cc-admin/drafts/{draft_id}/approve', data={'reviewed_fingerprint': 'stale'})
    assert resp.status_code == 302 and _status(app, draft_id) == 'submitted'
