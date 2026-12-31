"""Tests for the staff sheet-import approval gate (Issue #292).

A RoD sheet import lands as CharacterDraft(status='sheet_review') and must
go through staff approve/deny before it can become the character's live
sheet — approving one must supersede any prior 'approved' row for the same
character so player.character()'s single-approved-row lookup stays correct.
"""

import json
from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from flask import Blueprint, Flask, get_flashed_messages

from app.blueprints.cc_admin import bp as cc_admin_bp
from app.db import CharacterDraft, DbAuditLog, DbCharacter, db
from tests.approve_helpers import approve_post

# require_staff redirects unauthenticated requests to 'dashboard.login'.
# The real dashboard blueprint applies limiter.limit(...) at import time
# (module-level, not lazily), which needs create_app() to have run — so a
# minimal stand-in registers just the endpoint name url_for needs.
_fake_dashboard_bp = Blueprint('dashboard', __name__)


@_fake_dashboard_bp.route('/login')
def login():
    return 'login', 200


@pytest.fixture(autouse=True)
def _db_service(monkeypatch):
    """The blueprint's ``db_service`` is set by create_app(), which this file's minimal app
    skips: without it the approval routes fail when this file runs alone (they only passed
    after another test module had created it). Every test gets its own, put back afterwards."""
    import app.blueprints.cc_admin as cc_admin_module
    from app.db_service import DBService
    monkeypatch.setattr(cc_admin_module, 'db_service', DBService())


def _app():
    app = Flask(__name__)
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SECRET_KEY'] = 'test'
    db.init_app(app)
    app.register_blueprint(cc_admin_bp)
    app.register_blueprint(_fake_dashboard_bp)
    with app.app_context():
        db.create_all()
    return app


def _staff_client(app):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['discord_name'] = 'teststaff'
    return client


def _seed_character(app, name='Emmet Brown'):
    with app.app_context():
        char = DbCharacter(character_name=name, age_category='Neonate')
        db.session.add(char)
        db.session.commit()
        return char.id


def _seed_sheet_review(app, roster_character_id, character_data='{"clan": "Toreador"}', character_name='Emmet Brown'):
    with app.app_context():
        draft = CharacterDraft(
            player_discord_id='111',
            character_name=character_name,
            status='sheet_review',
            roster_character_id=roster_character_id,
            character_data=character_data,
            submitted_at=datetime.now(timezone.utc),
        )
        db.session.add(draft)
        db.session.commit()
        return draft.id


def _seed_approved(app, roster_character_id, character_data='{"clan": "Old Data"}', character_name='Emmet Brown'):
    with app.app_context():
        draft = CharacterDraft(
            player_discord_id='111',
            character_name=character_name,
            status='approved',
            roster_character_id=roster_character_id,
            character_data=character_data,
            approved_at=datetime.now(timezone.utc),
            approved_by='staff:someone',
        )
        db.session.add(draft)
        db.session.commit()
        return draft.id


def test_list_requires_staff():
    app = _app()
    with app.test_client() as client:
        res = client.get('/cc-admin/sheet-imports')
    assert res.status_code == 302  # redirected to login


def test_list_only_shows_sheet_review_status():
    # Bypasses actually rendering sheet_imports.html (which extends base.html
    # and needs a dozen unrelated blueprints registered just to resolve nav
    # url_for calls) — asserts on the data the route hands to the template.
    app = _app()
    char_id = _seed_character(app)
    _seed_sheet_review(app, char_id, character_name='Pending One')
    _seed_approved(app, char_id, character_name='Already Approved')
    client = _staff_client(app)
    with patch('app.blueprints.cc_admin.render_template', return_value='') as mock_render:
        res = client.get('/cc-admin/sheet-imports')
    assert res.status_code == 200
    kwargs = mock_render.call_args.kwargs
    names = [r['draft'].character_name for r in kwargs['rows']]
    assert names == ['Pending One']


