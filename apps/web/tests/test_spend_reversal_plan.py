"""What staff are shown, and must agree to, before a reversal that affects anything else.

Project decisions of 2026-12-31: a purchase the sheet does not show is refunded only when
staff choose it; a dot under later dots, or one other things need, is reversed once staff
have seen the list and ticked the box; what came with a background or loresheet is removed
or left as staff choose; a lost Mawla is a heads-up only; all of it is in the log.

Driven through the real routes, on the real Discipline and loresheet data where it is built.
"""
import json
import re
from functools import cache
from pathlib import Path

import pytest

from app import cc_ingrained_powers as ingrained
from app.blueprints import cc_admin
from app.db import Coterie, DbCharacterBackground, DbSpendRequest, db
from app.spend_reversal import (ACKNOWLEDGEMENT, ADVANTAGE, BACKGROUND_EXTRAS,
                                POWER_PREREQUISITES)
from tests.test_spend_approval_atomic import (  # noqa: F401  (fixtures)
    NAME, _app, _catalogue, _seed, _staff, mirror,
)
from tests.test_spend_reversal_atomic import _confirm, _edit_sheet, _reverse, _state

_DATA = Path(__file__).parents[2] / 'character-app' / 'src' / 'data'
IN_CLAN = 'Discipline (In-Clan)'

_POWERS = [
    ('dominate', 'Compel', 1, []), ('dominate', 'Mesmerize', 2, []),
    ('dominate', 'Submerged Directive', 3, []), ('dominate', 'Rationalize', 4, []),
    ('auspex', 'Heightened Senses', 1, []),
    ('auspex', 'Possession', 5, [{'discipline': 'dominate', 'level': 3}]),
    ('oblivion', 'Ashes to Ashes', 1, []), ('oblivion', 'Shadow Cast', 1, []),
    ('blood sorcery', 'Corrosive Vitae', 1, []), ('blood sorcery', 'A Taste for Blood', 1, []),
    ('thin-blood alchemy', 'Far Reach', 1, []),
]


@pytest.fixture(autouse=True)
def _powers(tmp_path, monkeypatch, _catalogue):  # noqa: F811
    path = tmp_path / 'powers.json'
    path.write_text(json.dumps([
        {'discipline': d, 'name': n, 'level': lv, 'amalgamPrerequisites': a} for d, n, lv, a in _POWERS]))
    monkeypatch.setattr(ingrained, '_CATALOG_JSON', str(path))
    ingrained._cached_catalog.cache_clear()


def _loresheets(monkeypatch, *dots, name='Test Sheet', problem=None):
    entries = [{'id': 'test-sheet', 'name': name, 'status': 'allowed', 'dots': [
        {'dot': n, 'name': f'Dot {n}', 'effects': effects} for n, effects in dots]}]
    monkeypatch.setattr(cc_admin, '_read_loresheet_catalog',
                        cache(lambda: ([], problem) if problem else (entries, None)))


def _power(name, discipline='dominate', level=1, **more):
    return {'name': name, 'discipline': discipline, 'level': level, **more}


def _spend(app, category, trait, current, new, power='', cost=3, **more):
    """An approved spend, placed directly; returns its row id."""
    with app.app_context():
        row = DbSpendRequest(
            timestamp='2026-12-30 12:00:00', character_name=NAME, spend_category=category,
            trait_name=trait, power_name=power, current_dots=current, new_dots=new,
            xp_cost=cost, status='Approved', verified_cost=cost, reviewed_by='Tester', **more)
        db.session.add(row)
        db.session.commit()
        return row.id


def _character(sheet):
    app = _app()
    _seed(app, data=sheet)
    return app


def _shown(app, row_id=1):
    """The confirm page's text for a reversal, which must not have changed anything."""
    before = _state(app)
    page = _reverse(app, row_id)
    assert b'id="reverse-confirm"' in page.data, 'no confirm page'
    assert _state(app) == before
    return page, _text(page)


def _choose(app, entry, row_id=1):
    """What picking an entry on the not-found page shows; it must not change anything."""
    before = _state(app)
    page = _staff(app).post(f'/spends/{row_id}/reverse', data={'entry': entry, 'notes': 'n'})
    assert _state(app) == before
    return page


def _text(page):
    return ' '.join(re.sub(r'<[^>]+>', ' ', page.get_data(as_text=True))
                    .replace('&#39;', "'").replace('&#34;', '"').split())


# ── Higher dots in the same trait ────────────────────────────────────────────

def _two_dots(app_sheet=2):
    app = _character({'skills': {'firearms': app_sheet}})
    _spend(app, 'New Skill', 'Firearms', 0, 1, cost=3)
    _spend(app, 'Skill', 'Firearms', 1, 2, cost=6)
    return app


def test_a_dot_under_a_later_one_is_reversed_only_once_acknowledged_and_logged(mirror):  # noqa: F811
    app = _two_dots()
    page, text = _shown(app)
    assert 'This reversal may leave an illegal sheet.' in text and ACKNOWLEDGEMENT in text
    assert 'Firearms 1 to 2 was bought later with XP' in text
    assert "sheet shows Firearms 2, not 1" in text and 'Firearms 2 to 1' in text

    before = _state(app)
    assert b'Tick the box' in _confirm(app, page).data          # the server checks it too
    assert _state(app) == before
    mirror.sync_reverse_spend.assert_not_called()

    done = _confirm(app, page, acknowledge='yes')
    assert b'XP restored' in done.data and b'out of date' in done.data
    state = _state(app)
    assert state['sheet']['skills'] == {'firearms': 1}
    assert state['xp_spent'] == 6                               # its own 3 XP, no more
    [log] = state['audits']
    assert 'Firearms 2 to 1' in log and 'Firearms 1 to 2 was bought later' in log
    assert ACKNOWLEDGEMENT in log and 'Bought by mistake' in log
    assert mirror.sync_log_action.call_args.kwargs['details'] == log


def test_reversing_the_newest_first_needs_no_warning(mirror):  # noqa: F811
    app = _two_dots()
    assert b'character sheet rolled back' in _reverse(app, 2).data
    assert b'character sheet rolled back' in _reverse(app, 1).data
    state = _state(app)
    assert state['xp_spent'] == 0 and state['sheet']['skills']['firearms'] == 0


def test_after_an_out_of_order_reversal_the_later_dot_is_not_left_behind_for_free(mirror):  # noqa: F811
    """A (0 to 1) goes from under B (1 to 2), so the sheet shows 1. Reversing B then finds the
    rating B started from, which looks like a dot already gone, but the dot is B's."""
    app = _two_dots()
    page, _ = _shown(app)
    _confirm(app, page, acknowledge='yes')

    page, text = _shown(app, 2)
    assert 'The sheet shows Firearms 1' in text and 'still there: lower Firearms 1 to 0' in text
    assert 'The log has these earlier reversals of Firearms' in text
    assert b'Choose what to do' in _confirm(app, page, 2).data

    page = _choose(app, 'lower', 2)
    text = _text(page)
    assert 'the sheet changes: Firearms 1 to 0' in text
    assert 'The log has these reversals of Firearms' in text
    _confirm(app, page, 2, entry='lower', acknowledge='yes')
    state = _state(app)
    assert state['sheet']['skills']['firearms'] == 0 and state['xp_spent'] == 0
    assert 'chose to lower the sheet. Sheet: Firearms 1 to 0' in state['audits'][-1]


