"""Nicknamed main advantages and what belongs to them: app/background_owners.py.

Driven through the real routes where one exists: the spend form, approval, reversal and the
staff form on the Edit Sheet page.
"""
import json
import re
from functools import cache
from html import unescape

import pytest

from app import background_owners as bo
from app.blueprints import cc_admin
from app.blueprints import roster as roster_module
from app.db import CharacterDraft, DbAuditLog, DbLedgerEntry, DbSpendRequest, db
from tests.test_spend_approval_atomic import (  # noqa: F401  (fixtures)
    NAME, _app, _catalogue, _player, _seed, _staff,
)
from tests.test_spend_reversal_atomic import _reverse
from tests.test_spend_reversal_plan import _text

ADVANTAGE = 'Advantage (Merit/Background)'


def _item(name, level=1, **more):
    return {'name': name, 'level': level, 'type': 'merit', 'summary': '', 'excludes': [], **more}


def _flaw(name, level=1, **more):
    return _item(name, level, **{'type': 'flaw', **more})


def _two_havens(**more):
    return {'backgrounds': [_item('Haven', 2), _item('Haven', 1)], 'merits': [], 'flaws': [], **more}


def _note(sheet, name, nth=0):
    found = [i for _f, i in bo.entries(sheet) if i['name'] == name]
    return bo.owner_note(found[nth], sheet)


# ── Working it out ───────────────────────────────────────────────────────────

def test_with_one_haven_nothing_needs_recording():
    sheet = {'backgrounds': [_item('Haven', 2), _item('Library')], 'flaws': [_flaw('Creepy'), _flaw('Enemy')]}
    assert [_note(sheet, n) for n in ('Library', 'Creepy', 'Enemy', 'Haven')] == ['on Haven', 'on Haven', '', '']


def test_with_two_havens_it_is_not_guessed():
    sheet = _two_havens(flaws=[_flaw('Creepy', background='Haven')])
    assert _note(sheet, 'Creepy') == 'which Haven? not recorded'
    assert [o.label for o in bo.owners(sheet)] == ['Haven #1, 2 dots', 'Haven #2, 1 dot']
    sheet['backgrounds'][0]['nickname'] = 'Loft'
    assert [o.name for o in bo.owners(sheet)] == ['Haven (Loft)', 'Haven']


def test_an_ally_is_its_effectiveness_and_its_reliability_and_either_may_be_nothing():
    sheet = {'backgrounds': [_item('Allies: Effectiveness', 3), _item('Allies: Reliability', 2), _item('Mawla', 2)],
             'flaws': [_flaw('Secret Master')], 'background_nicknames': {'Allies': 'Capone', 'Mawla': 'Ines'}}
    assert [o.label for o in bo.owners(sheet)] == [
        'Allies (Capone), Effectiveness 3, Reliability 2', 'Mawla (Ines), 2 dots']
    # Neither half belongs to the other: both say whose they are.
    assert [_note(sheet, n) for n in ('Allies: Effectiveness', 'Allies: Reliability')] == ['(Capone)', '(Capone)']
    assert _note(sheet, 'Secret Master') == 'from Mawla (Ines)'
    for half, says in ((0, 'Effectiveness 0, Reliability 2'), (1, 'Effectiveness 3, Reliability 0')):
        alone = {**sheet, 'backgrounds': [sheet['backgrounds'][1 - half]]}
        assert bo.owners(alone)[0].dots == says and bo.nickname_problems(alone) == []
        alone['backgrounds'].insert(0, {**sheet['backgrounds'][half], 'level': 0})
        assert len(bo.owners(alone)) == 1 and bo.owners(alone)[0].dots == says


def test_two_allies_are_told_apart_by_their_nicknames():
    sheet = {'backgrounds': [_item('Allies: Effectiveness', 3, nickname='Capone'),
                             _item('Allies: Effectiveness', 1, nickname='DMV'),
                             _item('Allies: Reliability', 4, nickname='DMV')]}
    assert [o.label for o in bo.owners(sheet)] == [
        'Allies (Capone), Effectiveness 3, Reliability 0', 'Allies (DMV), Effectiveness 1, Reliability 4']


def test_a_nickname_is_needed_on_each_and_no_two_of_a_kind_alike():
    sheet = _two_havens()
    assert bo.nickname_problems(sheet) == ['Haven #1 needs a nickname', 'Haven #2 needs a nickname']
    sheet['backgrounds'][0]['nickname'] = sheet['backgrounds'][1]['nickname'] = 'Loft'
    assert bo.nickname_problems(sheet) == ['Two Haven entries are both called Loft']
    assert bo.nickname_problems({'backgrounds': [_item('Haven (Loft)'), _item('Status')]}) == []
    assert bo.nickname_problems({'attached_backgrounds': [_item('Resources')]}) == ['Say who provides Resources']


def test_what_a_retainer_provides_is_a_list_apart_and_names_them():
    sheet = {'backgrounds': [_item('Retainer'), _item('Resources', 2)], 'background_nicknames': {'Retainer': 'Bob'},
             'attached_backgrounds': [_item('Resources', 3)]}
    assert _note(sheet, 'Resources') == ''      # the character's own
    assert _note(sheet, 'Resources', 1) == 'from whom? not recorded'
    sheet['background_owners'] = {'Resources': 'Retainer'}      # as the creator saves it
    assert [_note(sheet, 'Resources', n) for n in (0, 1)] == ['', 'from Retainer (Bob)']
    sheet['backgrounds'].pop(0)
    assert _note(sheet, 'Resources', 1) == 'from whom? not recorded'


def test_disassociated_belongs_to_nothing_even_with_one_haven():
    sheet = {'backgrounds': [_item('Haven', 2)], 'merits': [_item('Library')], 'background_owners': {'Library': 'disassociated'}}
    assert _note(sheet, 'Library') == 'disassociated'
    bo.settle(sheet)
    assert sheet['merits'][0]['belongs_to'] == 'disassociated' and _note(sheet, 'Library') == 'disassociated'


def test_a_link_survives_a_rename_and_says_when_its_owner_is_gone():
    sheet = _two_havens(merits=[_item('Library')])
    bo.set_owner(sheet['merits'][0], bo.owners(sheet)[1])
    sheet['backgrounds'][1]['name'] = 'Haven (Crypt)'
    assert _note(sheet, 'Library') == 'on Haven (Crypt)'
    sheet['backgrounds'].pop(1)
    # The Haven that is left is not taken to be its owner.
    assert _note(sheet, 'Library') == 'what this belonged to is no longer on the sheet'


def test_havens_granted_by_a_predator_type_or_loresheet_count(monkeypatch):
    sheet = {'backgrounds': [_item('Haven', 2)], 'flaws': [_flaw('Creepy')],
             'loresheet_purchases': [{'loresheet_id': 'test-sheet', 'dot': 1}]}
    monkeypatch.setattr(cc_admin, '_read_loresheet_catalog', cache(lambda: ([{
        'id': 'test-sheet', 'name': 'Test Sheet', 'status': 'allowed', 'dots': [
            {'dot': 1, 'name': 'One', 'effects': [{'kind': 'background', 'name': 'Haven', 'level': 1}]}]}], None)))
    assert _note(sheet, 'Creepy') == 'which Haven? not recorded'
    bo.set_owner(sheet['flaws'][0], bo.owners(sheet)[1])
    assert _note(sheet, 'Creepy') == 'on Haven (Test Sheet)'
    # An imported sheet lists a granted Haven itself: that is the same one.
    sheet['backgrounds'][0]['level'] = 1
    del sheet['flaws'][0]['belongs_to']
    assert _note(sheet, 'Creepy') == 'on Haven'
    trapdoor = {'flaws': [_flaw('Creepy')], 'predator_type_grants': [
        {'name': 'Haven', 'level': 1, 'type': 'merit', 'background': True}]}
    assert _note(trapdoor, 'Creepy') == 'on Haven'


@pytest.mark.parametrize('sheet', [
    {}, {'attached_backgrounds': 'x', 'background_nicknames': [1], 'coterie_assets': 3}, {'backgrounds': 'Haven', 'flaws': [None, 'x', {'name': 3}]}, {'background_owners': ['x']},
    {'backgrounds': [_item('Haven', 'two', uid=['x'])], 'flaws': [_flaw('Creepy', belongs_to={'a': 1})]},
    {'backgrounds': [_item('Haven', uid='same'), _item('Haven', uid='same'), _item('Library', belongs_to='same')]},
    {'predatorType': 'Trapdoor', 'loresheet_purchases': [None, {'dot': 'x'}]},
])
def test_an_odd_sheet_links_nothing_and_raises_nothing(sheet):
    for _field, item in list(bo.entries(sheet)):
        assert bo.link_of(item, sheet).state != 'linked'
    for of_it in (bo.owner_form, bo.spend_form_data, bo.nickname_problems, bo.coterie_rows, bo.settle):
        of_it(sheet)


# ── Spends ───────────────────────────────────────────────────────────────────

def _sheet_of(app):
    with app.app_context():
        return json.loads(CharacterDraft.query.one().character_data)


