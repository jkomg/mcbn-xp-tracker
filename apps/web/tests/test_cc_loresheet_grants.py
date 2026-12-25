"""What loresheet dots grant (#479): stories, submission, staff review, roster.

The web app works the grants out itself (cc_loresheet_effects.py) from the
dots a draft holds, the player's ``loresheet_choices`` and the effects in
loresheet-catalog.json. The ``loresheet_grants`` and ``loresheet_open_choices``
the creator sends are never read; tests below prove a forged list does
nothing. The creator's own copy of the logic is held by
apps/character-app/src/test/loresheetEffects.test.ts.

Most tests here write their own catalogue per test and go through the real
submit, review and approval routes; some call the helpers directly. One
optional check reads the gitignored build artifact and is skipped when the
creator hasn't been built (as in CI, where the creator's test holds the same
rule).
"""

import json
import os

import pytest

import app.blueprints.cc_admin as cc_admin_module
from app.cc_background_stories import (
    background_overflow,
    loresheet_catalog_unavailable,
    loresheet_grants,
    loresheet_open_choices,
    missing_stories,
    review_rows,
    roster_backgrounds,
)
from app.cc_loresheet_effects import loresheet_effects
from app.cc_loresheets import loresheet_clan_check, loresheet_ruling_check
from app.db import CharacterDraft, DbCharacter, DbCharacterBackground, db
from tests.test_cc_draft_lifecycle import _app, _player_client, _seed_draft, _staff_client
from tests.approve_helpers import approve_post
from tests.test_cc_draft_review_page import _review_page
from tests.test_cc_draft_review_page import app as review_app  # noqa: F401  (pytest fixture)
from tests.test_cc_loresheet_clan_check import (  # noqa: F401  (pytest fixtures)
    _block,
    _clear_catalog_cache,
    _draft,
    _merit,
    _review,
    _write,
    app,
    catalog_path,
)

_ALLIES_OPTIONS = ['Allies: Effectiveness', 'Allies: Reliability', 'Contacts', 'Mawla']
_ALLIES_MAX = {'Allies: Effectiveness': 4, 'Allies: Reliability': 3, 'Contacts': 3, 'Mawla': 4}


def _fx_dot(n, name, effects, status=None):
    return {'dot': n, 'name': name, 'clanRestriction': None, 'status': status, 'effects': effects}


WOLVES = {
    'id': 'wolves-in-sheeps-clothing', 'name': "Wolves in Sheep's Clothing", 'source': 'anarch',
    'clanRestriction': None, 'status': None, 'bloodline': False,
    'dots': [
        _fx_dot(1, 'Sheep', [{'kind': 'background', 'name': 'Herd', 'level': 2}]),
        _fx_dot(5, 'The Shepherd', [
            {'kind': 'split', 'total': 4, 'options': _ALLIES_OPTIONS[:2], 'max': {
                'Allies: Effectiveness': 4, 'Allies: Reliability': 3}},
            {'kind': 'bonus', 'text': 'Recognize the Wolves on sight.'},
        ]),
    ],
}
NICTUKU = {
    'id': 'the-nictuku', 'name': 'The Nictuku', 'source': 'winters-teeth',
    'clanRestriction': ['Nosferatu'], 'status': None, 'bloodline': False,
    'dots': [
        _fx_dot(3, 'Hunter', [{'kind': 'pick', 'prompt': 'Your quarry', 'options': [
            {'label': 'Bats', 'effects': [{'kind': 'bonus', 'text': '+2 dice against bats.'}]},
            {'label': 'Rats', 'effects': [{'kind': 'specialty', 'skill': 'animal ken'}]},
        ]}]),
        _fx_dot(4, 'Deathmark', [
            {'kind': 'flaw', 'name': 'Adversary', 'level': 4, 'note': 'the Nictuku'},
            {'kind': 'specialty', 'skill': 'brawl', 'name': 'Kindred'},
            {'kind': 'bonus', 'text': '+1 die to <b>day</b> rolls.'},
        ]),
    ],
}
FATIMA = {
    'id': 'fatima-al-faqadi', 'name': 'Fatima al-Faqadi', 'source': 'core',
    'clanRestriction': None, 'status': None, 'bloodline': False,
    'dots': [_fx_dot(2, 'Extended Web', [
        {'kind': 'split', 'total': 3, 'options': _ALLIES_OPTIONS, 'max': _ALLIES_MAX}])],
}
PONTIFEX = {
    'id': 'the-pyramid', 'name': 'The Pyramid', 'source': 'camarilla',
    'clanRestriction': None, 'status': None, 'bloodline': False,
    'dots': [_fx_dot(4, 'Pontifex', [{'kind': 'background', 'name': 'Resources', 'level': 5}], 'banned')],
}
EFFECTS_CATALOG = [WOLVES, NICTUKU, FATIMA, PONTIFEX]


@pytest.fixture(autouse=True)
def effects_catalog(tmp_path, monkeypatch):
    """Every test reads EFFECTS_CATALOG unless it writes its own."""
    path = tmp_path / 'effects-catalog.json'
    _write(path, EFFECTS_CATALOG)
    monkeypatch.setattr(cc_admin_module, '_CATALOG_JSON', str(path))
    _clear_catalog_cache()
    yield path
    _clear_catalog_cache()


def _held(*purchases, choices=None, **extra):
    return {
        'loresheet_purchases': [{'loresheet_id': i, 'dot': d} for i, d in purchases],
        'loresheet_choices': choices or {},
        **extra,
    }


_SHEPHERD_SPLIT = {'wolves-in-sheeps-clothing:5:0': {'split': {
    'Allies: Effectiveness': 3, 'Allies: Reliability': 1}}}


# ── Working out the grants ───────────────────────────────────────────────────

