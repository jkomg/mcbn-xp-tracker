"""Unit tests for character-creation XP budget maths (app/cc_xp.py).

Mirrors apps/character-app/src/test/ccXp.test.ts — the two implementations must
agree, since the creator shows the player a number and the server decides what
actually lands on the roster.
"""

import os

import pytest

import app.blueprints.cc_admin as cc_admin_module
from app.cc_xp import (
    CC_XP_BUDGETS,
    MAX_BANKED_XP,
    compute_banked_xp,
    compute_budget,
    compute_spent,
    era_xp_spent,
    purchase_rows,
)


def test_budgets_match_the_chronicle_rules():
    assert CC_XP_BUDGETS['mortal'] == 0
    assert CC_XP_BUDGETS['fledgling'] == 0
    assert CC_XP_BUDGETS['ghoul'] == 0
    assert CC_XP_BUDGETS['neonate'] == 15
    assert CC_XP_BUDGETS['ancilla'] == 35
    assert MAX_BANKED_XP == 5


def test_loresheet_dots_cost_three_each():
    data = {'loresheet_purchases': [{'loresheet_id': 'a', 'dot': 1},
                                    {'loresheet_id': 'b', 'dot': 3}]}
    assert compute_spent(data) == 3 + 9


def test_attribute_raises_are_progressive():
    # strength 2 -> 4 = (3x5) + (4x5) = 35
    data = {'cc_base_attributes': {'strength': 2}, 'attributes': {'strength': 4}}
    assert compute_spent(data) == 35


def test_skill_raises_are_progressive():
    # brawl 1 -> 3 = (2x3) + (3x3) = 15
    data = {'cc_base_skills': {'brawl': 1}, 'skills': {'brawl': 3}}
    assert compute_spent(data) == 15


def test_lowering_a_trait_does_not_refund():
    data = {'cc_base_attributes': {'strength': 3}, 'attributes': {'strength': 1}}
    assert compute_spent(data) == 0


def test_pre_v8_draft_without_baseline_counts_loresheets_only():
    """No cc_base_* keys means trait spend is unreconstructable; counting the
    raise would be a guess, so only loresheet spend is charged."""
    data = {'attributes': {'strength': 4},
            'loresheet_purchases': [{'loresheet_id': 'a', 'dot': 2}]}
    assert compute_spent(data) == 6


def test_budget_comes_from_the_age_category_not_the_draft():
    """character_data is client-authored. Trusting cc_xp_budget let a
    zero-budget character submit a nonzero one and collect roster XP."""
    data = {'age_category': 'ancilla', 'cc_xp_budget': 999}
    assert compute_budget(data) == 35


def test_zero_budget_ages_cannot_claim_a_budget():
    for age in ('mortal', 'fledgling', 'ghoul'):
        data = {'age_category': age, 'cc_xp_budget': 50}
        assert compute_budget(data) == 0, age
        assert compute_banked_xp(data) == 0, age


def test_inherited_xp_is_ignored():
    """Nothing in the creator writes inherited_xp — it is read in two display
    spots and always defaults to 0 — so there is no legitimate non-zero
    source for it, and a submitted one must not become roster XP."""
    data = {'age_category': 'ancilla', 'cc_xp_budget': 35, 'inherited_xp': 10}
    assert compute_budget(data) == 35


def test_in_memoriam_budget_comes_from_eras_not_the_age_table():
    """An In-Memoriam ancilla's pool is era-derived rather than the flat 35 —
    but what reaches the Starting XP step is the capped remainder, not the
    whole pool."""
    data = {'age_category': 'ancilla', 'cc_xp_budget': 0,
            'in_memoriam': {'use_standard': False, 'total_xp': 42}}
    assert compute_budget(data) == MAX_BANKED_XP
    # A standard ancilla with the same age category gets the flat table value,
    # which is what makes this path distinguishable at all.
    assert compute_budget({'age_category': 'ancilla'}) == 35


