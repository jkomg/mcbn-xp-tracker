# ruff: noqa: F811  (the merit-restriction `app` fixture is imported, then named as an argument)
"""Oblivion Ceremony prerequisites enforced on the server (#545 item 2).

A Ceremony names the Oblivion powers that open it; any one is enough, an empty
list is no prerequisite, and Mystic of the Void picks count as known. A
player's submit, and a player's save to a draft in review, are refused
(``ceremony_prerequisite_missing``) while a Ceremony on the sheet has none of
them; staff saves and approval are not held to it, and the review page warns.
The race binding of a save is in test_cc_draft_atomic_save.py. Modelled on
test_cc_loresheet_bans.
"""

import json
import re
from pathlib import Path

import pytest

from tests.sheet_editor_helpers import sheet_fields

from app.cc_ceremonies import (
    CEREMONY_PREREQUISITES,
    ceremony_prerequisite_problems,
    ceremony_prerequisite_submit_problem,
    held_ceremony_names,
    holds_ceremony_prerequisite_problem,
)
from app.cc_mystic_of_the_void import mystic_known_powers
from app.db import CharacterDraft, DbAuditLog, db
from tests.test_cc_draft_lifecycle import _real_player
from tests.test_roster_skill_specialty_edit import _app as _roster_app
from tests.test_roster_skill_specialty_edit import _seed as _roster_seed
from tests.test_roster_skill_specialty_edit import _staff_client as _roster_staff
from tests.test_cc_merit_restrictions import (  # noqa: F401  (app is a pytest fixture)
    _draft,
    _put,
    _review,
    _sheet,
    _staff,
    _staff_owner,
    _status,
    _stored,
    _submit,
    app,
)

CEREMONIES_TS = Path(__file__).resolve().parents[2] / 'character-app' / 'src' / 'data' / 'Ceremonies.ts'
CODE = 'ceremony_prerequisite_missing'


def _power(name, level=1):
    return {'name': name, 'level': level, 'discipline': 'oblivion'}


def _ceremony(name, **over):
    return {'name': name, 'level': 1, 'discipline': 'oblivion', 'summary': '', **over}


def _mystic(powers, level=1):
    return {'name': 'Mystic of the Void', 'level': level, 'summary': '', 'excludes': [],
            'type': 'merit', 'powers': powers}


# Gift of False Life needs Ashes to Ashes; Knowing Stone needs it or The Binding Fetter.
GIFT = 'The Gift of False Life'
STONE = 'Knowing Stone'
MAW = 'Maw of Ahriman'  # no prerequisite


def _held(*ceremonies, powers=('Shadow Cloak',), **over):
    return _sheet(disciplines=[_power(n) for n in powers],
                  ceremonies=[_ceremony(c) for c in ceremonies], **over)


# ── The table ────────────────────────────────────────────────────────────────

def _parse_ceremonies_ts():
    text = CEREMONIES_TS.read_text()
    block = text[text.index('export const Ceremonies'):]
    parsed = {}
    for m in re.finditer(r'name:\s*"([^"]+)",.*?prerequisitePowers:\s*\[([^\]]*)\]', block, re.S):
        parsed[m.group(1)] = tuple(re.findall(r'"([^"]+)"', m.group(2)))
    return parsed


def test_the_table_equals_the_creators_ceremonies():
    """The character app's test compares the file to Ceremonies.ts too; this one
    fails in the web suite as soon as the two drift."""
    parsed = _parse_ceremonies_ts()
    assert len(parsed) > 20
    assert CEREMONY_PREREQUISITES == parsed
    # Order is the creator's, so a reviewer can diff the two by eye.
    assert list(CEREMONY_PREREQUISITES) == list(parsed)


# ── What the check says ──────────────────────────────────────────────────────

def test_a_ceremony_without_its_power_is_a_problem():
    assert ceremony_prerequisite_problems(_held(GIFT)) == [f'{GIFT} needs Ashes to Ashes.']


def test_a_ceremony_with_its_power_is_fine():
    assert ceremony_prerequisite_problems(_held(GIFT, powers=('Ashes to Ashes',))) == []


@pytest.mark.parametrize('power', ['Ashes to Ashes', 'The Binding Fetter'])
def test_an_or_list_is_met_by_any_one_power(power):
    assert ceremony_prerequisite_problems(_held(STONE, powers=(power,))) == []


def test_an_or_list_names_every_option_when_none_is_known():
    assert ceremony_prerequisite_problems(_held(STONE)) == [
        f'{STONE} needs Ashes to Ashes or The Binding Fetter.']


def test_an_empty_prerequisite_list_needs_nothing():
    assert CEREMONY_PREREQUISITES[MAW] == ()
    assert ceremony_prerequisite_problems(_held(MAW, powers=())) == []


