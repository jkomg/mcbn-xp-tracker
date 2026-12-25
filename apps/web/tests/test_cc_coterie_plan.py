"""The optional coterie pick a player makes at character creation (#395, #429).

A player may name a coterie they plan to join, say they plan to form a new one, or
skip. The pick is a note in the draft's character_data (``coterie_plan``) that staff
read on the review page; nothing acts on it. It never blocks a save or a submit, so
a malformed value is normalised or dropped, never refused. Sessions here are a real
non-staff player (``_real_player``): ``_player_client`` sets ``authenticated``,
which ``is_staff()`` reads as staff.
"""
import json

import pytest

from app import cc_coterie_plan
from app.blueprints import character_creator as character_creator_module
from app.db import CharacterDraft, Coterie, CoterieMember, DbAuditLog, DbCharacter, db
from tests import test_atlas
from tests.test_cc_draft_lifecycle import (
    _DEFAULT_DATA, _app, _put, _real_player, _seed_draft, _staff_client,
)
from tests.test_cc_draft_review_page import _review_page
from tests.test_cc_draft_review_page import app as review_app  # noqa: F401  (pytest fixture)

PICK = cc_coterie_plan.FIELD


def _stored(app, draft_id):
    with app.app_context():
        return json.loads(db.session.get(CharacterDraft, draft_id).character_data)


def _submit(app, data, status='draft'):
    draft_id = _seed_draft(app, status=status, character_data=json.dumps(data))
    return _real_player(app).post(f'/api/cc/characters/{draft_id}/submit'), draft_id


# ── Submit is never blocked ──────────────────────────────────────────────────

@pytest.mark.parametrize('plan', [
    {'mode': 'join', 'name': 'Rose Court', 'note': 'invited by Ana'},
    {'mode': 'form', 'name': 'The Lamplighters', 'note': ''},
    {'mode': 'none', 'name': '', 'note': ''},
    None,  # no pick at all
])
def test_submit_succeeds_with_each_mode_and_with_none(plan):
    app = _app()
    data = dict(_DEFAULT_DATA) if plan is None else {**_DEFAULT_DATA, PICK: plan}
    res, draft_id = _submit(app, data)
    assert res.status_code == 200
    assert _stored(app, draft_id).get(PICK) == plan


@pytest.mark.parametrize('odd', [
    'Rose Court', 7, ['join'], True, {}, {'mode': 'recruit', 'name': 'x'},
    {'mode': ['join'], 'name': 'x'}, {'mode': 'join'}, {'mode': 'join', 'name': ''},
    {'mode': 'join', 'name': 12}, {'mode': 'form', 'name': {'a': 1}, 'note': [1]},
    {'mode': 'join', 'name': 'x' * 100000},
])
def test_submit_survives_a_malformed_pick_stored_by_hand(odd):
    """A draft edited outside the creator still submits; the pick just reads as nothing."""
    app = _app()
    res, draft_id = _submit(app, {**_DEFAULT_DATA, PICK: odd})
    assert res.status_code == 200
    assert _stored(app, draft_id)['sect'] == 'Camarilla'


def test_a_pick_creates_no_membership_dots_or_roster_row():
    app = _app()
    res, draft_id = _submit(app, {**_DEFAULT_DATA, PICK: {'mode': 'join', 'name': 'Rose Court'}})
    assert res.status_code == 200
    with app.app_context():
        assert CoterieMember.query.count() == 0
        assert DbCharacter.query.count() == 0


# ── What a save stores ───────────────────────────────────────────────────────

def test_a_save_keeps_the_three_fields_and_drops_anything_else():
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(_DEFAULT_DATA))
    res = _put(_real_player(app), draft_id, {**_DEFAULT_DATA, PICK: {
        'mode': 'join', 'name': 'Rose Court', 'note': 'hi',
        'coterie_id': 'abc-123', 'id': 5, 'members': ['x']}})
    assert res.status_code == 200
    assert _stored(app, draft_id)[PICK] == {'mode': 'join', 'name': 'Rose Court', 'note': 'hi'}