@pytest.mark.parametrize('category,trait,power,sheet,after', [
    ('Humanity', 'Humanity', '', {'humanity': 8}, {'humanity': 7}),
    ('Blood Potency', 'Blood Potency', '', {'bloodPotency': 9}, {'bloodPotency': 8}),
    ('Attribute', 'Strength', '', {'attributes': {'Strength': 9}}, {'attributes': {'Strength': 8}}),
    ('Skill', 'Animal Ken', '', {'skills': {'animal ken': 9}}, {'skills': {'animal ken': 8}}),
    (ADVANTAGE, 'Status', 'Tremere', {'merits': [{'name': 'status (tremere) ', 'level': 9}]},
     {'merits': [{'name': 'status (tremere) ', 'level': 8}]}),
])
def test_every_rated_trait_raised_since_loses_only_what_this_spend_bought(
        mirror, category, trait, power, sheet, after):  # noqa: F811
    app = _character(sheet)
    _spend(app, category, trait, 1, 2, power)
    page, _ = _shown(app)
    _confirm(app, page, acknowledge='yes')
    state = _state(app)
    assert {k: state['sheet'][k] for k in after} == after and state['xp_spent'] == 0


def test_a_rating_lowered_by_hand_never_drops_below_where_the_purchase_started(mirror):  # noqa: F811
    app = _character({'backgrounds': [{'name': 'Resources', 'level': 2}]})
    _spend(app, ADVANTAGE, 'Resources', 1, 4)
    page, _ = _shown(app)
    _confirm(app, page, acknowledge='yes')
    assert _state(app)['sheet']['backgrounds'] == [{'name': 'Resources', 'level': 1}]


def test_lowering_below_where_the_purchase_started_warns_about_creation_dots(mirror):  # noqa: F811
    """Blood Potency 3 from creation, 4 bought, and the 4 taken off by hand: "still there"
    would take a creation dot, so staff are told at the choice and must tick the box."""
    app = _character({'bloodPotency': 3})
    _spend(app, 'Blood Potency', 'Blood Potency', 3, 4, cost=40)
    before = _state(app)
    assert 'below the 3 it was at before this purchase' in _shown(app)[1]

    page = _choose(app, 'lower')
    text = _text(page)
    assert 'Lowering it to 2 goes below the 3 it was at before this purchase' in text
    assert 'can take off a dot from character creation' in text
    assert 'The log has these reversals' not in text
    assert b'Tick the box' in _confirm(app, page, entry='lower').data
    assert _state(app) == before

    _confirm(app, page, entry='lower', acknowledge='yes')
    state = _state(app)
    assert state['sheet']['bloodPotency'] == 2 and state['xp_spent'] == 0
    assert 'can take off a dot from character creation' in state['audits'][-1]


def test_a_loresheet_background_only_on_the_tracker_is_named(mirror, monkeypatch):  # noqa: F811
    """Staff add what a dot gives by hand (#648), which may be on the tracker alone."""
    _loresheets(monkeypatch, (1, [{'kind': 'background', 'name': 'Mawla', 'level': 3}]))
    app = _character({'loresheet_purchases': [{'loresheet_id': 'test-sheet', 'dot': 1}]})
    _spend(app, 'Loresheet', 'test-sheet', 0, 1)
    with app.app_context():
        coterie = Coterie(name='The Pack', slug='the-pack', status='active')
        db.session.add(coterie)
        db.session.flush()
        for name in ('Mawla (Old Friend)', 'Resources'):
            db.session.add(DbCharacterBackground(character_name=NAME, background_name=name,
                                                 background_key=name.lower(), dots_total=3,
                                                 donated_coterie_id=coterie.id))
        db.session.commit()
    page, text = _shown(app)
    assert 'Mawla (Old Friend) is donated to The Pack' in text
    assert 'The Backgrounds tracker lists Mawla (Old Friend) at 3 dots' in text and 'Resources' not in text
    _confirm(app, page, acknowledge='yes')
    assert _state(app)['sheet']['loresheet_purchases'] == []


def test_a_trait_listed_twice_is_never_changed_without_saying_which(mirror):  # noqa: F811
    app = _character({'backgrounds': [{'name': 'Allies', 'level': 1}], 'merits': [{'name': 'allies', 'level': 2}]})
    _spend(app, ADVANTAGE, 'Allies', 0, 1)
    page, text = _shown(app)
    assert 'more than one Allies. The one at 1 (#1) would be changed.' in text
    _confirm(app, page, acknowledge='yes')
    sheet = _state(app)['sheet']
    assert sheet['backgrounds'] == [] and sheet['merits'] == [{'name': 'allies', 'level': 2}]


def test_a_trait_listed_twice_but_not_raised_shows_what_is_there(mirror):  # noqa: F811
    app = _character({'backgrounds': [{'name': 'Allies', 'level': 1}], 'merits': [{'name': 'allies', 'level': 1}]})
    _spend(app, ADVANTAGE, 'Allies', 1, 2)
    text = _shown(app)[1]
    assert 'The sheet shows Allies 1' in text and 'still there: lower' not in text


def test_two_raised_entries_of_one_trait_are_refused_not_guessed(mirror):  # noqa: F811
    app = _character({'backgrounds': [{'name': 'Allies', 'level': 3}], 'merits': [{'name': 'allies', 'level': 2}]})
    _spend(app, ADVANTAGE, 'Allies', 0, 1)
    before = _state(app)
    assert b'Cannot reverse' in _reverse(app).data
    assert _state(app) == before


def test_status_with_another_faction_is_another_line(mirror):  # noqa: F811
    app = _character({'merits': [{'name': 'Status (Tremere)', 'level': 1}, {'name': 'Status (Anarch)', 'level': 2}]})
    _spend(app, ADVANTAGE, 'Status', 0, 1, 'Tremere')
    _spend(app, ADVANTAGE, 'Status', 1, 2, 'Anarch')
    assert b'character sheet rolled back' in _reverse(app).data
    assert _state(app)['sheet']['merits'] == [{'name': 'Status (Anarch)', 'level': 2}]


def test_a_later_purchase_under_the_full_status_name_is_the_same_line(mirror):  # noqa: F811
    app = _character({'merits': [{'name': 'Status (Tremere)', 'level': 2}]})
    _spend(app, ADVANTAGE, 'Status', 0, 1, 'Tremere')
    _spend(app, ADVANTAGE, 'Status (Tremere)', 1, 2)
    assert 'Status (Tremere) 1 to 2 was bought later' in _shown(app)[1]


# ── What else needs it ───────────────────────────────────────────────────────