def test_grants_come_from_the_catalogue_and_the_players_choices():
    data = _held(('wolves-in-sheeps-clothing', 5), ('the-nictuku', 4), choices=_SHEPHERD_SPLIT)
    grants = [(g['kind'], g['name'], g['level']) for g in loresheet_grants(data)]
    assert grants == [
        ('background', 'Allies: Effectiveness', 3), ('background', 'Allies: Reliability', 1),
        ('bonus', 'Recognize the Wolves on sight.', 0),
        ('flaw', 'Adversary', 4), ('specialty', 'kindred', 0), ('bonus', '+1 die to <b>day</b> rolls.', 0),
    ]
    assert loresheet_open_choices(data) == []


def test_freebies_merits_count_once_alongside_purchases():
    data = _held(('wolves-in-sheeps-clothing', 1), merits=[_merit("Wolves in Sheep's Clothing: Sheep", 1)])
    assert [(g['name'], g['level']) for g in loresheet_grants(data)] == [('Herd', 2)]


def test_a_forged_grant_list_is_ignored():
    """A player can't claim Resources 5 by sending it; only held dots grant."""
    forged = {'loresheet_id': 'the-pyramid', 'loresheet': 'The Pyramid', 'dot': 4, 'dot_name': 'Pontifex',
              'kind': 'background', 'name': 'Resources', 'level': 5}
    assert loresheet_grants({'loresheet_grants': [forged]}) == []
    assert roster_backgrounds({'loresheet_grants': [forged]}) == []
    # Holding the banned dot grants nothing either.
    assert loresheet_grants(_held(('the-pyramid', 4))) == []


def test_open_choices_are_worked_out_not_read_from_the_draft():
    data = _held(('fatima-al-faqadi', 2), loresheet_open_choices=[])
    assert loresheet_open_choices(data) == [
        'Fatima al-Faqadi • Extended Web: place 3 dots among Allies: Effectiveness, '
        'Allies: Reliability, Contacts, Mawla',
    ]
    assert loresheet_open_choices({'loresheet_open_choices': ['made up']}) == []


@pytest.mark.parametrize('split, complete', [
    ({'Contacts': 3}, True),
    ({'Contacts': 2, 'Mawla': 1}, True),
    ({'Contacts': 2}, False),                       # short
    ({'Contacts': 2, 'Mawla': 2}, False),           # over
    ({'Allies: Reliability': 3}, True),
    ({'Contacts': -1, 'Mawla': 4}, False),          # negative
    ({'Contacts': 1.5, 'Mawla': 1.5}, False),       # not whole dots
    ({'Contacts': True, 'Mawla': 2}, False),        # not a number
    ({'Herd': 3}, False),                           # not an option
])
def test_splits_need_whole_dots_adding_up_to_the_total(split, complete):
    data = _held(('fatima-al-faqadi', 2), choices={'fatima-al-faqadi:2:0': {'split': split}})
    assert (loresheet_open_choices(data) == []) is complete


def test_split_options_stay_within_their_top_rating():
    wolves = {**WOLVES, 'dots': [_fx_dot(5, 'The Shepherd', [
        {'kind': 'split', 'total': 4, 'options': ['Cell', 'Postern'], 'max': {'Cell': 1, 'Postern': 3}}])]}
    data = _held(('wolves-in-sheeps-clothing', 5))
    over = {**data, 'loresheet_choices': {'wolves-in-sheeps-clothing:5:0': {'split': {'Cell': 4}}}}
    assert loresheet_effects(over, [wolves])[1] != []
    legal = {**data, 'loresheet_choices': {'wolves-in-sheeps-clothing:5:0': {'split': {'Cell': 1, 'Postern': 3}}}}
    assert loresheet_effects(legal, [wolves]) == ([
        {'loresheet_id': 'wolves-in-sheeps-clothing', 'loresheet': "Wolves in Sheep's Clothing", 'dot': 5,
         'dot_name': 'The Shepherd', 'kind': 'background', 'name': 'Cell', 'level': 1},
        {'loresheet_id': 'wolves-in-sheeps-clothing', 'loresheet': "Wolves in Sheep's Clothing", 'dot': 5,
         'dot_name': 'The Shepherd', 'kind': 'background', 'name': 'Postern', 'level': 3},
    ], [])


@pytest.mark.parametrize('split,complete', [
    ({'Spare Plates': 1, 'Postern': 3}, False),     # Spare Plates starts at two
    ({'Spare Plates': 2, 'Postern': 2}, True),
    ({'Postern': 4}, True),
])
def test_split_options_respect_their_lowest_rating(split, complete):
    wolves = {**WOLVES, 'dots': [_fx_dot(5, 'The Shepherd', [
        {'kind': 'split', 'total': 4, 'options': ['Spare Plates', 'Postern'],
         'max': {'Spare Plates': 2, 'Postern': 4}, 'min': {'Spare Plates': 2, 'Postern': 1}}])]}
    data = {**_held(('wolves-in-sheeps-clothing', 5)),
            'loresheet_choices': {'wolves-in-sheeps-clothing:5:0': {'split': split}}}
    assert (loresheet_effects(data, [wolves])[1] == []) is complete


def test_picks_walk_into_the_chosen_option():
    data = _held(('the-nictuku', 3))
    assert loresheet_open_choices(data) == ['The Nictuku • Hunter: choose your quarry']
    data['loresheet_choices'] = {'the-nictuku:3:0': {'pick': 1}}
    assert loresheet_open_choices(data) == ['The Nictuku • Hunter: name your Animal Ken specialty']
    data['loresheet_choices']['the-nictuku:3:0/1/0'] = {'specialty': ' Rats '}
    assert [(g['kind'], g['name']) for g in loresheet_grants(data)] == [
        ('bonus', 'Your quarry: Rats'), ('specialty', 'rats')]
    data['loresheet_choices'] = {'the-nictuku:3:0': {'pick': 7}}
    assert loresheet_open_choices(data) == ['The Nictuku • Hunter: choose your quarry']


def test_no_catalogue_no_grants(effects_catalog):
    effects_catalog.unlink()
    _clear_catalog_cache()
    data = _held(('fatima-al-faqadi', 2))
    assert loresheet_grants(data) == [] and loresheet_open_choices(data) == []


def _without_effects(entries):
    return [{**e, 'dots': [{k: v for k, v in d.items() if k != 'effects'} for d in e['dots']]} for e in entries]


