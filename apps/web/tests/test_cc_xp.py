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
@pytest.mark.parametrize('loresheet_id, dot, name, discipline, price, _other', _OPENS)
def test_a_row_names_the_rate_it_was_charged_at(real_catalog, loresheet_id, dot, name, discipline, price, _other):
    """#478 P3: the review page words its note from `price`, which must agree with `cost`."""
    row = purchase_rows(_brujah([_power(discipline)], **_held_dot(loresheet_id, dot)))[0]
    assert row['cost'] == price
    assert row['price'] == ('in-clan' if price == 5 else 'out-of-clan')


def test_a_row_price_is_the_rate_of_the_multiplier_used():
    assert purchase_rows(_toreador([_power('celerity')]))[0]['price'] == 'in-clan'
    assert purchase_rows(_toreador([_power('potence')]))[0]['price'] == 'out-of-clan'
    assert purchase_rows({**_toreador([_power('potence')]), 'clan': 'Caitiff'})[0]['price'] == 'caitiff'
    # Trade Among Equals charges its one Discipline in-clan.
    held = _toreador([_power('potence')], merits=[{'name': 'Low Clan: Trade Among Equals', 'level': 4}])
    assert purchase_rows(held)[0]['price'] == 'in-clan'
    # Not a Discipline: no rate.
    assert purchase_rows(_toreador([{'kind': 'specialty', 'skill': 'brawl', 'name': 'x'}]))[0]['price'] is None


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


# ── Trade Among Equals: the Discipline the player names (#480) ───────────────

# The options of the pick on Low Clan dot 4, in the catalogue's order (a saved
# choice is an index into them).
_TRADE_OPTIONS = ['animalism', 'auspex', 'blood sorcery', 'celerity', 'dominate',
                  'fortitude', 'obfuscate', 'potence', 'presence', 'protean']
_LOW_CLAN_TRADE = {'loresheet_id': 'low-clan', 'dot': 4}


def _names(discipline):
    """loresheet_choices naming this Discipline for Trade Among Equals (the pick is effect 1)."""
    return {'loresheet_choices': {'low-clan:4:1': {'pick': _TRADE_OPTIONS.index(discipline)}}}


def _trade(purchases, named=None, extra_dots=(), **extra):
    held = {'loresheet_purchases': [_LOW_CLAN_TRADE, *extra_dots]}
    return _brujah(purchases, **held, **(_names(named) if named else {}), **extra)


def _priced(data):
    return [(r['cost'], r['teacher']) for r in purchase_rows(data)]


@needs_catalog
def test_the_catalogue_offers_the_low_clan_disciplines_in_the_order_saved_choices_use(real_catalog):
    from app.cc_background_stories import _catalog_entries
    dot = next(d for e in _catalog_entries() if e['id'] == 'low-clan' for d in e['dots'] if d['dot'] == 4)
    pick = next(e for e in dot['effects'] if e['kind'] == 'pick')
    assert dot['effects'].index(pick) == 1
    assert [o['label'].lower() for o in pick['options']] == _TRADE_OPTIONS
    from app.cc_xp import _LOW_CLAN_DISCIPLINES
    assert set(_TRADE_OPTIONS) == _LOW_CLAN_DISCIPLINES


@needs_catalog
def test_the_named_discipline_is_priced_in_clan_not_the_first_bought(real_catalog):
    bought = [_power('obfuscate', 'Ob1'), _power('animalism', 'An1')]
    assert _priced(_trade(bought)) == [(5, 'Trade Among Equals'), (7, None)]
    assert _priced(_trade(bought, named='animalism')) == [(7, None), (5, 'Trade Among Equals')]


@needs_catalog
def test_changing_the_pick_changes_the_price(real_catalog):
    bought = [_power('obfuscate', 'Ob1'), _power('animalism', 'An1')]
    first = _trade(bought, named='obfuscate')
    assert _priced(first) == [(5, 'Trade Among Equals'), (7, None)]
    changed = {**first, **_names('animalism')}
    assert _priced(changed) == [(7, None), (5, 'Trade Among Equals')]
    assert compute_spent(first) == compute_spent(changed) == 5 + 7 + 4 * 3


@needs_catalog
def test_a_named_discipline_with_nothing_bought_yet_prices_nothing(real_catalog):
    assert purchase_rows(_trade([], named='animalism')) == []


