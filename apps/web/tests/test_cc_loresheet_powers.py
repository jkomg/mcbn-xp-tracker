# ruff: noqa: F811  (the merit-restriction `app` fixture is imported, then named as an argument)
"""Powers a held loresheet dot says must be taken (#478, step 2).

Descendant of Baron Vollgirre 2 says the second Protean dot must be Vicissitude:
a ``requiresPower`` effect in the loresheet catalogue, checked here at submit
and on a player's save to a draft in review, and in the creator's Review step.
Descendant of the Ankou 2 (which Oblivion powers "gather information") and the
fourth Protean dot of Vollgirre 2 (a power with Vicissitude as a prerequisite)
cannot be checked from the repo's Discipline data: they are ``staffPowerCheck``
effects, listed on the staff review page and never enforced.

These read the real catalogue, which the creator's build writes from the same
effects the creator reads (npm run catalog in apps/character-app); CI sets
REQUIRE_LORESHEET_CATALOG so a missing file fails instead of skipping. The cases
in CASES are the same as in apps/character-app/src/test/loresheetPowers.test.ts,
with the same expected lines. Modelled on test_cc_ceremonies.
"""

import json

import pytest

from app.cc_loresheet_powers import (
    CODE,
    holds_required_power_problem,
    required_power_problems,
    required_power_submit_problem,
    staff_power_notes,
)
from app.db import CharacterDraft, DbAuditLog, db
from tests.test_cc_draft_atomic_save import (
    BASE_DATA,
    _change_row_before_the_update,
    _create,
    _flip_status_before_the_update,
    _row,
)
from tests.test_cc_draft_atomic_save import _app as _atomic_app
from tests.test_cc_draft_atomic_save import _player as _atomic_player
from tests.test_cc_draft_atomic_save import _put as _atomic_put
from tests.test_cc_draft_lifecycle import _real_player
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
from tests.test_cc_xp import needs_catalog, real_catalog  # noqa: F401  (real_catalog is a fixture)

pytestmark = needs_catalog

VOLLGIRRE = 'descendant-of-baron-vollgirre'
ANKOU = 'descendant-of-the-ankou'
LINE = ('Descendant of Baron Vollgirre • Prodigy of Flesh: once you know 2 Protean powers, '
        'Vicissitude must be one of them.')


def _power(name, discipline='protean', **over):
    return {'name': name, 'level': 1, 'discipline': discipline, **over}


def _held(powers, dots=((VOLLGIRRE, 2),), **over):
    return _sheet(disciplines=list(powers), loresheet_purchases=[{'loresheet_id': i, 'dot': d} for i, d in dots],
                  **over)


def _storied(sheet):
    """The sheet with a write-up for every background or flaw its dots grant that asks for one
    (Vollgirre 2's Dark Secret), so a submit gets as far as the power check."""
    from app.cc_background_stories import missing_stories
    return {**sheet, 'background_stories': {k: {'text': 'Written.', 'sphere': 'Police'}
                                            for k in missing_stories(sheet)}}


TWO_NO_VICISSITUDE = (_power('Eyes of the Beast'), _power('Feral Weapons'))
TWO_WITH_VICISSITUDE = (_power('Eyes of the Beast'), _power('Vicissitude'))