def test_powers_above_the_dots_left_and_amalgams_in_other_disciplines_are_listed(mirror):  # noqa: F811
    app = _character({'clan': 'Malkavian', 'disciplines': [
        _power('Compel'), _power('Mesmerize', level=2), _power('Submerged Directive', level=3),
        _power('Heightened Senses', 'auspex'),
        *[_power(f'Hold {i}', 'auspex') for i in range(3)],
        _power('Possession', 'auspex', 5)]})
    _spend(app, IN_CLAN, 'Dominate', 1, 2, 'Mesmerize')
    _spend(app, IN_CLAN, 'Dominate', 2, 3, 'Submerged Directive')
    page, text = _shown(app)
    assert 'Possession (Auspex 5) needs Dominate 3. They would have Dominate 2.' in text
    assert 'Submerged Directive (Dominate 3) needs Dominate 3. They would have Dominate 2.' in text
    assert 'Submerged Directive needs Mesmerize. They would no longer have it.' in text
    assert 'was bought later' not in text, 'listed once, for its level'
    assert 'needs Auspex' not in text, 'nothing this reversal does not change'
    _confirm(app, page, acknowledge='yes')
    names = [p['name'] for p in _state(app)['sheet']['disciplines']]
    assert 'Mesmerize' not in names and 'Possession' in names


def test_a_level_saved_as_the_rating_bought_is_not_read_as_the_powers_level(mirror):  # noqa: F811
    """A level 1 power bought as the third dot is stored at 3; with two dots left it is fine."""
    app = _character({'disciplines': [_power('Compel', level=3), _power('Hold'), _power('Mesmerize', level=2)]})
    _spend(app, IN_CLAN, 'Dominate', 1, 2, 'Mesmerize')
    assert b'character sheet rolled back' in _reverse(app).data


def test_an_ingrained_power_counts_for_its_amalgam_but_not_for_its_level(mirror):  # noqa: F811
    app = _character({'disciplines': [
        _power('Compel'), _power('Hold'), _power('Mesmerize', level=3),
        _power('Rationalize', level=4, source='ingrained'),
        _power('Possession', 'auspex', 5, source='ingrained')]})
    _spend(app, IN_CLAN, 'Dominate', 2, 3, 'Mesmerize')
    text = _shown(app)[1]
    assert 'Possession (Auspex 5) needs Dominate 3. They would have Dominate 2.' in text
    assert 'Rationalize' not in text and 'needs Auspex' not in text


@pytest.mark.parametrize('discipline,power,sheet,line', [
    ('Blood Sorcery', 'Corrosive Vitae',
     {'rituals': [{'name': 'Ward', 'level': 2, 'discipline': 'blood sorcery'}]},
     'Ward (level 2 ritual) needs Blood Sorcery 2. They would have Blood Sorcery 1.'),
    ('Thin-Blood Alchemy', 'Far Reach',
     {'rituals': [{'name': 'Haze', 'level': 2, 'discipline': 'thin-blood alchemy'}]},
     'Haze (level 2 formula) needs Thin-blood Alchemy 2.'),
    ('Oblivion', 'Ashes to Ashes', {'ceremonies': [{'name': 'The Gift of False Life', 'level': 2}]},
     'The Gift of False Life (level 2 ceremony) needs Oblivion 2.'),
    ('Oblivion', 'Ashes to Ashes', {'ceremonies': [{'name': 'The Gift of False Life', 'level': 1}]},
     'The Gift of False Life needs Ashes to Ashes. They would no longer have it.'),
    ('Oblivion', 'Ashes to Ashes',
     {'rituals': [{'name': 'The Gift of False Life', 'level': 2, 'discipline': 'blood sorcery'}]},
     'needs Oblivion 2.'),
])
def test_rituals_formulae_and_ceremonies_are_listed(mirror, discipline, power, sheet, line):  # noqa: F811
    key = discipline.lower()
    app = _character({'disciplines': [_power('Held', key), _power(power, key, 2)], **sheet})
    _spend(app, IN_CLAN, discipline, 1, 2, power)
    assert line in _shown(app)[1]


@pytest.mark.parametrize('spelling', ['Animal Ken', 'animal_ken', 'Animal  Ken'])
def test_specialties_a_skill_no_longer_covers_are_listed(mirror, spelling):  # noqa: F811
    app = _character({'skills': {'animal_ken': 1}, 'skill_specialties': {'animal_ken': ['Dogs']}})
    _spend(app, 'New Skill', 'Animal Ken', 0, 1)
    _spend(app, 'Skill Specialty', spelling, 0, 1, 'Dogs')
    assert 'Animal Ken specialty Dogs needs Animal Ken 1. They would have Animal Ken 0.' in _shown(app)[1]
    _edit_sheet(app, lambda d: d.pop('skill_specialties'))
    assert 'specialty Dogs was bought with XP and needs this skill' in _shown(app)[1]


def test_a_spend_filed_as_depending_on_it_is_listed(mirror):  # noqa: F811
    app = _character({'skills': {'firearms': 1}})
    parent = _spend(app, 'New Skill', 'Firearms', 0, 1)
    _spend(app, 'Skill', 'Brawl', 1, 2, depends_on=parent)
    assert 'Brawl 1 to 2 (Iron Ivan) was filed as depending on this purchase.' in _shown(app)[1]


def test_another_characters_dependent_spend_is_not_described(mirror):  # noqa: F811
    """The list goes into the changelog, which the reversed character's player reads."""
    app = _character({'skills': {'firearms': 1}})
    parent = _spend(app, 'New Skill', 'Firearms', 0, 1)
    other = _spend(app, 'Skill', 'Occult', 1, 2, depends_on=parent)
    with app.app_context():
        db.session.get(DbSpendRequest, other).character_name = 'Secret Sue'
        db.session.commit()
    text = _shown(app)[1]
    assert f'spend (number {other}) was filed as depending on this purchase.' in text
    assert 'Secret Sue' not in text and 'Occult' not in text


def test_a_background_donated_to_a_coterie_is_listed_and_the_tracker_named(mirror):  # noqa: F811
    app = _character({'backgrounds': [{'name': 'Resources', 'level': 1}]})
    _spend(app, ADVANTAGE, 'Resources', 0, 1)
    with app.app_context():
        coterie = Coterie(name='The Nightshift', slug='nightshift')
        db.session.add(coterie)
        db.session.flush()
        db.session.add(DbCharacterBackground(character_name=NAME, background_key='resources',
                                             background_name='Resources', dots_total=1,
                                             donated_coterie_id=coterie.id))
        db.session.commit()
    page, text = _shown(app)
    assert 'Resources is donated to The Nightshift' in text
    assert 'tracker lists Resources at 1 dot.' in text
    done = _confirm(app, page, acknowledge='yes')
    assert b'Check by hand' in done.data
    with app.app_context():
        assert DbCharacterBackground.query.one().dots_total == 1


# ── The answers belong to the list that was shown ────────────────────────────