@pytest.mark.parametrize('catalogue', ['missing', 'malformed', 'pre-effects'])
def test_submit_and_approval_wait_for_a_catalogue_that_has_effects(effects_catalog, catalogue, review_app):  # noqa: F811
    if catalogue == 'missing':
        effects_catalog.unlink()
    elif catalogue == 'malformed':
        effects_catalog.write_text('{not json', encoding='utf-8')
    else:
        _write(effects_catalog, _without_effects(EFFECTS_CATALOG))
    _clear_catalog_cache()
    lifecycle_app = _app()
    data = {'clan': 'Toreador', 'age_category': 'neonate', 'sect': 'Camarilla',
            **_held(('wolves-in-sheeps-clothing', 5), choices=_SHEPHERD_SPLIT),
            'background_stories': {'Allies': {'text': 'Wolves.', 'sphere': 'Street'}}}
    draft_id = _seed_draft(lifecycle_app, status='draft', character_data=json.dumps(data))
    res = _player_client(lifecycle_app).post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 503
    assert res.get_json()['code'] == 'loresheet_catalog_unavailable'

    submitted = _seed_draft(lifecycle_app, name='Fiona Vale', character_data=json.dumps(data))
    staff = _staff_client(lifecycle_app)
    res = approve_post(staff, f'/cc-admin/drafts/{submitted}/approve')
    assert res.status_code == 302
    with lifecycle_app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'draft'
        assert db.session.get(CharacterDraft, submitted).status == 'submitted'
        assert DbCharacterBackground.query.count() == 0
    assert 'data-testid="loresheet-catalog-unavailable"' in _review_page(review_app, data)


def test_a_draft_without_loresheet_dots_needs_no_catalogue(effects_catalog):
    effects_catalog.unlink()
    _clear_catalog_cache()
    lifecycle_app = _app()
    draft_id = _seed_draft(lifecycle_app, status='draft', character_data=json.dumps({
        'clan': 'Toreador', 'age_category': 'neonate', 'sect': 'Camarilla', 'merits': [_merit('Luxury', 1)]}))
    assert _player_client(lifecycle_app).post(f'/api/cc/characters/{draft_id}/submit').status_code == 200


def test_granted_backgrounds_and_flaws_need_a_story_but_bonuses_do_not():
    data = _held(('wolves-in-sheeps-clothing', 5), ('the-nictuku', 4), choices=_SHEPHERD_SPLIT)
    assert missing_stories(data) == ['Allies', 'Adversary']


def test_story_ratings_include_loresheet_dots():
    data = _held(('wolves-in-sheeps-clothing', 1), backgrounds=[{'name': 'Herd', 'level': 2}])
    (row,) = review_rows(data)
    assert row['picks'] == [{'name': 'Herd', 'level': 4}]
    assert row['level'] == 4 == dict(roster_backgrounds(data))['Herd']


# ── The roster ───────────────────────────────────────────────────────────────

def test_roster_backgrounds_add_loresheet_dots_on_top_up_to_five():
    data = _held(('wolves-in-sheeps-clothing', 5), choices=_SHEPHERD_SPLIT)
    assert roster_backgrounds(data) == [('Allies: Effectiveness', 3), ('Allies: Reliability', 1)]
    sheet = {**data, 'backgrounds': [{'name': 'Allies: Effectiveness', 'level': 3}]}
    assert dict(roster_backgrounds(sheet)) == {'Allies: Effectiveness': 5, 'Allies: Reliability': 1}
    assert background_overflow(sheet) == [('Allies: Effectiveness', 6)]
    # Flaws, specialties and bonuses never reach the roster's backgrounds.
    assert roster_backgrounds(_held(('the-nictuku', 4))) == []
    assert background_overflow({'backgrounds': [{'name': 'Herd', 'level': 5}]}) == []


def test_loresheet_status_is_left_for_staff_to_place(effects_catalog, review_app):  # noqa: F811
    xaviar = {'id': 'descendant-of-xaviar', 'name': 'Descendant of Xaviar', 'source': 'anarch',
              'clanRestriction': ['Gangrel'], 'status': None, 'bloodline': True,
              'dots': [_fx_dot(1, 'Martyred Ancestor', [
                  {'kind': 'background', 'name': 'Status', 'level': 2, 'note': 'with Gangrel'}])]}
    _write(effects_catalog, [xaviar])
    _clear_catalog_cache()
    data = _held(('descendant-of-xaviar', 1), backgrounds=[{'name': 'Status', 'level': 1}])
    assert dict(roster_backgrounds(data)) == {'Status': 1}
    assert background_overflow({**data, 'backgrounds': [{'name': 'Status', 'level': 5}]}) == []
    body = _review_page(review_app, {'clan': 'Gangrel', 'age_category': 'neonate', **data})
    assert 'data-testid="loresheet-by-hand"' in body


def test_a_mask_is_left_for_staff_to_place(effects_catalog):
    """A Mask is a cover identity, not a rating: never written to the roster."""
    bankers = {'id': 'bankers-of-dunsirn', 'name': 'Bankers of Dunsirn', 'source': 'players-guide',
               'clanRestriction': ['Hecata'], 'status': None, 'bloodline': True,
               'dots': [_fx_dot(1, 'Money Obfuscates', [{'kind': 'background', 'name': 'Mask', 'level': 2}]),
                        _fx_dot(4, 'Money Multiplies', [{'kind': 'background', 'name': 'Resources', 'level': 3}])]}
    _write(effects_catalog, [bankers])
    _clear_catalog_cache()
    data = _held(('bankers-of-dunsirn', 1), ('bankers-of-dunsirn', 4))
    assert {g['name']: g.get('by_hand', False) for g in loresheet_grants(data)} == {'Mask': True, 'Resources': False}
    assert dict(roster_backgrounds(data)) == {'Resources': 3}


