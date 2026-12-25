"""Hand-edited drafts with non-string text fields must not 500 staff (#542).

``character_data`` is client-authored JSON, so a string field can arrive as a
number, list, dict, null or bool. Staff must still be able to open the review
page, approve (which may refuse, but not crash) and send the draft back.
"""
import json

from unittest.mock import patch

import pytest

from app import cc_xp
from app.db import CharacterDraft, db
from tests.approve_helpers import approve_post
from tests.test_cc_draft_lifecycle import _DEFAULT_DATA, _app, _seed_draft, _staff_client
from tests.test_cc_draft_review_page import _review_page
from tests.test_cc_draft_review_page import app as review_app  # noqa: F401,F811  (pytest fixture)

_ODD = [7, [], {}, None, True]
_FIELDS = ['age_category', 'clan', 'sect']


def _status(app, draft_id):
    with app.app_context():
        return db.session.get(CharacterDraft, draft_id).status


def _cases():
    for field in _FIELDS:
        for odd in _ODD:
            yield {**_DEFAULT_DATA, field: odd}, f'{field}={odd!r}'
    # The in-memoriam ancilla branch is the one that reads age_category first.
    for odd in _ODD:
        yield {**_DEFAULT_DATA, 'age_category': odd,
               'in_memoriam': {'use_standard': False, 'total_xp': 30}}, f'im age={odd!r}'
    odd_im = [7, [], 'x', True, [7, 'x']] + [
        {'use_standard': False, 'era_xp_spends': spends}
        for spends in (7, 'x', {}, [7, None, 'x'], [{'pool': 'free', 'xp_cost': 'x'}])
    ]
    for odd in odd_im:
        yield {**_DEFAULT_DATA, 'age_category': 'ancilla', 'in_memoriam': odd}, f'ancilla im={odd!r}'
    for odd in _ODD:
        yield {**_DEFAULT_DATA, 'backgrounds': [{'name': odd, 'level': 2}]}, f'bg name={odd!r}'
        yield {**_DEFAULT_DATA, 'predatorType': odd}, f'predatorType={odd!r}'


_CASES = list(_cases())
_IDS = [label for _, label in _CASES]
_DATA = [data for data, _ in _CASES]


@pytest.mark.parametrize('data', _DATA, ids=_IDS)
def test_pricing_takes_any_json_value(data):
    assert cc_xp.compute_budget(data) >= 0
    cc_xp.compute_spent(data)
    assert 0 <= cc_xp.compute_banked_xp(data)


@pytest.mark.parametrize('data', _DATA, ids=_IDS)
def test_staff_can_open_the_review_page(review_app, data):  # noqa: F811
    # Renders the real template; _review_page asserts a 200.
    assert _review_page(review_app, data)


@pytest.mark.parametrize('data', _DATA, ids=_IDS)
def test_approve_may_refuse_but_never_crashes(data):
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(data))
    res = approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code in (200, 302)


@pytest.mark.parametrize('data', _DATA, ids=_IDS)
def test_staff_can_send_the_draft_back(data):
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(data))
    res = _staff_client(app).post(
        f'/cc-admin/drafts/{draft_id}/request-revision', data={'revision_notes': 'x'})
    assert res.status_code in (200, 302)
    assert _status(app, draft_id) == 'revision_requested'


@pytest.mark.parametrize('data', _DATA, ids=_IDS)
def test_staff_can_open_the_drafts_list(data):
    app = _app()
    _seed_draft(app, character_data=json.dumps(data))
    with patch('app.blueprints.cc_admin.render_template', return_value=''):
        assert _staff_client(app).get('/cc-admin/drafts').status_code == 200
