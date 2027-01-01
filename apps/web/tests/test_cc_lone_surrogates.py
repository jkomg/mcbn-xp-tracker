"""Lone UTF-16 surrogates in a draft must not 500 staff or reach the roster (#555).

``json.loads`` accepts ``"Allies\\ud800"``, but the string cannot be encoded into a
response, so the staff review page crashed. Saves now refuse such text with a 400
and store nothing; drafts already stored this way still open, list and send back,
and approve refuses and leaves the draft unchanged.
"""
import html
import json
import re

import pytest
from flask import get_flashed_messages

from app.cc_normalize import scrub_unencodable_text, unencodable_text_problem
from app.db import CharacterDraft, DbAuditLog, DbCharacter, DbCharacterBackground, db
from tests.approve_helpers import approve_post
from tests.sheet_editor_helpers import sheet_fields
from tests.test_cc_draft_lifecycle import _DEFAULT_DATA, _app, _player_client, _seed_draft, _staff_client
from tests.test_cc_draft_review_page import _review_page
from tests.test_cc_draft_review_page import app as review_app  # noqa: F401,F811  (pytest fixture)

_BAD = 'Allies\ud800'

_BODIES = {
    'background name': {'character_name': 'Fiona', 'character_data': {
        **_DEFAULT_DATA, 'backgrounds': [{'name': _BAD, 'level': 2}]}},
    'character name': {'character_name': 'Fiona\udc00', 'character_data': dict(_DEFAULT_DATA)},
    'nested story': {'character_name': 'Fiona', 'character_data': {
        **_DEFAULT_DATA, 'story': {'chapters': [{'text': ['ok', 'bad \ud83d']}]}}},
    'dict key': {'character_name': 'Fiona', 'character_data': {**_DEFAULT_DATA, 'bad\ud800key': 1}},
    'nested dict key': {'character_name': 'Fiona', 'character_data': {
        **_DEFAULT_DATA, 'story': {'x\udfff': 'fine'}}},
}
_STORED = {k: v['character_data'] for k, v in _BODIES.items() if k != 'character name'}


def _post_raw(client, method, url, body):
    # json.dumps writes the surrogate as an escape, exactly as a real client does.
    return getattr(client, method)(url, data=json.dumps(body), content_type='application/json')


@pytest.mark.parametrize('body', _BODIES.values(), ids=_BODIES.keys())
def test_create_refuses_and_stores_nothing(body):
    app = _app()
    res = _post_raw(_player_client(app), 'post', '/api/cc/characters', body)
    assert res.status_code == 400
    assert res.get_json()['code'] == 'unencodable_text'
    assert 'cannot be saved' in res.get_json()['error']
    with app.app_context():
        assert CharacterDraft.query.count() == 0


@pytest.mark.parametrize('body', _BODIES.values(), ids=_BODIES.keys())
def test_save_refuses_and_leaves_the_draft_alone(body):
    app = _app()
    raw = json.dumps(_DEFAULT_DATA)
    draft_id = _seed_draft(app, status='draft', character_data=raw)
    with app.app_context():
        audits = DbAuditLog.query.count()
    res = _post_raw(_player_client(app), 'put', f'/api/cc/characters/{draft_id}', body)
    assert res.status_code == 400
    assert res.get_json()['code'] == 'unencodable_text'
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.character_data == raw
        assert draft.character_name == 'Fiona Vale'
        assert DbAuditLog.query.count() == audits


def test_staff_save_is_refused_too():
    app = _app()
    draft_id = _seed_draft(app, status='submitted')
    res = _post_raw(_staff_client(app), 'put', f'/api/cc/characters/{draft_id}', _BODIES['dict key'])
    assert res.status_code == 400


def test_clean_text_with_real_astral_characters_still_saves():
    app = _app()
    data = {**_DEFAULT_DATA, 'story': 'caf\u00e9 \U0001f9db'}
    res = _post_raw(_player_client(app), 'post', '/api/cc/characters',
                    {'character_name': 'Zo\u00eb', 'character_data': data})
    assert res.status_code == 201


def test_helpers_find_the_text_wherever_it_hides():
    assert unencodable_text_problem({'a': [{'b': 'x\ud800'}]}) == 'a[0].b'
    assert unencodable_text_problem({'k\ud800': 1})
    assert unencodable_text_problem({'a': ['fine', 3, None, {'b': 'caf\u00e9'}]}) == ''
    assert scrub_unencodable_text({'k\ud800': ['a\udc00b']}) == {'k\ufffd': ['a\ufffdb']}


# ── Drafts already stored with a lone surrogate ────────────────────────────

@pytest.mark.parametrize('data', _STORED.values(), ids=_STORED.keys())
def test_review_page_opens(review_app, data):  # noqa: F811
    body = _review_page(review_app, data)
    assert '/request-revision' in body