def test_an_any_dot_effect_applies_once_per_sheet(effects_catalog):
    """"Any dot gives Retainer (•)": once, at the lowest held dot, never per dot."""
    ducheski = {'id': 'revenant-family-ducheski', 'name': 'Revenant Family: Ducheski', 'source': 'chicago',
                'clanRestriction': ['Tremere'], 'status': None, 'bloodline': False,
                'anyDotEffects': [{'kind': 'background', 'name': 'Retainer', 'level': 1, 'note': 'a revenant'}],
                'dots': [_fx_dot(n, f'Dot {n}', []) for n in (1, 2, 4, 5)]
                + [_fx_dot(3, 'Research Team', [{'kind': 'background', 'name': 'Retainer', 'level': 2}])]}
    _write(effects_catalog, [ducheski])
    _clear_catalog_cache()

    def retainers(*dots):
        data = _held(*[('revenant-family-ducheski', d) for d in dots])
        return sorted((g['level'], g['dot']) for g in loresheet_grants(data) if g['name'] == 'Retainer')

    assert retainers(2) == [(1, 2)]
    assert retainers(5, 2, 4) == [(1, 2)]
    assert retainers(3, 1) == [(1, 1), (2, 3)]
    assert dict(roster_backgrounds(_held(('revenant-family-ducheski', 4)))) == {'Retainer': 1}
    # A catalogue built before once-per-sheet effects simply has none.
    del ducheski['anyDotEffects']
    _write(effects_catalog, [ducheski])
    _clear_catalog_cache()
    assert retainers(2) == []


def test_scoped_backgrounds_and_domain_are_left_for_staff_to_place(effects_catalog):
    salvador = {'id': 'salvador-garcia', 'name': 'Salvador Garcia', 'source': 'anarch',
                'clanRestriction': None, 'status': None, 'bloodline': False,
                'dots': [
                    _fx_dot(3, 'Loyal Hound', [{'kind': 'split', 'total': 4, 'options': ['Domain', 'Herd'],
                                                'max': {'Domain': 4, 'Herd': 4}}]),
                    _fx_dot(4, 'Comrades', [{'kind': 'split', 'total': 3, 'scoped': True,
                                             'options': ['Allies: Effectiveness', 'Allies: Reliability'],
                                             'max': {'Allies: Effectiveness': 3, 'Allies: Reliability': 3},
                                             'note': 'in any Anarch domain'}]),
                ]}
    _write(effects_catalog, [salvador])
    _clear_catalog_cache()
    data = _held(('salvador-garcia', 3), ('salvador-garcia', 4), choices={
        'salvador-garcia:3:0': {'split': {'Domain': 2, 'Herd': 2}},
        'salvador-garcia:4:0': {'split': {'Allies: Effectiveness': 2, 'Allies: Reliability': 1}},
    }, backgrounds=[{'name': 'Allies: Effectiveness', 'level': 1}])
    by_hand = {g['name']: g.get('by_hand', False) for g in loresheet_grants(data)}
    assert by_hand == {'Domain': True, 'Herd': False, 'Allies: Effectiveness': True, 'Allies: Reliability': True}
    # Only Herd is added; the sheet's own Allies stays as bought.
    assert dict(roster_backgrounds(data)) == {'Allies: Effectiveness': 1, 'Herd': 2}
    # The write-up covers the scoped Allies at its own rating, not added to the sheet's.
    allies = next(r for r in review_rows(data) if r['key'] == 'Allies')
    assert allies['picks'] == [{'name': 'Allies: Effectiveness', 'level': 2},
                               {'name': 'Allies: Reliability', 'level': 1}]


@pytest.mark.parametrize('pick', [
    {'loresheet_purchases': [{'loresheet_id': 'renamed-sheet', 'dot': 1}]},
    {'loresheet_purchases': [{'loresheet_id': 'wolves-in-sheeps-clothing', 'dot': 3}]},
    {'loresheet_purchases': [{'loresheet_id': 'wolves-in-sheeps-clothing', 'dot': 'one'}]},
    {'merits': [_merit("Wolves in Sheep's Clothing: A Dot Since Renamed", 1)]},
])
def test_a_pick_the_catalogue_does_not_list_waits_too(pick):
    lifecycle_app = _app()
    data = {'clan': 'Toreador', 'age_category': 'neonate', 'sect': 'Camarilla', **pick}
    draft_id = _seed_draft(lifecycle_app, status='draft', character_data=json.dumps(data))
    res = _player_client(lifecycle_app).post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 503
    assert res.get_json()['code'] == 'loresheet_catalog_unavailable'
    submitted = _seed_draft(lifecycle_app, name='Fiona Vale', character_data=json.dumps(data))
    assert approve_post(_staff_client(lifecycle_app), f'/cc-admin/drafts/{submitted}/approve').status_code == 302
    with lifecycle_app.app_context():
        assert db.session.get(CharacterDraft, submitted).status == 'submitted'


def test_an_entry_without_dots_cannot_back_a_purchase(effects_catalog):
    _write(effects_catalog, [{k: v for k, v in WOLVES.items() if k != 'dots'}])
    _clear_catalog_cache()
    lifecycle_app = _app()
    draft_id = _seed_draft(lifecycle_app, status='draft', character_data=json.dumps({
        'clan': 'Toreador', 'age_category': 'neonate', 'sect': 'Camarilla', **_held(('wolves-in-sheeps-clothing', 1))}))
    assert _player_client(lifecycle_app).post(f'/api/cc/characters/{draft_id}/submit').status_code == 503


def _book_of_nod(ls_id, dot_name):
    return {'id': ls_id, 'name': 'The Book of Nod', 'source': 'core', 'clanRestriction': None,
            'status': None, 'bloodline': False,
            'dots': [_fx_dot(2, dot_name, [{'kind': 'bonus', 'text': f'{ls_id} bonus'}])]}


