"""Merits and flaws that need a player-written detail (#482).

Folkloric Bane, Grief Phobia and the rest in packages/rules/merit_flaw_details.json
mean nothing without their subject. A player's submit is refused while one is
missing, so is a later save of a draft in review, and the text is cleaned and
escaped wherever it is shown. The creator's side is
apps/character-app/src/test/meritFlawDetails.test.tsx.
"""

import json
import os
import re
from datetime import datetime, timezone

import pytest
from flask import Blueprint, Flask
from flask_wtf.csrf import CSRFProtect
from jinja2 import ChoiceLoader, DictLoader, FileSystemLoader

import app as app_module
import app.blueprints.cc_admin as cc_admin_module
from app.blueprints import player as player_module
from app.blueprints.cc_admin import bp as cc_admin_bp
from app.blueprints.character_creator import bp as character_creator_bp
from app.cc_merit_detail import (
    DETAIL_MAX_LENGTH,
    DETAIL_PROMPTS,
    clean_text_detail,
    detail_problems,
    detail_review_flags,
    predator_pick_items,
    with_detail,
)
from app.character_sheet import _generate_stats_markdown
from app.db import CharacterDraft, DbCharacter, db
from app.db_service import DBService
from tests.test_cc_draft_lifecycle import (
    _DEFAULT_DATA,
    _app,
    _player_client,
    _put,
    _real_player,
    _seed_draft,
    _staff_client,
)

_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')
_STATIC_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'static')

REPORTED = ['Grief Phobia', 'Folkloric Bane', 'Folkloric Block', 'Remarkable Feature',
            'Object of Power', 'Cursed Object']

# Anything that could break out of the page, the sheet's wiki section or Discord.
HOSTILE = '<script>alert(1)</script> **bold** [x](https://evil.example) @everyone <@123> `tick`'


def _item(name='Folkloric Bane', detail='Silver', kind='flaw', level=1):
    entry = {'name': name, 'level': level, 'summary': 's', 'excludes': [], 'type': kind}
    if detail is not None:
        entry['detail'] = detail
    return entry


def _sheet(flaws=(), merits=(), picked=(), **extra):
    return {**_DEFAULT_DATA, 'flaws': list(flaws), 'merits': list(merits),
            'predatorType': {'name': 'Osiris', 'pickedMeritsAndFlaws': list(picked)}, **extra}


# ── The shared list ──────────────────────────────────────────────────────────

def test_the_six_reported_merits_and_flaws_are_on_the_list():
    for name in REPORTED:
        assert name in DETAIL_PROMPTS and DETAIL_PROMPTS[name].endswith('?')


def test_the_list_is_pinned_so_dropping_one_fails():
    # The creator's test pins the prompts too (meritFlawDetails.test.tsx).
    assert sorted(DETAIL_PROMPTS) == sorted([
        'Grief Phobia', 'Folkloric Bane', 'Folkloric Block', 'Remarkable Feature', 'Object of Power',
        'Cursed Object', 'Prey Exclusion', 'Prey Exclusion (another scene)', 'Outdated Preference',
        'Addiction', 'Hopeless Addiction', 'High-functioning addict', 'Knowledge Hungry', 'Soothed Beast',
        'False Love', 'Custodian of History', 'Bull-Slayer', 'Linguistics', 'Banned From...',
        'Inherited Bane', 'Baneful Blood', 'Clan Curse', 'Discipline Affinity'])
    assert len(DETAIL_PROMPTS) == 23
    assert 'staff will confirm or create' in DETAIL_PROMPTS['Soothed Beast']
    assert 'Salubri' in DETAIL_PROMPTS['Baneful Blood']


# ── Length is counted in code points, as the creator does ────────────────────

def test_sixty_one_emoji_are_accepted_whole():
    emoji = '\U0001F980' * 61
    assert detail_problems(_sheet([_item(detail=emoji)])) == []
    assert clean_text_detail(emoji) == emoji


def test_119_ascii_and_one_emoji_are_exactly_the_limit():
    text = 'a' * 119 + '\U0001F980'
    assert detail_problems(_sheet([_item(detail=text)])) == []
    assert clean_text_detail(text) == text


def test_121_code_points_are_refused_and_a_cap_never_splits_a_pair():
    assert len(detail_problems(_sheet([_item(detail='a' * 120 + '\U0001F980')]))) == 1
    assert clean_text_detail('\U0001F980' * 200) == '\U0001F980' * 120


def test_the_list_does_not_hold_ingrained_discipline():
    # It has its own Discipline picker and checks (#475).
    assert 'Ingrained Discipline' not in DETAIL_PROMPTS


# ── Cleaning ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('raw,shown', [
    ('Silver (and holy water)', 'Silver (and holy water)'),
    ('**bold** and _italic_', 'bold and italic'),
    ('@everyone <@123456> look', 'everyone 123456 look'),
    ('<!-- /CHARACTER_SHEET -->', '!-- /CHARACTER SHEET --'),
    ('line one\nline two\t\ttabbed', 'line one line two tabbed'),
    ('  padded  ', 'padded'),
    ('rtl\u202eoverride\u200bzero', 'rtl override zero'),
])
def test_clean_text_detail(raw, shown):
    assert clean_text_detail(raw) == shown