def test_review_page_shows_a_replacement_mark(review_app):  # noqa: F811
    body = _review_page(review_app, _STORED['background name'])
    assert 'Allies\ufffd' in body


@pytest.mark.parametrize('data', _STORED.values(), ids=_STORED.keys())
def test_send_back_works(data):
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(data))
    res = _staff_client(app).post(
        f'/cc-admin/drafts/{draft_id}/request-revision', data={'revision_notes': 'x'})
    assert res.status_code in (200, 302)
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'revision_requested'


@pytest.mark.parametrize('data', _STORED.values(), ids=_STORED.keys())
def test_approve_refuses_and_changes_nothing(data):
    app = _app()
    raw = json.dumps(data)
    draft_id = _seed_draft(app, character_data=raw)
    with app.app_context():
        audits = DbAuditLog.query.count()
    res = approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code == 302
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'submitted'
        assert draft.character_data == raw
        assert draft.roster_character_id is None
        assert DbCharacter.query.count() == 0
        assert DbCharacterBackground.query.count() == 0
        assert DbAuditLog.query.count() == audits


# ── Real templates: drafts list, sheet imports, living sheet ───────────────

@pytest.fixture
def page_app():
    """A minimal app whose pages render from the real templates (base.html stubbed)."""
    import os

    from flask import Blueprint, Flask
    from jinja2 import ChoiceLoader, DictLoader, FileSystemLoader

    import app as app_module
    from app.blueprints import cc_admin as cc_admin_module
    from app.blueprints import player as player_module
    from app.blueprints import roster as roster_module
    from app.blueprints.character_creator import bp as cc_bp
    from app.db_service import DBService

    app = Flask(__name__)
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
                      SQLALCHEMY_TRACK_MODIFICATIONS=False, SECRET_KEY='test',
                      WTF_CSRF_ENABLED=False)
    templates = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')
    app.jinja_loader = ChoiceLoader([
        DictLoader({'base.html': '{% block content %}{% endblock %}'}),
        FileSystemLoader(templates),
    ])
    app.jinja_env.globals['csrf_token'] = lambda: 'token'
    db.init_app(app)
    service = DBService(sheets_client=None)
    for module in (app_module, cc_admin_module, player_module, roster_module):
        module.db_service = service
    dash = Blueprint('dashboard', __name__)
    for name in ('login', 'index', 'logout', 'clear_view_as'):
        dash.add_url_rule(f'/{name}', name, lambda: '')
    app.register_blueprint(dash)
    app.register_blueprint(cc_admin_module.bp)
    app.register_blueprint(player_module.bp, url_prefix='/player')
    app.register_blueprint(cc_bp)  # after player, as in create_app: both claim /player/<name>/sheet
    app.register_blueprint(roster_module.bp, url_prefix='/roster')
    with app.app_context():
        db.create_all()
    return app


def _staff(app):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['discord_name'] = 'teststaff'
        sess['staff_user'] = 'teststaff'
    return client


def _character(app, name='Emmet Brown'):
    with app.app_context():
        char = DbCharacter(character_name=name, age_category='Neonate', active=True, status='active')
        db.session.add(char)
        db.session.commit()
        return char.id


def _sheet_draft(app, char_id, status, raw, name='Emmet Brown'):
    with app.app_context():
        draft = CharacterDraft(player_discord_id='111', character_name=name, status=status,
                               roster_character_id=char_id, character_data=raw)
        db.session.add(draft)
        db.session.commit()
        return draft.id


_LEGACY = json.dumps({'clan': 'Toreador\ud800', 'merits': [{'name': 'Looks\ud800', 'level': 1}]})


def test_drafts_list_renders_a_stored_surrogate(page_app):
    _seed_draft(page_app, character_data=json.dumps({**_DEFAULT_DATA, 'clan': 'Toreador\ud800'}))
    res = _staff(page_app).get('/cc-admin/drafts')
    assert res.status_code == 200
    assert 'Toreador\ufffd' in res.get_data(as_text=True)


def test_sheet_import_review_renders_a_stored_surrogate(page_app):
    draft_id = _sheet_draft(page_app, _character(page_app), 'sheet_review', _LEGACY)
    res = _staff(page_app).get(f'/cc-admin/sheet-imports/{draft_id}')
    assert res.status_code == 200
    assert 'Looks\ufffd' in res.get_data(as_text=True)


def test_sheet_import_approve_refuses_and_changes_nothing(page_app):
    char_id = _character(page_app)
    old_id = _sheet_draft(page_app, char_id, 'approved', '{"clan": "Old"}')
    draft_id = _sheet_draft(page_app, char_id, 'sheet_review', _LEGACY)
    with page_app.app_context():
        audits = DbAuditLog.query.count()
    res = approve_post(_staff(page_app), f'/cc-admin/sheet-imports/{draft_id}/approve')
    assert res.status_code == 302
    assert res.headers['Location'].endswith(f'/cc-admin/sheet-imports/{draft_id}')
    with page_app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'sheet_review'
        assert draft.character_data == _LEGACY
        assert draft.approved_by is None
        assert db.session.get(CharacterDraft, old_id).status == 'approved'
        assert DbAuditLog.query.count() == audits