def test_only_oblivion_powers_count():
    sheet = _sheet(disciplines=[{'name': 'Ashes to Ashes', 'level': 1, 'discipline': 'auspex'}],
                   ceremonies=[_ceremony(GIFT)])
    assert len(ceremony_prerequisite_problems(sheet)) == 1


def test_names_are_compared_trimmed_and_case_insensitively():
    sheet = _sheet(disciplines=[_power('  ashes TO ashes ')], ceremonies=[_ceremony(f'  {GIFT.upper()} ')])
    assert ceremony_prerequisite_problems(sheet) == []
    assert len(ceremony_prerequisite_problems(_held(f' {GIFT.lower()} '))) == 1


@pytest.mark.usefixtures('oblivion_catalogue')
def test_a_mystic_of_the_void_pick_counts_as_known():
    # Oblivion 1 (Shadow Cloak): Ashes to Ashes is level 1 and may be chosen.
    sheet = _held(GIFT, merits=[_mystic(['Ashes to Ashes'])])
    assert mystic_known_powers(sheet) == ['Ashes to Ashes']
    assert ceremony_prerequisite_problems(sheet) == []


@pytest.mark.usefixtures('oblivion_catalogue')
def test_a_mystic_pick_the_merit_could_not_make_does_not_count():
    # Shadow Cast is level 2 and the character has one Oblivion dot.
    sheet = _held('Blinding the Alloy Eye', merits=[_mystic(['Shadow Cast'])])
    assert ceremony_prerequisite_problems(sheet)
    # Two dots of room for a one-dot rating: only the first pick counts.
    sheet = _held(GIFT, 'Summon Spirit', powers=('Shadow Cloak', "Oblivion's Sight", 'Shadow Cast'),
                  merits=[_mystic(['Ashes to Ashes', 'The Binding Fetter'])])
    assert ceremony_prerequisite_problems(sheet) == ['Summon Spirit needs The Binding Fetter.']


def test_death_rattle_is_opened_by_fatal_prediction(app):
    """Ceremonies.ts once named "Fatal Precognition", which no character can hold."""
    assert CEREMONY_PREREQUISITES['Death Rattle'] == ('Fatal Prediction',)
    sheet = _held('Death Rattle', powers=('Fatal Prediction',))
    assert ceremony_prerequisite_problems(sheet) == []
    draft_id, res = _submit(app, sheet)
    assert res.status_code == 200 and _status(app, draft_id) == 'submitted'
    assert ceremony_prerequisite_problems(_held('Death Rattle')) == [
        'Death Rattle needs Fatal Prediction.']


def test_ceremonies_bought_with_starting_xp_are_checked():
    sheet = _sheet(disciplines=[_power('Shadow Cloak')],
                   cc_xp_purchases=[{'kind': 'ceremony', 'name': GIFT, 'level': 1}])
    assert ceremony_prerequisite_problems(sheet) == [f'{GIFT} needs Ashes to Ashes.']
    ok = {**sheet, 'disciplines': [_power('Ashes to Ashes')]}
    assert ceremony_prerequisite_problems(ok) == []


def test_ceremonies_taken_with_era_xp_are_checked():
    spends = [{'category': 'ceremony', 'ceremony_name': GIFT, 'label': 'x'}]
    sheet = _sheet(disciplines=[_power('Shadow Cloak')], in_memoriam={'era_xp_spends': spends})
    assert ceremony_prerequisite_problems(sheet) == [f'{GIFT} needs Ashes to Ashes.']
    # A spend that is not a Ceremony is not one.
    other = _sheet(in_memoriam={'era_xp_spends': [{'category': 'skill', 'ceremony_name': GIFT}]})
    assert ceremony_prerequisite_problems(other) == []


def test_a_ceremony_held_in_several_places_is_one_problem():
    sheet = _held(GIFT, cc_xp_purchases=[{'kind': 'ceremony', 'name': GIFT}],
                  in_memoriam={'era_xp_spends': [{'category': 'ceremony', 'ceremony_name': GIFT}]})
    assert len(held_ceremony_names(sheet)) == 3
    assert len(ceremony_prerequisite_problems(sheet)) == 1


def test_a_core_ceremony_is_judged_by_the_table_whatever_the_draft_says_of_it():
    sheet = _held(GIFT)
    sheet['ceremonies'][0].update(isCustom=True, prerequisitePowers=[])
    assert len(ceremony_prerequisite_problems(sheet)) == 1


def test_a_custom_ceremony_is_not_checked():
    """Its prerequisite is free text the player wrote (CustomCeremonyModal); the
    server cannot judge it, so a Storyteller's homebrew is not stranded."""
    sheet = _held('Homebrew Rite')
    sheet['ceremonies'][0].update(isCustom=True, prerequisitePowers=['Something Nobody Has'])
    assert ceremony_prerequisite_problems(sheet) == []