def test_review_404s_for_non_sheet_review_draft():
    app = _app()
    char_id = _seed_character(app)
    approved_id = _seed_approved(app, char_id)
    client = _staff_client(app)
    res = client.get(f'/cc-admin/sheet-imports/{approved_id}')
    assert res.status_code == 404


def test_review_shows_current_and_proposed():
    app = _app()
    char_id = _seed_character(app)
    _seed_approved(app, char_id, character_data='{"clan": "Old Data"}')
    review_id = _seed_sheet_review(app, char_id, character_data='{"clan": "New Data"}')
    client = _staff_client(app)
    with patch('app.blueprints.cc_admin.render_template', return_value='') as mock_render:
        res = client.get(f'/cc-admin/sheet-imports/{review_id}')
    assert res.status_code == 200
    kwargs = mock_render.call_args.kwargs
    # The page is given each sheet already drawn (#592), so what it shows is what approval builds.
    assert 'Old Data' in kwargs['current_html'] and 'New Data' not in kwargs['current_html']
    assert 'New Data' in kwargs['proposed_html'] and 'Old Data' not in kwargs['proposed_html']


def test_approve_supersedes_prior_approved_and_makes_new_one_live():
    app = _app()
    char_id = _seed_character(app)
    old_approved_id = _seed_approved(app, char_id)
    review_id = _seed_sheet_review(app, char_id)
    client = _staff_client(app)

    res = approve_post(client, f'/cc-admin/sheet-imports/{review_id}/approve', follow_redirects=False)
    assert res.status_code == 302

    with app.app_context():
        old = db.session.get(CharacterDraft, old_approved_id)
        new = db.session.get(CharacterDraft, review_id)
        assert old.status == 'superseded'
        assert new.status == 'approved'
        assert new.approved_at is not None
        # Exactly one approved row remains for this character.
        approved_count = CharacterDraft.query.filter_by(
            roster_character_id=char_id, status='approved',
        ).count()
        assert approved_count == 1


def test_approve_first_import_with_no_prior_approved_row():
    app = _app()
    char_id = _seed_character(app)
    review_id = _seed_sheet_review(app, char_id)
    client = _staff_client(app)

    res = approve_post(client, f'/cc-admin/sheet-imports/{review_id}/approve', follow_redirects=False)
    assert res.status_code == 302

    with app.app_context():
        new = db.session.get(CharacterDraft, review_id)
        assert new.status == 'approved'


def test_deny_leaves_current_approved_sheet_untouched():
    app = _app()
    char_id = _seed_character(app)
    approved_id = _seed_approved(app, char_id, character_data='{"clan": "Untouched"}')
    review_id = _seed_sheet_review(app, char_id)
    client = _staff_client(app)

    res = client.post(
        f'/cc-admin/sheet-imports/{review_id}/deny',
        data={'deny_notes': "Doesn't match approved spends"},
        follow_redirects=False,
    )
    assert res.status_code == 302

    with app.app_context():
        approved = db.session.get(CharacterDraft, approved_id)
        denied = db.session.get(CharacterDraft, review_id)
        assert approved.status == 'approved'
        assert approved.character_data == '{"clan": "Untouched"}'
        assert denied.status == 'denied'
        assert denied.revision_notes == "Doesn't match approved spends"


def test_approve_requires_staff():
    app = _app()
    char_id = _seed_character(app)
    review_id = _seed_sheet_review(app, char_id)
    with app.test_client() as client:
        res = approve_post(client, f'/cc-admin/sheet-imports/{review_id}/approve')
    assert res.status_code == 302  # redirected to login, not applied
    with app.app_context():
        draft = db.session.get(CharacterDraft, review_id)
        assert draft.status == 'sheet_review'


# ── Storyteller consent to Ingrained Discipline (#475) ──────────────────────

_INGRAINED_SHEET = json.dumps({
    'clan': 'Toreador',
    'flaws': [{'name': 'Ingrained Discipline', 'level': 0, 'detail': 'Auspex'}],
})


