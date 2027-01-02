"""The player's sheet and spend form read a sheet as the character creator stores it.

The creator keeps backgrounds and Ceremonies in lists of their own, predator type grants in
a third, and spells multi-word skills with a space; an imported sheet does none of that.
"""
import json
import re
import shutil
import subprocess

import pytest

from app.character_sheet import _generate_stats_markdown, sheet_advantages
from tests.test_spend_approval_atomic import NAME, _app, _approve, _player, _seed, _state

_POWER = {'summary': '', 'rouseChecks': 0}
SHEET = {
    'clan': 'Tremere', 'humanity': 7, 'bloodPotency': 1, 'willpower': 5,
    'skills': {'animal ken': 3, 'brawl': 1},
    'backgrounds': [{'name': 'Haven', 'level': 2, 'type': 'merit'}],
    'merits': [{'name': 'Bloodhound', 'level': 1, 'type': 'merit'}],
    'flaws': [{'name': 'Adversary', 'level': 1, 'type': 'flaw'}],
    'predatorType': {'name': 'Sandman', 'pickedMeritsAndFlaws': [
        {'name': 'Contacts', 'level': 3, 'type': 'merit'}, {'name': 'Haven', 'level': 1, 'type': 'merit'}]},
    'predator_type_grants': [{'name': 'Resources', 'level': 1, 'type': 'merit', 'background': True}],
    'rituals': [{'name': 'Blood Walk', 'level': 1, 'discipline': 'blood sorcery'}],
    'ceremonies': [{'name': 'Summon Spirit', 'level': 1}],
    'disciplines': [
        {'name': 'Corrosive Vitae', 'discipline': 'blood sorcery', 'level': 1, **_POWER},
        {'name': 'A Taste for Blood', 'discipline': 'blood sorcery', 'level': 1, **_POWER},
        {'name': 'Mesmerize', 'discipline': 'dominate', 'level': 3, **_POWER},
    ],
}


def _page(path='', sheet=SHEET):
    app = _app()
    _seed(app, sheet)
    resp = _player(app).get(f'/player/{NAME}{path}')
    assert resp.status_code == 200
    return resp.get_data(as_text=True)


def _dots(page, label):
    row = re.search(rf'sheet-trait-name">{label}</span>(.*?)</div>', page, re.S)
    return row and row.group(1).count('dot-pip filled')


@pytest.mark.parametrize('path', ['', '/sheet'])
def test_both_sheet_views_show_what_creation_stored(path):
    page = _page(path)
    assert _dots(page, 'Animal Ken') == 3
    assert _dots(page, 'Haven') == 2
    assert _dots(page, 'Resources') == 1, 'given by the predator type'
    assert _dots(page, 'Bloodhound') == 1
    assert _dots(page, 'Adversary') == 1
    assert 'Ceremonies' in page and 'Summon Spirit' in page and 'Blood Walk' in page


@pytest.mark.parametrize('path', ['', '/sheet'])
def test_an_imported_sheet_still_reads_the_same(path):
    page = _page(path, {**SHEET, 'skills': {'animal_ken': 2, 'animal ken': 4}})
    assert _dots(page, 'Animal Ken') == 2, 'the underscore spelling wins, as for a spend'


def test_a_damaged_list_is_skipped_not_an_error():
    merits, flaws = sheet_advantages({'backgrounds': 7, 'merits': ['x', {'name': 'Linguistics'}], 'flaws': None})
    assert (merits, flaws) == ([{'name': 'Linguistics', 'level': 0}], [])


@pytest.mark.parametrize('path', ['', '/sheet'])
def test_an_odd_level_or_a_missing_name_does_not_break_the_page_or_the_wiki(path):
    odd = {**SHEET, 'backgrounds': [{'name': 'Haven', 'level': '2'}, {'name': 'Mask', 'level': None}],
           'ceremonies': [{'level': 1}, {'name': 'Summon Spirit', 'level': '2'}, {'name': 'Awaken'}]}
    page = _page(path, odd)
    assert _dots(page, 'Haven') == 2 and _dots(page, 'Mask') == 0
    assert 'Awaken' in page
    assert '**Ceremonies**\nAwaken (L0), ? (L1), Summon Spirit (L2)' in _generate_stats_markdown(odd)


def test_wiki_stats_list_ceremonies():
    assert '**Ceremonies**\nSummon Spirit (L1)' in _generate_stats_markdown(SHEET)


@pytest.mark.skipif(shutil.which('node') is None, reason='needs node')
def test_the_spend_form_reads_current_dots_off_a_creator_sheet():
    page = _page()
    code = (page[page.index('const SHEET_DATA ='):page.index('// One more than the current dots')]
            + "const SUBCATEGORY_ADVANTAGES = {'status': 'Faction / Group'};")
    asked = [('Skill', 'Animal Ken'), ('Discipline (In-Clan)', 'Blood Sorcery'),
             ('Discipline (In-Clan)', 'Dominate'), ('Humanity', 'Humanity'),
             ('Blood Potency', 'Blood Potency'), ('Advantage (Merit/Background)', 'Haven'),
             ('Advantage (Merit/Background)', 'Resources'),
             ('Advantage (Merit/Background)', 'Contacts'), ('Advantage (Merit/Background)', 'Adversary'),
             ('Ghoul Discipline', 'Dominate'), ('Discipline (In-Clan)', 'Auspex')]
    probe = f"{code}\nconsole.log(JSON.stringify({json.dumps(asked)}.map(([c, t]) => lookupCurrentDots(c, t, ''))));"
    out = subprocess.run(['node', '-e', probe], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == [3, 2, 3, 7, 1, 2, 1, 3, None, None, None]


def test_resources_without_a_sheet_goes_back_to_the_sheet_page():
    app = _app()
    _seed(app, draft=False)
    player = _player(app)
    resp = player.get(f'/player/{NAME}/resources')
    assert resp.status_code == 302 and resp.headers['Location'].endswith('/sheet')
    assert 'Current resources</a>' not in player.get(f'/player/{NAME}/sheet').get_data(as_text=True)


@pytest.mark.parametrize('current, status, level', [(3, 'Approved', 4), (1, 'Pending', 1)])
def test_approval_agrees_with_the_form_when_a_predator_pick_is_above_the_sheets_own_entry(current, status, level):
    app = _app()
    _seed(app, {**SHEET, 'backgrounds': [{'name': 'Contacts', 'level': 1, 'type': 'merit'}]})
    _player(app).post(f'/player/{NAME}/spend', data={
        'spend_category': 'Advantage (Merit/Background)', 'trait_name': 'Contacts',
        'current_dots': current, 'new_dots': current + 1, 'justification': 'Favours'})
    _approve(app)
    state = _state(app)
    assert state['statuses'] == [status]
    assert json.loads(state['sheet'])['backgrounds'][0]['level'] == level
