"""What belongs together is listed together on the sheet (app/sheet_groups.py, issue #264)."""
from functools import cache
from types import SimpleNamespace

import pytest

from app import background_owners as bo
from app.blueprints import cc_admin
from app.sheet_groups import advantage_groups


def _item(name, level=1, **more):
    return {'name': name, 'level': level, 'type': 'merit', 'summary': '', 'excludes': [], **more}


def _flaw(name, level=1, **more):
    return _item(name, level, **{'type': 'flaw', **more})


def _shown(data, coterie=None):
    """Each section as its title and its rows, indented by how deep they are."""
    return {s['title']: ['  ' * r['depth'] + f'{r["label"]} {r["dots"]}' for r in s['rows']]
            for s in advantage_groups({'backgrounds': [], 'merits': [], 'flaws': [], **data}, coterie)}


@pytest.fixture
def sheets(monkeypatch):
    def dot(n, *effects):
        return {'dot': n, 'name': f'Dot {n}', 'effects': [dict(zip(('kind', 'name', 'level'), e)) for e in effects]}
    monkeypatch.setattr(cc_admin, '_read_loresheet_catalog', cache(lambda: ([{
        'id': 't', 'name': 'Theo Bell', 'status': 'allowed', 'dots': [
            dot(1, ('background', 'Status', 1)), dot(2, ('background', 'Haven', 2), ('merit', 'Library', 1)),
            dot(3, ('flaw', 'Enemy', 1))]}], None)))


def test_what_a_haven_has_is_under_it_and_not_in_alphabetical_order():
    assert _shown({
        'backgrounds': [_item('Status', 2), _item('Haven', 2, nickname='Loft', uid='h')],
        'merits': [_item('Beautiful', 2), _item('Library', 1, belongs_to='h')],
        'flaws': [_flaw('Creepy', belongs_to='h'), _flaw('Addiction')]}) == {
            'Merits & Backgrounds': ['Haven 2', '  Library 1', '  Creepy 1', 'Status 2', 'Beautiful 2'],
            'Flaws': ['Addiction 1']}


def test_what_a_loresheet_gives_is_directly_under_that_dot(sheets):
    shown = _shown({
        'backgrounds': [_item('Resources', 1, nickname='Shop')],
        'merits': [_item('Laboratory', 1, belongs_to='loresheet:t:2:haven')],
        'loresheet_purchases': [{'loresheet_id': 't', 'dot': n} for n in (2, 1, 3)]})
    assert shown['Merits & Backgrounds'] == ['Resources 1']
    assert [line.strip() for line in shown['Loresheets']][1:2] == ['Status 1']
    assert [len(line) - len(line.lstrip()) for line in shown['Loresheets']] == [0, 2, 0, 2, 4, 2, 0, 2]
    assert shown['Loresheets'][3:6] == ['  Haven (Theo Bell) 2', '    Laboratory 1', '  Library 1']


def test_a_lost_loresheet_grant_is_not_listed(sheets):
    shown = _shown({'loresheet_purchases': [{'loresheet_id': 't', 'dot': 1}], 'lost_grants': ['loresheet:t:1:status']})
    assert len(shown['Loresheets']) == 1


def test_contingent_advantages_are_under_what_grants_them(sheets):
    data = {'backgrounds': [], 'flaws': [], 'merits': [_item('Beautiful', 2), _item('Side Hustler', 2, uid='s')],
            'attached_backgrounds': [_item('Resources', 1, belongs_to='s'), _item('Contacts', 1, belongs_to='loresheet:t'),
                                     _item('Herd', 1)],
            'loresheet_purchases': [{'loresheet_id': 't', 'dot': 3}]}
    shown = _shown(data)
    assert shown['Merits & Backgrounds'] == ['Side Hustler 2', '  Resources 1', 'Beautiful 2']
    assert shown['Loresheets'][-1] == '  Contacts 1'
    assert shown['Contingent, source not recorded'] == ['Herd 1']
    assert [o.name for o in bo.sources(data)] == ['Beautiful', 'Side Hustler', 'Theo Bell']