def _approve_import(app, review_id, data=None):
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['authenticated'] = True
            sess['discord_name'] = 'teststaff'
        res = approve_post(client, f'/cc-admin/sheet-imports/{review_id}/approve', data=data or {})
        return res, get_flashed_messages(with_categories=True)


def _status(app, draft_id):
    with app.app_context():
        return db.session.get(CharacterDraft, draft_id).status


def _audit_details(app):
    with app.app_context():
        return [r.details for r in DbAuditLog.query.filter_by(action_type='sheet_import_approve')]


def test_import_approve_refuses_ingrained_discipline_without_consent():
    app = _app()
    review_id = _seed_sheet_review(app, _seed_character(app), character_data=_INGRAINED_SHEET)
    res, messages = _approve_import(app, review_id)
    assert res.status_code == 302
    assert res.headers['Location'].endswith(f'/cc-admin/sheet-imports/{review_id}')
    assert "Storyteller's consent" in messages[0][1] and 'Auspex' in messages[0][1]
    assert _status(app, review_id) == 'sheet_review'
    assert _audit_details(app) == []


@pytest.mark.parametrize('value', ['false', '0', 'no', '', 'on', 'true'])
def test_import_approve_refuses_anything_but_the_checkboxs_own_value(value):
    app = _app()
    review_id = _seed_sheet_review(app, _seed_character(app), character_data=_INGRAINED_SHEET)
    res, _messages = _approve_import(app, review_id, {'ingrained_consent': value})
    assert res.status_code == 302
    assert _status(app, review_id) == 'sheet_review'
    assert _audit_details(app) == []


def test_import_approve_with_consent_records_it():
    app = _app()
    char_id = _seed_character(app)
    old_id = _seed_approved(app, char_id)
    review_id = _seed_sheet_review(app, char_id, character_data=_INGRAINED_SHEET)
    res, _messages = _approve_import(app, review_id, {'ingrained_consent': '1'})
    assert res.status_code == 302
    assert _status(app, review_id) == 'approved'
    assert _status(app, old_id) == 'superseded'
    assert any('Storyteller consented to Ingrained Discipline (Auspex)' in d for d in _audit_details(app))


def test_import_without_the_flaw_approves_as_before_and_is_audited():
    app = _app()
    review_id = _seed_sheet_review(app, _seed_character(app))
    res, _messages = _approve_import(app, review_id)
    assert res.status_code == 302
    assert _status(app, review_id) == 'approved'
    details = _audit_details(app)
    assert details == [f'Approved sheet import {review_id}. It held:\n• Clan: added "Toreador"']


def test_the_audit_entry_lists_what_the_import_changed():
    app = _app()
    char_id = _seed_character(app)
    _seed_approved(app, char_id)
    review_id = _seed_sheet_review(app, char_id)
    _approve_import(app, review_id)
    assert _audit_details(app) == [
        f'Approved sheet import {review_id}. Changed from the sheet it replaced:\n'
        '• Clan: "Old Data" → "Toreador"']


def test_import_review_offers_the_consent_box_only_with_the_flaw():
    app = _app()
    char_id = _seed_character(app)
    with_flaw = _seed_sheet_review(app, char_id, character_data=_INGRAINED_SHEET)
    plain = _seed_sheet_review(app, char_id, character_name='Other')
    client = _staff_client(app)
    with patch('app.blueprints.cc_admin.render_template', return_value='') as mock_render:
        client.get(f'/cc-admin/sheet-imports/{with_flaw}')
        assert mock_render.call_args.kwargs['ingrained_consent'] == 'Auspex'
        client.get(f'/cc-admin/sheet-imports/{plain}')
        assert mock_render.call_args.kwargs['ingrained_consent'] is None


def _fingerprint(app, draft_id):
    from app.blueprints.cc_admin import review_fingerprint
    with app.app_context():
        return review_fingerprint(db.session.get(CharacterDraft, draft_id))