# The same cases as loresheetPowers.test.ts: (name, powers, dots, expected lines).
CASES = [
    ('two Protean powers, no Vicissitude', TWO_NO_VICISSITUDE, [(VOLLGIRRE, 2)], [LINE]),
    ('two Protean powers with Vicissitude', TWO_WITH_VICISSITUDE, [(VOLLGIRRE, 2)], []),
    ('one Protean power is below the second dot', (_power('Eyes of the Beast'),), [(VOLLGIRRE, 2)], []),
    ('no Protean at all', (_power('Awe', 'presence'),), [(VOLLGIRRE, 2)], []),
    ('a Vicissitude held under another Discipline does not count',
     (*TWO_NO_VICISSITUDE, _power('Vicissitude', 'presence')), [(VOLLGIRRE, 2)], [LINE]),
    ('a client-authored ingrained marker does not hide a power from the count',
     (_power('Eyes of the Beast'), _power('Feral Weapons', source='ingrained')), [(VOLLGIRRE, 2)], [LINE]),
    ('an Ingrained Vicissitude satisfies the rule',
     (_power('Eyes of the Beast'), _power('Vicissitude', source='ingrained')), [(VOLLGIRRE, 2)], []),
    ('every power tagged ingrained still counts toward the rating',
     (_power('Eyes of the Beast', source='ingrained'), _power('Feral Weapons', source='ingrained')),
     [(VOLLGIRRE, 2)], [LINE]),
    ('three Protean powers still need it',
     (*TWO_NO_VICISSITUDE, _power('Earth Meld')), [(VOLLGIRRE, 2)], [LINE]),
    ('another dot of the sheet asks nothing', TWO_NO_VICISSITUDE, [(VOLLGIRRE, 3)], []),
    ('Ankou 2 asks nothing the creator can check', (_power('Shadow Cloak', 'oblivion'),), [(ANKOU, 2)], []),
]


# ── What the check says (parity with the creator) ────────────────────────────

@pytest.mark.parametrize('name, powers, dots, expected', CASES, ids=[c[0] for c in CASES])
def test_the_same_cases_as_the_creator(real_catalog, name, powers, dots, expected):
    assert required_power_problems(_held(powers, dots)) == expected


def test_a_power_name_is_read_trimmed_and_in_any_case(real_catalog):
    assert required_power_problems(_held((_power('Eyes of the Beast'), _power('  vicissitude ')))) == []


def test_a_freebies_dot_is_found_too(real_catalog):
    merit = {'name': 'Descendant of Baron Vollgirre: Prodigy of Flesh', 'level': 2, 'type': 'merit',
             'loresheet_id': VOLLGIRRE, 'loresheet_dot': 2}
    sheet = _sheet(disciplines=list(TWO_NO_VICISSITUDE), merits=[merit])
    assert required_power_problems(sheet) == [LINE]


def test_the_sheet_alone_decides_not_the_grants_it_carries(real_catalog):
    sheet = _held(TWO_NO_VICISSITUDE, dots=())
    assert required_power_problems(sheet) == []
    sheet['loresheet_grants'] = [{'loresheet_id': VOLLGIRRE, 'dot': 2}]
    assert required_power_problems(sheet) == []


def test_no_other_loresheet_asks_for_a_power(real_catalog):
    from app.cc_background_stories import _catalog_entries
    kinds = sorted(f"{e['id']}:{d['dot']}:{x['kind']}" for e in _catalog_entries() for d in e['dots']
                   for x in d['effects'] if x['kind'] in ('requiresPower', 'staffPowerCheck'))
    assert kinds == sorted([f'{ANKOU}:2:staffPowerCheck', f'{VOLLGIRRE}:2:requiresPower',
                            f'{VOLLGIRRE}:2:staffPowerCheck'])


@pytest.mark.parametrize('data', [
    None, 5, 'x', [], {}, {'disciplines': 'x', 'loresheet_purchases': 'x'},
    {'loresheet_purchases': [None, 5, {'loresheet_id': VOLLGIRRE, 'dot': 'two'}, {'dot': 2}],
     'disciplines': [None, 5, {'name': 7, 'discipline': 3}]},
    {'loresheet_purchases': [{'loresheet_id': VOLLGIRRE, 'dot': 2}], 'disciplines': [None, 5, 'x', {}]},
    {'loresheet_purchases': [{'loresheet_id': VOLLGIRRE, 'dot': 2}],
     'disciplines': [{'discipline': 'protean'}, {'discipline': 'protean', 'name': None}]},
])
def test_malformed_sheets_never_raise(real_catalog, data):
    assert isinstance(required_power_problems(data), list)
    assert isinstance(staff_power_notes(data), list)
    assert holds_required_power_problem(data) in (True, False)
    problem = required_power_submit_problem(data)
    assert problem is None or problem[0] == CODE