def test_a_none_pick_keeps_no_name_or_note():
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(_DEFAULT_DATA))
    _put(_real_player(app), draft_id, {**_DEFAULT_DATA, PICK: {'mode': 'none', 'name': 'Rose Court', 'note': 'x'}})
    assert _stored(app, draft_id)[PICK] == {'mode': 'none', 'name': '', 'note': ''}


def test_a_save_strips_control_characters_and_tidies_whitespace():
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(_DEFAULT_DATA))
    dirty = '  Rose\x00 \x07Court\u202e\u200b\n\t Two  '
    _put(_real_player(app), draft_id, {**_DEFAULT_DATA, PICK: {'mode': 'form', 'name': dirty, 'note': 'a\x1b[31mb\r\nc'}})
    assert _stored(app, draft_id)[PICK] == {'mode': 'form', 'name': 'Rose Court Two', 'note': 'a[31mb c'}


def test_a_save_caps_the_name_and_the_note():
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(_DEFAULT_DATA))
    _put(_real_player(app), draft_id, {**_DEFAULT_DATA, PICK: {
        'mode': 'join', 'name': 'n' * 500, 'note': 'm' * 5000}})
    stored = _stored(app, draft_id)[PICK]
    assert len(stored['name']) == cc_coterie_plan.NAME_MAX == 80
    assert len(stored['note']) == cc_coterie_plan.NOTE_MAX


@pytest.mark.parametrize('odd', [
    'Rose Court', 7, None, ['join'], True, {}, {'mode': 'recruit', 'name': 'x'}, {'mode': 7, 'name': 'x'},
    {'mode': 'JOIN', 'name': 'x'}, {'mode': 'join'}, {'mode': 'join', 'name': '   '},
    {'mode': 'join', 'name': '\x00\x01'}, {'mode': 'form', 'name': 12},
])
def test_a_malformed_pick_is_dropped_and_the_save_still_lands(odd):
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(_DEFAULT_DATA))
    res = _put(_real_player(app), draft_id, {**_DEFAULT_DATA, 'clan': 'Brujah', PICK: odd})
    assert res.status_code == 200
    stored = _stored(app, draft_id)
    assert PICK not in stored
    assert stored['clan'] == 'Brujah'


@pytest.mark.parametrize('body', [None, [], 'x', 5])
def test_a_save_whose_character_data_is_not_a_dict_does_not_crash(body):
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(_DEFAULT_DATA))
    res = _real_player(app).put(f'/api/cc/characters/{draft_id}', json={'character_data': body})
    assert res.status_code < 500


def test_a_save_without_a_pick_leaves_the_sheet_as_it_was():
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(_DEFAULT_DATA))
    _put(_real_player(app), draft_id, {**_DEFAULT_DATA, 'clan': 'Brujah'})
    assert PICK not in _stored(app, draft_id)


def test_the_pick_can_be_changed_and_cleared_after_submitting():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps({**_DEFAULT_DATA, PICK: {'mode': 'join', 'name': 'A'}}))
    client = _real_player(app)
    assert _put(client, draft_id, {**_DEFAULT_DATA, PICK: {'mode': 'form', 'name': 'B'}}).status_code == 200
    assert _stored(app, draft_id)[PICK] == {'mode': 'form', 'name': 'B', 'note': ''}
    assert _put(client, draft_id, {**_DEFAULT_DATA, PICK: {'mode': 'none'}}).status_code == 200
    assert _stored(app, draft_id)[PICK]['mode'] == 'none'


def test_a_staff_save_is_normalised_too():
    app = _app()
    draft_id = _seed_draft(app)
    assert _put(_staff_client(app), draft_id, {**_DEFAULT_DATA, PICK: {'mode': 'join', 'name': 'A\x00B', 'coterie_id': 9}}).status_code == 200
    assert _stored(app, draft_id)[PICK] == {'mode': 'join', 'name': 'AB', 'note': ''}


# ── The create path (the SPA's first autosave is a POST) ────────────────────

def _post(app, data):
    res = _real_player(app).post('/api/cc/characters', json={'character_name': 'Fiona', 'character_data': data})
    assert res.status_code == 201
    with app.app_context():
        return json.loads(db.session.get(CharacterDraft, res.get_json()['id']).character_data)