def test_in_memoriam_budget_subtracts_era_spends():
    """EraXpPicker applies era purchases to the sheet before the XP step
    captures its baseline, so compute_spent cannot see them. Without this an
    ancilla who spent all 60 era XP still banked the 5 XP maximum."""
    data = {'age_category': 'ancilla',
            'in_memoriam': {'use_standard': False, 'total_xp': 60,
                            'era_xp_spends': [{'xp_cost': 40}, {'xp_cost': 20}]}}
    assert era_xp_spent(data) == 60
    assert compute_budget(data) == 0
    assert compute_banked_xp(data) == 0


def test_in_memoriam_partial_era_spend_still_caps():
    data = {'age_category': 'ancilla',
            'in_memoriam': {'use_standard': False, 'total_xp': 60,
                            'era_xp_spends': [{'xp_cost': 57}]}}
    assert compute_budget(data) == 3
    assert compute_banked_xp(data) == 3


def test_in_memoriam_cap_applies_before_starting_xp_spending():
    """Ordering matters. EraXpPicker caps what carries out of the era step and
    marks the rest wasted, so a 60 XP pool with 40 spent banks 5 and forfeits
    15. Spending 3 more at the Starting XP step must leave 2 — clamping only at
    the end would hand back the forfeited XP and return 5."""
    data = {
        'age_category': 'ancilla',
        'in_memoriam': {'use_standard': False, 'total_xp': 60,
                        'era_xp_spends': [{'xp_cost': 40}]},
        'loresheet_purchases': [{'loresheet_id': 'a', 'dot': 1}],  # 3 XP
    }
    assert compute_budget(data) == 5
    assert compute_spent(data) == 3
    assert compute_banked_xp(data) == 2


def test_in_memoriam_budget_is_capped_even_with_no_era_spending():
    data = {'age_category': 'ancilla',
            'in_memoriam': {'use_standard': False, 'total_xp': 60,
                            'era_xp_spends': []}}
    assert compute_budget(data) == MAX_BANKED_XP
    assert compute_banked_xp(data) == MAX_BANKED_XP


def test_in_memoriam_small_remainder_is_not_inflated_to_the_cap():
    data = {'age_category': 'ancilla',
            'in_memoriam': {'use_standard': False, 'total_xp': 60,
                            'era_xp_spends': [{'xp_cost': 58}]}}
    assert compute_budget(data) == 2
    assert compute_banked_xp(data) == 2


def test_budget_never_goes_negative():
    data = {'age_category': 'ancilla',
            'in_memoriam': {'use_standard': False, 'total_xp': 10,
                            'era_xp_spends': [{'xp_cost': 40}]}}
    assert compute_budget(data) == 0


def test_malformed_era_spends_are_survivable():
    data = {'age_category': 'ancilla',
            'in_memoriam': {'use_standard': False, 'total_xp': 60,
                            'era_xp_spends': 'not-a-list'}}
    assert era_xp_spent(data) == 0
    data['in_memoriam']['era_xp_spends'] = [{'xp_cost': None}, 'junk']
    assert era_xp_spent(data) == 0


def test_standard_ancilla_ignores_in_memoriam_total():
    """use_standard means the era path was not taken — the flat 35 applies."""
    data = {'age_category': 'ancilla', 'cc_xp_budget': 35,
            'in_memoriam': {'use_standard': True, 'total_xp': 99}}
    assert compute_budget(data) == 35


def test_banks_the_remainder_under_the_cap():
    data = {'age_category': 'neonate', 'cc_xp_budget': 15,
            'loresheet_purchases': [{'loresheet_id': 'a', 'dot': 4}]}  # 12
    assert compute_banked_xp(data) == 3


def test_banking_is_capped():
    data = {'age_category': 'ancilla', 'cc_xp_budget': 35}
    assert compute_banked_xp(data) == MAX_BANKED_XP


def test_over_budget_banks_nothing():
    data = {'age_category': 'neonate', 'cc_xp_budget': 15,
            'loresheet_purchases': [{'loresheet_id': 'a', 'dot': 5},
                                    {'loresheet_id': 'b', 'dot': 5}]}  # 30
    assert compute_banked_xp(data) == 0


def test_zero_budget_age_banks_nothing():
    assert compute_banked_xp({'age_category': 'ghoul', 'cc_xp_budget': 0}) == 0