def test_clean_text_detail_caps_the_length_and_drops_non_strings():
    assert len(clean_text_detail('x' * 500)) == DETAIL_MAX_LENGTH
    for bad in (None, 5, ['a'], {'a': 1}, True):
        assert clean_text_detail(bad) == ''


def test_with_detail_shows_a_detail_only_for_a_name_on_the_list():
    assert with_detail(_item(detail='Silver **now**')) == 'Folkloric Bane (Silver now)'
    assert with_detail(_item(detail=None)) == 'Folkloric Bane'
    assert with_detail(_item('Beautiful', 'tall', 'merit')) == 'Beautiful'


def test_the_ingrained_discipline_detail_is_unchanged():
    assert with_detail(_item('Ingrained Discipline', 'Auspex')) == 'Ingrained Discipline (Auspex)'
    assert with_detail(_item('Ingrained Discipline', 'Sorcery')) == 'Ingrained Discipline'


# ── What counts as a missing detail ──────────────────────────────────────────

@pytest.mark.parametrize('detail', [None, '', '   ', '\n\t', '***', 5, ['Silver'], {'a': 1}, True])
def test_a_missing_blank_or_non_string_detail_is_a_problem(detail):
    problems = detail_problems(_sheet([_item(detail=detail)]))
    assert problems == ['Folkloric Bane needs an answer to "What is the bane?"']


def test_a_detail_over_the_limit_is_a_problem_and_one_at_it_is_not():
    assert detail_problems(_sheet([_item(detail='x' * DETAIL_MAX_LENGTH)])) == []
    assert detail_problems(_sheet([_item(detail=f'  {"x" * DETAIL_MAX_LENGTH}  ')])) == []
    assert len(detail_problems(_sheet([_item(detail='x' * (DETAIL_MAX_LENGTH + 1))]))) == 1


def test_a_merit_is_checked_as_well_as_a_flaw():
    problems = detail_problems(_sheet(merits=[_item('Object of Power', None, 'merit')]))
    assert problems == ['Object of Power needs an answer to "What is the object?"']


def test_a_predator_type_pick_is_checked_but_a_grant_is_not():
    picked = _item('Folkloric Block', None)
    assert len(detail_problems(_sheet(picked=[picked]))) == 1
    assert detail_problems(_sheet(picked=[{**picked, 'detail': 'Running water'}])) == []
    # What a predator type grants outright carries its own subject in its summary.
    assert detail_problems(_sheet(predator_type_grants=[
        {'name': 'Prey Exclusion', 'level': 1, 'type': 'flaw', 'background': False}])) == []


def test_malformed_sheets_do_not_raise():
    for data in (None, 5, [], {'flaws': 'x'}, {'merits': [5, None, 'x']},
                 {'predatorType': 'Osiris'}, {'predatorType': {'pickedMeritsAndFlaws': 3}}):
        assert detail_problems(data) == []


# ── Submit ───────────────────────────────────────────────────────────────────

def _submit(data):
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(data))
    res = _player_client(app).post(f'/api/cc/characters/{draft_id}/submit')
    return res, app, draft_id


@pytest.mark.parametrize('name', REPORTED)
def test_submit_refuses_each_reported_one_without_a_detail(name):
    kind = 'merit' if name == 'Object of Power' else 'flaw'
    item = _item(name, None, kind)
    data = _sheet(merits=[item]) if kind == 'merit' else _sheet(flaws=[item])
    res, app, draft_id = _submit(data)
    assert res.status_code == 422
    body = res.get_json()
    assert body['code'] == 'missing_merit_detail'
    assert name in body['error'] and DETAIL_PROMPTS[name] in body['error']
    assert body['missing'] == [f'{name} needs an answer to "{DETAIL_PROMPTS[name]}"']
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'draft'


@pytest.mark.parametrize('detail', [None, '', '   ', 5, ['Silver'], 'x' * (DETAIL_MAX_LENGTH + 1)])
def test_submit_refuses_a_detail_that_is_missing_blank_not_text_or_too_long(detail):
    res, app, draft_id = _submit(_sheet([_item(detail=detail)]))
    assert res.status_code == 422
    assert res.get_json()['code'] == 'missing_merit_detail'
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'draft'


def test_submit_names_every_entry_still_to_fill_in():
    res, _app_, _id = _submit(_sheet([_item(detail=None), _item('Grief Phobia', None)],
                                     picked=[_item('Folkloric Block', None)]))
    assert res.status_code == 422
    assert len(res.get_json()['missing']) == 3


def test_submit_refuses_a_predator_type_pick_without_its_detail():
    res, _app_, _id = _submit(_sheet(picked=[_item('Folkloric Bane', None)]))
    assert res.status_code == 422 and res.get_json()['code'] == 'missing_merit_detail'


def test_submit_accepts_a_sheet_with_every_detail_given():
    res, app, draft_id = _submit(_sheet(
        [_item(detail='Silver')], [_item('Object of Power', 'Lucky dice', 'merit')],
        picked=[_item('Folkloric Block', 'Running water')]))
    assert res.status_code == 200 and res.get_json()['status'] == 'submitted'
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'submitted'


