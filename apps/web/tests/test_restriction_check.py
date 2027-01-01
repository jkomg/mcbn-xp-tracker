"""Approving a cult merit or loresheet asks the storyteller to tick that they checked its
restrictions. Nothing is refused for a missing faction, and the tick is in the audit entry."""
import json

import pytest

from app import restriction_check
from app.blueprints import cc_admin
from app.cc_background_stories import _read_catalog
from app.db import DbAuditLog, DbSpendRequest, db
from tests.test_background_owners import _item, _roster_app
from tests.test_cc_draft_lifecycle import _DEFAULT_DATA, _seed_draft
from tests.test_cc_draft_lifecycle import _app as _creator_app
from tests.test_cc_draft_lifecycle import _staff_client as _creator_staff
from tests.test_sheet_import_approval import (  # noqa: F401  (fixture)
    _app as _import_app, _approve_import, _audit_details, _db_service, _seed_character, _seed_sheet_review, _status,
)
from tests.test_spend_approval_atomic import NAME, _staff, _state
from tests.test_spend_reversal_plan import ADVANTAGE
from tests.approve_helpers import approve_post

BUILT = cc_admin._CATALOG_JSON


@pytest.fixture(autouse=True)
def _built_catalogue(_stand_in_loresheet_catalog, oblivion_catalogue, monkeypatch):
    """The catalogue the build writes, which lists the real loresheets."""
    monkeypatch.setattr(cc_admin, '_CATALOG_JSON', BUILT)
    cc_admin._read_loresheet_catalog.cache_clear()


SHEET = {'clan': 'Toreador', 'skills': {}, 'skill_specialties': {}, 'backgrounds': [], 'flaws': [], 'merits': []}


def _asked(monkeypatch, category, trait, new=1):
    app = _roster_app(SHEET, monkeypatch)
    with app.app_context():
        db.session.add(DbSpendRequest(character_name=NAME, trait_name=trait, spend_category=category, status='Pending',
                                      current_dots=0, new_dots=new, xp_cost=3 * new, justification='x'))
        db.session.commit()
    return app


def _approvals(app):
    with app.app_context():
        return [r.details for r in DbAuditLog.query.filter_by(action_type='approve_spend')]


def test_every_listed_loresheet_is_in_the_catalogue():
    assert restriction_check.CULT_LORESHEETS <= {e['id'] for e in _read_catalog()[0]}


@pytest.mark.parametrize('category, trait, name', [
    (ADVANTAGE, 'bull-slayer', 'Bull-Slayer'), ('Loresheet', 'bahari', 'The Bahari')])
def test_a_flagged_purchase_needs_the_tick(category, trait, name, monkeypatch):
    app = _asked(monkeypatch, category, trait)
    staff = _staff(app)
    assert 'data-testid="restriction-check"' in staff.get('/spends/1').get_data(as_text=True)
    for ticked in ({}, {'restrictions_checked': 'on'}):
        page = staff.post('/spends/1/approve', data={'verified_cost': 3, **ticked}, follow_redirects=True).get_data(as_text=True)
        assert f'checked the restrictions on {name}' in page and _state(app)['statuses'] == ['Pending']
    staff.post('/spends/bulk-approve', data={'spend_ids': ['1']})
    assert _state(app)['statuses'] == ['Pending'] and _approvals(app) == []
    staff.post('/spends/1/approve', data={'verified_cost': 3, 'restrictions_checked': '1', 'notes': 'Stolen lore.'})
    assert _state(app)['statuses'] == ['Approved']
    assert f'Checked the restrictions on {name}. Stolen lore.' in _approvals(app)[0]


@pytest.mark.parametrize('category, trait', [(ADVANTAGE, 'Beautiful'), ('Loresheet', 'Theo Bell'), ('Skill', 'Bull-Slayer')])
def test_anything_else_is_approved_as_before(category, trait, monkeypatch):
    app = _asked(monkeypatch, category, trait)
    assert 'restriction-check' not in _staff(app).get('/spends/1').get_data(as_text=True)
    with app.app_context():
        assert restriction_check.spend_checks(category, trait) == []


@pytest.mark.parametrize('category, trait', [(ADVANTAGE, 'Bull-Slayer'), ('Loresheet', 'The Bahari'), (ADVANTAGE, 'Mystic of the Void 2')])
def test_the_pending_list_has_the_tick_too(category, trait, monkeypatch):
    page = _staff(_asked(monkeypatch, category, trait)).get('/spends/').get_data(as_text=True)
    assert 'id="restrictions_checked-1" value="1" required' in page and 'for="restrictions_checked-1"' in page


def test_a_cult_loresheet_still_shows_what_its_dot_gives(monkeypatch):
    page = _staff(_asked(monkeypatch, 'Loresheet', 'The Bahari')).post(
        '/spends/1/approve', data={'verified_cost': 3, 'restrictions_checked': '1'}).get_data(as_text=True)
    assert 'Dangerous Reputation' in page


CULTIST = {'merits': [_item('Bull-Slayer', 1)], 'loresheet_purchases': [{'loresheet_id': 'bahari', 'dot': 1}]}


def test_a_new_character_needs_it_once_for_everything_flagged():
    app = _creator_app()
    draft_id = _seed_draft(app, character_data=json.dumps({**_DEFAULT_DATA, **CULTIST}))
    staff = _creator_staff(app)
    approve_post(staff, f'/cc-admin/drafts/{draft_id}/approve')
    with app.app_context():
        assert DbAuditLog.query.filter_by(action_type='cc_draft_approve').count() == 0
    approve_post(staff, f'/cc-admin/drafts/{draft_id}/approve', data={'restrictions_checked': '1'})
    with app.app_context():
        entry = DbAuditLog.query.filter_by(action_type='cc_draft_approve').one().details
    assert 'Checked the restrictions on Bull-Slayer, The Bahari' in entry


def test_so_does_a_sheet_import():
    app = _import_app()
    review = _seed_sheet_review(app, _seed_character(app), character_data=json.dumps({'clan': 'Toreador', **CULTIST}))
    _res, messages = _approve_import(app, review)
    assert 'Bull-Slayer, The Bahari' in messages[0][1] and _status(app, review) == 'sheet_review'
    _approve_import(app, review, {'restrictions_checked': '1'})
    assert _status(app, review) == 'approved' and 'Checked the restrictions on Bull-Slayer' in _audit_details(app)[0]