def _buy(app, trait, current=0, new=1, approve=True, **form):
    page = _player(app).post(f'/player/{NAME}/spend', data={
        'spend_category': ADVANTAGE, 'trait_name': trait, 'current_dots': current, 'new_dots': new,
        'justification': 'why', **form}, follow_redirects=True)
    if not approve or b'Spend request submitted' not in page.data:
        return page
    with app.app_context():
        row = DbSpendRequest.query.order_by(DbSpendRequest.id.desc()).first()
        row_id, cost = row.id, row.xp_cost
    return _staff(app).post(f'/spends/{row_id}/approve', data={'verified_cost': cost}, follow_redirects=True)


def _character(sheet):
    app = _app()
    _seed(app, data=sheet)
    return app


def test_a_library_bought_for_the_second_haven_is_linked_to_it():
    app = _character(_two_havens())
    assert b'Choose which Haven' in _buy(app, 'Library').data
    assert b'is not on the sheet' in _buy(app, 'Library', belongs_to='Haven #3').data
    with app.app_context():
        assert DbSpendRequest.query.count() == 0
    _buy(app, 'Library', belongs_to='Haven #2')
    sheet = _sheet_of(app)
    assert _note(sheet, 'Library') == 'on Haven #2'
    with app.app_context():
        assert 'Library (for Haven #2)' in DbAuditLog.query.filter_by(action_type='approve_spend').one().details


def test_each_haven_can_have_its_own_library_and_a_raise_finds_the_right_one():
    app = _character(_two_havens())
    _buy(app, 'Library', belongs_to='Haven #1')
    _buy(app, 'Library', belongs_to='Haven #2')
    _buy(app, 'Library', 1, 2, belongs_to='Haven #2')
    sheet = _sheet_of(app)
    held = [(i['level'], bo.owner_note(i, sheet)) for i in sheet['merits']]
    assert held == [(1, 'on Haven #1'), (2, 'on Haven #2')]


def test_a_second_haven_does_not_unsettle_what_the_first_one_had():
    app = _character({'backgrounds': [_item('Haven', 2), _item('Library')], 'merits': [], 'flaws': [_flaw('Creepy')]})
    _buy(app, 'Haven', nickname='Crypt')
    sheet = _sheet_of(app)
    assert (_note(sheet, 'Library'), _note(sheet, 'Creepy')) == ('on Haven', 'on Haven')
    assert [o.name for o in bo.owners(sheet)] == ['Haven', 'Haven (Crypt)']


def test_what_a_retainer_provides_is_never_bought_or_raised_with_xp():
    app = _character({'backgrounds': [_item('Retainer', 2, nickname='Bob', uid='bob')], 'merits': [], 'flaws': [],
                      'attached_backgrounds': [_item('Resources', 3, belongs_to='bob')]})
    _buy(app, 'Resources', nickname='Bar tips')
    sheet = _sheet_of(app)
    assert [i['level'] for i in sheet['merits']] == [1] and sheet['attached_backgrounds'][0]['level'] == 3
    _reverse(app, 1)
    sheet = _sheet_of(app)
    assert sheet['merits'] == [] and _note(sheet, 'Resources') == 'from Retainer (Bob)'


def test_a_main_advantage_needs_a_nickname_of_its_own():
    app = _character(_two_havens())
    assert b'Give this Haven a nickname' in _buy(app, 'Haven').data
    _buy(app, 'Haven', nickname=' The  Loft ')
    assert b'already have a Haven called the loft' in _buy(app, 'Haven', nickname='the loft').data
    _buy(app, 'Haven', approve=False, nickname='Crypt')
    assert b'already asked for a Haven called Crypt' in _buy(app, 'Haven', approve=False, nickname='Crypt').data
    _buy(app, 'Mask', approve=False, nickname='Crypt')      # another kind may share it
    with app.app_context():
        assert [r.trait_name for r in DbSpendRequest.query] == ['Haven', 'Haven', 'Mask']
        assert 'Haven (The Loft)' in DbAuditLog.query.filter_by(action_type='approve_spend').one().details
    assert 'New, nicknamed:</strong> Crypt' in _staff(app).get('/spends/2').get_data(as_text=True)
    sheet = _sheet_of(app)
    assert [o.name for o in bo.owners(sheet)] == ['Haven #1', 'Haven #2', 'Haven (The Loft)']
    _buy(app, 'Haven', 1, 2, belongs_to='Haven (The Loft)')
    assert [i['level'] for i in _sheet_of(app)['merits']] == [2]


def test_the_next_dot_can_be_asked_for_before_the_first_is_approved():
    app = _character({'backgrounds': [], 'merits': [], 'flaws': []})
    _buy(app, 'Haven', approve=False, nickname='Loft')
    _buy(app, 'Haven', 1, 2, approve=False, nickname='Loft')
    for row in (1, 2):
        _staff(app).post(f'/spends/{row}/approve', data={'verified_cost': 3})
    assert [(i['level'], i['nickname']) for i in _sheet_of(app)['merits']] == [(2, 'Loft')]


@pytest.mark.parametrize('together', [True, False])
def test_an_allys_two_halves_are_bought_apart_and_are_one_ally(together):
    app = _character({'backgrounds': [_item('Allies: Effectiveness', 2, nickname='DMV')], 'merits': [], 'flaws': []})
    _buy(app, 'Allies: Reliability', 0, 3, approve=not together, nickname='Capone')
    _buy(app, 'Allies: Effectiveness', 0, 1, approve=not together, nickname='Capone')
    if together:
        for row, cost in ((1, 9), (2, 3)):
            _staff(app).post(f'/spends/{row}/approve', data={'verified_cost': cost})
    assert [o.label for o in bo.owners(_sheet_of(app))] == [
        'Allies (DMV), Effectiveness 2, Reliability 0', 'Allies (Capone), Effectiveness 1, Reliability 3']
    _buy(app, 'Allies: Reliability', 0, 1, belongs_to='Allies (DMV)')
    assert bo.owners(_sheet_of(app))[0].dots == 'Effectiveness 2, Reliability 1'
    # Taking one half off leaves the Ally, at 0 in it.
    _reverse(app, 1)
    assert bo.owners(_sheet_of(app))[1].dots == 'Effectiveness 1, Reliability 0'


def test_a_disassociated_library_can_be_bought_with_or_without_a_haven():
    app = _character({'backgrounds': [_item('Haven', 2)], 'merits': [], 'flaws': []})
    _buy(app, 'Library', belongs_to='disassociated')
    assert _note(_sheet_of(app), 'Library') == 'disassociated'
    _buy(app, 'Library', 1, 2, belongs_to='disassociated')
    assert [i['level'] for i in _sheet_of(app)['merits']] == [2]


def test_a_nickname_that_was_taken_while_the_request_waited_is_refused():
    app = _character(_two_havens())
    _buy(app, 'Haven', approve=False, nickname='Loft')
    _edit(app, lambda sheet: sheet['backgrounds'][0].update(nickname='Loft'))
    page = _staff(app).post('/spends/1/approve', data={'verified_cost': 3}, follow_redirects=True)
    assert b'already a Haven called Loft' in page.data and _sheet_of(app)['merits'] == []


def test_a_second_haven_does_not_swallow_the_one_a_predator_type_gave():
    app = _character({'backgrounds': [], 'merits': [_item('Library')], 'flaws': [],
                      'background_nicknames': {'Haven': 'Den'},
                      'predator_type_grants': [{'name': 'Haven', 'level': 1}]})
    _buy(app, 'Haven', nickname='Loft')
    sheet = _sheet_of(app)
    assert sorted(o.name for o in bo.owners(sheet)) == ['Haven (Den)', 'Haven (Loft)']
    assert _note(sheet, 'Library') == 'on Haven (Den)'
    _buy(app, 'Haven', 1, 2, belongs_to='Haven (Den)')
    sheet = _sheet_of(app)
    assert sorted(o.label for o in bo.owners(sheet)) == ['Haven (Den), 2 dots', 'Haven (Loft), 1 dot']
    assert _note(sheet, 'Library') == 'on Haven (Den)'


def test_an_owner_that_left_the_sheet_while_the_request_waited_is_refused():
    app = _character(_two_havens())
    _buy(app, 'Library', approve=False, belongs_to='Haven #2')
    page = _staff(app).get('/spends/1').get_data(as_text=True)
    assert 'Belongs to:</strong> Haven #2' in page
    with app.app_context():
        draft = CharacterDraft.query.one()
        draft.character_data = json.dumps({'backgrounds': [_item('Haven', 2)]})
        db.session.commit()
    page = _staff(app).post('/spends/1/approve', data={'verified_cost': 3}, follow_redirects=True)
    assert b'Library was for Haven #2, which is not on the sheet' in page.data
    with app.app_context():
        assert DbSpendRequest.query.one().status == 'Pending'


# ── Reversals ────────────────────────────────────────────────────────────────

def test_reversing_a_haven_takes_only_its_own_additions_and_asks_about_the_rest():
    app = _character({'backgrounds': [_item('Haven', 2), _item('Library')], 'merits': [], 'flaws': [_flaw('Haunted')]})
    _buy(app, 'Haven', nickname='Crypt')
    _buy(app, 'Laboratory', belongs_to='Haven (Crypt)')
    page = _reverse(app, 1)
    text = _text(page)
    assert 'Laboratory 1 removed (belongs to Haven (Crypt); bought with its own XP' in text
    # The first Haven's own are neither offered nor asked about.
    assert 'Library' not in text and 'Haunted' not in text
    mark = re.search(r'name="fingerprint" value="(\w+)"', page.get_data(as_text=True)).group(1)
    _staff(app).post('/spends/1/reverse', data={'fingerprint': mark, 'linked': 'remove', 'acknowledged': '1'})
    sheet = _sheet_of(app)
    assert [i['name'] for i in sheet['backgrounds']] == ['Haven', 'Library'] and sheet['merits'] == []