def test_submit_accepts_a_detail_at_the_limit():
    res, _app_, _id = _submit(_sheet([_item(detail='x' * DETAIL_MAX_LENGTH)]))
    assert res.status_code == 200


def test_submit_accepts_a_predator_grant_that_names_its_own_subject():
    res, _app_, _id = _submit(_sheet(predator_type_grants=[
        {'name': 'Prey Exclusion', 'level': 1, 'type': 'flaw', 'background': False}]))
    assert res.status_code == 200


def test_submit_without_any_of_them_is_unchanged():
    res, _app_, _id = _submit(_sheet(merits=[_item('Beautiful', None, 'merit', 2)]))
    assert res.status_code == 200


# ── A player's later save of a draft in review ───────────────────────────────

_GOOD = _sheet([_item(detail='Silver')])


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
@pytest.mark.parametrize('sheet', [
    _sheet([_item(detail=None)]),
    _sheet([_item(detail='   ')]),
    _sheet([_item(detail=7)]),
    _sheet([_item(detail='x' * (DETAIL_MAX_LENGTH + 1))]),
    _sheet(picked=[_item('Folkloric Block', None)]),
    _sheet(merits=[_item('Cursed Object', None, 'merit')]),
], ids=['missing', 'blank', 'number', 'too-long', 'predator-pick', 'merit'])
def test_player_put_to_a_draft_in_review_refuses_a_missing_detail(status, sheet):
    app = _app()
    draft_id = _seed_draft(app, status=status, character_data=json.dumps(_GOOD))
    res = _put(_real_player(app), draft_id, sheet)
    assert res.status_code == 422
    body = res.get_json()
    assert body['code'] == 'missing_merit_detail' and body['error'] and body['missing']
    with app.app_context():
        stored = json.loads(db.session.get(CharacterDraft, draft_id).character_data)
        assert stored['flaws'][0]['detail'] == 'Silver'


def test_player_put_to_a_draft_in_review_passes_with_the_details_given():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_GOOD))
    changed = _sheet([_item(detail='Garlic')])
    assert _put(_real_player(app), draft_id, changed).status_code == 200
    with app.app_context():
        assert json.loads(db.session.get(CharacterDraft, draft_id).character_data)['flaws'][0]['detail'] == 'Garlic'


def test_player_put_without_one_of_them_is_unchanged():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_GOOD))
    assert _put(_real_player(app), draft_id, _sheet([])).status_code == 200


def test_autosave_of_a_plain_draft_is_not_held_to_the_check():
    # Mid-creation saves are incomplete by nature; only a draft in review is checked.
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(_GOOD))
    assert _put(_real_player(app), draft_id, _sheet([_item(detail=None)])).status_code == 200


def test_staff_save_of_a_draft_in_review_is_not_held_to_the_check():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_GOOD))
    assert _put(_staff_client(app), draft_id, _sheet([_item(detail=None)])).status_code == 200