def _rewrite(app, draft_id, data):
    with app.app_context():
        db.session.get(CharacterDraft, draft_id).character_data = json.dumps(data)
        db.session.commit()


def test_import_changed_after_the_review_opened_is_refused():
    app = _app()
    review_id = _seed_sheet_review(app, _seed_character(app), character_data=_INGRAINED_SHEET)
    seen = _fingerprint(app, review_id)
    _rewrite(app, review_id, {'clan': 'Toreador', 'flaws': [
        {'name': 'Ingrained Discipline', 'level': 0, 'detail': 'Auspex'},
        {'name': 'Ingrained Discipline', 'level': 0, 'detail': 'Celerity'}]})
    res, messages = _approve_import(app, review_id, {'ingrained_consent': '1', 'reviewed_fingerprint': seen})
    assert res.status_code == 302
    assert 'changed since you opened the review' in messages[0][1]
    assert _status(app, review_id) == 'sheet_review'
    assert _audit_details(app) == []


def test_import_with_a_matching_fingerprint_approves():
    app = _app()
    review_id = _seed_sheet_review(app, _seed_character(app), character_data=_INGRAINED_SHEET)
    res, _messages = _approve_import(app, review_id, {'ingrained_consent': '1',
                                                      'reviewed_fingerprint': _fingerprint(app, review_id)})
    assert res.status_code == 302
    assert _status(app, review_id) == 'approved'


def test_import_without_the_flaw_approves_with_its_fingerprint_and_not_with_a_wrong_one():
    app = _app()
    review_id = _seed_sheet_review(app, _seed_character(app))
    _res, messages = _approve_import(app, review_id, {'reviewed_fingerprint': 'wrong'})
    assert 'changed since you opened the review' in messages[0][1]
    assert _status(app, review_id) == 'sheet_review'
    _approve_import(app, review_id, {'reviewed_fingerprint': _fingerprint(app, review_id)})
    assert _status(app, review_id) == 'approved'


def test_import_approval_refuses_a_post_with_no_fingerprint_at_all():
    app = _app()
    review_id = _seed_sheet_review(app, _seed_character(app), character_data=_INGRAINED_SHEET)
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['authenticated'] = True
            sess['discord_name'] = 'teststaff'
        res = client.post(f'/cc-admin/sheet-imports/{review_id}/approve', data={'ingrained_consent': '1'})
        messages = get_flashed_messages(with_categories=True)
    assert res.status_code == 302
    assert 'changed since you opened the review' in messages[0][1]
    assert _status(app, review_id) == 'sheet_review'


def test_the_import_approval_audit_entry_follows_a_rename():
    from app.db_service import DBService
    app = _app()
    review_id = _seed_sheet_review(app, _seed_character(app))
    _approve_import(app, review_id)
    with app.app_context():
        DBService().rename_character('Emmet Brown', 'Emmet Vance')
        targets = [r.target_character for r in DbAuditLog.query.filter_by(action_type='sheet_import_approve')]
    assert targets == ['Emmet Vance']


def test_an_import_approved_after_a_rename_is_audited_under_the_current_name():
    # The import draft keeps the old name; the entry must name the linked
    # character as it is now, so a later rename of someone else reusing the old
    # name cannot move it.
    from app.db_service import DBService
    app = _app()
    char_id = _seed_character(app, 'Emmet Brown')
    review_id = _seed_sheet_review(app, char_id, character_name='Emmet Brown')
    with app.app_context():
        DBService().rename_character('Emmet Brown', 'Emmet Vance')
    _approve_import(app, review_id)
    _seed_character(app, 'Emmet Brown')
    with app.app_context():
        DBService().rename_character('Emmet Brown', 'Someone Else')
        targets = [r.target_character for r in DbAuditLog.query.filter_by(action_type='sheet_import_approve')]
    assert targets == ['Emmet Vance']
