"""Follow-ups from #555 (#557): specialty removal, wiki stats text, spend ingress."""
import json
from types import SimpleNamespace

import pytest

from app.character_sheet import _generate_stats_markdown, _spend_text_unencodable, patch_character_draft
from app.db import CharacterDraft, DbAuditLog, db
from tests.test_api_requester_authz import FakeSheets, _app, _auth
from tests.test_cc_lone_surrogates import _character, _sheet_draft, _staff
from tests.test_cc_lone_surrogates import page_app  # noqa: F401,F811  (pytest fixture)
from tests.sheet_editor_helpers import sheet_fields

_URL = '/roster/Emmet Brown/skill-specialty'


def _remove(client, specialty):
    return client.post(_URL, data={'action': 'remove', 'skill': 'athletics', 'specialty': specialty,
                                   **sheet_fields(client.application, 'Emmet Brown')})


def _specialties(app, draft_id):
    with app.app_context():
        data = json.loads(db.session.get(CharacterDraft, draft_id).character_data)
        return data['skill_specialties']['athletics']


def _seed(app, entries):
    raw = json.dumps({'skill_specialties': {'athletics': entries}})
    return _sheet_draft(app, _character(app), 'approved', raw)


@pytest.mark.parametrize('asked, left', [('jump', ['Jump']), ('Jump', ['jump'])])
def test_remove_prefers_the_exact_match(page_app, asked, left):  # noqa: F811
    draft_id = _seed(page_app, ['Jump', 'jump'])
    assert _remove(_staff(page_app), asked).status_code == 302
    assert _specialties(page_app, draft_id) == left


def test_remove_falls_back_to_a_single_case_insensitive_match(page_app):  # noqa: F811
    draft_id = _seed(page_app, ['Jump', 'Climb'])
    assert _remove(_staff(page_app), 'jump').status_code == 302
    assert _specialties(page_app, draft_id) == ['Climb']


def test_remove_ambiguous_case_refuses_and_changes_nothing(page_app):  # noqa: F811
    from flask import get_flashed_messages
    draft_id = _seed(page_app, ['Jump', 'jUMP'])
    client = _staff(page_app)
    with page_app.app_context():
        audits = DbAuditLog.query.count()
    with client:
        res = _remove(client, 'JUMP')
        flashed = get_flashed_messages(with_categories=True)
    assert res.status_code == 302
    assert flashed[0][0] == 'danger' and 'differ only in case' in flashed[0][1]
    assert _specialties(page_app, draft_id) == ['Jump', 'jUMP']
    with page_app.app_context():
        assert DbAuditLog.query.count() == audits


def test_add_refuses_a_case_insensitive_duplicate(page_app):  # noqa: F811
    draft_id = _seed(page_app, ['Jump'])
    res = _staff(page_app).post(_URL, data={'action': 'add', 'skill': 'athletics', 'specialty': 'jump',
                                            **sheet_fields(page_app, 'Emmet Brown')})
    assert res.status_code == 302
    assert _specialties(page_app, draft_id) == ['Jump']


def test_wiki_stats_scrub_stored_surrogates_without_touching_the_sheet():
    data = {
        'merits': [{'name': 'Looks\ud800', 'level': 1}],
        'disciplines': [{'discipline': 'auspex', 'name': 'Sense\udc00', 'level': 1}],
    }
    md = _generate_stats_markdown(data)
    md.encode('utf-8')  # must not raise
    assert 'Looks\ufffd' in md and 'Sense\ufffd' in md
    assert data['merits'][0]['name'] == 'Looks\ud800'  # input untouched


def _api_spend(**over):
    body = {
        'characterName': 'Alice', 'spendCategory': 'Skill Specialty', 'traitName': 'Athletics',
        'powerName': 'Jump', 'currentDots': 0, 'newDots': 1, 'justification': 'Bot flow',
        'isInClan': False, 'requesterDiscordId': '111111111111111111',
        'requesterDiscordName': 'alice-user',
    }
    body.update(over)
    return json.dumps(body)


@pytest.mark.parametrize('field', ['traitName', 'powerName', 'justification', 'characterName'])
def test_api_spend_refuses_lone_surrogates(field):
    fake = FakeSheets()
    app = _app(fake)
    with app.test_client() as client:
        res = client.post('/api/spends', headers=_auth(), data=_api_spend(**{field: 'Bad\ud800'}),
                          content_type='application/json')
    assert res.status_code == 400
    assert res.get_json()['code'] == 'unencodable_text'
    assert field in res.get_json()['error']
    assert not fake.spends and not fake.audit


def test_api_spend_still_accepts_clean_text():
    fake = FakeSheets()
    with _app(fake).test_client() as client:
        res = client.post('/api/spends', headers=_auth(), data=_api_spend(powerName='Jump \u2603'),
                          content_type='application/json')
    assert res.status_code == 201


def test_patch_backstop_skips_unencodable_spend_text(page_app):  # noqa: F811
    raw = json.dumps({'skill_specialties': {'athletics': ['Climb']}})
    draft_id = _sheet_draft(page_app, _character(page_app), 'approved', raw)
    spend = SimpleNamespace(character_name='Emmet Brown', spend_category='Skill Specialty',
                            trait_name='Athletics', power_name='Jump\ud800', new_dots=1, current_dots=0)
    assert _spend_text_unencodable(spend, spend.power_name)
    with page_app.app_context():
        assert patch_character_draft(spend) is False
    assert _specialties(page_app, draft_id) == ['Climb']


def test_form_decoding_cannot_deliver_a_surrogate(page_app):  # noqa: F811
    from flask import request
    with page_app.test_request_context('/x', method='POST',
                                       data=b'power_name=Jump%ED%A0%80',
                                       content_type='application/x-www-form-urlencoded'):
        value = request.form['power_name']
    value.encode('utf-8')  # replaced, never a lone surrogate


@pytest.mark.parametrize('entries, asked, left', [
    ([' Jump ', ' jump '], ' Jump ', [' jump ']),
    ([' Jump ', ' jump '], 'Jump', [' jump ']),
    ([' Jump ', ' Jump '], ' Jump ', [' Jump ']),
    ([' Jump '], ' Jump ', []),
    (['Jump', 'Jump'], 'Jump', ['Jump']),
])
def test_remove_handles_padded_entries(page_app, entries, asked, left):  # noqa: F811
    draft_id = _seed(page_app, entries)
    assert _remove(_staff(page_app), asked).status_code == 302
    assert _specialties(page_app, draft_id) == left


def test_api_spend_error_names_the_spend_request():
    fake = FakeSheets()
    with _app(fake).test_client() as client:
        res = client.post('/api/spends', headers=_auth(), data=_api_spend(powerName='Bad\ud800'),
                          content_type='application/json')
    assert res.get_json()['error'].startswith('The spend request contains text')


def test_reverse_patch_backstop_skips_unencodable_spend_text(page_app):  # noqa: F811
    from app.character_sheet import reverse_character_sheet_patch
    raw = json.dumps({'skill_specialties': {'athletics': ['Jump\ud800', 'Climb']}})
    draft_id = _sheet_draft(page_app, _character(page_app), 'approved', raw)
    spend = SimpleNamespace(character_name='Emmet Brown', spend_category='Skill Specialty',
                            trait_name='Athletics', power_name='Jump\ud800', new_dots=1, current_dots=0)
    with page_app.app_context():
        assert reverse_character_sheet_patch(spend) is False
        assert json.loads(db.session.get(CharacterDraft, draft_id).character_data) == json.loads(raw)