def test_malformed_input_is_not_fatal():
    """character_data is client-authored; junk must yield 0, not an exception."""
    assert compute_banked_xp(None) == 0
    assert compute_banked_xp({}) == 0
    assert compute_banked_xp({'cc_xp_budget': 'fifteen'}) == 0
    assert compute_banked_xp({'loresheet_purchases': 'not-a-list'}) == 0
    # No age_category means no derivable budget, so nothing can be banked —
    # a draft too broken to identify must not yield XP.
    assert compute_banked_xp({'cc_xp_budget': 15,
                              'loresheet_purchases': [{'dot': None}]}) == 0
    assert compute_banked_xp({'age_category': 'neonate',
                              'loresheet_purchases': [{'dot': None}]}) == MAX_BANKED_XP


# ── cc_xp_purchases (schema v9). Mirrors ccPurchases.test.ts. ────────────────

def _toreador(purchases, **extra):
    """Celerity 2 and Presence 2, plus whatever was bought."""
    powers = [('celerity', 'C1'), ('celerity', 'C2'), ('presence', 'P1'), ('presence', 'P2')]
    powers += [(p['discipline'], p['name']) for p in purchases if p['kind'] == 'discipline']
    return {
        'clan': 'Toreador', 'age_category': 'neonate',
        'predatorType': {'name': 'Osiris', 'pickedDiscipline': 'presence'},
        'disciplines': [{'discipline': d, 'name': n, 'level': 1} for d, n in powers],
        'cc_xp_purchases': purchases, **extra,
    }


def _power(discipline, name='X'):
    return {'kind': 'discipline', 'discipline': discipline, 'name': name}


def test_in_clan_discipline_costs_new_rating_times_five():
    data = _toreador([_power('celerity')])
    assert compute_spent(data) == 15
    assert compute_banked_xp(data) == 0
    assert purchase_rows(data)[0]['out_of_clan'] is False


def test_a_client_supplied_cost_is_ignored():
    assert compute_spent(_toreador([{**_power('celerity'), 'cost': 0, 'xp_cost': 0}])) == 15


def test_two_dots_in_one_discipline_are_progressive():
    data = _toreador([_power('auspex', 'A1'), _power('auspex', 'A2')])
    assert [r['cost'] for r in purchase_rows(data)] == [5, 10]


def test_predator_type_discipline_is_not_flagged_but_costs_seven():
    data = _toreador([_power('presence')])
    data['clan'] = 'Gangrel'
    row = purchase_rows(data)[0]
    assert row['cost'] == 21
    assert row['out_of_clan'] is False


def test_out_of_clan_is_flagged_with_what_allows_it():
    def check(**extra):
        row = purchase_rows(_toreador([_power('potence')], **extra))[0]
        assert row['out_of_clan'] is True
        return row['teacher'], row['cost']

    trade = ('Trade Among Equals', 5)
    assert check() == (None, 7)
    assert check(backgrounds=[{'name': 'Mawla', 'level': 1}]) == ('Mawla', 7)
    assert check(merits=[{'name': 'Low Clan: Trade Among Equals', 'level': 4}]) == trade
    assert check(loresheet_purchases=[{'loresheet_id': 'low-clan', 'dot': 4}]) == trade
    assert check(loresheet_purchases=[{'loresheet_id': 'low-clan', 'dot': 3}]) == (None, 7)


def test_a_mawla_a_loresheet_grants_teaches_too(monkeypatch):
    # Fiorenza Savona 3 grants Mawla (•••); worked out from the catalogue, never
    # read from the draft (#479).
    import app.cc_background_stories as stories

    def grants(char_data):
        held = any(p.get('loresheet_id') == 'fiorenza-savona' for p in char_data.get('loresheet_purchases') or [])
        return [{'kind': 'background', 'name': 'Mawla', 'level': 3}] if held else []

    monkeypatch.setattr(stories, 'loresheet_grants', grants)
    held = purchase_rows(_toreador([_power('potence')], loresheet_purchases=[{'loresheet_id': 'fiorenza-savona', 'dot': 3}]))[0]
    assert (held['teacher'], held['cost']) == ('Mawla', 7)
    # A Mawla written into the draft's own loresheet_grants is not trusted.
    forged = _toreador([_power('potence')], loresheet_grants=[{'kind': 'background', 'name': 'Mawla', 'level': 3}])
    assert purchase_rows(forged)[0]['teacher'] is None