def test_an_answer_to_an_older_list_is_not_used(mirror):  # noqa: F811
    app = _two_dots()
    page, _ = _shown(app)
    _spend(app, 'Skill', 'Firearms', 2, 3)
    _edit_sheet(app, lambda d: d['skills'].update(firearms=3))
    before = _state(app)
    again = _confirm(app, page, acknowledge='yes')
    assert b'changed since this page was opened' in again.data and b'2 to 3 was bought later' in again.data
    assert _state(app) == before
    _confirm(app, again, acknowledge='yes')
    assert _state(app)['sheet']['skills'] == {'firearms': 2}


def test_a_refund_only_answer_never_changes_a_sheet_that_has_the_dot_again(mirror):  # noqa: F811
    app = _character({'skills': {'firearms': 0}})
    _spend(app, 'New Skill', 'Firearms', 0, 1)
    page, _ = _shown(app)
    _edit_sheet(app, lambda d: d['skills'].update(firearms=1))
    before = _state(app)
    again = _confirm(app, page, missing='refund')
    assert b'changed since this page was opened' in again.data and _state(app) == before
    assert b'character sheet rolled back' in _confirm(app, again).data


@pytest.mark.parametrize('odd', [
    {'loresheet_purchases': [{'loresheet_id': ['x'], 'dot': 1}]},
    {'loresheet_purchases': [{'loresheet_id': {}, 'dot': 'x'}, 5, None]},
    {'merits': [{'name': ['x'], 'level': {}}, 7], 'flaws': 'none', 'clan': ['x']},
    {'disciplines': [{'name': 'X', 'discipline': 5, 'level': 'two'}, None], 'rituals': {'a': 1}},
    {'skill_specialties': {'firearms': [None, 5]}, 'ceremonies': [{'name': 'x', 'level': []}, 3]},
])
def test_odd_data_elsewhere_on_the_sheet_never_blocks_a_reversal(mirror, monkeypatch, odd):  # noqa: F811
    _loresheets(monkeypatch, (1, []))
    app = _character({'skills': {'firearms': 2}, **odd})
    _spend(app, 'Skill', 'Firearms', 1, 2)
    assert b'character sheet rolled back' in _reverse(app).data


def test_text_that_cannot_be_encoded_does_not_break_the_page(mirror):  # noqa: F811
    app = _character({'merits': [{'name': 'Bad \ud800', 'level': 1}]})
    _spend(app, ADVANTAGE, 'Status', 0, 1)
    page, _ = _shown(app)
    assert 'Bad \ufffd 1' in page.get_data(as_text=True)


def test_a_coterie_donation_says_it_is_not_undone_before_anything_happens(mirror):  # noqa: F811
    app = _character({})
    with app.app_context():
        db.session.add(Coterie(id=1, name='The Nightshift', slug='nightshift'))
        db.session.commit()
    _spend(app, 'Coterie Background', 'Chasse', 0, 1, coterie_id=1)
    assert 'coterie XP donation to The Nightshift. Reversing it does not undo' in _shown(app)[1]


def test_player_text_is_escaped_on_the_confirm_page(mirror):  # noqa: F811
    app = _character({'skills': {'firearms': 2}, 'skill_specialties': {'firearms': ['<img src=x>', 'b']}})
    _spend(app, 'Skill', 'Firearms', 1, 2, justification='<script>alert(1)</script>')
    page = _reverse(app).data
    assert b'<img src=x>' not in page and b'<script>alert(1)' not in page and b'&lt;img src=x&gt;' in page


# ── Linked items ─────────────────────────────────────────────────────────────

_HAVEN = {
    'backgrounds': [{'name': 'Haven', 'level': 2}, {'name': 'Resources', 'level': 1}],
    'merits': [{'name': 'Laboratory', 'level': 1}, {'name': 'Bloodhound', 'level': 1}],
    'flaws': [{'name': 'Creepy', 'level': 1, 'background': 'Haven'}, {'name': 'Haunted', 'level': 1},
              {'name': 'Stalkers', 'level': 1}],
}


@pytest.mark.parametrize('choice', ['remove', 'keep'])
def test_a_haven_lost_offers_to_take_its_own_merits_and_flaws(mirror, choice):  # noqa: F811
    app = _character(_HAVEN)
    _spend(app, ADVANTAGE, 'Haven', 0, 2)
    _spend(app, ADVANTAGE, 'Laboratory', 0, 1)
    page, text = _shown(app)
    assert ('This Background has multiple backgrounds linked to its acquisition. Reversing this '
            'spend will also remove the associated backgrounds. Proceed?') in text
    assert 'Laboratory 1 removed (belongs to Haven; bought with its own XP, which is not refunded here)' in text
    assert 'Creepy 1 removed' in text and 'Haunted 1 removed' in text
    assert 'Bloodhound' not in text and 'Stalkers' not in text
    assert b'Choose what happens' in _confirm(app, page).data

    _confirm(app, page, linked=choice)
    state = _state(app)
    names = {i['name'] for f in ('backgrounds', 'merits', 'flaws') for i in state['sheet'][f]}
    linked = {'Laboratory', 'Creepy', 'Haunted'}
    assert 'Haven' not in names and {'Resources', 'Bloodhound', 'Stalkers'} <= names
    assert (names & linked) == (set() if choice == 'remove' else linked)
    assert ('remove these linked items too' if choice == 'remove' else 'reverse only this purchase') in state['audits'][0]
    assert 'Creepy 1 removed' in state['audits'][0]
    assert state['xp_spent'] == 3


def test_a_haven_that_only_drops_a_dot_keeps_everything(mirror):  # noqa: F811
    app = _character(_HAVEN)
    _spend(app, ADVANTAGE, 'Haven', 1, 2)
    assert b'character sheet rolled back' in _reverse(app).data
    assert len(_state(app)['sheet']['flaws']) == 3


def _two_havens(first, second):
    return {'backgrounds': [{'name': first, 'level': 2}, {'name': second, 'level': 1}],
            'merits': [{'name': 'Library', 'level': 1}, {'name': 'Library', 'level': 1}, {'name': 'Bloodhound', 'level': 1}],
            'flaws': [{'name': 'Creepy', 'level': 1, 'background': 'Haven'}]}


def _boxes(page):
    return [(v.replace('&#34;', '"'), label) for v, label in re.findall(
        r'name="also" value="([^"]+)"[^>]*>\s*<label[^>]*>([^<]+)<', page.get_data(as_text=True))]


@pytest.mark.parametrize('first,second,trait', [
    ('Haven', 'Haven', 'Haven'), ('Haven (Loft)', 'Haven (Crypt)', 'Haven (Crypt)'),
    ('Haven', 'Haven: Crypt', 'Haven: Crypt'), ('Haven (Loft)', 'Haven', 'Haven'),
    ('Haven', 'The Old Mill', 'The Old Mill')])