def test_living_sheet_renders_a_stored_surrogate(page_app):
    _sheet_draft(page_app, _character(page_app), 'approved', _LEGACY)
    res = _staff(page_app).get('/player/Emmet Brown/sheet')
    assert res.status_code == 200
    assert 'Looks\ufffd' in res.get_data(as_text=True)


def test_character_page_renders_a_stored_surrogate(page_app):
    _sheet_draft(page_app, _character(page_app), 'approved', _LEGACY)
    res = _staff(page_app).get('/player/Emmet Brown')
    assert res.status_code == 200
    assert '\ufffd' in res.get_data(as_text=True)


def test_rod_import_refuses_a_surrogate(page_app):
    char_id = _character(page_app)
    with page_app.app_context():
        db.session.get(DbCharacter, char_id).player_discord = '111'
        db.session.commit()
        audits = DbAuditLog.query.count()
    client = _staff(page_app)
    with client:
        res = client.post('/player/Emmet Brown/import-sheet', data={
            'sheet_json': json.dumps({'attributes': {}, 'name': 'Emmet\ud800'})})
        flashed = get_flashed_messages(with_categories=True)
    assert res.status_code == 200
    assert [c for c, _ in flashed] == ['danger']
    assert 'cannot be saved' in flashed[0][1]
    with page_app.app_context():
        assert CharacterDraft.query.count() == 0
        assert DbAuditLog.query.count() == audits


def test_staff_sheet_edit_refuses_a_surrogate(page_app):
    char_id = _character(page_app)
    old = _sheet_draft(page_app, char_id, 'approved', '{"clan": "Old"}')
    client = _staff(page_app)
    with client:
        res = client.post('/roster/Emmet Brown/edit-sheet', data={
            'sheet_json': json.dumps({'clan': 'Toreador', 'merits': ['x\ud800']}),
            **sheet_fields(page_app, 'Emmet Brown')})
        flashed = get_flashed_messages(with_categories=True)
    assert res.status_code == 200
    assert [c for c, _ in flashed] == ['danger']
    assert 'cannot be saved' in flashed[0][1]
    with page_app.app_context():
        assert db.session.get(CharacterDraft, old).character_data == '{"clan": "Old"}'
        assert CharacterDraft.query.count() == 1


def test_sheet_editor_shows_the_stored_text_and_an_unedited_save_is_refused(page_app):
    char_id = _character(page_app)
    draft_id = _sheet_draft(page_app, char_id, 'approved', _LEGACY)
    client = _staff(page_app)
    page = client.get('/roster/Emmet Brown/edit-sheet').get_data(as_text=True)
    textarea = html.unescape(re.search(r'<textarea[^>]*name="sheet_json"[^>]*>(.*?)</textarea>',
                                       page, re.S).group(1))
    # The escape, as stored, not a replacement mark (a list beside the editor may show one).
    assert '\ufffd' not in textarea and 'Looks\\ud800' in textarea
    with client:
        res = client.post('/roster/Emmet Brown/edit-sheet', data={'sheet_json': textarea,
                                                              **sheet_fields(page_app, 'Emmet Brown')})
        flashed = get_flashed_messages(with_categories=True)
    assert res.status_code == 200
    assert 'cannot be saved' in flashed[0][1]
    with page_app.app_context():
        stored = db.session.get(CharacterDraft, draft_id).character_data
        assert stored == _LEGACY
        assert '\ufffd' not in stored


def test_a_scrubbed_specialty_cannot_remove_a_different_entry(page_app):
    raw = json.dumps({'skill_specialties': {'athletics': ['Jump\ud800', 'Jump\ufffd']}})
    char_id = _character(page_app)
    draft_id = _sheet_draft(page_app, char_id, 'approved', raw)
    client = _staff(page_app)
    page = client.get('/roster/Emmet Brown/edit-sheet').get_data(as_text=True)
    # The broken entry has no Remove form; the clean one keeps its own.
    assert page.count('data-testid="specialty-unremovable"') == 1
    removes = re.findall(r'<input type="hidden" name="specialty" value="([^"]*)"', page)
    assert removes == ['Jump\ufffd']
    assert page.count('value="remove"') == 1
    # Only the literal U+FFFD entry goes; the surrogate one stays.
    res = client.post('/roster/Emmet Brown/skill-specialty',
                      data={'action': 'remove', 'skill': 'athletics', 'specialty': 'Jump\ufffd',
                            **sheet_fields(page_app, 'Emmet Brown')})
    assert res.status_code == 302
    with page_app.app_context():
        stored = db.session.get(CharacterDraft, draft_id).character_data
        assert json.loads(stored) == {'skill_specialties': {'athletics': ['Jump\ud800']}}