def test_a_save_holding_one_of_them_is_bound_to_the_status_it_was_loaded_in():
    """A plain-draft autosave skips the check; if a submit lands before the write,
    that unchecked sheet must not end up submitted."""
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(_GOOD))
    fired = []

    def flip(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith('UPDATE CHARACTER_DRAFTS') and not fired:
            fired.append(True)
            cursor.execute("UPDATE character_drafts SET status = 'submitted'")

    event.listen(Engine, 'before_cursor_execute', flip)
    try:
        res = _put(_real_player(app), draft_id, _sheet([_item(detail=None)]))
    finally:
        event.remove(Engine, 'before_cursor_execute', flip)
    assert fired
    assert res.status_code == 409 and res.get_json()['code'] == 'draft_status_conflict'
    with app.app_context():
        stored = json.loads(db.session.get(CharacterDraft, draft_id).character_data)
        assert stored['flaws'][0]['detail'] == 'Silver'


# ── The Starting XP purchase carries a detail the creator uses (round 2) ─────

def _bought(name='Linguistics', detail='Latin', dots=1, frm=0, kind='merit'):
    p = {'kind': kind, 'name': name, 'dots': dots, 'from': frm}
    if detail is not None:
        p['detail'] = detail
    return p


def _with_purchase(sheet_detail, purchase, name='Linguistics', level=1, on_sheet=True):
    merits = [_item(name, sheet_detail, 'merit', level)] if on_sheet else []
    return _sheet(merits=merits, cc_xp_purchases=[purchase] if purchase else [])


_PURCHASE_REFUSED = [
    pytest.param(_with_purchase('Latin', _bought(detail='***')), id='purchase-cleans-to-nothing'),
    pytest.param(_with_purchase('Latin', _bought(detail=None)), id='purchase-detail-missing'),
    pytest.param(_with_purchase('Latin', _bought(detail='   ')), id='purchase-detail-blank'),
    pytest.param(_with_purchase('Latin', _bought(detail=7)), id='purchase-detail-not-text'),
    pytest.param(_with_purchase('Latin', _bought(detail='x' * (DETAIL_MAX_LENGTH + 1))), id='purchase-too-long'),
    pytest.param(_with_purchase(None, _bought(detail='Latin'), on_sheet=False), id='no-sheet-entry'),
    pytest.param(_with_purchase('Greek', _bought(detail='Latin')), id='mismatch'),
    pytest.param(_with_purchase(None, _bought(detail=None)), id='neither-has-one'),
]


@pytest.mark.parametrize('sheet', _PURCHASE_REFUSED)
def test_submit_refuses_a_starting_xp_purchase_the_creator_would_not_accept(sheet):
    res, app, draft_id = _submit(sheet)
    assert res.status_code == 422
    assert res.get_json()['code'] == 'missing_merit_detail' and res.get_json()['missing']
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'draft'


def test_submit_accepts_a_matching_pair_even_if_cleaned_differently():
    for sheet_detail, bought in (('Latin', 'Latin'), ('Latin', ' **Latin** ')):
        res, _a, _i = _submit(_with_purchase(sheet_detail, _bought(detail=bought)))
        assert res.status_code == 200, res.get_json()


def test_submit_accepts_a_raise_that_carries_a_copy_of_the_held_detail():
    # Object of Power taken at Freebies with "A sword", raised here: the creator copies
    # the held detail onto the purchase (ccPurchases.ts buyOne), so it agrees.
    sheet = _sheet(merits=[_item('Object of Power', 'A sword', 'merit', 2)],
                   cc_xp_purchases=[_bought('Object of Power', 'A sword', dots=1, frm=1)])
    res, _a, _i = _submit(sheet)
    assert res.status_code == 200, res.get_json()


@pytest.mark.parametrize('purchase_detail', [None, '***', '', 'A shield'], ids=['none', 'bad', 'empty', 'mismatch'])
def test_a_raise_is_held_to_the_same_rule_as_any_purchase(purchase_detail):
    # No exemption for `from` above 0: a replay may rebuild the item from this purchase.
    sheet = _sheet(merits=[_item('Object of Power', 'A sword', 'merit', 2)],
                   cc_xp_purchases=[_bought('Object of Power', purchase_detail, dots=1, frm=1)])
    assert _submit(sheet)[0].status_code == 422


_ORDER_REPRO = _sheet(merits=[_item('Object of Power', 'A sword', 'merit', 2)],
                      cc_xp_purchases=[_bought('Object of Power', '***', dots=1, frm=1),
                                       _bought('Object of Power', 'A sword', dots=1, frm=0)])


def test_the_reviewers_two_purchase_repro_is_refused_on_submit():
    assert _submit(_ORDER_REPRO)[0].status_code == 422


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_the_reviewers_two_purchase_repro_is_refused_on_a_players_put(status):
    app = _app()
    draft_id = _seed_draft(app, status=status, character_data=json.dumps(_with_purchase('Latin', _bought())))
    res = _put(_real_player(app), draft_id, _ORDER_REPRO)
    assert res.status_code == 422 and res.get_json()['code'] == 'missing_merit_detail'


def test_two_purchases_that_agree_with_the_entry_are_accepted():
    # Not Object of Power: it is capped at 2 dots (#485), and this is about details.
    ok = _sheet(merits=[_item('Remarkable Feature', 'A sword', 'merit', 3)],
                cc_xp_purchases=[_bought('Remarkable Feature', 'A sword', dots=1, frm=1),
                                 _bought('Remarkable Feature', ' **A sword** ', dots=1, frm=2)])
    assert _submit(ok)[0].status_code == 200


def test_a_purchase_not_on_the_list_asks_nothing():
    # Resources needs no detail, so a purchase of it carries none and none is wanted.
    sheet = _sheet(cc_xp_purchases=[_bought('Resources', None, kind='background')])
    res, _a, _i = _submit(sheet)
    assert res.status_code == 200


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
@pytest.mark.parametrize('sheet', _PURCHASE_REFUSED)
def test_player_put_to_a_draft_in_review_refuses_a_bad_purchase(status, sheet):
    app = _app()
    good = _with_purchase('Latin', _bought())
    draft_id = _seed_draft(app, status=status, character_data=json.dumps(good))
    res = _put(_real_player(app), draft_id, sheet)
    assert res.status_code == 422 and res.get_json()['code'] == 'missing_merit_detail'
    with app.app_context():
        stored = json.loads(db.session.get(CharacterDraft, draft_id).character_data)
        assert stored['cc_xp_purchases'][0]['detail'] == 'Latin'


def test_player_put_to_a_draft_in_review_passes_with_a_good_purchase():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_with_purchase('Latin', _bought())))
    changed = _with_purchase('Greek', _bought(detail='Greek'))
    assert _put(_real_player(app), draft_id, changed).status_code == 200


def test_staff_save_of_a_draft_in_review_is_not_held_to_the_purchase_check():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_with_purchase('Latin', _bought())))
    assert _put(_staff_client(app), draft_id, _with_purchase('Greek', _bought(detail='Latin'))).status_code == 200


def test_autosave_of_a_plain_draft_is_not_held_to_the_purchase_check():
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(_with_purchase('Latin', _bought())))
    assert _put(_real_player(app), draft_id, _with_purchase('Greek', _bought(detail='***'))).status_code == 200