def test_a_create_writes_one_metadata_only_audit_entry():
    app = _app()
    res = _real_player(app).post('/api/cc/characters', json={
        'character_name': 'Fiona',
        'character_data': {**_DEFAULT_DATA, PICK: {'mode': 'join', 'name': 'Rose Court', 'note': 'secret'}}})
    assert res.status_code == 201
    draft_id = res.get_json()['id']
    with app.app_context():
        rows = DbAuditLog.query.filter_by(action_type='cc_draft_create').all()
        assert len(rows) == 1
        assert rows[0].target_character == 'Fiona'
        assert draft_id in rows[0].details
        assert 'Rose Court' not in rows[0].details and 'secret' not in rows[0].details


def test_a_create_keeps_the_three_fields_and_drops_anything_else():
    stored = _post(_app(), {**_DEFAULT_DATA, PICK: {
        'mode': 'join', 'name': 'Rose Court', 'note': 'hi', 'coterie_id': 'abc', 'id': 5}})
    assert stored[PICK] == {'mode': 'join', 'name': 'Rose Court', 'note': 'hi'}


def test_a_create_caps_the_name_and_the_note():
    stored = _post(_app(), {**_DEFAULT_DATA, PICK: {'mode': 'form', 'name': 'n' * 500, 'note': 'm' * 5000}})
    assert len(stored[PICK]['name']) == 80
    assert len(stored[PICK]['note']) == cc_coterie_plan.NOTE_MAX


def test_a_create_strips_control_characters():
    stored = _post(_app(), {**_DEFAULT_DATA, PICK: {
        'mode': 'join', 'name': 'Rose\x00 \x07Court\u202e\n', 'note': 'a\x1bb'}})
    assert stored[PICK] == {'mode': 'join', 'name': 'Rose Court', 'note': 'ab'}


@pytest.mark.parametrize('odd', [
    {'mode': 'recruit', 'name': 'x'}, {'mode': 7, 'name': 'x'}, 'Rose Court', 7, ['join'], None, {},
    {'mode': 'join'},
])
def test_a_create_drops_an_unknown_mode_or_a_non_dict_pick(odd):
    stored = _post(_app(), {**_DEFAULT_DATA, 'clan': 'Brujah', PICK: odd})
    assert PICK not in stored
    assert stored['clan'] == 'Brujah'


def test_a_create_without_a_pick_or_without_data_is_unchanged():
    app = _app()
    assert PICK not in _post(app, dict(_DEFAULT_DATA))
    res = _real_player(app).post('/api/cc/characters', json={'character_name': 'x'})
    assert res.status_code == 201


# ── The staff review page ────────────────────────────────────────────────────

def test_the_review_page_shows_a_join(review_app):  # noqa: F811
    body = _review_page(review_app, {**_DEFAULT_DATA, PICK: {'mode': 'join', 'name': 'Rose Court', 'note': 'via Ana'}})
    assert 'data-testid="coterie-plan"' in body
    assert 'Plans to join the coterie' in body
    assert 'data-testid="coterie-plan-name">Rose Court<' in body
    assert 'via Ana' in body
    assert 'Approving does not add them to a coterie' in body


def test_the_review_page_shows_a_new_coterie(review_app):  # noqa: F811
    body = _review_page(review_app, {**_DEFAULT_DATA, PICK: {'mode': 'form', 'name': 'The Lamplighters'}})
    assert 'Plans to form a new coterie' in body
    assert 'The Lamplighters' in body


def test_the_review_page_says_none_was_chosen_or_shows_nothing(review_app):  # noqa: F811
    assert 'data-testid="coterie-plan-none"' in _review_page(
        review_app, {**_DEFAULT_DATA, PICK: {'mode': 'none'}})
    absent = _review_page(review_app, dict(_DEFAULT_DATA))
    assert 'coterie-plan' not in absent


def test_the_review_page_escapes_the_pick(review_app):  # noqa: F811
    evil = '<script>alert(1)</script>'
    body = _review_page(review_app, {**_DEFAULT_DATA, PICK: {
        'mode': 'join', 'name': evil, 'note': '<img src=x onerror=alert(2)>'}})
    assert evil not in body
    assert '<img src=x' not in body
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in body
    assert '&lt;img src=x onerror=alert(2)&gt;' in body