@needs_catalog
@pytest.mark.parametrize('choice', [
    {'pick': 99},                # out of range
    {'pick': -1},
    {'pick': True},
    {'pick': 'animalism'},
    {'pick': 1.5},
    {'pick': float('nan')},
    {},
    'animalism',
    None,
])
def test_a_malformed_pick_with_its_key_present_gets_no_discount_and_is_open(real_catalog, choice):
    from app.cc_background_stories import loresheet_open_choices
    from app.cc_xp import trade_among_equals_pick
    bought = [_power('obfuscate', 'Ob1'), _power('animalism', 'An1')]
    data = _trade(bought, loresheet_choices={'low-clan:4:1': choice})
    # The entry exists but names nothing valid: no first-bought fallback.
    assert _priced(data) == [(7, None), (7, None)]
    assert trade_among_equals_pick(data)['stale'] == ''
    assert any('saved choice is not valid' in m for m in loresheet_open_choices(data))


@needs_catalog
def test_a_whole_number_pick_written_as_a_float_names_the_discipline_like_the_creator_reads_it(real_catalog):
    # The browser parses the JSON 1.0 as the number 1, so the creator takes it as a
    # pick of Auspex. The server must read the saved choice the same way (#480).
    import json
    from app.cc_background_stories import loresheet_open_choices
    from app.cc_xp import trade_among_equals_pick
    bought = [_power('obfuscate', 'Ob1'), _power('auspex', 'Au1')]
    data = _trade(bought, loresheet_choices=json.loads('{"low-clan:4:1": {"pick": 1.0}}'))
    assert isinstance(data['loresheet_choices']['low-clan:4:1']['pick'], float)
    assert _priced(data) == _priced(_trade(bought, named='auspex')) == [(7, None), (5, 'Trade Among Equals')]
    assert trade_among_equals_pick(data) == {'discipline': 'auspex', 'named': True, 'stale': None}
    assert not any('Trade Among Equals' in m for m in loresheet_open_choices(data))


def test_pick_index_takes_only_what_the_creators_saved_pick_index_takes():
    from app.cc_loresheet_effects import pick_index
    assert [pick_index(v) for v in (0, 3, 1.0, 0.0, -0.0)] == [0, 3, 1, 0, 0]
    for bad in (1.5, -1, -1.0, float('nan'), float('inf'), '1', True, False, None, {}, []):
        assert pick_index(bad) is None


@needs_catalog
def test_a_pick_on_the_wrong_key_or_for_a_dot_not_held_is_ignored(real_catalog):
    bought = [_power('obfuscate', 'Ob1'), _power('animalism', 'An1')]
    index = _TRADE_OPTIONS.index('animalism')
    # No entry under the pick's own key: the legacy first-bought rule.
    for key in ('low-clan:4:0', 'low-clan:3:1', 'tegyrius-the-vizier:4:1'):
        data = _trade(bought, loresheet_choices={key: {'pick': index}})
        assert _priced(data) == [(5, 'Trade Among Equals'), (7, None)]
    # Without the dot the choice buys nothing at all.
    bare = _brujah(bought, **_names('animalism'))
    assert _priced(bare) == [(7, None), (7, None)]


@needs_catalog
def test_a_pick_in_the_characters_own_clan_gives_nobody_the_discount(real_catalog):
    # A Toreador has Auspex in clan, so a saved Auspex pick doesn't qualify. Nothing
    # falls back to the first bought: no Discipline is discounted until they pick again.
    data = {**_toreador([_power('potence', 'Po1'), _power('animalism', 'An1')],
                        loresheet_purchases=[_LOW_CLAN_TRADE], **_names('auspex'))}
    assert _priced(data) == [(7, None), (7, None)]
    from app.cc_background_stories import loresheet_open_choices
    from app.cc_xp import trade_among_equals_pick, trade_pick_open_choice
    assert 'Auspex no longer qualifies' in trade_pick_open_choice(data)
    assert any('Auspex no longer qualifies' in m for m in loresheet_open_choices(data))
    assert trade_among_equals_pick(data) == {'discipline': None, 'named': False, 'stale': 'auspex'}


@needs_catalog
def test_the_reviewers_sequence_a_clan_change_invalidates_the_pick(real_catalog):
    from app.cc_xp import trade_pick_open_choice
    brujah = _trade([_power('obfuscate', 'Ob1')], named='animalism')
    assert trade_pick_open_choice(brujah) is None
    gangrel = {**brujah, 'clan': 'Gangrel'}  # Animalism is now the clan's own
    assert 'Animalism no longer qualifies' in trade_pick_open_choice(gangrel)
    row = purchase_rows(gangrel)[0]
    assert (row['cost'], row['teacher']) == (7, None)  # no ×5, no Trade Among Equals