@pytest.mark.parametrize('sheet', [
    pytest.param(_with_purchase(None, _bought(detail='Latin'), on_sheet=False), id='purchase-only'),
    pytest.param(_with_purchase('Greek', _bought(detail='Latin')), id='mismatch'),
])
def test_a_save_carrying_a_purchase_is_bound_to_the_status_it_was_loaded_in(sheet):
    """A purchase of one of these counts as holding one, so a plain-draft save is
    bound even when the sheet has no entry for it."""
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    app = _app()
    good = _with_purchase('Latin', _bought())
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(good))
    fired = []

    def flip(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith('UPDATE CHARACTER_DRAFTS') and not fired:
            fired.append(True)
            cursor.execute("UPDATE character_drafts SET status = 'submitted'")

    event.listen(Engine, 'before_cursor_execute', flip)
    try:
        res = _put(_real_player(app), draft_id, sheet)
    finally:
        event.remove(Engine, 'before_cursor_execute', flip)
    assert fired
    assert res.status_code == 409 and res.get_json()['code'] == 'draft_status_conflict'
    with app.app_context():
        stored = json.loads(db.session.get(CharacterDraft, draft_id).character_data)
        assert stored['cc_xp_purchases'][0]['detail'] == 'Latin'


# ── What a replay keeps decides where a purchase must be recorded ─────────────
# ccPurchases.ts: buyOne puts an item in backgrounds only if its name is a
# background (Banned From... of these), whatever the purchase's kind, so a
# purchase must be recorded under that kind and have its entry in that list. A
# raise gets no exemption: every purchase carries a detail equal to the entry's.

_REPRO = _sheet(merits=[], backgrounds=[_item('Object of Power', 'A sword', 'merit', 1)],
                cc_xp_purchases=[_bought('Object of Power', '***', kind='background', frm=1)])


def test_the_reported_repro_is_refused_on_submit():
    res, app, draft_id = _submit(_REPRO)
    assert res.status_code == 422 and res.get_json()['code'] == 'missing_merit_detail'
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'draft'


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_the_reported_repro_is_refused_on_a_players_put(status):
    app = _app()
    draft_id = _seed_draft(app, status=status, character_data=json.dumps(_with_purchase('Latin', _bought())))
    res = _put(_real_player(app), draft_id, _REPRO)
    assert res.status_code == 422 and res.get_json()['code'] == 'missing_merit_detail'


def _raise(frm=1, entry_in='merits', kind='merit', purchase_detail='A sword', entry_detail='A sword'):
    # Remarkable Feature, not Object of Power: that one is capped (#485), and on a capped
    # item a malformed `from` reads as an unreadable rating, which these tests are not about.
    entry = [_item('Remarkable Feature', entry_detail, 'merit', 2)]
    return _sheet(**{'merits': [], 'backgrounds': [], entry_in: entry},
                  cc_xp_purchases=[_bought('Remarkable Feature', purchase_detail, dots=1, frm=frm, kind=kind)])


def test_a_genuine_raise_carrying_the_held_detail_is_accepted_on_submit_and_put():
    res, _a, _i = _submit(_raise())
    assert res.status_code == 200, res.get_json()
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_raise()))
    assert _put(_real_player(app), draft_id, _raise()).status_code == 200


@pytest.mark.parametrize('sheet', [
    pytest.param(_raise(entry_in='backgrounds'), id='entry-in-the-wrong-list'),
    pytest.param(_raise(kind='background'), id='purchase-kind-wrong'),
    pytest.param(_raise(entry_in='backgrounds', kind='background'), id='both-wrong'),
    pytest.param(_raise(entry_detail=None), id='entry-has-no-detail'),
    pytest.param(_raise(purchase_detail=None), id='purchase-has-none'),
])
def test_a_purchase_the_replay_would_not_keep_is_refused(sheet):
    assert _submit(sheet)[0].status_code == 422


@pytest.mark.parametrize('frm', [-1, 0, 1, 1.5, '1', True, None, [1]])
def test_whatever_from_says_the_purchase_is_checked(frm):
    bad = _raise(purchase_detail='***')
    bad['cc_xp_purchases'][0]['from'] = frm
    assert _submit(bad)[0].status_code == 422
    good = _raise()
    good['cc_xp_purchases'][0]['from'] = frm
    assert _submit(good)[0].status_code == 200


def test_banned_from_is_a_background_and_is_kept_there():
    def banned(in_list, kind, detail='Prague'):
        entry = [_item('Banned From...', detail, 'merit', 1)]
        return _sheet(**{'merits': [], 'backgrounds': [], in_list: entry},
                      cc_xp_purchases=[_bought('Banned From...', 'Prague', kind=kind)])
    assert _submit(banned('backgrounds', 'background'))[0].status_code == 200
    assert _submit(banned('merits', 'background'))[0].status_code == 422
    assert _submit(banned('backgrounds', 'merit'))[0].status_code == 422


# ── Staff review page ────────────────────────────────────────────────────────