@pytest.mark.parametrize('merit', [
    _merit('The Book of Nod: Well-versed', 2),                       # an older, name-only pick
    {**_merit('The Book of Nod: Well-versed', 2), 'loresheet_id': 'the-book-of-nod', 'loresheet_dot': 2},
])
def test_two_sheets_sharing_a_name_both_resolve(effects_catalog, merit):
    # Chicago spells the dot "Well-versed", the Apocrypha "Well-Versed".
    _write(effects_catalog, [_book_of_nod('the-book-of-nod', 'Well-versed'),
                             _book_of_nod('book-of-nod', 'Well-Versed')])
    _clear_catalog_cache()
    data = {'clan': 'Toreador', 'age_category': 'neonate', 'sect': 'Camarilla', 'merits': [merit]}
    assert [g['name'] for g in loresheet_grants(data)] == ['the-book-of-nod bonus']
    lifecycle_app = _app()
    draft_id = _seed_draft(lifecycle_app, status='draft', character_data=json.dumps(data))
    assert _player_client(lifecycle_app).post(f'/api/cc/characters/{draft_id}/submit').status_code == 200


def _freebies(ls_id, dot, name):
    return {**_merit(name, dot), 'loresheet_id': ls_id, 'loresheet_dot': dot}


def test_a_freebies_dot_is_placed_by_its_sheet_even_after_a_rename(effects_catalog):
    _write(effects_catalog, [{**WOLVES, 'name': 'Wolves Among Sheep'}])
    _clear_catalog_cache()
    data = {'merits': [_freebies('wolves-in-sheeps-clothing', 1, "Wolves in Sheep's Clothing: Sheep")]}
    assert [(g['loresheet'], g['name']) for g in loresheet_grants(data)] == [('Wolves Among Sheep', 'Herd')]


def test_a_freebies_dot_whose_sheet_is_gone_waits_for_the_catalogue(effects_catalog):
    _write(effects_catalog, [NICTUKU])
    _clear_catalog_cache()
    lifecycle_app = _app()
    data = {'clan': 'Toreador', 'age_category': 'neonate', 'sect': 'Camarilla',
            'merits': [_freebies('wolves-in-sheeps-clothing', 5, "Wolves in Sheep's Clothing: The Shepherd")],
            'loresheet_choices': _SHEPHERD_SPLIT,
            'background_stories': {'Allies': {'text': 'Wolves.', 'sphere': 'Street'}}}
    draft_id = _seed_draft(lifecycle_app, status='draft', character_data=json.dumps(data))
    res = _player_client(lifecycle_app).post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 503
    submitted = _seed_draft(lifecycle_app, name='Fiona Vale', character_data=json.dumps(data))
    assert approve_post(_staff_client(lifecycle_app), f'/cc-admin/drafts/{submitted}/approve').status_code == 302
    with lifecycle_app.app_context():
        assert db.session.get(CharacterDraft, submitted).status == 'submitted'
        assert DbCharacterBackground.query.count() == 0


@pytest.mark.parametrize('order', ['scoped first', 'ordinary first'])
def test_story_rating_does_not_depend_on_purchase_order(effects_catalog, order):
    salvador = {'id': 'salvador-garcia', 'name': 'Salvador Garcia', 'source': 'anarch',
                'clanRestriction': None, 'status': None, 'bloodline': False,
                'dots': [_fx_dot(2, 'Old School', [{'kind': 'background', 'name': 'Mawla', 'level': 3,
                                                   'scoped': True}])]}
    fiorenza = {'id': 'fiorenza-savona', 'name': 'Fiorenza Savona', 'source': 'camarilla',
                'clanRestriction': None, 'status': None, 'bloodline': False,
                'dots': [_fx_dot(3, 'Friendly Benefits', [{'kind': 'background', 'name': 'Mawla', 'level': 3}])]}
    sheets = [salvador, fiorenza] if order == 'scoped first' else [fiorenza, salvador]
    _write(effects_catalog, sheets)
    _clear_catalog_cache()
    picks = [('salvador-garcia', 2), ('fiorenza-savona', 3)]
    if order == 'ordinary first':
        picks.reverse()
    data = {'clan': 'Toreador', 'age_category': 'neonate', 'sect': 'Camarilla', 'cc_xp_budget': 15,
            'backgrounds': [{'name': 'Mawla', 'level': 1, 'summary': '', 'excludes': [], 'type': 'merit'}],
            **_held(*picks), 'background_stories': {'Mawla': {'text': 'Two mentors.'}}}
    (row,) = review_rows(data)
    assert row['level'] == 4 == dict(roster_backgrounds(data))['Mawla']
    lifecycle_app = _app()
    draft_id = _seed_draft(lifecycle_app, name='Fiona Vale', character_data=json.dumps(data))
    assert approve_post(_staff_client(lifecycle_app), f'/cc-admin/drafts/{draft_id}/approve').status_code == 302
    with lifecycle_app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'
        roster = DbCharacter.query.one()
        (story,) = json.loads(roster.background_stories)
        assert story['picks'] == [{'name': 'Mawla', 'level': 4}]
        assert {b.background_name: b.dots_total for b in DbCharacterBackground.query.all()} == {'Mawla': 4}


def test_an_ordinary_merit_with_a_colon_is_not_a_loresheet_pick():
    lifecycle_app = _app()
    draft_id = _seed_draft(lifecycle_app, status='draft', character_data=json.dumps({
        'clan': 'Toreador', 'age_category': 'neonate', 'sect': 'Camarilla', 'merits': [_merit('Linguistics: Latin', 1)]}))
    assert _player_client(lifecycle_app).post(f'/api/cc/characters/{draft_id}/submit').status_code == 200