def test_with_another_haven_kept_staff_tick_which_additions_go(mirror, first, second, trait):  # noqa: F811
    app = _character(_two_havens(first, second))
    _spend(app, ADVANTAGE, trait, 0, 1)
    if trait == 'The Old Mill':         # bought as a Haven and renamed since
        with app.app_context():
            DbSpendRequest.query.one().trait_name = 'Haven (Mill)'
            db.session.commit()
        page = _pick(app, _shown(app)[0], 'The Old Mill 1')
        page, entry = page[0], page[1]
    else:
        page, entry = _shown(app)[0], ''
    assert 'does not say which Haven these additions belong to' in _text(page)
    assert 'multiple backgrounds' not in _text(page)
    boxes = _boxes(page)
    assert [label for _v, label in boxes] == ['Library 1', 'Library 1', 'Creepy 1']

    before = _state(app)
    more = {'acknowledge': 'yes', **({'entry': entry} if entry else {})}
    assert b'Tick the items to remove again' in _confirm(app, page, also='nonsense', **more).data
    assert _state(app) == before
    _confirm(app, page, also=[boxes[1][0]], **more)
    state = _state(app)
    assert [b['name'] for b in state['sheet']['backgrounds']] == [first]
    assert [m['name'] for m in state['sheet']['merits']] == ['Library', 'Bloodhound']
    assert len(state['sheet']['flaws']) == 1
    log = state['audits'][0]
    assert 'Staff chose to remove:\n- Library 1\nThe sheet' in log
    assert 'Staff left them on the sheet:\n- Library 1\n- Creepy 1' in log


def test_additions_of_a_haven_and_a_mask_a_loresheet_gave_are_both_handled(mirror, monkeypatch):  # noqa: F811
    _loresheets(monkeypatch, (1, [{'kind': 'background', 'name': 'Haven', 'level': 1},
                                  {'kind': 'background', 'name': 'Mask', 'level': 1},
                                  {'kind': 'merit', 'name': 'Cell', 'level': 1}]))
    app = _character({
        'loresheet_purchases': [{'loresheet_id': 'test-sheet', 'dot': 1}],
        'backgrounds': [{'name': 'Haven', 'level': 1}, {'name': 'Haven: Loft', 'level': 1}],
        'merits': [{'name': 'Mask', 'level': 1}, {'name': 'Mask: Work', 'level': 1}, {'name': 'Cell', 'level': 3},
                   {'name': 'Library', 'level': 1}, {'name': 'Zeroed', 'level': 1}]})
    _spend(app, 'Loresheet', 'test-sheet', 0, 1)
    page, text = _shown(app)
    assert 'does not say which Haven or Mask these additions belong to' in text
    keys = {label: key for key, label in _boxes(page)}
    # The Cell is offered once, by the one dot given; both Havens and Masks could be the dot's.
    assert set(keys) == {'Library 1', 'Zeroed 1', 'Cell 3 to 2 (the dot gives Cell 1)',
                         'Haven 1 removed (the dot gives Haven 1)', 'Haven: Loft 1 removed (the dot gives Haven 1)',
                         'Mask 1 removed (the dot gives Mask 1)', 'Mask: Work 1 removed (the dot gives Mask 1)'}
    _confirm(app, page, also=[key for label, key in keys.items() if ': ' not in label])
    sheet = _state(app)['sheet']
    assert sheet['backgrounds'] == [{'name': 'Haven: Loft', 'level': 1}]
    assert sheet['merits'] == [{'name': 'Mask: Work', 'level': 1}, {'name': 'Cell', 'level': 2}]


def test_ticking_nothing_leaves_every_addition(mirror):  # noqa: F811
    app = _character(_two_havens('Haven (Loft)', 'Haven (Crypt)'))
    _spend(app, ADVANTAGE, 'Haven (Crypt)', 0, 1)
    _confirm(app, _shown(app)[0])
    sheet = _state(app)['sheet']
    assert len(sheet['merits']) == 3 and len(sheet['flaws']) == 1


def test_the_last_haven_under_its_own_label_still_takes_its_additions(mirror):  # noqa: F811
    app = _character({**_two_havens('Haven (Loft)', 'x'), 'backgrounds': [{'name': 'Haven (Loft)', 'level': 2}]})
    _spend(app, ADVANTAGE, 'Haven (Loft)', 0, 2)
    page, text = _shown(app)
    assert 'Creepy 1 removed (belongs to Haven (Loft))' in text and _boxes(page) == []


def test_what_a_loresheet_dot_gives_is_taken_off_only_where_ticked(mirror, monkeypatch):  # noqa: F811
    _loresheets(monkeypatch, (1, [{'kind': 'background', 'name': 'Allies', 'level': 1}]),
                (2, [{'kind': 'background', 'name': 'Resources', 'level': 1},
                     {'kind': 'background', 'name': 'Contacts', 'level': 2},
                     {'kind': 'flaw', 'name': 'Adversary', 'level': 1}]))
    app = _character({'loresheet_purchases': [{'loresheet_id': 'test-sheet', 'dot': 1},
                                              {'loresheet_id': 'Test Sheet', 'dot': 2}],
                      'backgrounds': [{'name': 'Resources', 'level': 3}, {'name': 'Allies', 'level': 1}],
                      'flaws': [{'name': 'Adversary', 'level': 1}]})
    _spend(app, 'Loresheet', 'Test Sheet', 0, 2)
    page, text = _shown(app)
    assert 'This loresheet dot gives entries with these names.' in text and 'name="linked"' not in str(page.data)
    keys = {label: key for key, label in _boxes(page)}
    assert list(keys) == ['Resources 3 to 2 (the dot gives Resources 1)',
                          'Adversary 1 removed (the dot gives Adversary 1)']
    assert 'also gave Contacts 2. The site did not find it on the sheet' in text
    # The Resources came from character creation; only the flaw came from the dot.
    _confirm(app, page, also=[keys['Adversary 1 removed (the dot gives Adversary 1)']])
    state = _state(app)
    sheet, log = state['sheet'], state['audits'][0]
    assert sheet['backgrounds'] == [{'name': 'Resources', 'level': 3}, {'name': 'Allies', 'level': 1}]
    assert sheet['flaws'] == [] and sheet['loresheet_purchases'] == [{'loresheet_id': 'test-sheet', 'dot': 1}]
    assert 'Staff chose to take off:\n- Adversary 1 removed' in log
    assert 'Staff left them as they are:\n- Resources 3 to 2' in log


def test_a_ticked_loresheet_background_loses_only_the_dots_given(mirror, monkeypatch):  # noqa: F811
    _loresheets(monkeypatch, (1, [{'kind': 'background', 'name': 'Resources', 'level': 1},
                                  {'kind': 'background', 'name': 'Haven', 'level': 1},
                                  {'kind': 'merit', 'name': 'Library', 'level': 1}]))
    app = _character({'loresheet_purchases': [{'loresheet_id': 'test-sheet', 'dot': 1}],
                      'backgrounds': [{'name': 'Resources', 'level': 3}], 'merits': [{'name': 'Library', 'level': 1}]})
    _spend(app, 'Loresheet', 'test-sheet', 0, 1)
    page, text = _shown(app)
    # The only Haven was the dot's: its Library is one choice, the Resources another.
    assert 'Library 1 removed (belongs to Haven (Test Sheet))' in text and len(_boxes(page)) == 1
    _confirm(app, page, linked='keep', also=[_boxes(page)[0][0]])
    sheet = _state(app)['sheet']
    assert sheet['backgrounds'] == [{'name': 'Resources', 'level': 2}] and len(sheet['merits']) == 1