def test_the_review_page_escapes_a_pick_that_was_never_normalised(review_app):  # noqa: F811
    """Stored by hand, past the save: the page normalises on read and still escapes."""
    body = _review_page(review_app, {**_DEFAULT_DATA, PICK: {
        'mode': 'form', 'name': '"><b id=x>bold</b>', 'coterie_id': '1'}})
    assert '<b id=x>' not in body
    assert '&lt;b id=x&gt;' in body


@pytest.mark.parametrize('odd', ['x', 7, [], {'mode': 'recruit'}, {'mode': 'join'}, {'mode': 'join', 'name': 5}])
def test_the_review_page_survives_a_malformed_pick(review_app, odd):  # noqa: F811
    body = _review_page(review_app, {**_DEFAULT_DATA, PICK: odd})
    assert 'data-testid="sect-value"' in body
    assert 'data-testid="coterie-plan"' not in body


def test_approving_a_draft_with_a_pick_links_and_moves_nothing():
    """Staff link the membership themselves: approval only files the character."""
    from tests.approve_helpers import approve_post
    app = _app()
    with app.app_context():
        # A real coterie by the name the player typed: even an exact match is not linked.
        db.session.add(Coterie(name='Rose Court', slug='rose-court', status='active',
                               chasse=1, lien=1, portillon=1))
        db.session.commit()
    draft_id = _seed_draft(app, status='submitted', character_data=json.dumps(
        {**_DEFAULT_DATA, PICK: {'mode': 'join', 'name': 'Rose Court', 'note': 'hi'}}))
    res = approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code in (200, 302)
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'
        assert DbCharacter.query.filter_by(character_name='Fiona Vale').count() == 1
        assert CoterieMember.query.count() == 0
        coterie = Coterie.query.one()
        assert (coterie.chasse, coterie.lien, coterie.portillon) == (1, 1, 1)


# ── The names list ───────────────────────────────────────────────────────────

def _list_app():
    app = test_atlas._app()
    app.register_blueprint(character_creator_module.bp)
    return app


def test_the_list_is_login_gated():
    app = _list_app()
    resp = test_atlas._client(app).get('/api/cc/coteries')
    assert resp.status_code == 302
    assert '/login' in resp.headers['Location']


def test_the_list_gives_names_only_of_public_active_coteries():
    app = _list_app()
    test_atlas._coterie(app, 'Rose Court', notes='secret plans', description='private blurb')
    test_atlas._coterie(app, 'Night Market')
    test_atlas._coterie(app, 'No Page Coterie', page=False)
    test_atlas._coterie(app, 'Disbanded Coterie', status='disbanded')
    test_atlas._coterie(app, 'Draft Page Coterie', page_status='draft')
    resp = test_atlas._client(app, test_atlas.PLAYER_ID).get('/api/cc/coteries')
    assert resp.status_code == 200
    assert resp.get_json() == {'coteries': ['Night Market', 'Rose Court']}
    text = resp.get_data(as_text=True)
    for secret in ('secret plans', 'private blurb', 'No Page', 'Disbanded', 'Draft Page',
                   '123456789012345678', 'About Rose Court', 'wiki'):
        assert secret not in text
    assert 'private' in resp.headers['Cache-Control'] and 'no-store' in resp.headers['Cache-Control']


def test_the_list_is_empty_when_there_are_no_public_coteries():
    app = _list_app()
    resp = test_atlas._client(app, test_atlas.PLAYER_ID).get('/api/cc/coteries')
    assert resp.get_json() == {'coteries': []}


# ── The helper on its own ────────────────────────────────────────────────────

def test_normalise_pick_is_total():
    for odd in (None, 0, 'x', [], {}, {'mode': None}, object, 3.5):
        assert cc_coterie_plan.normalise_pick(odd) is None
        assert cc_coterie_plan.review_pick({PICK: odd}) is None
    assert cc_coterie_plan.review_pick('not a dict') is None
    assert cc_coterie_plan.sanitise_character_data('not a dict') == 'not a dict'
    assert cc_coterie_plan.sanitise_character_data(None) is None