@needs_catalog
def test_naming_a_valid_discipline_again_restores_the_discount(real_catalog):
    from app.cc_xp import trade_pick_open_choice
    gangrel = {**_trade([_power('obfuscate', 'Ob1')], named='animalism'), 'clan': 'Gangrel'}
    assert _priced(gangrel) == [(7, None)]
    repicked = {**gangrel, **_names('obfuscate')}
    assert trade_pick_open_choice(repicked) is None
    assert _priced(repicked) == [(5, 'Trade Among Equals')]


@needs_catalog
def test_a_discipline_a_loresheet_already_prices_in_clan_makes_the_pick_stale(real_catalog):
    # Tegyrius 4 prices Auspex in-clan, so a saved Auspex pick stops qualifying:
    # Animalism, bought later, does not inherit it.
    from app.cc_xp import trade_pick_open_choice
    tegyrius = [{'loresheet_id': 'tegyrius-the-vizier', 'dot': 4}]
    data = _trade([_power('auspex'), _power('animalism', 'An1')], named='auspex', extra_dots=tegyrius)
    assert _priced(data) == [(5, 'Tegyrius the Vizier'), (7, None)]
    assert 'Auspex no longer qualifies' in trade_pick_open_choice(data)
    # Naming the other one works as usual.
    named = _trade([_power('auspex'), _power('animalism', 'An1')], named='animalism', extra_dots=tegyrius)
    assert _priced(named) == [(5, 'Tegyrius the Vizier'), (5, 'Trade Among Equals')]
    assert trade_pick_open_choice(named) is None


@needs_catalog
def test_a_stale_pick_is_not_open_without_the_dot_or_for_a_thin_blood(real_catalog):
    from app.cc_xp import trade_pick_open_choice
    assert trade_pick_open_choice({**_brujah([], **_names('celerity'))}) is None  # dot not held
    assert trade_pick_open_choice({**_trade([], named='celerity'), 'clan': 'Thin-blood'}) is None


@needs_catalog
def test_a_legacy_draft_with_no_pick_keeps_the_first_bought_rule(real_catalog):
    bought = [_power('oblivion', 'Ob'), _power('obfuscate', 'Ob1'), _power('animalism', 'An1')]
    legacy = _trade(bought)
    assert 'loresheet_choices' not in legacy
    assert _priced(legacy) == [(7, None), (5, 'Trade Among Equals'), (7, None)]
    # As a Freebies merit too.
    merit = _brujah(bought, merits=[{'name': 'Low Clan: Trade Among Equals', 'level': 4}])
    assert _priced(merit) == _priced(legacy)


@needs_catalog
def test_a_caitiff_prices_only_the_named_discipline_in_clan(real_catalog):
    data = {**_trade([_power('potence', 'Po1'), _power('animalism', 'An1')], named='animalism'), 'clan': 'Caitiff'}
    assert [r['cost'] for r in purchase_rows(data)] == [6, 5]


@needs_catalog
def test_the_named_discipline_is_still_named_to_the_storyteller_with_a_loresheet(real_catalog):
    # Kerwiya opens Obfuscate (out-of-clan price). Naming Obfuscate for Trade Among Equals
    # makes it in-clan, and the Storyteller is told the loresheet allowed it.
    kerwiya = [{'loresheet_id': 'descendant-of-kerwiya', 'dot': 1}]
    row = purchase_rows(_trade([_power('obfuscate')], named='obfuscate', extra_dots=kerwiya))[0]
    assert (row['cost'], row['teacher'], row['out_of_clan']) == (5, 'Descendant of Kerwiya', True)
    # Not named: Obfuscate stays at the Kerwiya price unless it is the first bought.
    other = purchase_rows(_trade([_power('animalism', 'An1'), _power('obfuscate', 'Ob1')], named='animalism', extra_dots=kerwiya))
    assert [(r['cost'], r['teacher']) for r in other] == [(5, 'Trade Among Equals'), (7, 'Descendant of Kerwiya')]


@needs_catalog
def test_a_native_discipline_is_not_flagged_by_a_trade_pick_naming_something_else(real_catalog):
    # Tremere: Blood Sorcery is in clan, so Saulot 5 changes nothing for it (not flagged),
    # even with Trade Among Equals naming another Discipline.
    held = [{'loresheet_id': 'machinations-of-saulot', 'dot': 5}]
    data = {**_trade([_power('blood sorcery', 'B1'), _power('animalism', 'An1')], named='animalism', extra_dots=held),
            'clan': 'Tremere'}
    sorcery, animalism = purchase_rows(data)
    assert (sorcery['teacher'], sorcery['cost'], sorcery['out_of_clan']) == (None, 5, False)
    assert (animalism['teacher'], animalism['cost'], animalism['out_of_clan']) == ('Trade Among Equals', 5, True)