def test_trade_among_equals_covers_one_low_clan_discipline():
    trade = {'merits': [{'name': 'Low Clan: Trade Among Equals', 'level': 4}]}
    bought = [_power('oblivion', 'O1'), _power('potence', 'Po1'),
              _power('animalism', 'A1'), _power('potence', 'Po2')]

    def rows(**extra):
        return [(r['cost'], r['teacher']) for r in purchase_rows(_toreador(bought, **trade, **extra))]

    pick = 'Trade Among Equals'
    # Oblivion belongs to no Low Clan, so it neither qualifies nor uses the pick.
    assert rows() == [(7, None), (5, pick), (7, None), (10, pick)]
    assert rows(backgrounds=[{'name': 'Mawla'}]) == [(7, 'Mawla'), (5, pick), (7, 'Mawla'), (10, pick)]


def test_trade_among_equals_gives_caitiff_the_in_clan_price_once():
    data = _toreador([_power('potence'), _power('animalism', 'A1')],
                     merits=[{'name': 'Low Clan: Trade Among Equals', 'level': 4}])
    data['clan'] = 'Caitiff'
    assert [r['cost'] for r in purchase_rows(data)] == [5, 6]


def test_caitiff_pay_six():
    data = _toreador([_power('potence')])
    data['clan'] = 'Caitiff'
    assert compute_spent(data) == 6


def test_other_purchases():
    data = _toreador([
        {'kind': 'specialty', 'skill': 'brawl', 'name': 'grappling'},
        {'kind': 'background', 'name': 'Mawla', 'dots': 2, 'from': 1},
        {'kind': 'merit', 'name': 'Beautiful', 'dots': 2},
        {'kind': 'ritual', 'name': 'Blood Walk', 'level': 1},
        {'kind': 'ceremony', 'name': 'Summon Spirit', 'level': 2},
    ])
    assert [r['cost'] for r in purchase_rows(data)] == [3, 6, 6, 3, 6]


def test_malformed_purchases_do_not_break_the_maths():
    for bad in ('nope', [None, 3], [{'kind': 'what'}], {}):
        assert purchase_rows({'cc_xp_purchases': bad}) == []
    data = {'clan': 7, 'predatorType': 'Osiris', 'disciplines': 'x',
            'cc_xp_purchases': [{'kind': 'background', 'dots': -9},
                                {'kind': 'discipline', 'name': None, 'discipline': 4}]}
    assert [r['cost'] for r in purchase_rows(data)] == [3, 7]


def test_purchases_that_match_the_sheet_have_no_mismatch():
    data = _toreador(
        [_power('celerity'),
         {'kind': 'specialty', 'skill': 'brawl', 'name': 'grappling'},
         {'kind': 'background', 'name': 'Mawla', 'dots': 1, 'from': 1},
         {'kind': 'background', 'name': 'Mawla', 'dots': 1, 'from': 2},
         {'kind': 'ritual', 'name': 'Blood Walk', 'level': 1}],
        skillSpecialties=[{'skill': 'brawl', 'name': 'grappling'}],
        backgrounds=[{'name': 'Mawla', 'level': 3}],
        rituals=[{'name': 'Blood Walk', 'level': 1}],
    )
    assert [r['mismatch'] for r in purchase_rows(data)] == [None] * 5


def test_a_purchase_smaller_than_the_sheet_item_is_caught():
    data = _toreador(
        [{'kind': 'background', 'name': 'Mawla', 'dots': 1, 'from': 0},
         {'kind': 'ritual', 'name': 'Big', 'level': 1},
         {'kind': 'ceremony', 'name': 'Missing', 'level': 1}],
        backgrounds=[{'name': 'Mawla', 'level': 5}],
        rituals=[{'name': 'Big', 'level': 5}],
    )
    mawla, ritual, missing = purchase_rows(data)
    assert 'The sheet has 5 dots, but this accounts for 1' in mawla['mismatch']
    assert ritual['cost'] == 15
    assert missing['mismatch'] == 'Not on the sheet.'


