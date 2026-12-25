"""Malformed ``backgrounds`` containers must not 500 staff (#552).

``character_data`` is client-authored JSON, so ``backgrounds`` can be a number,
string or object instead of a list, and its entries can be anything. Staff must
still open the review page and send the draft back; approve must refuse with a
message and leave the draft and the roster untouched.
"""
import json
from unittest.mock import patch

import pytest

from app import cc_xp

from app.db import CharacterDraft, DbAuditLog, DbCharacter, DbCharacterBackground, db
from tests.approve_helpers import approve_post
from tests.test_cc_draft_lifecycle import _DEFAULT_DATA, _app, _seed_draft, _staff_client
from tests.test_cc_draft_review_page import _review_page
from tests.test_cc_draft_review_page import app as review_app  # noqa: F401,F811  (pytest fixture)

_ODD = [
    7, 'x', {}, {'name': 'Allies', 'level': 2}, [7], [None], ['x'], [[]],
    [{'name': 7}], [{'name': 'Allies', 'level': 'abc'}], [{'level': 'abc'}],
    [{'name': 'Allies', 'level': []}], [{'name': 'Allies', 'level': True}],
    [{'name': 'Allies', 'level': 2}, 7],
    # A name that is present but unusable, on an entry with dots, must not vanish.
    [{'name': None, 'level': 2}], [{'name': '', 'level': 2}], [{'name': '   ', 'level': 2}],
    [{'level': 2}], [{'name': [], 'level': 2}],
    # Non-finite and absurd ratings (json.dumps writes Infinity/NaN, loads reads them back).
    [{'name': 'Allies', 'level': 1e309}], [{'name': 'Allies', 'level': float('-inf')}],
    [{'name': 'Allies', 'level': float('nan')}], [{'name': 'Allies', 'level': 10 ** 400}],
    # Fractional levels would lose dots if truncated; whole floats are refused too.
    [{'name': 'Allies', 'level': 0.5}], [{'name': 'Allies', 'level': 2.5}],
    [{'name': 'Allies', 'level': 2.0}], [{'name': 'Allies', 'level': '3.0'}],
    [{'name': 'Allies', 'level': '1e2'}], [{'name': '!!!', 'level': 2}],
    [{'name': 'Allies', 'level': 101}], [{'name': 'Allies', 'level': '9' * 400}],
]
_IDS = [f'backgrounds={odd!r}' for odd in _ODD]
_DATA = [{**_DEFAULT_DATA, 'backgrounds': odd} for odd in _ODD]


@pytest.mark.parametrize('data', _DATA, ids=_IDS)
def test_staff_can_open_the_review_page(review_app, data):  # noqa: F811
    body = _review_page(review_app, data)
    assert 'data-testid="backgrounds-problem"' in body
    assert '/request-revision' in body


@pytest.mark.parametrize('data', _DATA, ids=_IDS)
def test_approve_refuses_and_changes_nothing(data):
    app = _app()
    raw = json.dumps(data)
    draft_id = _seed_draft(app, character_data=raw)
    with app.app_context():
        audits_before = DbAuditLog.query.count()
    res = approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code in (200, 302)
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status != 'approved'
        assert draft.character_data == raw
        assert draft.roster_character_id is None
        assert DbCharacter.query.count() == 0
        assert DbCharacterBackground.query.count() == 0
        assert DbAuditLog.query.count() == audits_before


@pytest.mark.parametrize('data', _DATA, ids=_IDS)
def test_staff_can_send_the_draft_back(data):
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(data))
    res = _staff_client(app).post(
        f'/cc-admin/drafts/{draft_id}/request-revision', data={'revision_notes': 'x'})
    assert res.status_code in (200, 302)
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'revision_requested'
        assert DbAuditLog.query.filter_by(action_type='cc_draft_request_revision').count() == 1


def test_a_clean_draft_still_approves():
    app = _app()
    data = {**_DEFAULT_DATA, 'backgrounds': [{'name': 'Allies', 'level': '2'}, {'name': 'Fame'}]}
    draft_id = _seed_draft(app, character_data=json.dumps(data))
    approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'
        assert [(b.background_name, b.dots_total) for b in DbCharacterBackground.query.all()] \
            == [('Allies', 2)]


@pytest.mark.parametrize('data', _DATA, ids=_IDS)
def test_pricing_takes_any_backgrounds_value(data):
    assert cc_xp.compute_budget(data) >= 0
    cc_xp.compute_spent(data)
    assert 0 <= cc_xp.compute_banked_xp(data)


@pytest.mark.parametrize('data', _DATA, ids=_IDS)
def test_staff_can_open_the_drafts_list(data):
    app = _app()
    _seed_draft(app, character_data=json.dumps(data))
    with patch('app.blueprints.cc_admin.render_template', return_value=''):
        assert _staff_client(app).get('/cc-admin/drafts').status_code == 200


def _approved_rows(app, backgrounds):
    data = {**_DEFAULT_DATA, 'backgrounds': backgrounds}
    draft_id = _seed_draft(app, character_data=json.dumps(data))
    approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'
        return sorted((b.background_name, b.dots_total) for b in DbCharacterBackground.query.all())


@pytest.mark.parametrize('backgrounds, expected', [
    ([], []),
    (None, []),
    ([{'name': 'Allies', 'level': 2}], [('Allies', 2)]),
    ([{'name': ' Allies ', 'level': '3'}], [('Allies', 3)]),
    # Accepted but writes nothing, on purpose: no dots, so no row.
    ([{'name': 'Fame'}], []),
    ([{'name': 'Fame', 'level': None}, {'name': 'Haven', 'level': 0}], []),
    ([{}, {'name': '', 'level': ''}], []),
    ([{'name': 'Allies', 'level': -1}], []),
    # Same name twice keeps the higher rating, whatever the case or spacing,
    # in either order (the roster keys backgrounds by db_service._background_key).
    ([{'name': 'Allies', 'level': 1}, {'name': 'Allies', 'level': 3}], [('Allies', 3)]),
    ([{'name': 'Allies', 'level': 3}, {'name': 'allies', 'level': 1}], [('Allies', 3)]),
    ([{'name': 'allies', 'level': 1}, {'name': ' ALLIES ', 'level': 3}], [('ALLIES', 3)]),
    ([{'name': 'Allies', 'level': 2}, {'name': 'Allies!', 'level': 1}], [('Allies', 2)]),
])
def test_every_accepted_entry_is_written_or_ignored_for_a_reason(backgrounds, expected):
    from app.cc_background_stories import backgrounds_problem
    assert backgrounds_problem({'backgrounds': backgrounds}) == ''
    assert _approved_rows(_app(), backgrounds) == expected


def test_overflow_and_roster_agree_on_case_different_duplicates():
    from app.cc_background_stories import background_overflow, roster_backgrounds
    data = {'backgrounds': [{'name': 'Allies', 'level': 3}, {'name': 'allies', 'level': 5}]}
    assert roster_backgrounds(data) == [('allies', 5)]
    assert background_overflow(data) == []