def test_the_coteries_own_are_together_after_the_characters():
    def own(n, name, dots, kind):
        return SimpleNamespace(id=n, name=name, dots=dots, advantage_type=kind)
    coterie = SimpleNamespace(name='Accord', chasse=2, lien=1, portillon=0, advantages=[
        own(1, 'Bullies', 1, 'flaw'), own(2, 'Bolt Holes', 2, 'merit')])
    shown = _shown({'merits': [_item('Beautiful', 2)]}, coterie)
    assert list(shown) == ['Merits & Backgrounds', 'Coterie: Accord']
    assert shown['Coterie: Accord'] == ['Chasse 2', 'Lien 1', 'Portillon 0', 'Bolt Holes 2', 'Bullies 1']


@pytest.mark.parametrize('data', [None, [], 'x', {}, {'merits': 'x', 'backgrounds': [None, 7, {'name': []}], 'flaws': {}},
                                  {'loresheet_purchases': [7, {'loresheet_id': []}], 'merits': [{'name': 'A', 'level': 'x'}]}])
def test_odd_sheets_do_not_break_the_page(data):
    advantage_groups(data)
    bo.owner_form(data)


def test_every_entry_is_listed_exactly_once(sheets):
    data = {'backgrounds': [_item('Haven', 1, uid='h', nickname='Loft'), _item('Haven', 1, nickname='Crypt'),
                            _item('Allies: Reliability', 1, nickname='Capone', uid='a'), _item('Status', 1)],
            'merits': [_item('Library', 1), _item('Library', 1, belongs_to='h'), _item('Status', 1)],
            'flaws': [_flaw('Creepy', belongs_to='gone'), _flaw('Creepy', belongs_to='disassociated')],
            'attached_backgrounds': [_item('Herd', 2, belongs_to='a')],
            'loresheet_purchases': [{'loresheet_id': 't', 'dot': 1}]}
    rows = [r for s in advantage_groups(data) for r in s['rows']]
    assert sum(r['kind'] in ('entry', 'attached', 'pick') for r in rows) == len(list(bo.entries(data)))


def test_a_dot_bought_with_freebies_and_starting_xp_is_shown_once(monkeypatch):
    monkeypatch.setattr(cc_admin, '_read_loresheet_catalog', cache(lambda: ([{
        'id': 't', 'name': 'T', 'status': 'allowed', 'dots': [
            {'dot': 1, 'name': 'One', 'effects': [{'kind': 'background', 'name': 'Allies', 'level': 3}]},
            {'dot': 2, 'name': 'Two', 'effects': []}]}], None)))
    data = {'merits': [_item('T: One', 1, loresheet_id='t', loresheet_dot=1)],
            'loresheet_purchases': [{'loresheet_id': 't', 'dot': 1}, {'loresheet_id': 't', 'dot': 2}]}
    shown = _shown(data)['Loresheets']
    assert [sum(word in row for row in shown) for word in ('T: One', 'Allies', 'T: Two')] == [1, 1, 1]


def test_a_loresheets_merit_under_its_mask_is_not_listed_twice(monkeypatch):
    monkeypatch.setattr(cc_admin, '_read_loresheet_catalog', cache(lambda: ([{
        'id': 't', 'name': 'T', 'status': 'allowed', 'dots': [{'dot': 2, 'name': 'Two', 'effects': [
            {'kind': 'background', 'name': 'Mask', 'level': 1}, {'kind': 'merit', 'name': 'Zeroed', 'level': 1}]}]}], None)))
    dot = {'loresheet_id': 't', 'dot': 2}
    for purchases in ([dot], [dot, dot]):       # a dot stored twice is held once
        shown = _shown({'merits': [_item('Zeroed')], 'loresheet_purchases': purchases})
        assert shown == {'Loresheets': ['T: Two 2', '  Mask (T) 1', '    Zeroed 1']}