def _burnt_mask(app, linked):
    """Reverse the purchase of a Mask with everything on it."""
    page = _reverse(app, 1)
    mark = re.search(r'name="fingerprint" value="(\w+)"', page.get_data(as_text=True)).group(1)
    _staff(app).post('/spends/1/reverse', data={'fingerprint': mark, 'linked': linked, 'acknowledge': 'yes'})
    return _text(page)


@pytest.mark.parametrize('linked, left', [
    ('remove', []), ('keep', ['Cobbler', 'Known Blankbody', 'Known Corpse', 'Zeroed'])])
def test_a_mask_takes_all_it_holds_or_leaves_it_disassociated(linked, left):
    app = _character({'backgrounds': [_item('Mask', nickname='Ann')], 'merits': [], 'flaws': []})
    _buy(app, 'Mask', nickname='Bob')
    for name in ('Cobbler', 'Zeroed'):
        _buy(app, name, belongs_to='Mask (Bob)')

    def flaws(sheet):
        sheet['flaws'] = [_flaw(n, belongs_to=sheet['merits'][0]['uid']) for n in ('Known Corpse', 'Known Blankbody')]
    _edit(app, flaws)
    sheet = _sheet_of(app)
    assert all(_note(sheet, n) == 'on Mask (Bob)' for n in ('Cobbler', 'Zeroed', 'Known Corpse', 'Known Blankbody'))
    text = _burnt_mask(app, linked)
    assert 'Known Corpse 1 removed (belongs to Mask (Bob))' in text
    sheet = _sheet_of(app)
    assert [i['name'] for i in sheet['backgrounds']] == ['Mask']
    assert sorted(i['name'] for i in sheet['merits'] + sheet['flaws']) == left
    assert all(_note(sheet, name) == 'disassociated' for name in left)


def test_reversing_a_retainer_takes_what_they_provide():
    app = _character({'backgrounds': [], 'merits': [], 'flaws': []})
    _buy(app, 'Retainer', nickname='Bob')
    _buy(app, 'Resources')
    _edit(app, lambda sheet: sheet.update(attached_backgrounds=[_item('Resources', 3, belongs_to=sheet['merits'][0]['uid'])]))
    text = _text(_reverse(app, 1))
    # The character bought Resources of their own too; these are not those.
    assert 'Resources 3 removed (belongs to Retainer (Bob))' in text and 'Resources 1' not in text


def test_reversing_one_haven_s_library_leaves_the_others():
    app = _character(_two_havens())
    _buy(app, 'Library', belongs_to='Haven #1')
    _buy(app, 'Library', belongs_to='Haven #2')
    _reverse(app, 2)
    sheet = _sheet_of(app)
    assert [bo.owner_note(i, sheet) for i in sheet['merits']] == ['on Haven #1']


# ── A name like "Haven #2" is only a place on today's sheet ───────────────────

def _edit(app, change):
    with app.app_context():
        draft = CharacterDraft.query.one()
        sheet = json.loads(draft.character_data)
        change(sheet)
        draft.character_data = json.dumps(sheet)
        db.session.commit()


def _three_havens():
    return {'backgrounds': [_item('Haven', 1), _item('Haven', 2), _item('Haven', 3)], 'merits': [], 'flaws': []}


def test_a_waiting_request_keeps_its_haven_when_the_numbers_shift():
    app = _character(_three_havens())
    _buy(app, 'Library', approve=False, belongs_to='Haven #2')
    _edit(app, lambda sheet: sheet['backgrounds'].pop(0))
    _staff(app).post('/spends/1/approve', data={'verified_cost': 3})
    sheet = _sheet_of(app)
    assert bo.link_of(sheet['merits'][0], sheet).owner.dots == '2 dots'


def test_a_reversal_finds_its_own_library_when_the_numbers_shift():
    app = _character(_three_havens())
    _buy(app, 'Library', belongs_to='Haven #2')
    _buy(app, 'Library', belongs_to='Haven #3')
    _edit(app, lambda sheet: sheet['backgrounds'].pop(0))
    _reverse(app, 1)
    sheet = _sheet_of(app)
    assert [bo.link_of(i, sheet).owner.dots for i in sheet['merits']] == ['3 dots']


def _gone(sheet, *places):
    for field, place in places:
        sheet[field].pop(place)


@pytest.mark.parametrize('left', [[('merits', 1)], [('merits', 1), ('backgrounds', 1)]])
def test_a_library_that_is_gone_is_refunded_without_touching_another_havens(left):
    app = _character(_two_havens())
    _buy(app, 'Library', belongs_to='Haven #1')
    _buy(app, 'Library', belongs_to='Haven #2')
    _edit(app, lambda sheet: _gone(sheet, *left))
    before = _sheet_of(app)
    page = _reverse(app, 2).get_data(as_text=True)
    with app.app_context():
        assert db.session.get(DbSpendRequest, 2).status == 'Approved'      # staff are asked first
    mark = re.search(r'name="fingerprint" value="(\w+)"', page).group(1)
    _staff(app).post('/spends/2/reverse', data={'fingerprint': mark, 'missing': 'refund', 'acknowledged': '1'})
    assert _sheet_of(app) == before
    with app.app_context():
        assert db.session.get(DbSpendRequest, 2).status != 'Approved'


def test_reversing_a_haven_then_its_library_leaves_the_other_havens():
    app = _character({'backgrounds': [_item('Haven')], 'merits': [], 'flaws': []})
    _buy(app, 'Haven', nickname='Crypt')
    _buy(app, 'Library', belongs_to='Haven (Crypt)')
    _buy(app, 'Library', belongs_to='Haven')
    mark = re.search(r'name="fingerprint" value="(\w+)"', _reverse(app, 1).get_data(as_text=True)).group(1)
    _staff(app).post('/spends/1/reverse', data={'fingerprint': mark, 'linked': 'remove', 'acknowledged': '1'})
    _reverse(app, 2)
    sheet = _sheet_of(app)
    assert [bo.owner_note(i, sheet) for i in sheet['merits']] == ['on Haven']
    with app.app_context():
        assert db.session.get(DbSpendRequest, 2).status == 'Approved'


def test_an_orphaned_library_is_still_the_one_its_purchase_bought():
    app = _character(_two_havens())
    _buy(app, 'Library', belongs_to='Haven #1')
    _buy(app, 'Library', belongs_to='Haven #2')
    _edit(app, lambda sheet: _gone(sheet, ('backgrounds', 1)))
    _reverse(app, 2)
    sheet = _sheet_of(app)
    assert [bo.owner_note(i, sheet) for i in sheet['merits']] == ['on Haven']


@pytest.mark.parametrize('sheet, trait, owner, label', [
    ({'backgrounds': [_item('Haven')]}, 'Library', '', 'Library 1 (on Haven)'),
    (_two_havens(), 'Library', 'Haven #2', 'Library 1 (which Haven? not recorded)'),
])
def test_after_a_new_import_staff_pick_the_entry_or_refund_alone(sheet, trait, owner, label):
    app = _character({'merits': [], 'flaws': [], **sheet})
    _buy(app, trait, belongs_to=owner)
    _edit(app, lambda now: [i.pop(k, None) for i in now['backgrounds'] + now['merits'] for k in ('uid', 'belongs_to')])
    page = _reverse(app, 1).get_data(as_text=True)
    assert 'was not found on this sheet' in page
    key, shown = re.search(r'<option value="(\[[^>]*)">([^<]*)</option>', page).groups()
    assert shown == label
    picked = _staff(app).post('/spends/1/reverse', data={'entry': unescape(key)}).get_data(as_text=True)
    assert len(_sheet_of(app)['merits']) == 1       # shown first, then agreed to
    mark = re.search(r'name="fingerprint" value="(\w+)"', picked).group(1)
    _staff(app).post('/spends/1/reverse', data={'fingerprint': mark, 'entry': unescape(key), 'acknowledged': '1'})
    assert _sheet_of(app)['merits'] == []
    with app.app_context():
        assert db.session.get(DbSpendRequest, 1).status != 'Approved'


def test_two_unplaced_libraries_are_two_choices():
    app = _character(_two_havens())
    _buy(app, 'Library', belongs_to='Haven #2')
    _edit(app, lambda sheet: sheet.update(_two_havens(merits=[_item('Library'), _item('Library')])))
    assert _reverse(app, 1).get_data(as_text=True).count('>Library 1 (which Haven? not recorded)</option>') == 2


def test_a_refused_request_saves_no_id_to_the_sheet():
    app = _character(_two_havens())
    before = _sheet_of(app)
    _buy(app, 'Library', belongs_to='Haven #2', justification='')
    assert _sheet_of(app) == before