@pytest.fixture
def review_app():
    app = Flask(__name__)
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
                      SQLALCHEMY_TRACK_MODIFICATIONS=False, SECRET_KEY='test')
    app.jinja_loader = ChoiceLoader([
        DictLoader({'base.html': '{% block content %}{% endblock %}'}),
        FileSystemLoader(_TEMPLATES_DIR),
    ])
    app.jinja_env.globals['csrf_token'] = lambda: 'token'
    fake_dashboard = Blueprint('dashboard', __name__)
    fake_dashboard.add_url_rule('/login', 'login', lambda: ('login', 200))
    db.init_app(app)
    app.register_blueprint(cc_admin_bp)
    app.register_blueprint(character_creator_bp)
    app.register_blueprint(fake_dashboard)
    with app.app_context():
        db.create_all()
    # Approving a draft goes through the module's service; wire it here rather
    # than rely on whichever test ran before having left one behind.
    cc_admin_module.db_service = DBService(sheets_client=None)
    return app


def _review(app, data, status='submitted'):
    with app.app_context():
        draft = CharacterDraft(player_discord_id='111', character_name='Fiona Vale', status=status,
                               character_data=json.dumps(data), submitted_at=datetime.now(timezone.utc))
        db.session.add(draft)
        db.session.commit()
        draft_id = draft.id
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['discord_name'] = 'teststaff'
    res = client.get(f'/cc-admin/drafts/{draft_id}')
    assert res.status_code == 200
    return res.get_data(as_text=True)


def test_review_page_shows_the_detail_of_a_flaw_and_a_merit(review_app):
    body = _review(review_app, _sheet([_item(detail='Silver')],
                                      [_item('Object of Power', 'Lucky dice', 'merit', 2)]))
    assert 'Folkloric Bane (Silver)' in body
    assert 'Object of Power (Lucky dice) (•2)' in body
    assert 'merit-detail-warning' not in body


def test_review_page_shows_what_was_picked_at_the_predator_type(review_app):
    body = _review(review_app, _sheet(picked=[_item('Folkloric Block', 'Running water')]))
    assert 'data-testid="predator-picks"' in body
    assert 'Folkloric Block (Running water) (•1)' in body


def test_review_page_escapes_a_hostile_detail(review_app):
    body = _review(review_app, _sheet([_item(detail=HOSTILE)],
                                      [_item('Cursed Object', HOSTILE, 'merit')],
                                      picked=[_item('Folkloric Block', HOSTILE)]))
    assert '<script>' not in body and 'alert(1)</script>' not in body
    assert '@everyone' not in body and '<@123>' not in body
    assert '[x](' not in body and '**bold**' not in body
    # What is left is the cleaned text, HTML-escaped on top.
    assert 'Folkloric Bane (script alert(1) /script bold x (https://evil.example) everyone 123 tick)' in body


def test_review_page_flags_an_entry_with_no_detail(review_app):
    body = _review(review_app, _sheet([_item(detail=None)]))
    assert 'data-testid="merit-detail-warning"' in body
    assert 'Folkloric Bane needs an answer to' in body


def test_review_page_flags_nothing_once_decided(review_app):
    body = _review(review_app, _sheet([_item(detail=None)]), status='approved')
    assert 'merit-detail-warning' not in body


def test_review_flags_match_the_problems():
    assert detail_review_flags(_sheet([_item(detail=None)])) == [
        'Folkloric Bane needs an answer to "What is the bane?".']
    assert detail_review_flags(_sheet([_item(detail='Silver')])) == []
    assert predator_pick_items(_sheet(picked=[_item('Folkloric Block', 'Water')])) == [
        {'name': 'Folkloric Block', 'level': 1, 'type': 'flaw', 'label': 'Folkloric Block (Water)'}]


# ── The approved sheet ───────────────────────────────────────────────────────

def _player_app():
    app = Flask(__name__, template_folder=_TEMPLATES_DIR, static_folder=_STATIC_DIR)
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
                      SQLALCHEMY_TRACK_MODIFICATIONS=False, SECRET_KEY='test',
                      ALLOWED_DISCORD_IDS=set(), WTF_CSRF_ENABLED=False,
                      CHARACTER_CREATION_MODE='everyone')
    db.init_app(app)
    CSRFProtect().init_app(app)
    app_module.db_service = DBService(sheets_client=None)
    player_module.db_service = DBService(sheets_client=None)
    cc_admin_module.db_service = DBService(sheets_client=None)
    fake_dashboard = Blueprint('dashboard', __name__)
    fake_dashboard.add_url_rule('/login', 'login', lambda: ('login', 200))
    app.register_blueprint(player_module.bp, url_prefix='/player')
    app.register_blueprint(cc_admin_module.bp)
    app.register_blueprint(fake_dashboard)
    return app


def _approved_sheet_pages(data):
    app = _player_app()
    with app.app_context():
        db.create_all()
        char = DbCharacter(character_name='Alice', player_discord='111', active=True, status='active')
        db.session.add(char)
        db.session.commit()
        db.session.add(CharacterDraft(player_discord_id='111', character_name='Alice', status='approved',
                                      roster_character_id=char.id, character_data=json.dumps(data),
                                      approved_at=datetime.now(timezone.utc)))
        db.session.commit()
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['discord_id'] = '111'
        sess['discord_name'] = 'alice-player'
    pages = []
    for url in ('/player/Alice', '/player/Alice/sheet'):
        res = client.get(url)
        assert res.status_code == 200, url
        pages.append(res.get_data(as_text=True))
    return pages