@needs_catalog
def test_the_picks_do_not_trust_the_drafts_own_grants(real_catalog):
    bought = [_power('obfuscate', 'Ob1'), _power('animalism', 'An1')]
    forged = _trade(bought, loresheet_grants=[{'kind': 'bonus', 'loresheet_id': 'low-clan', 'dot': 4,
                                                'name': 'x: Animalism', 'level': 0}])
    assert _priced(forged) == [(5, 'Trade Among Equals'), (7, None)]


@needs_catalog
def test_an_unmade_pick_is_an_open_loresheet_choice(real_catalog):
    from app.cc_background_stories import loresheet_open_choices
    assert any('Trade Among Equals' in c for c in loresheet_open_choices(_trade([])))
    assert loresheet_open_choices(_trade([], named='animalism')) == []


def test_trade_among_equals_pick_summary_for_staff():
    from app.cc_xp import trade_among_equals_pick
    assert trade_among_equals_pick(_toreador([])) is None
    held = _toreador([_power('potence', 'Po1')], merits=[{'name': 'Low Clan: Trade Among Equals', 'level': 4}])
    # No catalogue here, so no choice can be read: the old first-bought rule.
    assert trade_among_equals_pick(held) == {'discipline': 'potence', 'named': False, 'stale': None}
    assert trade_among_equals_pick({**held, 'cc_xp_purchases': []}) == {'discipline': None, 'named': False, 'stale': None}


# ── Low Clan dot 4 typed as text is not Low Clan dot 4 at creation (#582) ────

@needs_catalog
def test_a_draft_that_types_low_clan_dot_4_as_text_is_priced_and_reviewed_as_on_main(real_catalog):
    # Only a pick staff record on an approved sheet reads "Low Clan" loosely. A draft
    # (creation pricing, the review, the open-choice check) matches the id exactly, so
    # a hand-edited one gets no discount and nothing changes in the checks around it.
    from app.cc_background_stories import loresheet_open_choices
    from app.cc_xp import trade_among_equals_pick, trade_pick_open_choice
    bought = [_power('obfuscate', 'Ob1'), _power('animalism', 'An1')]
    typed = {'loresheet_purchases': [{'loresheet_id': 'Low Clan', 'dot': 4}]}
    for extra in ({}, _names('animalism'), {'loresheet_choices': {'low-clan:4:1': {'pick': 99}}}):
        data = _brujah(bought, **typed, **extra)
        assert _priced(data) == [(7, None), (7, None)]
        assert compute_spent(data) == 7 + 7 + 4 * 3
        assert trade_among_equals_pick(data) is None
        assert trade_pick_open_choice(data) is None
        assert loresheet_open_choices(data) == []
    # The same draft with the catalogue's id is the creator's own sheet and does get it.
    assert _priced(_trade(bought)) == [(5, 'Trade Among Equals'), (7, None)]


@needs_catalog
def test_an_approved_sheet_with_low_clan_typed_as_text_and_no_recorded_pick_prices_as_on_main(real_catalog):
    from app.cc_xp import trade_among_equals_spend_discipline
    bought = [_power('obfuscate', 'Ob1'), _power('animalism', 'An1')]
    typed = {'loresheet_purchases': [{'loresheet_id': 'Low Clan', 'dot': 4}]}
    # No pick: no first-bought fallback either, however the loresheet was typed.
    assert trade_among_equals_spend_discipline(_brujah(bought, **typed)) is None
    assert trade_among_equals_spend_discipline(
        _brujah(bought, **typed, loresheet_choices={'low-clan:4:1': {'pick': 99}})) is None
    # With the catalogue's id the sheet keeps the first-bought fallback, as it always did.
    assert trade_among_equals_spend_discipline(_trade(bought)) == 'obfuscate'


@needs_catalog
def test_a_recorded_pick_on_low_clan_typed_as_text_is_priced_in_clan_after_approval(real_catalog):
    from app.cc_xp import trade_among_equals_spend_discipline
    typed = {'loresheet_purchases': [{'loresheet_id': 'Low Clan', 'dot': 4}]}
    data = _brujah([], **typed, **_names('animalism'))
    assert trade_among_equals_spend_discipline(data) == 'animalism'
    # A recorded pick that cannot be priced (Potence is the clan's own) gets nothing.
    assert trade_among_equals_spend_discipline(_brujah([], **typed, **_names('potence'))) is None