def test_a_choice_from_an_old_page_is_not_used():
    app = _character(_three_havens())
    seen = bo.spend_form_data(_sheet_of(app))['mark']
    _edit(app, lambda sheet: sheet['backgrounds'].pop(0))
    assert b'Your sheet changed' in _buy(app, 'Library', belongs_to='Haven #2', belongs_to_seen=seen).data
    with app.app_context():
        assert DbSpendRequest.query.count() == 0


def test_raising_a_haven_the_predator_type_gave_keeps_what_is_on_it():
    app = _character({'backgrounds': [], 'merits': [_item('Library')], 'flaws': [],
                      'predator_type_grants': [{'name': 'Haven', 'level': 1}]})
    _buy(app, 'Haven', 1, 2, belongs_to='Haven')
    assert _note(_sheet_of(app), 'Library') == 'on Haven'


def test_raising_a_haven_a_loresheet_gave_does_not_make_two(monkeypatch):
    monkeypatch.setattr(cc_admin, '_read_loresheet_catalog', cache(lambda: ([{
        'id': 't', 'name': 'T', 'status': 'allowed', 'dots': [
            {'dot': 1, 'name': 'One', 'effects': [{'kind': 'background', 'name': 'Haven', 'level': 1}]}]}], None)))
    app = _character({'backgrounds': [_item('Haven')], 'merits': [_item('Library')], 'flaws': [],
                      'loresheet_purchases': [{'loresheet_id': 't', 'dot': 1}]})
    _buy(app, 'Haven', 1, 2, belongs_to='Haven')
    sheet = _sheet_of(app)
    assert [o.label for o in bo.owners(sheet)] == ['Haven, 2 dots'] and _note(sheet, 'Library') == 'on Haven'


def test_a_library_nobody_placed_is_not_taken_for_the_named_havens():
    app = _character(_two_havens(merits=[_item('Library')]))
    _buy(app, 'Library', belongs_to='Haven #2')
    _buy(app, 'Library', 1, 2, belongs_to='Haven #2')
    sheet = _sheet_of(app)
    assert [(i['level'], bo.owner_note(i, sheet)) for i in sheet['merits']] == [
        (1, 'which Haven? not recorded'), (2, 'on Haven #2')]
    assert b'set that on Edit Sheet' in _buy(app, 'Library', 1, 2, belongs_to='Haven #1').data


def test_a_request_that_cannot_say_which_library_is_refused_when_there_are_two():
    app = _character(_two_havens())
    _buy(app, 'Library', belongs_to='Haven #1')
    _buy(app, 'Library', belongs_to='Haven #2')
    _buy(app, 'Library', 1, 2, approve=False, belongs_to='Haven #2')
    with app.app_context():
        DbSpendRequest.query.filter_by(status='Pending').one().power_name = ''      # as the wish list sends it
        db.session.commit()
    page = _staff(app).post('/spends/3/approve', data={'verified_cost': 3}, follow_redirects=True)
    assert b'does not say which' in page.data
    assert [i['level'] for i in _sheet_of(app)['merits']] == [1, 1]


def test_a_raise_bought_later_is_still_listed_when_only_one_of_them_said_whose():
    app = _character({'backgrounds': [_item('Haven', 2)], 'merits': [], 'flaws': []})
    _buy(app, 'Library')
    with app.app_context():
        assert DbSpendRequest.query.one().power_name.startswith('For: Haven [')
        DbSpendRequest.query.one().power_name = ''      # one from before owners were kept
        db.session.commit()
    _buy(app, 'Haven', nickname='Crypt')
    _buy(app, 'Library', 1, 2, belongs_to='Haven')
    assert 'bought later with XP' in _text(_reverse(app, 1))


def test_a_status_without_a_faction_does_not_block_one_with():
    app = _character({'backgrounds': [_item('Status')], 'merits': [], 'flaws': []})
    page = _buy(app, 'Status', 1, 2, power_name='Camarilla')
    assert b'belongs to something else' not in page.data
    assert _sheet_of(app)['merits'][0]['name'] == 'Status (Camarilla)'


@pytest.mark.parametrize('odd', [_item('Resources', '2'), 'Resources', {'name': 'Resources', 'level': None}])
def test_an_odd_background_does_not_break_the_sheet_pages(odd):
    from tests.test_cc_merit_detail import _approved_sheet_pages
    _approved_sheet_pages({'clan': 'Toreador', 'backgrounds': [odd], 'merits': [], 'flaws': []})


# ── The staff form ───────────────────────────────────────────────────────────

def _roster_app(sheet, monkeypatch):
    app = _app()
    from app import db_service
    monkeypatch.setattr(roster_module, 'db_service', db_service)
    monkeypatch.setattr(roster_module, 'sheets_sync', None)
    app.register_blueprint(roster_module.bp, url_prefix='/roster')
    _seed(app, data=sheet)
    return app


def _form(app):
    page = _staff(app).get(f'/roster/{NAME}/edit-sheet').get_data(as_text=True)
    mark = re.search(r'name="sheet" value="(\w+)"', page)
    return page, mark.group(1) if mark else ''


def _posted(app, **data):
    _page, mark = _form(app)
    return _staff(app).post(f'/roster/{NAME}/belongs-to', data={
        'sheet': mark, **({'xp': '0'} if 'lose' in data else {}), **{k.replace('_', '-'): v for k, v in data.items()}}, follow_redirects=True)


def _logged(app, action='staff_sheet_belongs_to'):
    with app.app_context():
        return [r.details for r in DbAuditLog.query.filter_by(action_type=action)]


def _returned(app):
    with app.app_context():
        return [-r.spent for r in DbLedgerEntry.query.filter(DbLedgerEntry.spent < 0)]


def test_staff_record_nicknames_and_owners_and_it_is_logged(monkeypatch):
    app = _roster_app(_two_havens(merits=[_item('Library'), _item('Beautiful', 2)], flaws=[_flaw('Creepy')]), monkeypatch)
    page, _mark = _form(app)
    assert page.count('Which Haven?') == 2 and page.count('Needs a nickname.') == 2
    assert 'Beautiful 2</label>' not in page.split('belongs-to-card')[1].split('</form>')[0]
    # Entries are counted backgrounds, merits, flaws; owners by their place too.
    _posted(app, nick_0='Loft', nick_1='Crypt', owner_2='1', owner_4='disassociated')
    sheet = _sheet_of(app)
    assert (_note(sheet, 'Library'), _note(sheet, 'Creepy')) == ('on Haven (Crypt)', 'disassociated')
    assert _logged(app) == [
        'Staff set what belongs to what: Haven #1, 2 dots: now called Loft; Haven #2, 1 dot: now called Crypt; '
        'Library 1: Not recorded -> Haven #2; Creepy 1 (flaw): Not recorded -> Disassociated']
    _posted(app, nick_1='Vault')        # the link follows the new name
    assert _note(_sheet_of(app), 'Library') == 'on Haven (Vault)'
    before = _sheet_of(app)
    assert b'both be called loft' in _posted(app, nick_1='loft').data and _sheet_of(app) == before


def test_a_new_nickname_replaces_the_one_in_the_name(monkeypatch):
    app = _roster_app({'backgrounds': [_item('Haven (Loft)')], 'merits': [], 'flaws': []}, monkeypatch)
    _posted(app, nick_0='Crypt')
    assert [o.name for o in bo.owners(_sheet_of(app))] == ['Haven (Crypt)']


def test_staff_add_and_remove_what_an_ally_provides(monkeypatch):
    app = _roster_app({'backgrounds': [_item('Haven', nickname='Loft'), _item('Allies: Reliability', nickname='DMV'),
                                       _item('Allies: Effectiveness', nickname='Capone')], 'merits': [], 'flaws': []}, monkeypatch)
    before = _sheet_of(app)
    _posted(app, add_name='Resources', add_dots='3', add_owner='0')     # a Haven provides nothing
    _posted(app, add_name='Resources', add_dots='9', add_owner='2')
    assert _sheet_of(app) == before
    _posted(app, add_name='Resources', add_dots='3', add_owner='2')
    sheet = _sheet_of(app)
    assert _note(sheet, 'Resources') == 'from Allies (Capone)' and [i['name'] for i in sheet['merits']] == []
    _posted(app, owner_3='1')
    assert _note(_sheet_of(app), 'Resources') == 'from Allies (DMV)'
    _posted(app, owner_3='remove')
    assert _sheet_of(app)['attached_backgrounds'] == []


def test_a_haven_lost_in_play_takes_what_staff_do_not_keep(monkeypatch):
    app = _roster_app(_two_havens(merits=[_item('Library'), _item('Laboratory'), _item('Surgery')],
                                  background_nicknames={'Haven': 'Loft'}), monkeypatch)
    _posted(app, nick_1='Crypt', owner_2='0', owner_3='0', owner_4='1')
    page, _mark = _form(app)
    assert 'Keep Library 1' in page and page.count(': Destroyed</summary>') == 2
    _posted(app, lose='0', keep_2='1', keep_4='1')      # 4 is on the other Haven: not asked about
    sheet = _sheet_of(app)
    assert [(i['name'], bo.owner_note(i, sheet)) for i in sheet['merits']] == [
        ('Library', 'disassociated'), ('Surgery', 'on Haven (Crypt)')]
    assert _logged(app, 'staff_advantage_destroyed') == [
        'Destroyed: Haven (Loft), 2 dots lost; with it Laboratory 1; now disassociated: Library 1; no XP returned']