@pytest.mark.parametrize('clan, discipline, forbidden', [
    ('Thin-blood', 'potence', True),
    ('Thin-blood', 'presence', True),  # even as the predator type's Discipline
    ('Thin-blood', 'thin-blood alchemy', False),
    ('Toreador', 'thin-blood alchemy', True),
    ('Toreador', 'potence', False),
])
def test_thin_bloods_and_alchemy_go_together(clan, discipline, forbidden):
    data = _toreador([_power(discipline)], backgrounds=[{'name': 'Mawla', 'level': 1}],
                     merits=[{'name': 'Low Clan: Trade Among Equals', 'level': 4}])
    data['clan'] = clan
    row = purchase_rows(data)[0]
    assert row['forbidden'] is forbidden
    if forbidden:
        assert row['out_of_clan'] is True
        assert row['teacher'] is None


def test_a_renamed_tagged_trade_among_equals_keeps_the_discount():
    def teacher(merit):
        return purchase_rows(_toreador([_power('potence')], merits=[merit]))[0]['teacher']

    renamed = {'name': 'Low Clan: Equal Trade', 'level': 4, 'loresheet_id': 'low-clan', 'loresheet_dot': 4}
    assert teacher(renamed) == 'Trade Among Equals'
    # A tag wins over the name: another tagged dot or a malformed dot is not it.
    assert teacher({**renamed, 'name': 'Low Clan: Trade Among Equals', 'loresheet_dot': 3}) is None
    assert teacher({**renamed, 'loresheet_dot': '4'}) is None
    assert teacher({**renamed, 'loresheet_dot': True}) is None


def test_a_non_string_loresheet_id_falls_back_to_the_name():
    merit = {'name': 'Low Clan: Trade Among Equals', 'level': 4, 'loresheet_id': None, 'loresheet_dot': 3}
    row = purchase_rows(_toreador([_power('potence')], merits=[merit]))[0]
    assert row['teacher'] == 'Trade Among Equals'


# ── Loresheet dots that open a Discipline (#478). Mirrors ccPurchases.test.ts. ─
# These read the real catalogue, which the creator's build writes from the same
# rules the browser uses (npm run catalog). CI sets REQUIRE_LORESHEET_CATALOG, so
# there a missing file fails instead of skipping.

_BUILT_CATALOG = cc_admin_module._CATALOG_JSON
_REQUIRE_CATALOG = os.environ.get('REQUIRE_LORESHEET_CATALOG') == '1'

needs_catalog = pytest.mark.skipif(
    not os.path.exists(_BUILT_CATALOG) and not _REQUIRE_CATALOG,
    reason='needs the catalogue (npm run catalog in apps/character-app)')


@pytest.fixture
def real_catalog(monkeypatch):
    assert os.path.exists(_BUILT_CATALOG), f'no catalogue at {_BUILT_CATALOG}: run npm run catalog'
    monkeypatch.setattr(cc_admin_module, '_CATALOG_JSON', _BUILT_CATALOG)
    cc_admin_module._read_loresheet_catalog.cache_clear()
    yield
    cc_admin_module._read_loresheet_catalog.cache_clear()


# (loresheet id, dot, loresheet name, Discipline, price of its first dot, a dot of the sheet that doesn't open it)
_OPENS = [
    ('descendant-of-the-ankou', 2, 'Descendant of the Ankou', 'oblivion', 5, 1),
    ('descendant-of-baron-vollgirre', 2, 'Descendant of Baron Vollgirre', 'protean', 5, 1),
    ('tegyrius-the-vizier', 4, 'Tegyrius the Vizier', 'auspex', 5, 3),
    ('descendant-of-kerwiya', 1, 'Descendant of Kerwiya', 'obfuscate', 7, 2),
    ('machinations-of-saulot', 5, 'Machinations of Saulot', 'blood sorcery', 5, 4),
    ('machinations-of-saulot', 5, 'Machinations of Saulot', 'fortitude', 5, 4),
]
_MAWLA = [{'name': 'Mawla', 'level': 1}]


def _brujah(purchases, **extra):
    """A Brujah (Celerity, Potence, Presence): none of the Disciplines above is in clan."""
    return {**_toreador(purchases, **extra), 'clan': 'Brujah'}


def _held_dot(loresheet_id, dot):
    return {'loresheet_purchases': [{'loresheet_id': loresheet_id, 'dot': dot}]}