@pytest.mark.parametrize('bad', [
    None, 5, 'x', [], {}, [None, 5, [], {}], ['not a ceremony'], [{'name': None}], [{'name': 7}], [{}],
])
def test_malformed_ceremonies_never_raise(bad):
    sheet = _sheet(disciplines=[_power('Shadow Cloak')], ceremonies=bad)
    assert isinstance(ceremony_prerequisite_problems(sheet), list)
    assert holds_ceremony_prerequisite_problem(sheet) in (True, False)


@pytest.mark.parametrize('data', [
    None, 5, 'x', [], [1, 2], {}, {'disciplines': 'x', 'ceremonies': 'x'},
    {'disciplines': [None, 5, 'x', {'name': 7, 'discipline': 3}, {'discipline': 'oblivion'}],
     'ceremonies': [{'name': GIFT}]},
    {'cc_xp_purchases': 'x', 'in_memoriam': 'x'},
    {'cc_xp_purchases': [None, 5, {'kind': 3, 'name': 4}, {'kind': 'ceremony'}],
     'in_memoriam': {'era_xp_spends': [None, 5, {'category': None}, {'category': 'ceremony'}]}},
    {'in_memoriam': {'era_xp_spends': 'x'}},
    {'merits': [_mystic('x'), None, 5], 'ceremonies': [{'name': GIFT}]},
    {'merits': [_mystic([None, 5, ['Ashes to Ashes']], level='x')], 'ceremonies': [{'name': GIFT}]},
])
def test_malformed_sheets_never_raise(data):
    assert isinstance(ceremony_prerequisite_problems(data), list)
    assert isinstance(holds_ceremony_prerequisite_problem(data), bool)
    problem = ceremony_prerequisite_submit_problem(data)
    assert problem is None or problem[0] == CODE


def test_a_sheet_with_a_ceremony_but_no_disciplines_is_refused():
    assert ceremony_prerequisite_problems({'ceremonies': [{'name': GIFT}]}) == [f'{GIFT} needs Ashes to Ashes.']


def test_the_submit_problem_has_the_shared_shape():
    code, message, problems = ceremony_prerequisite_submit_problem(_held(GIFT))
    assert code == CODE and problems == [f'{GIFT} needs Ashes to Ashes.']
    assert GIFT in message and 'submit again' in message
    assert ceremony_prerequisite_submit_problem(_held(GIFT, powers=('Ashes to Ashes',))) is None


# ── Submit ───────────────────────────────────────────────────────────────────

def test_submit_refuses_a_ceremony_without_its_power_and_writes_nothing(app):
    sheet = _held(GIFT)
    draft_id, res = _submit(app, sheet)
    body = res.get_json()
    assert res.status_code == 422 and body['code'] == CODE
    assert body['problems'] == [f'{GIFT} needs Ashes to Ashes.'] and GIFT in body['error']
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'draft' and draft.submitted_at is None
        assert json.loads(draft.character_data) == sheet
        assert DbAuditLog.query.filter(DbAuditLog.action_type.like('cc\\_draft%', escape='\\')).count() == 0


def test_submit_accepts_a_ceremony_with_its_power(app):
    draft_id, res = _submit(app, _held(GIFT, powers=('Ashes to Ashes',)))
    assert res.status_code == 200 and _status(app, draft_id) == 'submitted'


def test_submit_accepts_an_or_list_met_by_the_other_power(app):
    draft_id, res = _submit(app, _held(STONE, powers=('The Binding Fetter',)))
    assert res.status_code == 200


@pytest.mark.usefixtures('oblivion_catalogue')
def test_submit_accepts_a_ceremony_opened_by_a_mystic_pick(app):
    draft_id, res = _submit(app, _held(GIFT, merits=[_mystic(['Ashes to Ashes'])]))
    assert res.status_code == 200 and _status(app, draft_id) == 'submitted'


def test_submit_accepts_a_ceremony_with_no_prerequisite(app):
    draft_id, res = _submit(app, _held(MAW, powers=()))
    assert res.status_code == 200


def test_submit_refuses_a_starting_xp_ceremony_without_its_power(app):
    sheet = _sheet(disciplines=[_power('Shadow Cloak')], ceremonies=[_ceremony(GIFT)],
                   cc_xp_purchases=[{'kind': 'ceremony', 'name': GIFT, 'level': 1}])
    draft_id, res = _submit(app, sheet)
    assert res.status_code == 422 and res.get_json()['code'] == CODE


def test_submit_refuses_a_purchase_the_sheet_does_not_list(app):
    sheet = _sheet(disciplines=[_power('Shadow Cloak')],
                   cc_xp_purchases=[{'kind': 'ceremony', 'name': GIFT, 'level': 1}])
    assert _submit(app, sheet)[1].get_json()['code'] == CODE