def test_losing_an_ally_takes_both_halves_and_what_they_provide(monkeypatch):
    app = _roster_app({'backgrounds': [_item('Allies: Effectiveness', 2, nickname='Capone', uid='c'),
                                       _item('Allies: Reliability', nickname='Capone', uid='c')], 'merits': [], 'flaws': [],
                       'attached_backgrounds': [_item('Resources', 3, belongs_to='c')]}, monkeypatch)
    _posted(app, lose='0')
    sheet = _sheet_of(app)
    assert sheet['backgrounds'] == [] and sheet['attached_backgrounds'] == []


def test_the_staff_form_refuses_an_old_page_and_an_unknown_choice(monkeypatch):
    app = _roster_app(_two_havens(merits=[_item('Library')]), monkeypatch)
    before, (_page, mark) = _sheet_of(app), _form(app)
    for data in ({'sheet': 'old', 'owner-2': '1'}, {'sheet': mark, 'owner-2': '7'}, {'sheet': mark, 'owner-2': 'remove'},
                 {'sheet': mark, 'lose': '7'}, {'sheet': mark, 'nick-0': 'Loft', 'owner-2': 'x'}, {'sheet': mark}):
        _staff(app).post(f'/roster/{NAME}/belongs-to', data=data)
        assert _sheet_of(app) == before, data
    with app.app_context():
        assert DbAuditLog.query.filter_by(action_type='staff_sheet_belongs_to').count() == 0


def test_a_player_cannot_use_the_staff_form(monkeypatch):
    app = _roster_app(_two_havens(merits=[_item('Library')]), monkeypatch)
    _page, mark = _form(app)
    before = _sheet_of(app)
    _player(app).post(f'/roster/{NAME}/belongs-to', data={'sheet': mark, 'owner-2': '1'})
    assert _sheet_of(app) == before


# ── The sheet pages ──────────────────────────────────────────────────────────

def test_the_sheet_pages_list_backgrounds_and_who_provides_what_is_not_the_characters():
    from tests.test_cc_merit_detail import _approved_sheet_pages
    sheet = {'clan': 'Toreador', 'backgrounds': [_item('Retainer', nickname="Bob's", uid='b')],
             'attached_backgrounds': [_item('Resources', 2, belongs_to='b')], 'merits': [_item('Beautiful', 2)], 'flaws': []}
    for body in _approved_sheet_pages(sheet):
        # Under the Retainer, before the next of the character's own.
        retainer, provided, beautiful = (body.index(t) for t in (
            '>Retainer<', 'data-testid="attached-background"', '>Beautiful<'))
        assert retainer < provided < beautiful
        assert re.search(r'sheet-trait-child[^>]*attached-background">\s*<span class="sheet-trait-name">Resources', body)


@pytest.mark.parametrize('answers, problem', [
    ({}, 'Haven needs a nickname; Allies needs a nickname; Say who provides Resources'),
    ({'background_nicknames': {'Haven': 'Loft', 'Allies': ' <> '}}, 'Allies needs a nickname; Say who provides Resources'),
    ({'background_nicknames': {'Haven': 'Loft', 'Allies': 'Capone'}, 'background_owners': {'Resources': 'Allies'}}, None),
])
def test_the_creator_cannot_submit_without_nicknames(answers, problem):
    from tests import test_cc_draft_lifecycle as life
    text = {'text': 'x', 'sphere': 'Bureaucracy'}
    app = life._app()
    draft = life._seed_draft(app, status='draft', character_data=json.dumps({
        'age_category': 'neonate', 'clan': 'Brujah', 'cc_xp_budget': 500, 'sect': 'Anarch',
        'backgrounds': [_item('Haven'), _item('Allies: Reliability', 2)], 'merits': [_item('Library')], 'flaws': [],
        'attached_backgrounds': [_item('Resources', 3)],
        'background_stories': {k: text for k in ('Haven', 'Allies', 'Resources')}, **answers}))
    res = life._player_client(app).post(f'/api/cc/characters/{draft}/submit')
    if problem:
        assert (res.status_code, res.get_json()['code']) == (422, 'missing_background_nicknames')
        assert problem in res.get_json()['error']
    else:
        assert res.status_code == 200, res.get_json()


# ── Coterie assets ───────────────────────────────────────────────────────────

def _coterie(app, client=None, **data):
    page = _player(app).get(f'/player/{NAME}/sheet').get_data(as_text=True)
    mark = re.search(r'name="sheet" value="(\w+)"', page).group(1)
    (client or _player(app)).post(f'/player/{NAME}/sheet/coterie-assets', data={
        'sheet': mark, **{k.replace('_', '-'): v for k, v in data.items()}})
    return _sheet_of(app)


def test_a_player_records_coterie_assets_as_donated_or_purchased():
    app = _character({'backgrounds': [_item('Haven', 2, nickname='Loft'), _item('Resources')],
                      'merits': [_item('Beautiful')], 'flaws': []})
    sheet = _coterie(app, is_coterie_0='1', coterie_0='donated', is_coterie_1='1', coterie_1='purchased', coterie_2='donated')
    assert [_note(sheet, n) for n in ('Haven', 'Resources', 'Beautiful')] == [
        '(Loft), coterie asset, donated', 'coterie asset, purchased', '']
    with app.app_context():
        assert DbAuditLog.query.filter_by(action_type='player_coterie_assets').one().details == (
            'Coterie assets recorded: Haven (Loft), 2 dots: donated; Resources, 1 dot: purchased')
    sheet = _coterie(app, is_coterie_1='1', coterie_1='purchased')
    assert [_note(sheet, n) for n in ('Haven', 'Resources')] == ['(Loft)', 'coterie asset, purchased']


def test_an_ally_is_one_coterie_asset():
    app = _character({'backgrounds': [_item('Allies: Effectiveness', 2, nickname='DMV'), _item('Allies: Reliability', nickname='DMV')],
                      'merits': [], 'flaws': []})
    assert len(bo.coterie_rows(_sheet_of(app))) == 1
    assert [i['coterie'] for i in _coterie(app, is_coterie_0='1', coterie_0='donated')['backgrounds']] == ['donated'] * 2


def test_only_its_player_records_a_characters_coterie_assets():
    app = _character({'backgrounds': [_item('Haven')], 'merits': [], 'flaws': []})
    stranger = app.test_client()
    with stranger.session_transaction() as signed:
        signed['discord_id'] = '424242'
    assert 'coterie' not in _coterie(app, stranger, is_coterie_0='1')['backgrounds'][0]


def test_two_havens_that_read_the_same_say_which_is_which():
    sheet = _two_havens(merits=[_item('Library')])
    bo.set_owner(sheet['merits'][0], bo.owners(sheet)[1])
    assert [bo.owner_note(i, sheet) for i in sheet['backgrounds']] == ['#1', '#2']
    assert bo.owner_note(sheet['merits'][0], sheet) == 'on Haven #2'


# ── What a predator type gave ────────────────────────────────────────────────

def _given(*grants, **more):
    return {'backgrounds': [], 'merits': [], 'flaws': [],
            'predator_type_grants': [{'name': n, 'level': level} for n, level in grants], **more}


@pytest.mark.parametrize('given, trait, current', [
    ('Haven', 'Haven', 2), ('Retainers', 'Retainer', 2), ('Retainers', 'Retainers', 2), ('Allies', 'Allies: Effectiveness', 0)])
def test_raising_what_a_predator_type_gave_leaves_one_and_what_it_holds(given, trait, current):
    app = _character(_given((given, 2), background_nicknames={given: 'Med'},
                            attached_backgrounds=[_item('Resources', 2, belongs_to=f'predator:{given.lower()}')]))
    owner = bo.owners(_sheet_of(app))[0].name
    # Asked for from another rating than it has: refused, so not priced as one dot.
    _buy(app, trait, 3, 4, belongs_to=owner)
    assert _sheet_of(app)['merits'] == []
    for step in (0, 1):
        _buy(app, trait, current + step, current + step + 1, belongs_to=bo.owners(_sheet_of(app))[0].name)
    sheet = _sheet_of(app)
    assert [(i['name'], i['level']) for i in sheet['merits']] == [(trait, current + 2)]
    assert len(bo.owners(sheet)) == 1
    if given != 'Haven':
        assert _note(sheet, 'Resources') == f'from {bo.owners(sheet)[0].name}'
    _reverse(app, 3)
    assert [i['level'] for i in _sheet_of(app)['merits']] == [current + 1]
    from app.character_sheet import _generate_stats_markdown
    if trait != given and given != 'Allies':
        assert 'Retainers' not in _generate_stats_markdown(sheet)      # not twice, under both names


def test_a_retainer_is_raised_under_either_name():
    app = _character({'backgrounds': [_item('Retainer', nickname='Bob')], 'merits': [], 'flaws': []})
    _buy(app, 'Retainers', 1, 2, belongs_to='Retainer (Bob)')
    sheet = _sheet_of(app)
    assert [(i['name'], i['level']) for i in sheet['backgrounds'] + sheet['merits']] == [('Retainer', 2)]