def test_approval_puts_loresheet_backgrounds_on_the_roster(effects_catalog):
    data = {
        'clan': 'Toreador', 'age_category': 'neonate', 'sect': 'Camarilla', 'cc_xp_budget': 15,
        'backgrounds': [{'name': 'Herd', 'level': 1, 'summary': '', 'excludes': [], 'type': 'merit'}],
        'merits': [_merit("Wolves in Sheep's Clothing: Sheep", 1)],
        **_held(('wolves-in-sheeps-clothing', 5), choices=_SHEPHERD_SPLIT),
        # Forged: ignored.
        'loresheet_grants': [{'kind': 'background', 'name': 'Resources', 'level': 5}],
        'background_stories': {'Allies': {'text': 'A cell of Wolves.', 'sphere': 'Street'},
                               'Herd': {'text': 'Night-shift nurses.'}},
    }
    lifecycle_app = _app()
    draft_id = _seed_draft(lifecycle_app, name='Fiona Vale', character_data=json.dumps(data))
    res = approve_post(_staff_client(lifecycle_app), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code in (200, 302)
    with lifecycle_app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'
        dots = {b.background_name: b.dots_total for b in DbCharacterBackground.query.all()}
        assert dots == {'Herd': 3, 'Allies: Effectiveness': 3, 'Allies: Reliability': 1}


# ── Submission ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize('status', ['draft', 'revision_requested'])
def test_submit_refuses_a_draft_with_open_loresheet_choices(status):
    lifecycle_app = _app()
    draft_id = _seed_draft(lifecycle_app, status=status, character_data=json.dumps({
        'clan': 'Toreador', 'age_category': 'neonate', 'sect': 'Camarilla',
        # The creator claiming nothing is open changes nothing.
        **_held(('fatima-al-faqadi', 2), loresheet_open_choices=[]),
    }))
    res = _player_client(lifecycle_app).post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 422
    body = res.get_json()
    assert body['code'] == 'missing_loresheet_choices'
    assert body['missing'] == [
        'Fatima al-Faqadi • Extended Web: place 3 dots among Allies: Effectiveness, '
        'Allies: Reliability, Contacts, Mawla',
    ]
    with lifecycle_app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == status


def test_submit_accepts_a_draft_whose_choices_are_made():
    lifecycle_app = _app()
    draft_id = _seed_draft(lifecycle_app, status='draft', character_data=json.dumps({
        'clan': 'Toreador', 'age_category': 'neonate', 'sect': 'Camarilla',
        **_held(('the-nictuku', 3), choices={'the-nictuku:3:0': {'pick': 0}}),
        'loresheet_open_choices': ['stale label from the creator'],
    }))
    res = _player_client(lifecycle_app).post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 200


# ── Staff review ─────────────────────────────────────────────────────────────

def test_review_page_lists_grants_open_choices_and_overflow(review_app):  # noqa: F811
    body = _review_page(review_app, {
        'clan': 'Toreador', 'age_category': 'neonate', 'sect': 'Camarilla',
        'backgrounds': [{'name': 'Allies: Effectiveness', 'level': 3}],
        **_held(('wolves-in-sheeps-clothing', 5), ('the-nictuku', 4), ('fatima-al-faqadi', 2),
                choices=_SHEPHERD_SPLIT),
    })
    assert 'data-testid="loresheet-grants"' in body
    assert 'Allies: Effectiveness (•3)' in body
    assert 'Flaw: Adversary (•4)' in body
    assert 'Specialty: Brawl (kindred)' in body
    assert '+1 die to &lt;b&gt;day&lt;/b&gt; rolls.' in body  # escaped
    assert "Wolves in Sheep&#39;s Clothing • The Shepherd" in body
    assert 'data-testid="loresheet-open-choices"' in body
    assert 'Extended Web: place 3 dots' in body
    assert 'data-testid="loresheet-overflow"' in body
    assert 'Allies: Effectiveness (6)' in body
    # The page tells staff which grants approval leaves to them.
    assert 'Status, Domain, Mask, and backgrounds that only count in one place' in body


def test_review_page_has_no_loresheet_section_without_grants(review_app):  # noqa: F811
    body = _review_page(review_app, {'clan': 'Toreador', 'age_category': 'neonate'})
    assert 'data-testid="loresheet-grants"' not in body


# ── Server rulings from the catalogue ───────────────────────────────────────

def _dot(n, name, status=None, clans=None):
    return {'dot': n, 'name': name, 'clanRestriction': clans, 'status': status}


PYRAMID = {
    'id': 'the-pyramid', 'name': 'The Pyramid', 'source': 'camarilla', 'clanRestriction': None,
    'status': None, 'bloodline': False,
    'dots': [_dot(1, 'Apprentice'), _dot(3, 'Regent', 'restricted'), _dot(4, 'Pontifex', 'banned')],
}
MINNEAPOLIS = {
    'id': 'minneapolis', 'name': 'Minneapolis', 'source': 'winters-teeth', 'clanRestriction': None,
    'status': 'banned', 'bloodline': False,
    'dots': [_dot(1, 'The Nod Lot', 'banned')],
}
XAVIAR = {
    'id': 'descendant-of-xaviar', 'name': 'Descendant of Xaviar', 'source': 'core', 'clanRestriction': None,
    'status': None, 'bloodline': True, 'dots': [_dot(1, 'Martyred Ancestor')],
}
TYLER = {
    'id': 'descendant-of-tyler', 'name': 'Descendant of Tyler', 'source': 'core', 'clanRestriction': None,
    'status': None, 'bloodline': True, 'dots': [_dot(1, 'Instigator')],
}
RULED = [PYRAMID, MINNEAPOLIS, XAVIAR, TYLER]


def test_ruling_check_flags_banned_restricted_and_second_bloodlines():
    data = {
        'merits': [_merit('The Pyramid: Pontifex', 4), _merit('Descendant of Xaviar: Martyred Ancestor', 1)],
        'loresheet_purchases': [
            {'loresheet_id': 'the-pyramid', 'dot': 3}, {'loresheet_id': 'minneapolis', 'dot': 1},
            {'loresheet_id': 'descendant-of-tyler', 'dot': 1}, {'loresheet_id': 'the-pyramid', 'dot': 1},
        ],
    }
    result = loresheet_ruling_check(data, RULED, None)
    assert [f['pick'] for f in result['banned']] == ['Minneapolis • 1 (The Nod Lot)', 'The Pyramid • 4 (Pontifex)']
    assert [(f['pick'], f['where']) for f in result['needs_approval']] == [('The Pyramid • 3 (Regent)', 'Starting XP')]
    assert result['bloodlines'] == ['Descendant of Tyler', 'Descendant of Xaviar']
    # No catalogue, nothing to check against (the clan check reports that).
    assert loresheet_ruling_check(data, [], 'missing') == {'banned': [], 'needs_approval': [], 'bloodlines': []}


def test_ruling_check_sees_older_bare_dot_names():
    # Older drafts saved "Martyred Ancestor", not "Descendant of Xaviar: Martyred Ancestor".
    entries = [{**XAVIAR, 'legacyMeritNames': {'Martyred Ancestor': 1}},
               {**MINNEAPOLIS, 'legacyMeritNames': {'The Nod Lot': 1}}, TYLER]
    data = {'merits': [_merit('Martyred Ancestor', 1), _merit('The Nod Lot', 1), _merit('Beautiful', 2)],
            'loresheet_purchases': [{'loresheet_id': 'descendant-of-tyler', 'dot': 1}]}
    result = loresheet_ruling_check(data, entries, None)
    assert [f['pick'] for f in result['banned']] == ['Minneapolis • 1 (The Nod Lot)']
    assert result['bloodlines'] == ['Descendant of Tyler', 'Descendant of Xaviar']
    # Without the map, bare names are not recognised, as before.
    assert loresheet_ruling_check(data, [XAVIAR, MINNEAPOLIS, TYLER], None)['banned'] == []


def test_review_page_shows_ruling_flags_from_the_catalogue(app, catalog_path):  # noqa: F811
    _write(catalog_path, RULED)
    draft_id = _draft(app, 'Gangrel', merits=[_merit('The Pyramid: Pontifex', 4)],
                      purchases=[{'loresheet_id': 'the-pyramid', 'dot': 3},
                                 {'loresheet_id': 'descendant-of-xaviar', 'dot': 1},
                                 {'loresheet_id': 'descendant-of-tyler', 'dot': 1}])
    body = _review(app, draft_id)
    assert 'The Pyramid • 4 (Pontifex)' in _block(body, 'loresheet-banned')
    assert 'The Pyramid • 3 (Regent): needs ST approval' in _block(body, 'loresheet-needs-approval')
    assert 'Descendant of Xaviar, Descendant of Tyler' in _block(body, 'loresheet-bloodlines')


def _renamed(entry, name):
    return {**entry, 'name': name}


def test_tagged_freebies_dots_keep_their_warnings_after_a_rename(app, catalog_path):  # noqa: F811
    entries = [_renamed(PYRAMID, 'The Great Pyramid'), _renamed(MINNEAPOLIS, 'Mill City'),
               {**_renamed(XAVIAR, 'Line of Xaviar'), 'clanRestriction': ['Gangrel']}, TYLER]
    _write(catalog_path, entries)
    merits = [
        {**_merit('The Pyramid: Regent', 3), 'loresheet_id': 'the-pyramid', 'loresheet_dot': 3},
        {**_merit('Minneapolis: The Nod Lot', 1), 'loresheet_id': 'minneapolis', 'loresheet_dot': 1},
        {**_merit('Descendant of Xaviar: Martyred Ancestor', 1),
         'loresheet_id': 'descendant-of-xaviar', 'loresheet_dot': 1},
    ]
    data = {'clan': 'Toreador', 'merits': merits,
            'loresheet_purchases': [{'loresheet_id': 'descendant-of-tyler', 'dot': 1}]}
    rulings = loresheet_ruling_check(data, entries, None)
    assert [f['pick'] for f in rulings['banned']] == ['Mill City • 1 (The Nod Lot)']
    assert [f['pick'] for f in rulings['needs_approval']] == ['The Great Pyramid • 3 (Regent)']
    assert rulings['bloodlines'] == ['Descendant of Tyler', 'Line of Xaviar']
    clan = loresheet_clan_check(data, entries, None)
    assert [(f['pick'], f['reason']) for f in clan['incompatible']] == [
        ('Descendant of Xaviar: Martyred Ancestor', 'Line of Xaviar is Gangrel only')]
    # A tagged dot the catalogue lacks is reported unchecked, never passed.
    lost = {'merits': [{**_merit('Gone: Dot', 1), 'loresheet_id': 'gone', 'loresheet_dot': 1}]}
    assert [f['pick'] for f in loresheet_clan_check(lost, entries, None)['unchecked']] == ['Gone: Dot']
    body = _review(app, _draft(app, 'Toreador', merits=merits,
                               purchases=[{'loresheet_id': 'descendant-of-tyler', 'dot': 1}]))
    assert 'Mill City • 1 (The Nod Lot)' in _block(body, 'loresheet-banned')
    assert 'Line of Xaviar' in _block(body, 'loresheet-bloodlines')


@pytest.mark.parametrize('dot', [[], {}, '3', True, None])
def test_a_malformed_tagged_dot_number_is_unchecked_not_a_crash(app, catalog_path, dot):  # noqa: F811
    _write(catalog_path, RULED)
    merits = [{**_merit('The Pyramid: Regent', 3), 'loresheet_id': 'the-pyramid', 'loresheet_dot': dot}]
    data = {'clan': 'Tremere', 'merits': merits}
    clan = loresheet_clan_check(data, RULED, None)
    assert [(f['pick'], f['reason']) for f in clan['unchecked']] == [('The Pyramid: Regent', 'no valid dot number')]
    assert loresheet_ruling_check(data, RULED, None)['needs_approval'] == []
    # Saved through the creator's routes, the staff review page still loads.
    body = _review(app, _draft(app, 'Tremere', merits=merits))
    assert 'The Pyramid: Regent' in _block(body, 'loresheet-clan-unchecked')


_BUILT_CATALOG = cc_admin_module._CATALOG_JSON


# CI's web job writes the catalogue first (npm run catalog) and sets
# REQUIRE_LORESHEET_CATALOG, so there a missing file fails instead of skipping.
_REQUIRE_CATALOG = os.environ.get('REQUIRE_LORESHEET_CATALOG') == '1'


@pytest.mark.skipif(not os.path.exists(_BUILT_CATALOG) and not _REQUIRE_CATALOG,
                    reason='needs the catalogue (npm run catalog in apps/character-app)')
def test_owner_rulings_and_by_hand_grants_in_the_built_catalogue(monkeypatch):
    """The real catalogue: the owner ruled every needs-review dot (2026-12-22),
    and Anarch Revolt 4's dots are placed by staff, not written to the roster."""
    assert os.path.exists(_BUILT_CATALOG), f'no catalogue at {_BUILT_CATALOG}: run npm run catalog'
    monkeypatch.setattr(cc_admin_module, '_CATALOG_JSON', _BUILT_CATALOG)
    cc_admin_module._read_loresheet_catalog.cache_clear()
    with open(_BUILT_CATALOG, encoding='utf-8') as f:
        entries = json.load(f)
    under_review = [(e['id'], d['dot']) for e in entries for d in e['dots'] if d.get('status') == 'needs-review']
    assert under_review == []
    revolt = _held(('anarch-revolt', 4))
    assert {g['name']: g.get('by_hand', False) for g in loresheet_grants(revolt) if g['kind'] == 'background'} == {
        'Status': True, 'Herd': True, 'Resources': True}
    assert dict(roster_backgrounds(revolt)) == {}
    # Part 2's by-hand and split fixes, on the real catalogue.
    society = _held(('society-of-st-leopold', 4))
    assert {g['name']: g.get('by_hand', False) for g in loresheet_grants(society) if g['kind'] == 'background'} == {
        'Influence': True, 'Haven': False}
    assert dict(roster_backgrounds(society)) == {'Haven': 2}
    haven_only = _held(('circulatory-system', 5), choices={'circulatory-system:5:1': {'split': {'Haven': 3}}})
    assert loresheet_open_choices(haven_only) != []
    assert dict(roster_backgrounds(haven_only)) == {}
    one_plate = _held(('circulatory-system', 5),
                      choices={'circulatory-system:5:1': {'split': {'Spare Plates': 1, 'Contacts': 2}}})
    assert loresheet_open_choices(one_plate) != []
    two_plates = _held(('circulatory-system', 5),
                       choices={'circulatory-system:5:1': {'split': {'Spare Plates': 2, 'Contacts': 1}}})
    assert loresheet_open_choices(two_plates) == []
    ducheski = next(e for e in entries if e['id'] == 'revenant-family-ducheski')
    assert [(x['name'], x['level']) for x in ducheski['anyDotEffects']] == [('Retainer', 1)]
    assert dict(roster_backgrounds(_held(('revenant-family-ducheski', 2)))) == {'Retainer': 1}
    # Older bare names pair with the real sheets, renamed ones included.
    gangrel = {'clan': 'Gangrel', 'merits': [_merit('Viscus', 1), _merit('Sway the Low', 2)]}
    assert sorted(f['pick'] for f in loresheet_clan_check(gangrel, entries, None)['incompatible']) == [
        'Sway the Low', 'Viscus']
    carna = loresheet_clan_check({'clan': 'Brujah', 'merits': [_merit('Embrace the Vision', 1)]}, entries, None)
    assert [f['reason'] for f in carna['incompatible']] == ['Carna is Tremere only']
    # Dots the owner allowed as printed add notes only, on the real catalogue.
    for ls_id, dot in [('bahari', 3), ('carna', 4), ('veins-of-the-earth', 3), ('occult-artifacts', 5),
                       ('relics-of-the-veil', 4), ('succubus-club-copycat', 2)]:
        data = {'merits': [], 'backgrounds': [], 'loresheet_purchases': [{'loresheet_id': ls_id, 'dot': dot}]}
        assert loresheet_catalog_unavailable(data) is False, (ls_id, dot)
        assert {g['kind'] for g in loresheet_grants(data)} == {'bonus'}, (ls_id, dot)
        assert loresheet_open_choices(data) == [], (ls_id, dot)
        assert roster_backgrounds(data) == [], (ls_id, dot)
    # The caps staff check show among the grants staff review lists.
    def notes(*held):
        return [g['name'] for g in loresheet_grants(_held(*held)) if g['kind'] == 'bonus']

    assert any('One Copycat club per server' in n for n in notes(('succubus-club-copycat', 2)))
    assert any('One per server' in n for n in notes(('descendant-of-helena', 5)))
    assert any('three Nails' in n for n in notes(('relics-of-the-veil', 4)))
    # The Eternal Arena 1 was renamed; a draft that saved it by its old name,
    # without the loresheet id, still holds that dot.
    arena = {'clan': 'Brujah', 'merits': [_merit('The Eternal Arena: Bloody Ancestry', 1)],
             'backgrounds': [], 'loresheet_purchases': []}
    assert loresheet_catalog_unavailable(arena) is False
    assert any("Intimidation" in g['name'] for g in loresheet_grants(arena))
    assert loresheet_clan_check(arena, entries, None)['unchecked'] == []


def test_ruling_check_does_not_read_a_bool_dot_as_dot_one():
    # True == 1 in Python: without the int check this would flag Minneapolis 1.
    merit = {**_merit('Minneapolis: The Nod Lot', 1), 'loresheet_id': 'minneapolis', 'loresheet_dot': True}
    assert loresheet_ruling_check({'merits': [merit]}, RULED, None)['banned'] == []
    merit['loresheet_dot'] = 1
    assert [f['pick'] for f in loresheet_ruling_check({'merits': [merit]}, RULED, None)['banned']] == [
        'Minneapolis • 1 (The Nod Lot)']


def test_clan_check_says_why_a_tagged_dot_could_not_be_checked():
    no_data = {k: v for k, v in TYLER.items() if k != 'clanRestriction'}
    entries = [PYRAMID, no_data]

    def reason(ls_id, dot):
        merit = {**_merit('Some: Dot', 1), 'loresheet_id': ls_id, 'loresheet_dot': dot}
        [flagged] = loresheet_clan_check({'clan': 'Tremere', 'merits': [merit]}, entries, None)['unchecked']
        return flagged['reason']

    assert reason('gone', 1) == '"gone" is not in the loresheet catalogue'
    assert reason('descendant-of-tyler', 1) == 'the catalogue has no clan-restriction data for this loresheet'
    assert reason('the-pyramid', 9) == 'dot 9 is not in the catalogue for this loresheet'