@needs_catalog
@pytest.mark.parametrize('loresheet_id, dot, name, discipline, price, _other', _OPENS)
def test_a_loresheet_dot_opens_a_discipline_at_its_price(real_catalog, loresheet_id, dot, name, discipline, price, _other):
    data = _brujah([_power(discipline, 'A1'), _power(discipline, 'A2')], **_held_dot(loresheet_id, dot))
    first, second = purchase_rows(data)
    # The loresheet allows it, so no Mawla is named, and a Storyteller is asked to check it.
    assert (first['teacher'], first['cost']) == (name, price)
    assert second['cost'] == price * 2
    assert first['out_of_clan'] is True
    assert first['forbidden'] is False
    assert first['mismatch'] is None
    # The 2-dot purchase plus the loresheet dot itself (3 XP a dot).
    assert compute_spent(data) == price * 3 + dot * 3


@needs_catalog
@pytest.mark.parametrize('loresheet_id, dot, name, discipline, price, _other', _OPENS)
def test_a_mawla_changes_neither_the_price_nor_who_is_named(real_catalog, loresheet_id, dot, name, discipline, price, _other):
    row = purchase_rows(_brujah([_power(discipline)], backgrounds=_MAWLA, **_held_dot(loresheet_id, dot)))[0]
    assert (row['teacher'], row['cost']) == (name, price)


@needs_catalog
@pytest.mark.parametrize('loresheet_id, dot, name, discipline, price, other', _OPENS)
def test_without_the_dot_the_price_and_the_mawla_rule_are_the_usual_ones(real_catalog, loresheet_id, dot, name, discipline, price, other):
    for held in ({}, _held_dot(loresheet_id, other)):
        bare = purchase_rows(_brujah([_power(discipline)], **held))[0]
        assert (bare['teacher'], bare['cost'], bare['out_of_clan']) == (None, 7, True)
        with_mawla = purchase_rows(_brujah([_power(discipline)], backgrounds=_MAWLA, **held))[0]
        assert (with_mawla['teacher'], with_mawla['cost']) == ('Mawla', 7)


@needs_catalog
def test_a_loresheet_opens_only_the_disciplines_it_names(real_catalog):
    row = purchase_rows(_brujah([_power('oblivion')], **_held_dot('tegyrius-the-vizier', 4)))[0]
    assert (row['teacher'], row['cost']) == (None, 7)


@needs_catalog
def test_a_loresheet_never_opens_a_thin_bloods_disciplines(real_catalog):
    data = {**_brujah([_power('auspex')], **_held_dot('tegyrius-the-vizier', 4)), 'clan': 'Thin-blood'}
    row = purchase_rows(data)[0]
    assert row['forbidden'] is True
    assert row['teacher'] is None


@needs_catalog
def test_a_caitiff_pays_the_in_clan_price_only_where_the_loresheet_says_so(real_catalog):
    tegyrius = {**_brujah([_power('auspex'), _power('potence', 'Po1')], **_held_dot('tegyrius-the-vizier', 4)), 'clan': 'Caitiff'}
    assert [r['cost'] for r in purchase_rows(tegyrius)] == [5, 6]
    # Kerwiya only removes the teacher: a Caitiff still pays x6, and the
    # purchase is still named to the Storyteller.
    kerwiya = {**_brujah([_power('obfuscate')], **_held_dot('descendant-of-kerwiya', 1)), 'clan': 'Caitiff'}
    row = purchase_rows(kerwiya)[0]
    assert (row['teacher'], row['cost'], row['out_of_clan']) == ('Descendant of Kerwiya', 6, True)


@needs_catalog
def test_a_caitiffs_loresheet_discipline_is_flagged_and_named(real_catalog):
    data = {**_brujah([_power('auspex')], **_held_dot('tegyrius-the-vizier', 4)), 'clan': 'Caitiff'}
    row = purchase_rows(data)[0]
    assert (row['teacher'], row['cost'], row['out_of_clan']) == ('Tegyrius the Vizier', 5, True)