def test_two_gifts_of_one_name_are_offered_together_and_an_old_answer_is_not_used(mirror, monkeypatch):  # noqa: F811
    _loresheets(monkeypatch, (1, [{'kind': 'background', 'name': 'Resources', 'level': 1},
                                  {'kind': 'background', 'name': 'Resources', 'level': 2}]))
    sheet = {'loresheet_purchases': [{'loresheet_id': 'test-sheet', 'dot': 1}],
             'backgrounds': [{'name': 'Resources', 'level': 5}]}
    app = _character(sheet)
    _spend(app, 'Loresheet', 'test-sheet', 0, 1)
    page, _ = _shown(app)
    assert [label for _k, label in _boxes(page)] == ['Resources 5 to 2 (the dot gives Resources 3)']
    _edit_sheet(app, lambda data: data['backgrounds'][0].update(level=4))
    before = _state(app)
    assert b'changed since this page was opened' in _confirm(app, page).data
    assert _state(app) == before


def test_a_given_specialty_is_named_without_claiming_to_have_looked(mirror, monkeypatch):  # noqa: F811
    _loresheets(monkeypatch, (1, [{'kind': 'specialty', 'skill': 'occult', 'name': 'Noddism'}]))
    app = _character({'loresheet_purchases': [{'loresheet_id': 'test-sheet', 'dot': 1}], 'skills': {'occult': 1},
                      'skill_specialties': {'occult': ['Noddism']}})
    _spend(app, 'Loresheet', 'test-sheet', 0, 1)
    done = _text(_reverse(app))
    assert 'also gave the specialty Noddism' in done and 'did not find' not in done
    assert _state(app)['sheet']['skill_specialties'] == {'occult': ['Noddism']}


def test_a_flaw_filed_under_another_background_is_not_the_havens(mirror):  # noqa: F811
    app = _character({**_HAVEN, 'flaws': [{'name': 'Creepy', 'level': 1, 'background': 'Mask'},
                                          {'name': 'Haunted', 'level': 1}]})
    _spend(app, ADVANTAGE, 'Haven', 0, 2)
    text = _shown(app)[1]
    assert 'Haunted 1 removed' in text and 'Creepy' not in text


def test_lowering_a_haven_not_found_as_bought_offers_its_linked_items_too(mirror):  # noqa: F811
    app = _character({'backgrounds': [{'name': 'Haven', 'level': 1}], 'merits': [{'name': 'Library', 'level': 1}]})
    _spend(app, ADVANTAGE, 'Haven', 1, 2)
    _shown(app)
    page = _choose(app, 'lower')
    assert 'Library 1 removed (belongs to Haven)' in _text(page)
    _confirm(app, page, entry='lower', acknowledge='yes', linked='remove')
    sheet = _state(app)['sheet']
    assert sheet['backgrounds'] == [] and sheet['merits'] == []


def test_higher_dots_of_the_same_loresheet_are_listed_however_it_is_spelled(mirror, monkeypatch):  # noqa: F811
    _loresheets(monkeypatch, (1, []), (2, []), (3, []), name='The Bahari')
    app = _character({'loresheet_purchases': [{'loresheet_id': 'Bahari', 'dot': 1},
                                              {'loresheet_id': 'test-sheet', 'dot': 3}]})
    _spend(app, 'Loresheet', 'Bahari', 0, 1)
    _spend(app, 'Loresheet', 'The Bahari', 1, 2)
    text = _shown(app)[1]
    assert 'The Bahari 1 to 2 was bought later' in text and 'Bahari dot 3 is on the sheet' in text


def test_a_haven_a_loresheet_gave_takes_its_flaws_too(mirror, monkeypatch):  # noqa: F811
    _loresheets(monkeypatch, (1, [{'kind': 'background', 'name': 'Haven', 'level': 1}]))
    app = _character({'loresheet_purchases': [{'loresheet_id': 'test-sheet', 'dot': 1}],
                      'backgrounds': [{'name': 'Haven', 'level': 1}],
                      'flaws': [{'name': 'Haunted', 'level': 1}]})
    _spend(app, 'Loresheet', 'test-sheet', 0, 1)
    page, _ = _shown(app)
    assert [label for _k, label in _boxes(page)] == ['Haven 1 removed (the dot gives Haven 1)', 'Haunted 1']
    _confirm(app, page, also=[key for key, _label in _boxes(page)])
    sheet = _state(app)['sheet']
    assert sheet['backgrounds'] == [] and sheet['flaws'] == []


def test_without_a_loresheet_catalogue_staff_are_told_to_check(mirror, monkeypatch):  # noqa: F811
    _loresheets(monkeypatch, problem='missing')
    app = _character({'loresheet_purchases': [{'loresheet_id': 'Test Sheet', 'dot': 1}]})
    _spend(app, 'Loresheet', 'Test Sheet', 0, 1)
    assert b'loresheet catalogue is missing' in _reverse(app).data
    assert _state(app)['sheet']['loresheet_purchases'] == []


# ── Renamed by hand ──────────────────────────────────────────────────────────

def _pick(app, page, label):
    options = dict((text, value.replace('&#34;', '"').replace('&#39;', "'")) for value, text in re.findall(
        r'<option value="([^"]+)">([^<]+)</option>', page.get_data(as_text=True)))
    return _choose(app, options[label]), options[label], options


@pytest.mark.parametrize('category,trait,power,sheet,offered,after', [
    (ADVANTAGE, 'Status', '', {'merits': [{'name': 'Status (Tremere)', 'level': 3}, {'name': 'Bloodhound', 'level': 1}]},
     ['Status (Tremere) 3'], {'merits': [{'name': 'Status (Tremere)', 'level': 2}, {'name': 'Bloodhound', 'level': 1}]}),
    ('Skill Specialty', 'Firearms', 'Pistols', {'skills': {'firearms': 1}, 'skill_specialties': {'firearms': ['Handguns'], 'brawl': ['Kicks']}},
     ['Handguns (Firearms specialty)'], {'skill_specialties': {'firearms': [], 'brawl': ['Kicks']}}),
    (IN_CLAN, 'Dominate', 'Homebrew', {'disciplines': [_power('My Homebrew'), _power('Compel'), _power('Odd', 'auspex')]},
     ['My Homebrew (level 1)'], {'disciplines': [_power('Compel'), _power('Odd', 'auspex')]}),
    ('Ingrained Discipline power', 'Dominate', 'Compel', {'disciplines': [_power('Compel')]},
     ['Compel (level 1)'], {'disciplines': []}),
    ('Blood Sorcery Ritual', 'Ward', '', {'rituals': [{'name': 'Ward vs Ghouls', 'level': 1, 'discipline': 'blood sorcery'},
                                                      {'name': 'Haze', 'level': 1, 'discipline': 'thin-blood alchemy'}]},
     ['Ward vs Ghouls (level 1)'], {'rituals': [{'name': 'Haze', 'level': 1, 'discipline': 'thin-blood alchemy'}]}),
    ('Loresheet', 'Test Sheet', '', {'loresheet_purchases': [{'loresheet_id': 'Our own sheet', 'dot': 1}]},
     ['Our own sheet dot 1'], {'loresheet_purchases': []}),
])
def test_a_renamed_purchase_can_be_picked_from_the_custom_entries(
        mirror, monkeypatch, category, trait, power, sheet, offered, after):  # noqa: F811
    _loresheets(monkeypatch, (1, []))
    monkeypatch.setattr(cc_admin, '_read_merit_catalog', cache(lambda: ([{'name': 'Bloodhound'}, {'name': 'Status'}], None)))
    app = _character(sheet)
    _spend(app, category, trait, 0, 1, power)
    page, text = _shown(app)
    assert 'There are custom abilities on this sheet, do you mean one of these?' in text
    page, key, options = _pick(app, page, offered[0])
    assert list(options) == offered
    assert b'You picked the entry' in page.data
    assert b'XP restored' in _confirm(app, page, entry=key).data
    state = _state(app)
    assert {k: state['sheet'][k] for k in after} == after and state['xp_spent'] == 0
    assert 'staff picked the entry it is now' in state['audits'][0]