def test_approved_sheet_pages_show_the_detail_of_merits_flaws_and_predator_picks():
    for body in _approved_sheet_pages(_sheet(
            [_item(detail='Silver')], [_item('Object of Power', 'Lucky dice', 'merit', 2)],
            picked=[_item('Folkloric Block', 'Running water')])):
        assert 'Folkloric Bane (Silver)' in body
        assert 'Object of Power (Lucky dice)' in body
        assert 'Folkloric Block (Running water)' in body
        assert 'data-testid="predator-pick"' in body
        # The header names the predator type; it once printed the whole dict, picks and all.
        assert 'pickedMeritsAndFlaws' not in re.sub(r'<script\b.*?</script>', '', body, flags=re.DOTALL)


def test_approved_sheet_pages_escape_a_hostile_detail():
    for body in _approved_sheet_pages(_sheet(
            [_item(detail=HOSTILE)], [_item('Cursed Object', HOSTILE, 'merit')],
            picked=[_item('Folkloric Block', HOSTILE)])):
        # The player page also hands the sheet to its own script as JSON, in which
        # `<` is already \u003c; what a reader sees is the markup outside it.
        markup = re.sub(r'<script\b.*?</script>', '', body, flags=re.DOTALL)
        assert 'Cursed Object (script alert(1) /script bold x (https://evil.example) everyone 123 tick)' in markup
        assert '<script>alert' not in markup and '@everyone' not in markup
        assert '[x](' not in markup and '**bold**' not in markup


# ── The wiki's stats block ───────────────────────────────────────────────────

def test_stats_markdown_shows_a_free_text_detail_cleaned():
    markdown = _generate_stats_markdown({'flaws': [_item(detail='Silver')],
                                         'merits': [_item('Object of Power', 'Lucky dice', 'merit')]})
    assert 'Folkloric Bane (Silver)' in markdown
    assert 'Object of Power (Lucky dice)' in markdown


@pytest.mark.parametrize('detail', [HOSTILE, '<!-- /CHARACTER_SHEET -->', 'Silver\n## Injected heading',
                                    '[x](javascript:alert(1))'])
def test_stats_markdown_cannot_be_injected_through_a_detail(detail):
    markdown = _generate_stats_markdown({'flaws': [_item(detail=detail)]})
    for bad in ('<', '>', '@', '`', '*', '[', ']', '\n##', 'CHARACTER_SHEET'):
        assert bad not in markdown.replace('**Flaws:**', '').replace('**Merits', '')


# ── Gaps left from #482 (#538) ───────────────────────────────────────────────

def _banned(detail='Prague', level=1):
    return {'name': 'Banned From...', 'level': level, 'summary': 's', 'excludes': [],
            'type': 'merit', 'detail': detail}


def test_review_page_shows_the_detail_of_a_background_row(review_app):
    body = _review(review_app, _sheet(backgrounds=[_banned('Prague', 1)]))
    assert 'Banned From... (Prague) (•1)' in body


def test_review_page_escapes_and_survives_odd_background_rows(review_app):
    body = _review(review_app, _sheet(backgrounds=[
        _banned(HOSTILE),
        _banned('Lone \ud800 surrogate'),   # stored before surrogates were refused
        {'name': 'Banned From...', 'level': 1, 'detail': ['not', 'text']},
        {'name': 'Banned From...', 'level': 1},
        {'name': 5, 'level': 1, 'detail': 'x'},
        {'level': 1},
        'not a dict',
    ]))
    assert '<script>alert' not in re.sub(r'<script\b.*?</script>', '', body, flags=re.DOTALL)
    assert '@everyone' not in body and '[x](' not in body
    assert 'Banned From... (script alert(1) /script bold x' in body
    assert 'Banned From... (Lone \ufffd surrogate) (•1)' in body


def test_with_detail_scrubs_lone_surrogates():
    assert with_detail(_banned('a\ud800b')) == 'Banned From... (a\ufffdb)'
    assert with_detail({'name': 'x\udfffy'}) == 'x\ufffdy'
    assert with_detail('not a dict') == '?'


# Clan Curse and Discipline Affinity are on the list since #538: required, free text cleaned.
def test_clan_curse_and_discipline_affinity_are_on_the_list():
    assert DETAIL_PROMPTS['Clan Curse'] == "Which clan's bane?"
    assert DETAIL_PROMPTS['Discipline Affinity'] == 'Which Discipline?'


def test_clan_curse_and_affinity_show_their_pick_and_older_text():
    assert with_detail({'name': 'Clan Curse', 'level': 1, 'detail': 'Banu Haqim'}) == 'Clan Curse (Banu Haqim)'
    assert with_detail({'name': 'Clan Curse', 'level': 1, 'detail': 'Thin-blood'}) == 'Clan Curse (Thin-blood)'
    assert with_detail({'name': 'Discipline Affinity', 'level': 1, 'detail': 'Auspex'}) \
        == 'Discipline Affinity (Auspex)'
    # Older or hand-edited text is cleaned, as for any other detail.
    assert with_detail({'name': 'Clan Curse', 'level': 1, 'detail': '**Brujah**'}) == 'Clan Curse (Brujah)'
    assert with_detail({'name': 'Clan Curse', 'level': 1}) == 'Clan Curse'