def test_the_submit_problem_has_the_shared_shape(real_catalog):
    code, message, problems = required_power_submit_problem(_held(TWO_NO_VICISSITUDE))
    assert code == CODE == 'loresheet_required_power_missing' and problems == [LINE]
    assert 'Vicissitude' in message and 'submit again' in message
    assert required_power_submit_problem(_held(TWO_WITH_VICISSITUDE)) is None


# ── Submit ───────────────────────────────────────────────────────────────────

def test_submit_refuses_a_missing_required_power_and_writes_nothing(real_catalog, app):
    sheet = _storied(_held(TWO_NO_VICISSITUDE))
    draft_id, res = _submit(app, sheet)
    body = res.get_json()
    assert res.status_code == 422 and body['code'] == CODE
    assert body['problems'] == [LINE] and 'Vicissitude' in body['error']
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'draft' and draft.submitted_at is None
        assert json.loads(draft.character_data) == sheet
        assert DbAuditLog.query.filter(DbAuditLog.action_type.like('cc\\_draft%', escape='\\')).count() == 0


def test_submit_accepts_the_required_power(real_catalog, app):
    draft_id, res = _submit(app, _storied(_held(TWO_WITH_VICISSITUDE)))
    assert res.status_code == 200 and _status(app, draft_id) == 'submitted'


def test_submit_accepts_a_sheet_below_the_rating(real_catalog, app):
    draft_id, res = _submit(app, _storied(_held((_power('Eyes of the Beast'),))))
    assert res.status_code == 200


def test_submit_does_not_enforce_what_the_data_cannot_check(real_catalog, app):
    """Ankou 2's information powers are the staff's to judge: any Oblivion power submits."""
    sheet = _held((_power('Shadow Cloak', 'oblivion'), _power('Aura of Decay', 'oblivion')), dots=[(ANKOU, 2)],
                  flaws=[{'name': 'Folkloric Bane', 'level': 1, 'type': 'flaw', 'detail': 'silver'}])
    draft_id, res = _submit(app, sheet)
    assert res.status_code != 422 or res.get_json()['code'] != CODE


def test_submit_refuses_the_ingrained_marker_exploit(real_catalog, app):
    """A player tags a regular power "ingrained" to drop below two Protean dots (#478)."""
    sheet = _storied(_held((_power('Eyes of the Beast'), _power('Feral Weapons', source='ingrained'))))
    draft_id, res = _submit(app, sheet)
    assert res.status_code == 422 and res.get_json()['code'] == CODE
    assert _status(app, draft_id) == 'draft'


def test_submit_accepts_an_ingrained_vicissitude(real_catalog, app):
    sheet = _storied(_held((_power('Eyes of the Beast'), _power('Vicissitude', source='ingrained'))))
    draft_id, res = _submit(app, sheet)
    assert res.status_code == 200 and _status(app, draft_id) == 'submitted'


def _audit_actions(app):
    with app.app_context():
        return [r.action_type for r in DbAuditLog.query.filter(
            DbAuditLog.action_type.like('cc\\_draft%', escape='\\')).order_by(DbAuditLog.id)]


