"""Which specific background a merit, flaw or background belongs to: app/background_owners.py.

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
from app.db import CharacterDraft, DbAuditLog, DbSpendRequest, db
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
    assert [o.label for o in bo.owners(sheet)] == ['Haven #1 (2 dots)', 'Haven #2 (1 dot)']


def test_reliability_goes_with_effectiveness_and_a_mawlas_flaw_with_the_mawla():
    sheet = {'backgrounds': [_item('Allies: Effectiveness', 3), _item('Allies: Reliability', 2), _item('Mawla', 2)],
             'flaws': [_flaw('Secret Master')]}
    assert _note(sheet, 'Allies: Reliability') == 'with Allies: Effectiveness'
    assert _note(sheet, 'Secret Master') == 'with Mawla'


def test_what_a_retainer_came_with_is_only_ever_recorded():
    sheet = {'backgrounds': [_item('Retainer'), _item('Resources', 2)]}
    assert _note(sheet, 'Resources') == ''
    sheet['background_owners'] = {'Resources': 'Retainer'}      # as the creator saves it
    assert _note(sheet, 'Resources') == 'with Retainer'
    sheet['backgrounds'].pop(0)
    assert _note(sheet, 'Resources') == ''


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
    assert _note(sheet, 'Creepy') == 'on Haven #2'
    # An imported sheet lists a granted Haven itself: that is the same one.
    sheet['backgrounds'][0]['level'] = 1
    del sheet['flaws'][0]['belongs_to']
    assert _note(sheet, 'Creepy') == 'on Haven'
    trapdoor = {'flaws': [_flaw('Creepy')], 'predator_type_grants': [
        {'name': 'Haven', 'level': 1, 'type': 'merit', 'background': True}]}
    assert _note(trapdoor, 'Creepy') == 'on Haven'


@pytest.mark.parametrize('sheet', [
    {}, {'backgrounds': 'Haven', 'flaws': [None, 'x', {'name': 3}]}, {'background_owners': ['x']},
    {'backgrounds': [_item('Haven', 'two', uid=['x'])], 'flaws': [_flaw('Creepy', belongs_to={'a': 1})]},
    {'backgrounds': [_item('Haven', uid='same'), _item('Haven', uid='same'), _item('Library', belongs_to='same')]},
    {'predatorType': 'Trapdoor', 'loresheet_purchases': [None, {'dot': 'x'}]},
])
def test_an_odd_sheet_links_nothing_and_raises_nothing(sheet):
    for _field, item in list(bo.entries(sheet)):
        assert not bo.link_of(item, sheet).owner
    bo.owner_rows(sheet), bo.spend_form_data(sheet), bo.record_links(sheet)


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
    _buy(app, 'Haven (Crypt)')
    sheet = _sheet_of(app)
    assert (_note(sheet, 'Library'), _note(sheet, 'Creepy')) == ('on Haven', 'on Haven')
    assert len(bo.owners(sheet)) == 2


def test_the_characters_own_resources_are_not_the_retainers():
    app = _character({'backgrounds': [_item('Retainer', 2), _item('Resources', 3, belongs_to='Retainer')],
                      'merits': [], 'flaws': []})
    # A raise that forgot to say whose is refused, not added as a second entry at 4.
    assert b'belongs to something else' in _buy(app, 'Resources', 3, 4).data
    assert [i['level'] for i in _sheet_of(app)['backgrounds']] == [2, 3]
    _buy(app, 'Resources')
    sheet = _sheet_of(app)
    assert [i['name'] for i in sheet['merits']] == ['Resources'] and sheet['merits'][0]['level'] == 1
    _buy(app, 'Resources', 3, 4, belongs_to='Retainer')
    assert _sheet_of(app)['backgrounds'][1]['level'] == 4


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
    assert b'Library was to belong to Haven #2, which is not on the sheet' in page.data
    with app.app_context():
        assert DbSpendRequest.query.one().status == 'Pending'


# ── Reversals ────────────────────────────────────────────────────────────────

def test_reversing_a_haven_takes_only_its_own_additions_and_asks_about_the_rest():
    app = _character({'backgrounds': [_item('Haven', 2), _item('Library')], 'merits': [], 'flaws': [_flaw('Haunted')]})
    _buy(app, 'Haven (Crypt)')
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


def test_reversing_a_retainer_takes_what_they_came_with_and_what_that_had():
    app = _character({'backgrounds': [_item('Haven', 1, uid='h2'), _item('Haven', 3)],
                      'merits': [_item('Library', belongs_to='h2')], 'flaws': []})
    _buy(app, 'Retainer')
    with app.app_context():
        draft = CharacterDraft.query.one()
        sheet = json.loads(draft.character_data)
        bo.set_owner(sheet['backgrounds'][0], next(o for o in bo.owners(sheet) if o.kind == 'Retainer'))
        draft.character_data = json.dumps(sheet)
        db.session.commit()
    text = _text(_reverse(app, 1))
    assert 'Haven 1 removed (belongs to Retainer)' in text and 'Library 1 removed (belongs to Haven #1)' in text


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
    assert bo.link_of(sheet['merits'][0], sheet).owner.level == 2


def test_a_reversal_finds_its_own_library_when_the_numbers_shift():
    app = _character(_three_havens())
    _buy(app, 'Library', belongs_to='Haven #2')
    _buy(app, 'Library', belongs_to='Haven #3')
    _edit(app, lambda sheet: sheet['backgrounds'].pop(0))
    _reverse(app, 1)
    sheet = _sheet_of(app)
    assert [bo.link_of(i, sheet).owner.level for i in sheet['merits']] == [3]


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
    _buy(app, 'Haven (Crypt)')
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


def test_the_characters_own_resources_survive_reversing_a_gone_retainers():
    app = _character({'backgrounds': [_item('Retainer')], 'merits': [], 'flaws': []})
    _buy(app, 'Resources')
    _buy(app, 'Resources', belongs_to='Retainer')
    _edit(app, lambda sheet: _gone(sheet, ('merits', 1), ('backgrounds', 0)))
    _reverse(app, 2)
    assert [i['name'] for i in _sheet_of(app)['merits']] == ['Resources']


@pytest.mark.parametrize('sheet, trait, owner, label', [
    ({'backgrounds': [_item('Haven')]}, 'Library', '', 'Library 1 (on Haven)'),
    (_two_havens(), 'Library', 'Haven #2', 'Library 1 (which Haven? not recorded)'),
    ({'backgrounds': [_item('Retainer')]}, 'Resources', 'Retainer', 'Resources 1'),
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


def test_the_characters_own_resources_are_not_taken_for_the_ones_the_creator_asked_about():
    app = _character({'backgrounds': [_item('Retainer', 2), _item('Resources', 3)], 'merits': [], 'flaws': [],
                      'background_owners': {'Resources': 'Retainer'}})
    _buy(app, 'Resources')
    _buy(app, 'Resources', 1, 2)
    sheet = _sheet_of(app)
    assert (sheet['merits'][0]['level'], bo.owner_note(sheet['merits'][0], sheet)) == (2, '')


def test_raising_a_haven_the_predator_type_gave_keeps_what_is_on_it():
    app = _character({'backgrounds': [], 'merits': [_item('Library')], 'flaws': [],
                      'predator_type_grants': [{'name': 'Haven', 'level': 1}]})
    _buy(app, 'Haven', 1, 2)
    assert _note(_sheet_of(app), 'Library') == 'on Haven'


def test_raising_a_haven_a_loresheet_gave_does_not_make_two(monkeypatch):
    monkeypatch.setattr(cc_admin, '_read_loresheet_catalog', cache(lambda: ([{
        'id': 't', 'name': 'T', 'status': 'allowed', 'dots': [
            {'dot': 1, 'name': 'One', 'effects': [{'kind': 'background', 'name': 'Haven', 'level': 1}]}]}], None)))
    app = _character({'backgrounds': [_item('Haven')], 'merits': [_item('Library')], 'flaws': [],
                      'loresheet_purchases': [{'loresheet_id': 't', 'dot': 1}]})
    _buy(app, 'Haven', 1, 2)
    sheet = _sheet_of(app)
    assert [o.label for o in bo.owners(sheet)] == ['Haven (2 dots)'] and _note(sheet, 'Library') == 'on Haven'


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
    _buy(app, 'Haven (Crypt)')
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


def test_staff_record_the_owners_and_it_is_logged(monkeypatch):
    app = _roster_app(_two_havens(merits=[_item('Library'), _item('Beautiful', 2)], flaws=[_flaw('Creepy')]), monkeypatch)
    page, mark = _form(app)
    assert page.count('Which Haven?') == 2 and 'Beautiful' not in page.split('belongs-to-card')[1].split('</form>')[0]
    # Entries are counted backgrounds, merits, flaws; owners by their place too.
    done = _staff(app).post(f'/roster/{NAME}/belongs-to', data={'sheet': mark, 'owner-2': '1', 'owner-4': '0'})
    assert done.status_code == 302
    sheet = _sheet_of(app)
    assert (_note(sheet, 'Library'), _note(sheet, 'Creepy')) == ('on Haven #2', 'on Haven #1')
    with app.app_context():
        assert DbAuditLog.query.filter_by(action_type='staff_sheet_belongs_to').one().details == (
            'Staff set what belongs to what: Library (1 dot): Not recorded -> Haven #2 (1 dot); '
            'Creepy (1 dot) (flaw): Not recorded -> Haven #1 (2 dots)')


def test_the_staff_form_refuses_an_old_page_an_unknown_choice_and_a_circle(monkeypatch):
    app = _roster_app({'backgrounds': [_item('Mawla', 2), _item('Retainer')], 'merits': [], 'flaws': []}, monkeypatch)
    before, (_page, mark) = _sheet_of(app), _form(app)
    for data in ({'sheet': 'old', 'owner-0': '1'}, {'sheet': mark, 'owner-0': '7'}, {'sheet': mark, 'owner-0': '0'},
                 {'sheet': mark, 'owner-0': '1', 'owner-1': '0'}, {'sheet': mark}):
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

def test_the_sheet_pages_list_backgrounds_and_what_they_came_with():
    from tests.test_cc_merit_detail import _approved_sheet_pages
    sheet = {'clan': 'Toreador', 'backgrounds': [_item('Retainer'), _item('Resources', 2, belongs_to='Retainer')],
             'merits': [_item('Beautiful', 2)], 'flaws': []}
    for body in _approved_sheet_pages(sheet):
        assert 'Beautiful' in body and re.search(r'Resources<small[^>]*>with Retainer</small>', body)


def test_two_havens_that_read_the_same_say_which_is_which():
    sheet = {'backgrounds': [{'name': 'Haven', 'level': 2}, {'name': 'Haven', 'level': 1},
                             {'name': 'Mawla', 'level': 1}],
             'merits': [{'name': 'Library', 'level': 1}]}
    held = bo.owners(sheet)
    bo.set_owner(sheet['merits'][0], held[1])
    bo.set_owner(sheet['backgrounds'][1], held[2])
    assert [bo.owner_note(i, sheet) for i in sheet['backgrounds']] == ['#1', '#2, with Mawla', '']
    assert bo.owner_note(sheet['merits'][0], sheet) == 'on Haven #2'
    assert [r['label'] for r in bo.owner_rows(sheet)] == [
        'Haven #1 (2 dots)', 'Haven #2 (1 dot)', 'Library (1 dot)']