def test_the_pickers_clans_are_the_creators_clan_list_less_caitiff_and_thin_blood():
    # Clans.ts lists these sixteen; the pickers offer 14 (owner decision, #538). The web app
    # reads packages/rules/clan_disciplines.json, which names the same sixteen.
    from app.shared_contract import load_json
    ts = open(os.path.join(os.path.dirname(__file__), '..', '..', 'character-app', 'src', 'data',
                           'Clans.ts'), encoding='utf-8').read()
    in_ts = re.findall(r'^    (?:"([^"]+)"|([A-Za-z]+)): \{\n        name:', ts, flags=re.M)
    names = {a or b for a, b in in_ts}
    rules = set(load_json('packages/rules/clan_disciplines.json')['clans'])
    assert names == rules and len(names) == 16
    assert len(rules - {'Caitiff', 'Thin-blood'}) == 14


def _legacy(name):
    kind = 'flaw' if name == 'Clan Curse' else 'merit'
    item = {'name': name, 'level': 1, 'summary': '', 'excludes': [], 'type': kind}
    return _sheet(flaws=[item]) if kind == 'flaw' else _sheet(merits=[item])


@pytest.mark.parametrize('name', ['Clan Curse', 'Discipline Affinity'])
def test_a_legacy_draft_with_no_detail_is_refused_at_submit(name):
    # As for every other required-detail item: Submit refuses it, 422 missing_merit_detail.
    res, _app_, _id = _submit(_legacy(name))
    assert res.status_code == 422 and res.get_json()['code'] == 'missing_merit_detail'


@pytest.mark.parametrize('name', ['Clan Curse', 'Discipline Affinity'])
def test_a_legacy_draft_with_no_detail_still_reviews_and_approves(review_app, name):
    from tests.approve_helpers import approve_post
    body = _review(review_app, _legacy(name))
    assert f'{name} needs an answer to' in body       # a warning, not a block
    client = review_app.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['discord_name'] = 'teststaff'
    with review_app.app_context():
        draft_id = CharacterDraft.query.first().id
    res = approve_post(client, f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code in (200, 302)
    with review_app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'


@pytest.mark.parametrize('name', ['Inherited Bane', 'Baneful Blood'])
def test_a_picked_clan_and_older_free_text_both_pass_detail_validation(name):
    for detail in ('Lasombra', 'Banu Haqim', 'Thin-blood', 'my sire is Tremere-ish'):
        flaw = {'name': name, 'level': 1, 'detail': detail}
        assert detail_problems(_sheet([flaw])) == []
        assert with_detail(flaw) == f'{name} ({detail})'
    assert detail_problems(_sheet([{'name': name, 'level': 1}]))   # still required


def test_stats_markdown_lists_what_the_predator_type_granted_and_let_the_player_pick():
    markdown = _generate_stats_markdown({
        'flaws': [_item('Grief Phobia', 'Fire')],
        'merits': [],
        'predator_type_grants': [
            {'name': 'Resources', 'level': 2, 'type': 'merit', 'background': True},
            {'name': 'Dark Secret', 'level': 1, 'type': 'flaw', 'background': False},
        ],
        'predatorType': {'name': 'Osiris', 'pickedMeritsAndFlaws': [
            _item('Folkloric Block', 'Running water'),
            _item('Remarkable Feature', 'Gold teeth', 'merit', 1),
        ]},
    })
    merits_line = next(line for line in markdown.splitlines() if line.startswith('**Merits'))
    flaws_line = next(line for line in markdown.splitlines() if line.startswith('**Flaws'))
    assert 'Resources ●●○○○' in merits_line and 'Remarkable Feature (Gold teeth)' in merits_line
    assert 'Dark Secret' in flaws_line and 'Folkloric Block (Running water)' in flaws_line
    assert 'Grief Phobia (Fire)' in flaws_line


def test_stats_markdown_does_not_list_a_predator_entry_twice_and_survives_odd_shapes():
    markdown = _generate_stats_markdown({
        'merits': [_item('Resources', None, 'merit', 1)],
        'predator_type_grants': [{'name': 'Resources', 'level': 3, 'type': 'merit'},
                                 {'name': 'Bad', 'level': 'x'}, 'junk', {'level': 1}],
        'predatorType': {'pickedMeritsAndFlaws': [
            _item('Remarkable Feature', 'a\ud800b', 'merit'), 'junk', {'detail': 'no name'},
            _item('Remarkable Feature', 'Gold teeth', 'merit')]},
    })
    merits_line = next(line for line in markdown.splitlines() if line.startswith('**Merits'))
    assert merits_line.count('Resources') == 1 and 'Resources ●●●○○' in merits_line
    # The first pick's detail has a lone surrogate (scrubbed); the second repeats the name.
    assert merits_line.count('Remarkable Feature') == 1 and 'a\ufffdb' in merits_line
    assert 'no name' not in markdown and 'junk' not in markdown
    markdown.encode('utf-8')   # no lone surrogate survives