def test_a_save_landing_between_the_checks_and_the_status_change_is_not_submitted(real_catalog):
    """Submit validates the sheet it loaded, then commits the status. A concurrent save that
    drops Vicissitude in between must not leave the changed sheet submitted (#478): the
    UPDATE is bound to the exact sheet that was checked, so it matches no row, and no
    audit row is written."""
    app = _atomic_app()
    good = _storied({**BASE_DATA, 'disciplines': list(TWO_WITH_VICISSITUDE),
                     'loresheet_purchases': [{'loresheet_id': VOLLGIRRE, 'dot': 2}]})
    bad = {**good, 'disciplines': list(TWO_NO_VICISSITUDE)}
    draft_id = _create(app, status='draft', data=good)
    fired, remove = _change_row_before_the_update(
        app, draft_id, 'UPDATE character_drafts SET character_data = ? WHERE id = ?', (json.dumps(bad), draft_id))
    try:
        res = _atomic_player(app).post(f'/api/cc/characters/{draft_id}/submit')
    finally:
        remove()
    assert fired
    assert res.status_code == 409 and res.get_json()['code'] == 'draft_changed_during_submit'
    row = _row(app, draft_id)
    assert row['status'] == 'draft' and json.loads(row['data']) == bad
    assert _audit_actions(app) == ['cc_draft_create']


def test_a_clean_submit_still_writes_its_audit_row_with_the_status_change(real_catalog):
    app = _atomic_app()
    good = _storied({**BASE_DATA, 'disciplines': list(TWO_WITH_VICISSITUDE),
                     'loresheet_purchases': [{'loresheet_id': VOLLGIRRE, 'dot': 2}]})
    draft_id = _create(app, status='draft', data=good)
    res = _atomic_player(app).post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 200 and res.get_json()['status'] == 'submitted'
    assert _row(app, draft_id)['status'] == 'submitted'
    assert _audit_actions(app) == ['cc_draft_create', 'cc_draft_submitted']


def test_a_staff_member_submitting_their_own_character_is_held_to_it(real_catalog, app):
    draft_id, res = _submit(app, _storied(_held(TWO_NO_VICISSITUDE)), client=_staff_owner(app))
    assert res.status_code == 422 and res.get_json()['code'] == CODE
    assert _status(app, draft_id) == 'draft'


# ── A player's save to a draft in review ─────────────────────────────────────

@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_players_save_to_a_draft_in_review_cannot_drop_the_required_power(real_catalog, app, status):
    stored = _held(TWO_WITH_VICISSITUDE)
    draft_id = _draft(app, stored, status=status)
    res = _put(_real_player(app), draft_id, _held(TWO_NO_VICISSITUDE))
    assert res.status_code == 422 and res.get_json()['code'] == CODE
    assert res.get_json()['problems'] == [LINE]
    assert _stored(app, draft_id) == stored  # nothing was written
    assert _status(app, draft_id) == status


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_players_save_may_take_the_loresheet_dot_off(real_catalog, app, status):
    draft_id = _draft(app, _held(TWO_WITH_VICISSITUDE), status=status)
    assert _put(_real_player(app), draft_id, _held(TWO_NO_VICISSITUDE, dots=())).status_code == 200


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_players_save_that_keeps_the_power_goes_through(real_catalog, app, status):
    draft_id = _draft(app, _held(TWO_WITH_VICISSITUDE), status=status)
    ok = _held((*TWO_WITH_VICISSITUDE, _power('Earth Meld')))
    assert _put(_real_player(app), draft_id, ok).status_code == 200
    assert _stored(app, draft_id) == ok


def test_a_plain_drafts_autosave_is_not_held_to_it(real_catalog, app):
    draft_id = _draft(app, _held(()), status='draft')
    assert _put(_real_player(app), draft_id, _held(TWO_NO_VICISSITUDE)).status_code == 200
    assert _stored(app, draft_id) == _held(TWO_NO_VICISSITUDE)


def test_a_save_lacking_the_power_is_bound_to_the_status_it_was_checked_against(real_catalog):
    """Like the Ceremony check (#545): if a submit lands before the write, a plain draft's save
    that the submit check would refuse must not end up submitted."""
    app = _atomic_app()
    draft_id = _create(app, status='draft')
    before = _row(app, draft_id)
    sheet = {**BASE_DATA, 'disciplines': list(TWO_NO_VICISSITUDE),
             'loresheet_purchases': [{'loresheet_id': VOLLGIRRE, 'dot': 2}]}
    fired, remove = _flip_status_before_the_update(app, draft_id)
    try:
        res = _atomic_put(_atomic_player(app), draft_id, character_data=sheet)
    finally:
        remove()
    assert fired
    assert res.status_code == 409 and res.get_json()['code'] == 'draft_status_conflict'
    assert _row(app, draft_id)['data'] == before['data']