def test_one_picked_at_the_predator_type_is_raised_and_reversed_in_place():
    app = _character(_given(predatorType={'name': 'Bagger', 'pickedMeritsAndFlaws': [_item('Retainers', 2)]},
                            background_nicknames={'Retainers': 'Bob'}))
    _buy(app, 'Retainer', 2, 3, belongs_to='Retainers (Bob)')
    picks = _sheet_of(app)['predatorType']['pickedMeritsAndFlaws']
    assert [i['level'] for i in picks] == [3] and _sheet_of(app)['merits'] == []
    _reverse(app, 1)
    assert [i['level'] for i in _sheet_of(app)['predatorType']['pickedMeritsAndFlaws']] == [2]
    # Another one, bought new, does not hide it.
    _buy(app, 'Retainers', nickname='Eve')
    assert [o.name for o in bo.owners(_sheet_of(app))] == ['Retainers (Eve)', 'Retainers (Bob)']


def test_an_ally_the_player_rated_stays_one_after_an_approval():
    app = _character(_given(('Allies', 1), background_nicknames={'Allies': 'Cap'}))
    _edit(app, lambda sheet: sheet['backgrounds'].append(_item('Allies: Effectiveness', 3)))
    _buy(app, 'Beautiful')
    assert [o.name for o in bo.owners(_sheet_of(app))] == ['Allies (Cap)']


def test_an_allys_half_at_nothing_is_raised_not_doubled():
    app = _character({'backgrounds': [_item('Allies: Effectiveness', 0), _item('Allies: Reliability', 2)],
                      'merits': [], 'flaws': [], 'background_nicknames': {'Allies': 'Cap'}})
    assert len(bo.coterie_rows(_sheet_of(app))) == 1
    _buy(app, 'Allies: Effectiveness', 0, 1, belongs_to='Allies (Cap)')
    sheet = _sheet_of(app)
    assert sheet['merits'] == [] and [i['level'] for i in sheet['backgrounds']] == [1, 2]
    assert bo.owners({'backgrounds': [_item('Allies: Effectiveness', 0)]}) == []


@pytest.mark.parametrize('sheet', [
    _given(('Haven', 1)), {**_given(('Haven', 1)), 'backgrounds': [_item('Haven', 2)]},
    {**_given(('Haven', 1)), 'backgrounds': [_item('Haven', 2, uid='predator:haven')]},
    _given(('Haven', 1), predatorType={'name': 'X', 'pickedMeritsAndFlaws': [_item('Haven', 2)]})])
def test_a_haven_lost_in_play_is_gone_whoever_gave_it(sheet, monkeypatch):
    app = _roster_app({**sheet, 'merits': [_item('Library')], 'background_nicknames': {'Haven': 'Loft'}}, monkeypatch)
    _posted(app, lose='0')
    after = _sheet_of(app)
    assert bo.owners(after) == [] and after['merits'] == []
    from app.character_sheet import _generate_stats_markdown
    assert 'Haven' not in _generate_stats_markdown(after)
    # The next one is not called by the old one's name, and a new sheet can't claim a loss.
    after['backgrounds'].append(_item('Haven'))
    assert [o.name for o in bo.owners(after)] == ['Haven']
    assert bo.nickname_problems({**_given(('Haven', 1)), 'lost_grants': ['predator:haven']}) == ['Haven needs a nickname']


def test_a_haven_a_loresheet_gave_can_be_lost(monkeypatch):
    monkeypatch.setattr(cc_admin, '_read_loresheet_catalog', cache(lambda: ([{
        'id': 't', 'name': 'T', 'status': 'allowed', 'dots': [
            {'dot': 1, 'name': 'One', 'effects': [{'kind': 'background', 'name': 'Haven', 'level': 1}]}]}], None)))
    app = _roster_app({'backgrounds': [_item('Haven', 3, nickname='Loft')], 'merits': [], 'flaws': [],
                       'loresheet_purchases': [{'loresheet_id': 't', 'dot': 1}]}, monkeypatch)
    _posted(app, lose='1')
    assert [o.name for o in bo.owners(_sheet_of(app))] == ['Haven (Loft)']


def test_losing_one_haven_asks_about_what_nobody_placed(monkeypatch):
    app = _roster_app(_two_havens(merits=[_item('Library'), _item('Surgery')]), monkeypatch)
    page, _mark = _form(app)
    assert page.count('It is not recorded whose these are') == 2 and 'Nothing is linked to it' not in page
    _posted(app, lose='1', take_3='1')
    assert [i['name'] for i in _sheet_of(app)['merits']] == ['Library']
    assert _logged(app, 'staff_advantage_destroyed')[-1].endswith(
        'Haven #2, 1 dot lost; with it Surgery 1; not recorded as its, and left: Library 1; no XP returned')


def test_a_loss_reaches_the_wiki_page(monkeypatch):
    from app import character_sheet
    seen = []
    monkeypatch.setattr(character_sheet, '_find_character_wiki_page', lambda name: 'page')
    monkeypatch.setattr(character_sheet, '_update_wiki_stats_section', lambda page, data: seen.append(data))
    app = _roster_app({'backgrounds': [_item('Haven')], 'merits': [], 'flaws': []}, monkeypatch)
    _posted(app, lose='0')
    assert seen and seen[-1]['backgrounds'] == []


def test_reversing_an_old_haven_leaves_the_new_nicknamed_one():
    app = _character({'backgrounds': [_item('Haven', 2)], 'merits': [], 'flaws': []})
    with app.app_context():     # as every one approved before nicknames
        for current in (0, 1):
            db.session.add(DbSpendRequest(
                character_name=NAME, spend_category=ADVANTAGE, trait_name='Haven', power_name='', current_dots=current,
                new_dots=current + 1, status='Approved', xp_cost=3, verified_cost=3))
        db.session.commit()
    _buy(app, 'Haven', nickname='Loft')
    _buy(app, 'Library', belongs_to='Haven (Loft)')
    _burnt_mask(app, 'remove')
    sheet = _sheet_of(app)
    assert [o.label for o in bo.owners(sheet)] == ['Haven, 1 dot', 'Haven (Loft), 1 dot']
    assert _note(sheet, 'Library') == 'on Haven (Loft)'
    # With the old one gone altogether, the new one is still not it.
    _edit(app, lambda sheet: sheet['backgrounds'].clear())
    page = _text(_reverse(app, 2))
    assert 'not found on this sheet' in page and 'Haven (Loft)' in [o.name for o in bo.owners(_sheet_of(app))]


def test_an_odd_grant_does_not_break_the_character_page():
    app = _character(_given(('Haven', True)))
    assert _player(app).get(f'/player/{NAME}').status_code == 200


# ── What the pages say ───────────────────────────────────────────────────────

def test_the_spend_form_has_the_fields_the_server_reads():
    page = _player(_character(_two_havens())).get(f'/player/{NAME}').get_data(as_text=True)
    for tag, name, ident in (('input', 'nickname', 'nickname'), ('select', 'nickname', 'nickname-choice'),
                             ('select', 'belongs_to', 'belongs_to'), ('input', 'belongs_to_seen', '')):
        assert re.search(rf'<{tag}[^>]*name="{name}"' + (f'[^>]*id="{ident}"' if ident else ''), page), ident or name


def test_staff_review_says_what_is_not_filled_in_and_what_others_provide():
    from tests import test_cc_draft_review_corrupt as review
    app = review.app.__wrapped__() if hasattr(review.app, '__wrapped__') else review.app()
    draft = review._seed(app, {'clan': 'Brujah', 'backgrounds': [_item('Haven'), _item('Retainer', nickname='Bob')],
                                'merits': [], 'flaws': [], 'attached_backgrounds': [_item('Resources', 3, belongs_to='Retainer (Bob)')]})
    page = review._page(app, draft).get_data(as_text=True)
    assert 'Not filled in: Haven needs a nickname.' in page
    assert re.search(r'Resources \(•3\).*from Retainer \(Bob\)', page)


def test_staff_name_a_haven_the_predator_type_gave(monkeypatch):
    app = _roster_app(_given(('Haven', 1)), monkeypatch)
    _posted(app, nick_0='Loft')
    assert [o.name for o in bo.owners(_sheet_of(app))] == ['Haven (Loft)']


def test_the_creators_answers_move_to_the_entries_at_the_next_approval():
    app = _character({'backgrounds': [_item('Haven')], 'merits': [], 'flaws': [],
                      'background_nicknames': {'Haven': 'Loft'}, 'coterie_assets': {'Haven': 'donated'}})
    _buy(app, 'Haven', nickname='Crypt')
    sheet = _sheet_of(app)
    assert [_note(sheet, 'Haven', n) for n in (0, 1)] == ['(Loft), coterie asset, donated', '(Crypt)']
    assert not sheet['background_nicknames'] and not sheet['coterie_assets']


# ── Resources, Contacts, Herd and Influence ──────────────────────────────────

def test_a_character_can_have_several_incomes_each_with_its_name():
    app = _character({'backgrounds': [_item('Resources', 2)], 'merits': [_item('Side Hustler', 2)], 'flaws': [],
                      'background_nicknames': {'Resources': 'Bar'}})
    assert b'Give these Resources a nickname' in _buy(app, 'Resources').data
    _buy(app, 'Resources', nickname='Old money')
    _buy(app, 'Resources', 2, 3, belongs_to='Resources (Bar)')
    sheet = _sheet_of(app)
    assert [o.label for o in bo.owners(sheet)] == ['Resources (Bar), 3 dots', 'Resources (Old money), 1 dot']
    assert _note(sheet, 'Side Hustler') == ''       # specific enough already