def test_a_staff_member_submitting_their_own_character_is_held_to_it(app):
    draft_id, res = _submit(app, _held(GIFT), client=_staff_owner(app))
    assert res.status_code == 422 and res.get_json()['code'] == CODE
    assert _status(app, draft_id) == 'draft'


# ── A player's save to a draft in review ─────────────────────────────────────

@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_players_save_to_a_draft_in_review_cannot_add_an_unqualified_ceremony(app, status):
    stored = _held()
    draft_id = _draft(app, stored, status=status)
    res = _put(_real_player(app), draft_id, _held(GIFT))
    assert res.status_code == 422 and res.get_json()['code'] == CODE
    assert res.get_json()['problems'] == [f'{GIFT} needs Ashes to Ashes.']
    assert _stored(app, draft_id) == stored  # nothing was written
    assert _status(app, draft_id) == status


@pytest.mark.usefixtures('oblivion_catalogue')
@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_players_save_may_add_a_ceremony_it_qualifies_for(app, status):
    draft_id = _draft(app, _held(), status=status)
    ok = _held(GIFT, merits=[_mystic(['Ashes to Ashes'])])
    assert _put(_real_player(app), draft_id, ok).status_code == 200
    assert _stored(app, draft_id) == ok


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_players_save_is_refused_while_an_unqualified_ceremony_is_held(app, status):
    draft_id = _draft(app, _held(GIFT), status=status)
    res = _put(_real_player(app), draft_id, _held(GIFT, merits=[{'name': 'Plain', 'level': 1}]))
    assert res.status_code == 422 and res.get_json()['code'] == CODE


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_players_save_may_take_the_ceremony_off(app, status):
    draft_id = _draft(app, _held(GIFT), status=status)
    assert _put(_real_player(app), draft_id, _held()).status_code == 200


@pytest.mark.usefixtures('oblivion_catalogue')
@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_save_that_drops_the_mystic_pick_a_ceremony_rested_on_is_refused(app, status):
    stored = _held(GIFT, merits=[_mystic(['Ashes to Ashes'])])
    draft_id = _draft(app, stored, status=status)
    res = _put(_real_player(app), draft_id, _held(GIFT, merits=[_mystic(['The Binding Fetter'])]))
    assert res.status_code == 422 and res.get_json()['code'] == CODE
    assert _stored(app, draft_id) == stored


def test_a_plain_drafts_autosave_is_not_held_to_it(app):
    draft_id = _draft(app, _held(), status='draft')
    assert _put(_real_player(app), draft_id, _held(GIFT)).status_code == 200
    assert _stored(app, draft_id) == _held(GIFT)


# ── Staff ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_staff_may_save_what_players_may_not(app, status):
    draft_id = _draft(app, _held(), status=status)
    assert _put(_staff(app), draft_id, _held(GIFT)).status_code == 200
    assert _stored(app, draft_id) == _held(GIFT)


def test_the_review_page_warns_about_an_unqualified_ceremony_and_never_blocks(app):
    body = _review(app, _held(GIFT))
    assert 'ceremony-prerequisite-problems' in body
    assert f'{GIFT} needs Ashes to Ashes.' in body


def test_the_review_page_has_no_warning_for_a_qualified_ceremony(app):
    assert 'ceremony-prerequisite-problems' not in _review(app, _held(GIFT, powers=('Ashes to Ashes',)))
    assert 'ceremony-prerequisite-problems' not in _review(app, _held())


def test_staff_approval_is_not_blocked(app):
    from tests.approve_helpers import approve_post
    draft_id = _draft(app, _held(GIFT), status='submitted')
    res = approve_post(_staff(app), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code == 302 and _status(app, draft_id) == 'approved'


# ── Approved characters are left alone ───────────────────────────────────────

def test_an_approved_draft_shows_no_warning_on_its_review_page(app):
    """The warning is for drafts awaiting a decision; nothing runs on the roster."""
    sheet = _held(GIFT)
    assert 'ceremony-prerequisite-problems' in _review(app, sheet, status='submitted')
    assert 'ceremony-prerequisite-problems' not in _review(app, sheet, status='approved')


def test_a_staff_edit_of_an_approved_sheet_holding_one_is_not_refused():
    """/roster/<name>/edit-sheet is the living-sheet editor for approved ones."""
    app = _roster_app()
    _roster_seed(app, _held(GIFT))
    new = _held(GIFT, 'Summon Spirit', STONE)
    res = _roster_staff(app).post('/roster/Specialized Sam/edit-sheet',
                                  data={'sheet_json': json.dumps(new),
                                        **sheet_fields(app, 'Specialized Sam')})
    assert res.status_code == 302
    with app.app_context():
        draft = CharacterDraft.query.filter_by(character_name='Specialized Sam').one()
        assert draft.status == 'approved'
        assert json.loads(draft.character_data) == new