# ── Staff ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_staff_may_save_what_players_may_not(real_catalog, app, status):
    draft_id = _draft(app, _held(TWO_WITH_VICISSITUDE), status=status)
    assert _put(_staff(app), draft_id, _held(TWO_NO_VICISSITUDE)).status_code == 200
    assert _stored(app, draft_id) == _held(TWO_NO_VICISSITUDE)


def test_the_review_page_warns_about_a_missing_required_power_and_never_blocks(real_catalog, app):
    body = _review(app, _held(TWO_NO_VICISSITUDE))
    assert 'loresheet-required-power-problems' in body
    assert 'Vicissitude must be one of them.' in body


def test_the_review_page_is_quiet_when_the_power_is_known(real_catalog, app):
    assert 'loresheet-required-power-problems' not in _review(app, _held(TWO_WITH_VICISSITUDE))
    assert 'loresheet-required-power-problems' not in _review(app, _held(()))


def test_staff_approval_is_not_blocked(real_catalog, app):
    from tests.approve_helpers import approve_post
    draft_id = _draft(app, _held(TWO_NO_VICISSITUDE), status='submitted')
    res = approve_post(_staff(app), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code == 302 and _status(app, draft_id) == 'approved'


def test_an_approved_draft_shows_no_warning(real_catalog, app):
    sheet = _held(TWO_NO_VICISSITUDE)
    assert 'loresheet-required-power-problems' in _review(app, sheet, status='submitted')
    assert 'loresheet-required-power-problems' not in _review(app, sheet, status='approved')
    assert 'loresheet-power-notes' not in _review(app, sheet, status='approved')


# ── The rules the data cannot check are shown to staff ───────────────────────

def test_staff_are_told_the_ankou_rule_with_the_oblivion_powers_held(real_catalog, app):
    sheet = _held((_power('Shadow Cloak', 'oblivion'), _power("Oblivion's Sight", 'oblivion'),
                   _power('Eyes of the Beast')), dots=[(ANKOU, 2)])
    notes = staff_power_notes(sheet)
    assert len(notes) == 1
    assert notes[0]['loresheet'] == 'Descendant of the Ankou' and notes[0]['discipline'] == 'Oblivion'
    assert notes[0]['powers'] == ['Shadow Cloak', "Oblivion's Sight"]
    assert 'perception or gaining information' in notes[0]['text']
    body = _review(app, sheet)
    assert 'loresheet-power-notes' in body
    assert 'perception or gaining information' in body
    assert 'Oblivion powers on the sheet: Shadow Cloak, Oblivion&#39;s Sight.' in ' '.join(body.split())


def test_staff_are_told_vollgirres_fourth_dot_rule(real_catalog, app):
    notes = staff_power_notes(_held(TWO_WITH_VICISSITUDE))
    assert [n['dot'] for n in notes] == ['Prodigy of Flesh']
    assert 'Vicissitude as a prerequisite' in notes[0]['text']
    assert notes[0]['powers'] == ['Eyes of the Beast', 'Vicissitude']
    assert 'loresheet-power-notes' in _review(app, _held(TWO_WITH_VICISSITUDE))


def test_no_note_without_the_dot(real_catalog, app):
    assert staff_power_notes(_held(TWO_WITH_VICISSITUDE, dots=[(VOLLGIRRE, 3)])) == []
    assert 'loresheet-power-notes' not in _review(app, _held(TWO_WITH_VICISSITUDE, dots=[(VOLLGIRRE, 3)]))