def test_an_influence_is_named_by_a_sphere_on_the_list():
    app = _character({'backgrounds': [_item('Influence', 2)], 'merits': [], 'flaws': [],
                      'background_stories': {'Influence': {'text': 'x', 'sphere': 'Media'}}})
    assert [o.name for o in bo.owners(_sheet_of(app))] == ['Influence (Media)']
    for given in ('', 'Astrology'):
        assert b'Pick which sphere this Influence is in' in _buy(app, 'Influence', nickname=given).data
    assert b'You already have an Influence called Media' in _buy(app, 'Influence', nickname='media').data
    _buy(app, 'Influence', nickname='police')
    assert [o.name for o in bo.owners(_sheet_of(app))] == ['Influence (Media)', 'Influence (Police)']


def test_the_sphere_in_the_write_up_is_not_given_to_the_next_influence(monkeypatch):
    app = _roster_app({'backgrounds': [_item('Influence', 2)], 'merits': [], 'flaws': [],
                       'background_stories': {'Influence': {'text': 'x', 'sphere': 'Media'}}}, monkeypatch)
    page, _mark = _form(app)
    assert '<option selected>Media</option>' in page
    _posted(app, nick_0='Astrology')
    assert [o.name for o in bo.owners(_sheet_of(app))] == ['Influence (Media)']
    _posted(app, nick_0='Legal')
    assert [o.name for o in bo.owners(_sheet_of(app))] == ['Influence (Legal)']
    _posted(app, lose='0')
    after = _sheet_of(app)
    after['backgrounds'].append(_item('Influence'))
    assert bo.nickname_problems(after) == ['Influence needs a sphere']
    assert after['background_stories']['Influence']['sphere'] == 'Media'


def _loresheet(monkeypatch, name):
    monkeypatch.setattr(cc_admin, '_read_loresheet_catalog', cache(lambda: ([{
        'id': 't', 'name': 'T', 'status': 'allowed', 'dots': [
            {'dot': 1, 'name': 'One', 'effects': [{'kind': 'background', 'name': name, 'level': 1}]}]}], None)))
    return {'backgrounds': [], 'merits': [], 'flaws': [], 'loresheet_purchases': [{'loresheet_id': 't', 'dot': 1}]}


@pytest.mark.parametrize('name', ['Resources', 'Contacts', 'Herd', 'Haven', 'Mask', 'Fame', 'Mawla', 'Retainer'])
def test_each_generic_background_needs_a_nickname(name):
    assert bo.nickname_problems({'backgrounds': [_item(name)]}) == [f'{name} needs a nickname']


@pytest.mark.parametrize('answers', [
    {'background_nicknames': {'Influence': 'Astrology'}, 'background_stories': {'Influence': {'text': 'x', 'sphere': 'Media'}}},
    {'backgrounds': [_item('Influence', nickname='Astrology')]}, {'backgrounds': [_item('Influence (Astrology)')]}])
def test_an_influence_off_the_list_cannot_be_submitted(answers):
    assert [p.split(')')[-1].strip() for p in bo.nickname_problems({'backgrounds': [_item('Influence')], **answers})][-1].endswith(
        'needs a sphere')


def test_an_influence_a_loresheet_gave_is_named_by_a_sphere_too(monkeypatch):
    sheet = _loresheet(monkeypatch, 'Influence')
    assert bo.nickname_problems(sheet) == ['Influence needs a sphere']      # not named for the loresheet
    ident = bo.owners(sheet)[0].id
    assert bo.nickname_problems({**sheet, 'background_nicknames': {ident: 'My pals'}}) == ['Influence (My pals) needs a sphere']
    # With no other, the write-up's sphere is about this one, and stays its when another arrives.
    app = _character({**sheet, 'background_stories': {'Influence': {'text': 'x', 'sphere': 'Media'}}})
    _buy(app, 'Influence', nickname='Police')
    assert [o.name for o in bo.owners(_sheet_of(app))] == ['Influence (Police)', 'Influence (Media)']
    both = {**sheet, 'backgrounds': [_item('Influence', 2)], 'background_stories': {'Influence': {'text': 'x', 'sphere': 'Media'}}}
    assert bo.nickname_problems(both) == ['Influence needs a sphere']


def test_both_kinds_of_tick_mean_what_the_page_showed(monkeypatch):
    app = _roster_app({'backgrounds': [_item('Haven', nickname='A', uid='a'), _item('Haven', nickname='B', uid='b')], 'flaws': [],
                       'merits': [_item('Library'), _item('Laboratory', belongs_to='a'), _item('Luxury', belongs_to='a')]}, monkeypatch)
    _posted(app, lose='0', take_2='1', keep_3='1')
    assert [(i['name'], i['belongs_to']) for i in _sheet_of(app)['merits']] == [('Laboratory', 'disassociated')]


@pytest.mark.parametrize('lost', [[], ['loresheet:t:1:haven']])
def test_reversing_a_loresheet_leaves_the_haven_the_player_bought(lost, monkeypatch):
    app = _character({**_loresheet(monkeypatch, 'Haven'), 'loresheet_purchases': [], 'lost_grants': lost})
    _player(app).post(f'/player/{NAME}/spend', data={
        'spend_category': 'Loresheet', 'trait_name': 'T', 'current_dots': 0, 'new_dots': 1, 'justification': 'why'})
    _staff(app).post('/spends/1/approve', data={'verified_cost': 3})
    assert _sheet_of(app)['loresheet_purchases']
    _buy(app, 'Haven', nickname='Loft')
    _buy(app, 'Library', belongs_to='Haven (Loft)')
    assert 'removed (' not in _text(_reverse(app, 1))
    _burnt_mask(app, 'remove') if 'fingerprint' in _reverse(app, 1).get_data(as_text=True) else None
    sheet = _sheet_of(app)
    assert not sheet['loresheet_purchases']
    assert [i['name'] for i in sheet['merits']] == ['Haven', 'Library'] and _note(sheet, 'Library') == 'on Haven (Loft)'


def test_the_wiki_lists_a_bought_haven_apart_from_the_predator_types():
    from app.character_sheet import _generate_stats_markdown
    app = _character(_given(('Haven', 2)))
    _buy(app, 'Haven', nickname='Loft')
    assert _generate_stats_markdown(_sheet_of(app)).count('Haven') == 2


def test_the_players_own_haven_is_not_a_loresheets_of_the_same_dots(monkeypatch):
    sheet = {**_loresheet(monkeypatch, 'Haven'), 'backgrounds': [_item('Haven')], 'merits': [_item('Library')],
             'background_nicknames': {'Haven': 'Loft', 'loresheet:t:1:haven': 'Den'},
             'background_owners': {'Library': 'loresheet:t:1:haven'}}
    assert [o.name for o in bo.owners(sheet)] == ['Haven (Loft)', 'Haven (Den)'] and _note(sheet, 'Library') == 'on Haven (Den)'
    app = _roster_app(sheet, monkeypatch)
    _buy(app, 'Haven', 1, 2, belongs_to='Haven (Loft)')
    assert [o.label for o in bo.owners(_sheet_of(app))] == ['Haven (Loft), 2 dots', 'Haven (Den), 1 dot']
    _posted(app, lose='0')
    after = _sheet_of(app)
    assert [o.name for o in bo.owners(after)] == ['Haven (Den)'] and _note(after, 'Library') == 'on Haven (Den)'


def test_naming_an_imported_loresheet_haven_does_not_make_two(monkeypatch):
    app = _roster_app({**_loresheet(monkeypatch, 'Haven'), 'backgrounds': [_item('Haven')]}, monkeypatch)
    _posted(app, nick_0='Loft')
    assert [o.name for o in bo.owners(_sheet_of(app))] == ['Haven (Loft)']


def test_influences_from_a_predator_type_and_a_loresheet_keep_their_spheres(monkeypatch):
    sheet = {**_loresheet(monkeypatch, 'Influence'), 'predator_type_grants': [{'name': 'Influence', 'level': 2}],
             'background_nicknames': {'Influence': 'Media', 'loresheet:t:1:influence': 'Police'}}
    bo.settle(sheet)
    assert [o.name for o in bo.owners(sheet)] == ['Influence (Media)', 'Influence (Police)']


def test_reversing_a_loresheet_whose_haven_was_lost_takes_no_other(monkeypatch):
    app = _character({**_loresheet(monkeypatch, 'Haven'), 'loresheet_purchases': []})
    _player(app).post(f'/player/{NAME}/spend', data={
        'spend_category': 'Loresheet', 'trait_name': 'T', 'current_dots': 0, 'new_dots': 1, 'justification': 'why'})
    _staff(app).post('/spends/1/approve', data={'verified_cost': 3})
    # One without a nickname could otherwise be the loresheet's.
    _edit(app, lambda sheet: sheet.update(backgrounds=[_item('Haven')], lost_grants=['loresheet:t:1:haven']))
    _reverse(app, 1)
    after = _sheet_of(app)
    assert not after['loresheet_purchases'] and [i['name'] for i in after['backgrounds']] == ['Haven']


# ── Destroyed: the XP comes back ─────────────────────────────────────────────