def test_a_custom_entry_added_after_the_page_opened_is_shown_not_logged_as_declined(mirror):  # noqa: F811
    app = _character({'skills': {'firearms': 1}, 'skill_specialties': {}})
    _spend(app, 'Skill Specialty', 'Firearms', 0, 1, 'Pistols')
    page, _ = _shown(app)
    _edit_sheet(app, lambda d: d['skill_specialties'].update(firearms=['Handguns']))
    before = _state(app)
    again = _confirm(app, page, missing='refund')
    assert b'changed since this page was opened' in again.data and b'Handguns (Firearms' in again.data
    assert _state(app) == before


def test_pick_again_only_shows_the_page(mirror):  # noqa: F811
    app = _character({'skills': {'firearms': 1}})
    _spend(app, 'New Skill', 'Firearms', 0, 1)      # would reverse at once with no page
    before = _state(app)
    page = _staff(app).post('/spends/1/reverse', data={'fingerprint': 'restart'})
    assert b'id="reverse-confirm"' in page.data and b'changed since' not in page.data
    assert _state(app) == before


def test_a_background_bought_from_a_coterie_says_it_is_not_handed_back(mirror):  # noqa: F811
    app = _character({'backgrounds': [{'name': 'Resources', 'level': 1}]})
    with app.app_context():
        db.session.add(Coterie(id=1, name='The Nightshift', slug='nightshift'))
        db.session.add(DbCharacterBackground(id=9, character_name=NAME, background_key='resources',
                                             background_name='Resources', dots_total=1))
        db.session.commit()
    _spend(app, ADVANTAGE, 'Resources', 0, 1, coterie_id=1, purchased_background_id=9)
    assert 'does not hand the background back' in _shown(app)[1]


def test_only_what_this_spend_could_have_left_is_offered_and_a_refusal_is_logged(mirror):  # noqa: F811
    app = _character({'rituals': [{'name': 'Ward X', 'level': 5}, {'name': 'Ward Y', 'level': 1}]})
    _spend(app, 'Blood Sorcery Ritual', 'Ward', 0, 1)
    page, text = _shown(app)
    assert 'Ward Y (level 1)' in text and 'Ward X' not in text
    _confirm(app, page, missing='refund')
    assert 'none of these custom entries:\n- Ward Y (level 1)' in _state(app)['audits'][0]


def test_a_picked_entry_gets_the_same_warnings(mirror):  # noqa: F811
    app = _character({'disciplines': [_power('Compel, Ivan style'), _power('Mesmerize', level=2)]})
    _spend(app, IN_CLAN, 'Dominate', 0, 1, 'Compel')
    page, key, _ = _pick(app, _shown(app)[0], 'Compel, Ivan style (level 1)')
    assert 'Mesmerize (Dominate 2) needs Dominate 2. They would have Dominate 1.' in _text(page)
    before = _state(app)
    assert b'Tick the box' in _confirm(app, page, entry=key).data
    assert _state(app) == before


def test_an_entry_bought_by_another_spend_is_not_offered_and_a_stale_pick_is_refused(mirror):  # noqa: F811
    app = _character({'skill_specialties': {'firearms': ['Rifles', 'Handguns']}, 'skills': {'firearms': 3}})
    _spend(app, 'Skill Specialty', 'Firearms', 0, 1, 'Pistols')
    _spend(app, 'Skill Specialty', 'Firearms', 0, 1, 'Rifles')
    page, key, options = _pick(app, _shown(app)[0], 'Handguns (Firearms specialty)')
    assert len(options) == 1
    _edit_sheet(app, lambda d: d['skill_specialties'].update(firearms=['Rifles']))
    before = _state(app)
    assert b'changed since you picked' in _confirm(app, page, entry=key).data
    assert _state(app) == before


# ── A Mawla, or a loresheet that opens a Discipline: a heads-up only ─────────

def test_losing_a_mawla_is_a_heads_up_with_the_players_reasons_and_no_box_to_tick(mirror):  # noqa: F811
    app = _character({'clan': 'Ventrue', 'merits': [{'name': 'Mawla', 'level': 1}],
                      'disciplines': [_power('Heightened Senses', 'auspex'), _power('Compel')]})
    _spend(app, ADVANTAGE, 'Mawla', 0, 1)
    _spend(app, 'Discipline (Out-of-Clan)', 'Auspex', 0, 1, 'Heightened Senses',
           justification='Taught by Sister Agnes')
    _spend(app, 'Blood Sorcery Ritual', 'Ward', 0, 1, justification='My mawla shared the cult rite')
    _spend(app, 'Skill', 'Brawl', 1, 2, justification='Fights a lot')
    page, text = _shown(app)
    assert 'can take away access that earlier purchases may have used' in text
    assert 'Auspex: outside their clan, so a Mawla may have taught it.' in text
    assert 'Reason given: "Taught by Sister Agnes"' in text and 'My mawla shared' in text
    assert 'Fights a lot' not in text and 'Dominate:' not in text
    assert 'illegal sheet' not in text and b'name="acknowledge"' not in page.data
    _confirm(app, page)
    state = _state(app)
    assert state['sheet']['merits'] == [] and len(state['sheet']['disciplines']) == 2
    assert 'What was learned stays' in state['audits'][0]


def test_a_mawla_that_only_drops_a_dot_is_still_there(mirror):  # noqa: F811
    app = _character({'clan': 'Ventrue', 'backgrounds': [{'name': 'Mawla', 'level': 2}],
                      'disciplines': [_power('Heightened Senses', 'auspex')]})
    _spend(app, ADVANTAGE, 'Mawla', 1, 2)
    assert b'character sheet rolled back' in _reverse(app).data


