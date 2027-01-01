"""Follow-ups from #557 (#560): approval sheet warning, API surrogate guards, odd specialties."""
import itertools
import json
import time

import pytest
from flask import get_flashed_messages

import app as app_module
from app.blueprints.spends import NOT_PATCHED_NOTE
from app.db import CharacterDraft, DbAuditLog, DbCharacter, DbSpendRequest, WikiPage, db
from tests.test_cc_lone_surrogates import _character, _sheet_draft, _staff
from tests.test_cc_lone_surrogates import page_app  # noqa: F401,F811  (pytest fixture)
from tests.sheet_editor_helpers import sheet_fields
from tests.test_plot_scenes_api import (
    CHANNEL, GUILD, ROLE_A, STAFF, _requester, app_ctx,  # noqa: F401
)
from tests.test_spends_skill_specialty_approval import _app as _spends_app
from tests.test_spends_skill_specialty_approval import _seed as _seed_sheet
from tests.test_spends_skill_specialty_approval import _staff_client

# --- 1. approval warns when the sheet patch matched nothing -----------------

_WARNING = 'sheet was not updated'


def _submit(app, name='Specialized Sam', power='Quickdraw'):
    with app.app_context():
        app_module.db_service.submit_spend_request(
            character_name=name, spend_category='Skill Specialty', trait_name='Firearms',
            current_dots=0, new_dots=1, is_in_clan=False, justification='Practice',
            power_name=power,
        )
        return DbSpendRequest.query.order_by(DbSpendRequest.id.desc()).first().id


def _seed_without_sheet(app, name='Sheetless Sue'):
    with app.app_context():
        db.session.add(DbCharacter(character_name=name, active=True, status='active', creation_xp=20))
        db.session.commit()


def _warnings(flashed):
    return [m for cat, m in flashed if cat == 'warning']


def test_approval_that_patches_the_sheet_shows_no_warning():
    app = _spends_app()
    _seed_sheet(app)
    row_id = _submit(app)
    client = _staff_client(app)
    with client:
        res = client.post(f'/spends/{row_id}/approve', data={'verified_cost': '3'})
        flashed = get_flashed_messages(with_categories=True)
    assert res.status_code == 302
    assert not _warnings(flashed)
    with app.app_context():
        data = json.loads(CharacterDraft.query.filter_by(status='approved').first().character_data)
        assert data['skill_specialties']['firearms'] == ['Quickdraw']


def test_approval_that_matches_no_sheet_still_approves_and_warns():
    app = _spends_app()
    _seed_without_sheet(app)
    row_id = _submit(app, name='Sheetless Sue')
    client = _staff_client(app)
    with client:
        res = client.post(f'/spends/{row_id}/approve', data={'verified_cost': '3'})
        flashed = get_flashed_messages(with_categories=True)
    assert res.status_code == 302
    warned = _warnings(flashed)
    assert len(warned) == 1 and _WARNING in warned[0] and "Sheetless Sue's sheet manually" in warned[0]
    assert any(cat == 'success' for cat, _ in flashed)
    with app.app_context():
        assert DbSpendRequest.query.get(row_id).status == 'Approved'
        assert app_module.db_service.get_xp_totals('Sheetless Sue')['total_spends'] == 3
        assert DbAuditLog.query.one().details.endswith(NOT_PATCHED_NOTE)


def test_bulk_approval_warns_for_unpatched_spends_only():
    app = _spends_app()
    _seed_sheet(app)
    _seed_without_sheet(app)
    ok_id = _submit(app)
    bad_id = _submit(app, name='Sheetless Sue')
    client = _staff_client(app)
    with client:
        res = client.post('/spends/bulk-approve', data={'spend_ids': [str(ok_id), str(bad_id)]})
        flashed = get_flashed_messages(with_categories=True)
    assert res.status_code == 302
    warned = _warnings(flashed)
    assert len(warned) == 1
    assert 'Sheetless Sue / Firearms' in warned[0] and 'Specialized Sam' not in warned[0]
    with app.app_context():
        assert DbSpendRequest.query.get(ok_id).status == 'Approved'
        assert DbSpendRequest.query.get(bad_id).status == 'Approved'
        assert {r.target_character: NOT_PATCHED_NOTE in r.details for r in DbAuditLog.query} == {
            'Specialized Sam': False, 'Sheetless Sue': True}


# --- 2. lone surrogates are refused before any write ------------------------

_BAD = 'bad\ud800'


# Its own nonce prefix: the replay cache is process-wide, and the plot-scene tests
# (imported here for their fixture) mint theirs from a separate counter.
_nonce = itertools.count(1)


def _write_headers():
    return {
        'Authorization': 'Bearer write-token',
        'X-Request-Timestamp': str(int(time.time())),
        'X-Request-Nonce': f'followups-560-{next(_nonce)}',
    }


def _post(client, url, body):
    return client.post(url, headers=_write_headers(), data=json.dumps(body), content_type='application/json')


def _refused(res):
    assert res.status_code == 400, res.get_data(as_text=True)
    assert res.get_json()['code'] == 'unencodable_text'
    assert 'cannot be saved' in res.get_json()['error']


def test_wiki_page_refuses_a_lone_surrogate_and_stores_nothing(app_ctx):  # noqa: F811
    with app_ctx.test_client() as client:
        res = _post(client, '/api/wiki/page', {'slug': 'x', 'title': 'X', 'body_markdown': _BAD})
        _refused(res)
        assert 'body_markdown' in res.get_json()['error']
        clean = _post(client, '/api/wiki/page', {'slug': 'x', 'title': 'X', 'body_markdown': 'ok \u2603'})
        assert clean.status_code == 201
    assert WikiPage.query.count() == 1