def _loft(**more):
    return {'backgrounds': [_item('Haven', 2, nickname='Loft', uid='h')], 'flaws': [_flaw('Creepy', belongs_to='h')],
            'merits': [_item('Library', 1, belongs_to='h'), _item('Laboratory', 2, belongs_to='h')], **more}


def test_a_destroyed_haven_returns_what_its_dots_cost(monkeypatch):
    app = _roster_app(_loft(), monkeypatch)
    page, _mark = _form(app)
    assert 'name="xp" id="xp-0" value="15"' in page and 'Keep Laboratory 2 (6 XP)' in page and 'Keep Creepy 1 (flaw)<' in page
    _posted(app, lose='0', xp='15', why=' Burned  down ')
    assert _returned(app) == [15] and _sheet_of(app)['merits'] == []
    assert _logged(app, 'staff_advantage_destroyed') == [
        'Destroyed: Haven (Loft), 2 dots lost; with it Library 1, Laboratory 2, Creepy 1 (flaw); 15 XP returned; '
        'what happened: Burned down']
    with app.app_context():
        from app.db_service import DBService
        row = DbLedgerEntry.query.one()
        assert (row.awarded, row.spent, row.character_name) == (0, -15, NAME) and 'Haven (Loft)' in row.reason
        assert DBService().get_xp_totals(NAME)['ledger_spent'] == -15


@pytest.mark.parametrize('xp', ['10', '-1', '', 'x', '1.5', '٣'])
def test_no_more_xp_comes_back_than_the_dots_that_go_cost(xp, monkeypatch):
    app = _roster_app(_loft(), monkeypatch)
    before = _sheet_of(app)
    _posted(app, lose='0', xp=xp, keep_2='1')       # the Laboratory stays, so 9 at most
    assert _sheet_of(app) == before and _returned(app) == [] and _logged(app, 'staff_advantage_destroyed') == []
    _posted(app, lose='0', xp='9', keep_2='1')
    assert _returned(app) == [9]


def test_a_destroyed_haven_sent_twice_returns_xp_once(monkeypatch):
    app = _roster_app(_loft(), monkeypatch)
    _page, mark = _form(app)
    for _ in range(2):
        _staff(app).post(f'/roster/{NAME}/belongs-to', data={'sheet': mark, 'lose': '0', 'xp': '15'})
    assert _returned(app) == [15]


@pytest.mark.parametrize('sheet, xp', [
    (_given(('Haven', 1)), 0),                                                          # the predator type's own
    ({**_given(('Haven', 1)), 'backgrounds': [_item('Haven', 3)]}, 6),                  # included in the entry
    ({**_given(('Haven', 1)), 'backgrounds': [_item('Haven', 3, uid='predator:haven')]}, 6),
    ({**_given(('Allies', 1)), 'backgrounds': [_item('Allies: Effectiveness', 2), _item('Allies: Reliability', 1)]}, 6),
    (_given(('Haven', 1), predatorType={'name': 'X', 'pickedMeritsAndFlaws': [_item('Haven', 2)]}), 0),
])
def test_dots_that_cost_no_xp_are_not_paid_back(sheet, xp):
    assert [m['xp'] for m in bo.owner_form({'merits': [], 'flaws': [], **sheet})['mains']] == [xp]


def test_a_loresheets_dots_are_not_paid_back(monkeypatch):
    sheet = {**_loresheet(monkeypatch, 'Haven'), 'backgrounds': [_item('Haven', 3, uid='loresheet:t:1:haven')]}
    assert [m['xp'] for m in bo.owner_form(sheet)['mains']] == [6]


def test_what_an_ally_provides_is_not_paid_back(monkeypatch):
    app = _roster_app({'backgrounds': [_item('Retainer', 1, nickname='Bob', uid='b')], 'merits': [], 'flaws': [],
                       'attached_backgrounds': [_item('Resources', 3, belongs_to='b')]}, monkeypatch)
    assert 'name="xp" id="xp-0" value="3"' in _form(app)[0]


def test_reversing_a_destroyed_purchase_warns_its_xp_came_back(monkeypatch):
    from app.db_service import _row_to_spend
    from app.spend_reversal import plan_reversal
    app = _roster_app(_loft(), monkeypatch)
    _posted(app, lose='0', xp='15')
    with app.app_context():
        spend = DbSpendRequest(character_name=NAME, spend_category=ADVANTAGE, trait_name='Library', current_dots=0,
                               new_dots=1, verified_cost=3, status='Approved', power_name='For: Haven (Loft) [1a2b3c4d]')
        db.session.add(spend)
        db.session.commit()
        assert len(plan_reversal(_row_to_spend(spend)).destroyed) == 1
        spend.trait_name = 'Beautiful'
        assert plan_reversal(_row_to_spend(spend)).destroyed == []


@pytest.mark.parametrize('more, xp', [
    ({}, 3),                                                    # bought, whatever it is called
    ({'loresheet_purchases': [{'loresheet_id': 't', 'dot': 1}]}, 0),      # the loresheet's, added by hand
])
def test_a_merit_a_loresheet_gave_is_not_paid_back(more, xp, monkeypatch):
    monkeypatch.setattr(cc_admin, '_read_loresheet_catalog', cache(lambda: ([{
        'id': 't', 'name': 'T', 'status': 'allowed', 'dots': [
            {'dot': 1, 'name': 'One', 'effects': [{'kind': 'merit', 'name': 'Zeroed', 'level': 1}]}]}], None)))
    sheet = {'backgrounds': [_item('Mask', 1, nickname='Ann', uid='m')], 'merits': [_item('Zeroed', 1, belongs_to='m')],
             'flaws': [], **more}
    assert bo.owner_form(sheet)['mains'][0]['xp'] == 3 + xp


def test_a_predator_pick_raised_with_xp(monkeypatch):
    pick = {'name': 'X', 'pickedMeritsAndFlaws': [_item('Retainer', 3, nickname='Bob')]}
    app = _roster_app({'backgrounds': [], 'merits': [], 'flaws': [], 'predatorType': pick}, monkeypatch)
    page, _mark = _form(app)
    # The sheet can't say how many of its dots were bought: staff add those, up to its rating.
    assert 'id="xp-0" value="0"' in page and 'add 3 XP for each dot bought on top of one' in page
    _posted(app, lose='0', xp='10')
    assert _returned(app) == []
    _posted(app, lose='0', xp='6')
    assert _returned(app) == [6]
    # Raised as an entry beside the pick, its first dot is the pick's.
    pick['pickedMeritsAndFlaws'][0]['level'] = 1
    assert [m['xp'] for m in bo.owner_form({'backgrounds': [_item('Retainer', 3)], 'merits': [], 'flaws': [],
                                            'predatorType': pick})['mains']] == [6]


@pytest.mark.parametrize('name', ['Retainers', 'Retainer'])
def test_the_destroyed_warning_finds_either_spelling(name, monkeypatch):
    from app.spend_reversal import _destroyed
    app = _roster_app({'backgrounds': [_item(name, 1, nickname='Bob')], 'merits': [], 'flaws': []}, monkeypatch)
    _posted(app, lose='0', xp='3')
    with app.app_context():
        for bought in ('Retainer', 'Retainers'):
            assert len(_destroyed(DbSpendRequest(character_name=NAME, trait_name=bought))) == 1
        assert _destroyed(DbSpendRequest(character_name=NAME, trait_name='Haven')) == []


def test_no_xp_comes_back_when_the_sheet_is_not_saved(monkeypatch):
    from app.db_service import DBService
    app = _roster_app(_loft(), monkeypatch)
    before = _sheet_of(app)

    def fails(*_args, **_kwargs):
        raise RuntimeError('no audit row')
    with monkeypatch.context() as broken:
        broken.setattr(DBService, 'stage_audit_row', fails)
        page = _posted(app, lose='0', xp='15').get_data(as_text=True)
    assert 'nothing was changed' in page
    assert _returned(app) == [] and _sheet_of(app) == before


def test_two_masks_from_one_loresheet_dot_are_two(monkeypatch):
    monkeypatch.setattr(cc_admin, '_read_loresheet_catalog', cache(lambda: ([{
        'id': 't', 'name': 'T', 'status': 'allowed', 'dots': [
            {'dot': 5, 'name': 'Five', 'effects': [{'kind': 'background', 'name': 'Mask', 'level': n} for n in (1, 2)]}]}], None)))
    sheet = {'backgrounds': [], 'merits': [], 'flaws': [], 'loresheet_purchases': [{'loresheet_id': 't', 'dot': 5}]}
    assert [(o.name, o.dots) for o in bo.owners(sheet)] == [('Mask (T) #1', '1 dot'), ('Mask (T) #2', '2 dots')]
    assert bo.destroy(sheet, {'lose': '0', 'xp': '0'})[0] == ''
    assert [(o.name, o.dots) for o in bo.owners(sheet)] == [('Mask (T)', '2 dots')]


def test_a_source_alone_still_gets_the_card(monkeypatch):
    app = _roster_app({'backgrounds': [], 'merits': [_item('Side Hustler', 2)], 'flaws': []}, monkeypatch)
    assert 'name="add-name"' in _form(app)[0]
    _posted(app, add_name='Contacts', add_dots='1', add_owner='0')
    assert _note(_sheet_of(app), 'Contacts') == 'from Side Hustler'