def test_a_loresheet_that_opened_a_discipline_is_a_heads_up(mirror, monkeypatch):  # noqa: F811
    _loresheets(monkeypatch, (1, [{'kind': 'discipline', 'disciplines': ['auspex'], 'price': 'in-clan'}]))
    app = _character({'clan': 'Ventrue', 'loresheet_purchases': [{'loresheet_id': 'Test Sheet', 'dot': 1}],
                      'disciplines': [_power('Heightened Senses', 'auspex')]})
    _spend(app, 'Loresheet', 'Test Sheet', 0, 1)
    assert 'Auspex: opened by Test Sheet.' in _shown(app)[1]


@pytest.mark.parametrize('ticked', [True, False])
def test_a_mawla_a_loresheet_gave_gets_the_heads_up(mirror, monkeypatch, ticked):  # noqa: F811
    _loresheets(monkeypatch, (1, [{'kind': 'background', 'name': 'Mawla', 'level': 1}]))
    app = _character({'clan': 'Ventrue', 'loresheet_purchases': [{'loresheet_id': 'test-sheet', 'dot': 1}],
                      'backgrounds': [{'name': 'Mawla', 'level': 1}],
                      'disciplines': [_power('Heightened Senses', 'auspex')]})
    _spend(app, 'Loresheet', 'test-sheet', 0, 1)
    page, text = _shown(app)
    assert ('If the Mawla is taken off too: Auspex: outside their clan, so a Mawla may have '
            'taught it.') in text
    _confirm(app, page, also=[_boxes(page)[0][0]] if ticked else [])
    assert bool(_state(app)['sheet']['backgrounds']) is not ticked


@pytest.mark.parametrize('stored', ['test-sheet', 'Test Sheet'])
def test_a_lost_stand_in_discipline_is_listed_however_the_loresheet_is_stored(
        mirror, monkeypatch, stored):  # noqa: F811
    _loresheets(monkeypatch, (1, [{'kind': 'amalgamSubstitute', 'discipline': 'auspex',
                                   'use': 'oblivion', 'instead': ['dominate']}]))
    app = _character({'loresheet_purchases': [{'loresheet_id': stored, 'dot': 1}],
                      'disciplines': [_power('Possession', 'auspex', 5), *[
                          _power(f'Shade {n}', 'oblivion', n) for n in (1, 2, 3)]]})
    _spend(app, 'Loresheet', stored, 0, 1)
    assert 'Possession (Auspex 5) needs Dominate 3. They would have Dominate 0.' in _shown(app)[1]


# ── Wording that follows from the numbers ────────────────────────────────────

@pytest.mark.parametrize('level,stale', [(2, False), (5, True)])
def test_the_request_is_called_out_of_date_only_when_it_is(mirror, level, stale):  # noqa: F811
    app = _character({'backgrounds': [{'name': 'Resources', 'level': level}]})
    _spend(app, ADVANTAGE, 'Resources', 1, 4)
    done = _confirm(app, _shown(app)[0], acknowledge='yes')
    assert b'XP restored' in done.data and (b'out of date' in done.data) is stale


@pytest.mark.parametrize('dots,listed', [(1, True), (3, False)])
def test_a_specialty_is_listed_only_when_the_skill_is_gone(mirror, dots, listed):  # noqa: F811
    app = _character({'skills': {'firearms': dots}, 'skill_specialties': {'firearms': ['Rifles']}})
    _spend(app, 'New Skill', 'Firearms', 0, 1)
    _spend(app, 'Skill Specialty', 'Firearms', 0, 1, 'Rifles')
    _spend(app, 'Skill', 'Firearms', 1, 2)
    assert ('specialty Rifles' in _shown(app)[1]) is listed


def test_a_name_that_differs_only_in_spelling_is_said_plainly(mirror):  # noqa: F811
    app = _character({'attributes': {'Strength ': 2}})
    _spend(app, 'Attribute', 'Strength', 1, 2)
    text = _shown(app)[1]
    assert 'spells this entry differently from the purchase' in text and 'not 2' not in text


def test_an_advantages_capitals_and_spacing_do_not_matter(mirror):  # noqa: F811
    app = _character({'merits': [{'name': 'beautiful ', 'level': 2, 'type': 'merit'}]})
    _spend(app, ADVANTAGE, 'Beautiful', 1, 2)
    assert b'id="reverse-confirm"' not in _reverse(app, 1).data       # found, so reversed at once
    from app.db import CharacterDraft
    with app.app_context():
        assert json.loads(CharacterDraft.query.one().character_data)['merits'][0]['level'] == 1


def test_earlier_reversals_are_of_exactly_this_trait(mirror):  # noqa: F811
    from app.db import DbAuditLog
    app = _character({})
    _spend(app, ADVANTAGE, 'Haven', 0, 1)
    with app.app_context():
        for trait in ('Haven (Loft)', 'Haven'):
            db.session.add(DbAuditLog(
                timestamp='t', staff_user='s', action_type='reverse_spend', target_character=NAME,
                details=f'Reversed spend: {trait} (0→1), restoring 3 XP.'))
        db.session.commit()
    text = _shown(app)[1]
    assert 'Reversed spend: Haven (0→1)' in text and 'Haven (Loft)' not in text


def test_the_audit_page_opens_a_long_entry_in_full(mirror):  # noqa: F811
    app = _character({'skills': {'firearms': 1}})
    _spend(app, 'Skill', 'Firearms', 0, 1)
    _reverse(app)
    from flask import render_template, session
    from app.db import DbAuditLog
    with app.test_request_context('/'):
        session['authenticated'] = True
        page = render_template('audit/log.html', entries=DbAuditLog.query.all(), action_types=[],
                               staff_users=[], character_names=set())
    assert re.search(r'<details[^>]*>\s*<summary[^>]*>Reversed spend: Firearms', page)


# ── The tables copied from the creator's data ────────────────────────────────

def test_power_prerequisites_match_the_creators_text():
    source = (_DATA / 'Disciplines.ts').read_text(encoding='utf-8')
    stated = {}
    for block in re.split(r'\bname: "', source)[1:]:
        found = re.search(r"(?:prerequisite: |[Rr]equires )(?!vitae)'?([A-Z][^.()';\"]*)", block)
        if found:
            stated[block.split('"')[0]] = tuple(found.group(1).strip().split(' or '))
    # Lower-case "(requires Mesmerize)" and the like are caught by the same pattern.
    assert stated == POWER_PREREQUISITES


def test_background_extras_match_the_creators_categories():
    found = {name: set() for name in BACKGROUND_EXTRAS}
    for file in ('MeritsAndFlawsEssentials.ts', 'MeritsAndFlawsAdvanced.ts'):
        for block in re.split(r'\n        title: "', (_DATA / file).read_text(encoding='utf-8'))[1:]:
            title = re.sub(r'^\W+', '', block.split('"')[0])
            if title in found:
                found[title] |= set(re.findall(r'\bname: "([^"]+)"', block))
    for name in found:
        found[name] -= {name, f'No {name}'}
    assert found == {name: set(extras) for name, extras in BACKGROUND_EXTRAS.items()}