def test_wiki_page_update_refuses_a_lone_surrogate(app_ctx):  # noqa: F811
    with app_ctx.test_client() as client:
        assert _post(client, '/api/wiki/page', {'slug': 'x', 'title': 'X', 'body_markdown': 'old'}).status_code == 201
        _refused(_post(client, '/api/wiki/page', {'slug': 'x', 'title': 'X', 'body_markdown': _BAD}))
    assert WikiPage.query.filter_by(slug='x').one().body_markdown == 'old'


def test_plot_export_refuses_a_lone_surrogate(app_ctx):  # noqa: F811
    with app_ctx.test_client() as client:
        res = _post(client, f'/api/plots/{ROLE_A}/export',
                    {'title': 'T', 'bodyMarkdown': _BAD, **_requester()})
    _refused(res)
    assert WikiPage.query.count() == 0


def test_plot_scene_start_and_end_refuse_a_lone_surrogate(app_ctx):  # noqa: F811
    from app.db import PlotScene
    with app_ctx.test_client() as client:
        start = _post(client, '/api/plot-scenes/start', {
            'guildId': GUILD, 'channelId': CHANNEL, 'startMessageId': '400000000000000001',
            'plots': [{'roleId': ROLE_A, 'name': _BAD}], **_requester()})
        end = _post(client, '/api/plot-scenes/end', {
            'channelId': CHANNEL, 'endMessageId': '400000000000000099',
            'participants': [{'discordId': STAFF, 'displayName': _BAD, 'messageCount': 1}],
            **_requester()})
    _refused(start)
    _refused(end)
    assert PlotScene.query.count() == 0


@pytest.mark.parametrize('url, body', [
    ('/api/claims', {'characterName': 'A', 'playPeriod': 'x', 'categories': {}, 'requesterDiscordId': STAFF}),
    ('/api/boons', {'creditorCharacterName': 'A', 'debtorCharacterName': 'B', 'tier': 'trivial',
                    'reason': _BAD, 'requesterDiscordId': STAFF}),
    ('/api/scene-requests', {'characterName': 'A', 'spcName': 'B', 'justification': _BAD,
                             'requesterDiscordId': STAFF}),
    ('/api/rumors', {'discovery': 'x', 'rumorText': _BAD, 'roll': '1', 'kind': 'x',
                     'requesterCharacterName': 'A', 'requesterDiscordId': STAFF}),
    ('/api/contact-threads', {'senderCharacterName': 'A', 'recipientCharacterNames': ['B'], 'body': _BAD,
                              'requesterDiscordId': STAFF}),
    ('/api/contact-threads/1/messages', {'senderCharacterName': 'A', 'body': _BAD,
                                         'requesterDiscordId': STAFF}),
    ('/api/roster/character', {'character_name': _BAD, 'clan': 'Brujah'}),
])
def test_other_bot_routes_refuse_a_lone_surrogate_before_any_write(app_ctx, url, body):  # noqa: F811
    if url == '/api/claims':
        body = {**body, 'justification': _BAD}
    with app_ctx.test_client() as client:
        res = _post(client, url, body)
    _refused(res)
    assert DbAuditLog.query.count() == 0


def test_roster_patch_and_rename_refuse_a_lone_surrogate(app_ctx):  # noqa: F811
    db.session.add(DbCharacter(character_name='Astrid', active=True, status='active'))
    db.session.commit()
    with app_ctx.test_client() as client:
        patch = client.patch('/api/roster/character/Astrid', headers=_write_headers(),
                             data=json.dumps({'clan': _BAD}), content_type='application/json')
        rename = _post(client, '/api/roster/character/Astrid/rename', {'new_name': _BAD})
    _refused(patch)
    _refused(rename)
    assert DbCharacter.query.filter_by(character_name='Astrid').count() == 1
    assert DbAuditLog.query.count() == 0


# --- 3. a non-string specialty entry no longer crashes add and remove -------

_URL = '/roster/Emmet Brown/skill-specialty'


def _seed_entries(app, entries):
    raw = json.dumps({'skill_specialties': {'athletics': entries}})
    return _sheet_draft(app, _character(app), 'approved', raw)


def _stored(app, draft_id):
    with app.app_context():
        return json.loads(db.session.get(CharacterDraft, draft_id).character_data)['skill_specialties']['athletics']


def _edit(app, action, specialty):
    return _staff(app).post(_URL, data={'action': action, 'skill': 'athletics', 'specialty': specialty,
                                        **sheet_fields(app, 'Emmet Brown')})


def test_add_with_non_string_entries_stored(page_app):  # noqa: F811
    draft_id = _seed_entries(page_app, [7, None, 'Climb'])
    assert _edit(page_app, 'add', 'Jump').status_code == 302
    assert _stored(page_app, draft_id) == [7, None, 'Climb', 'Jump']


def test_add_duplicate_is_still_refused_next_to_non_string_entries(page_app):  # noqa: F811
    draft_id = _seed_entries(page_app, [7, None, 'Climb'])
    assert _edit(page_app, 'add', 'climb').status_code == 302
    assert _stored(page_app, draft_id) == [7, None, 'Climb']


@pytest.mark.parametrize('asked', ['jump', 'Jump'])
def test_remove_with_non_string_entries_stored(page_app, asked):  # noqa: F811
    draft_id = _seed_entries(page_app, [7, None, 'Jump'])
    assert _edit(page_app, 'remove', asked).status_code == 302
    assert _stored(page_app, draft_id) == [7, None]


def test_remove_of_a_missing_specialty_with_non_string_entries_changes_nothing(page_app):  # noqa: F811
    draft_id = _seed_entries(page_app, [7, None])
    assert _edit(page_app, 'remove', 'Jump').status_code == 302
    assert _stored(page_app, draft_id) == [7, None]