@needs_catalog
def test_the_predator_types_discipline_is_flagged_when_a_loresheet_prices_it(real_catalog):
    # A Brujah Consensualist-style pick of Auspex: not out-of-clan by itself, but the
    # in-clan price for Auspex 2 comes from Tegyrius, so a Storyteller must see it.
    data = _brujah([_power('auspex', 'A1'), _power('auspex', 'A2')], **_held_dot('tegyrius-the-vizier', 4))
    data['predatorType'] = {'name': 'Consensualist', 'pickedDiscipline': 'auspex'}
    rows = purchase_rows(data)
    assert [(r['cost'], r['teacher'], r['out_of_clan']) for r in rows] == [(5, 'Tegyrius the Vizier', True), (10, 'Tegyrius the Vizier', True)]
    # Without the dot the predator type's Discipline is not flagged.
    data['loresheet_purchases'] = []
    assert [r['out_of_clan'] for r in purchase_rows(data)] == [False, False]


@needs_catalog
def test_the_loresheet_is_named_over_trade_among_equals(real_catalog):
    # Kerwiya leaves Obfuscate at the out-of-clan price, so Trade Among Equals can take it.
    held = {'loresheet_purchases': [{'loresheet_id': 'low-clan', 'dot': 4}, {'loresheet_id': 'descendant-of-kerwiya', 'dot': 1}]}
    row = purchase_rows(_brujah([_power('obfuscate')], **held))[0]
    assert (row['teacher'], row['cost'], row['out_of_clan']) == ('Descendant of Kerwiya', 5, True)


@needs_catalog
def test_a_discipline_natively_in_clan_is_not_flagged(real_catalog):
    # A Tremere has Blood Sorcery in clan: Saulot 5 changes nothing for it, but Fortitude is new.
    data = {**_brujah([_power('blood sorcery', 'B1'), _power('fortitude', 'F1')], **_held_dot('machinations-of-saulot', 5)),
            'clan': 'Tremere'}
    sorcery, fortitude = purchase_rows(data)
    assert (sorcery['teacher'], sorcery['cost'], sorcery['out_of_clan']) == (None, 5, False)
    assert (fortitude['teacher'], fortitude['cost'], fortitude['out_of_clan']) == ('Machinations of Saulot', 5, True)


@needs_catalog
def test_trade_among_equals_is_kept_for_a_discipline_a_loresheet_does_not_cover(real_catalog):
    # Auspex is a Low Clan Discipline, so it would have used the one pick.
    held = {'loresheet_purchases': [{'loresheet_id': 'low-clan', 'dot': 4},
                                    {'loresheet_id': 'tegyrius-the-vizier', 'dot': 4}]}
    rows = purchase_rows(_brujah([_power('auspex'), _power('animalism', 'An1')], **held))
    assert [(r['cost'], r['teacher']) for r in rows] == [(5, 'Tegyrius the Vizier'), (5, 'Trade Among Equals')]


@needs_catalog
def test_each_discipline_is_priced_by_the_dot_that_opens_it(real_catalog):
    held = {'loresheet_purchases': [{'loresheet_id': 'descendant-of-kerwiya', 'dot': 1},
                                    {'loresheet_id': 'machinations-of-saulot', 'dot': 5}]}
    rows = purchase_rows(_brujah([_power('obfuscate'), _power('fortitude', 'F1')], **held))
    assert [(r['cost'], r['teacher']) for r in rows] == [(7, 'Descendant of Kerwiya'), (5, 'Machinations of Saulot')]


@needs_catalog
def test_a_discipline_grant_written_into_the_draft_is_not_trusted(real_catalog):
    forged = _brujah([_power('auspex')], loresheet_grants=[
        {'kind': 'discipline', 'name': 'auspex', 'price': 'in-clan', 'loresheet': 'Tegyrius the Vizier', 'level': 0}])
    row = purchase_rows(forged)[0]
    assert (row['teacher'], row['cost']) == (None, 7)


@needs_catalog
def test_the_catalogue_names_each_discipline_dot_once(real_catalog):
    import json
    with open(_BUILT_CATALOG, encoding='utf-8') as f:
        entries = json.load(f)
    opens = sorted(
        (e['id'], d['dot']) for e in entries for d in e['dots']
        if any(x['kind'] == 'discipline' for x in d['effects'])
    )
    assert opens == sorted({(i, d) for i, d, *_ in _OPENS})
