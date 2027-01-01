"""Mystic of the Void bought with XP is held to the creation rules: one power at one dot, three
at two for Hecata and Lasombra, none already known or above the character's Oblivion dots."""
import json
import re

import pytest

from app.db import DbSpendRequest
from app.mystic_spend import mystic_form_data, mystic_spend_problem, typed_rating
from tests.test_background_owners import _roster_app
from tests.test_spend_approval_atomic import (  # noqa: F401  (fixtures)
    NAME, _catalogue, _player, _staff, _state,
)
from tests.test_spend_reversal_plan import ADVANTAGE, _spend

MERIT = 'Mystic of the Void'
THREE = ['Ashes to Ashes', 'The Binding Fetter', 'Arms of Ahriman']


def _sheet(clan='Lasombra', merits=(), known=('Shadow Cloak', 'Shadow Cast')):
    return {'clan': clan, 'skills': {}, 'skill_specialties': {}, 'backgrounds': [], 'flaws': [], 'merits': list(merits),
            'disciplines': [{'name': n, 'discipline': 'oblivion', 'level': i + 1} for i, n in enumerate(known)]}


def _held(level, powers):
    return {'name': MERIT, 'level': level, 'type': 'merit', 'summary': '', 'excludes': [], 'powers': powers}


def _merits(app):
    return json.loads(_state(app)['sheet'])['merits']


def _ask(app, powers, trait=MERIT, current=0, new=1):
    page = _player(app).post(f'/player/{NAME}/spend', follow_redirects=True, data={
        'spend_category': ADVANTAGE, 'trait_name': trait, 'current_dots': current, 'new_dots': new,
        'justification': 'studied', 'mystic_power': powers}).get_data(as_text=True)
    with app.app_context():
        return page, [(r.trait_name, r.power_name) for r in DbSpendRequest.query.filter_by(status='Pending')]


@pytest.mark.parametrize('typed, said', [
    ('Mystic of the Void', (True, None)), ('mystic of the void 2', (True, 2)), ('Mystic of the Void (1)', (True, 1)),
    ('Mystic of the Void ••', (True, 2)), ('Mystic of the Void 3', (False, None)), ('Mystic', (False, None)), (None, (False, None))])
def test_the_names_it_goes_by(typed, said):
    assert typed_rating(typed) == said


@pytest.mark.parametrize('sheet, powers, new, says', [
    (_sheet(), '', 1, 'needs exactly 1 Oblivion power chosen'),
    (_sheet(), 'Arms of Ahriman', 2, 'needs exactly 3'),
    (_sheet('Tremere'), ', '.join(THREE), 2, 'Hecata and Lasombra only'),
    (_sheet(), 'Shadow Cast', 1, 'already know Shadow Cast'),
    (_sheet(), 'Shadow Step', 1, 'is level 5, and you have 2 dots'),
    (_sheet(), 'Arms of Ahriman, arms of ahriman, Ashes to Ashes', 2, 'more than once'),
    (_sheet(), 'Celerity', 1, 'is not an Oblivion power'),
    (_sheet(), 'Arms of Ahriman', 3, 'one or two dot merit'),
    (_sheet(merits=[_held(1, ['Ashes to Ashes'])]), 'Arms of Ahriman', 1, 'is 1 on the character sheet'),
    (None, 'Arms of Ahriman', 2, 'needs exactly 3')])
def test_what_is_refused(sheet, powers, new, says):
    assert says in mystic_spend_problem(sheet, MERIT, powers, 0, new)


@pytest.mark.parametrize('sheet, powers, new', [
    (_sheet('Tremere'), 'arms of  ahriman', 1), (_sheet('Hecata'), ', '.join(THREE), 2), (_sheet(known=()), '', 1),
    (None, 'Arms of Ahriman', 1)])
def test_what_is_allowed(sheet, powers, new):
    assert mystic_spend_problem(sheet, MERIT, powers, 0, new) == ''


def test_the_form_offers_what_can_be_chosen():
    offered = mystic_form_data(_sheet('Tremere'))
    names = [name for name, _level in offered['powers']]
    assert offered['two'] is False and 'Arms of Ahriman' in names and 'Shadow Cast' not in names and 'Shadow Step' not in names
    assert mystic_form_data(_sheet())['two'] is True


def test_bought_approved_raised_and_reversed(monkeypatch):
    app = _roster_app(_sheet(), monkeypatch)
    _spend(app, 'Claim', 'x', 0, 0, cost=0)
    page, pending = _ask(app, ['Arms of Ahriman'], trait='Mystic of the Void 1')
    assert pending == [(MERIT, 'Arms of Ahriman')], page
    staff = _staff(app)
    review = staff.get('/spends/2').get_data(as_text=True)
    assert re.search(r'Powers chosen:</strong>\s*Arms of Ahriman', review)
    staff.post('/spends/2/approve', data={'verified_cost': 3, 'restrictions_checked': '1'})
    assert [(m['name'], m['level'], m['powers']) for m in _merits(app)] == [(MERIT, 1, ['Arms of Ahriman'])]

    _page, pending = _ask(app, THREE, trait='Mystic of the Void 2', current=1, new=2)
    assert pending == [(MERIT, ', '.join(THREE))]
    staff.post('/spends/3/approve', data={'verified_cost': 3, 'restrictions_checked': '1'})
    assert [(m['level'], m['powers']) for m in _merits(app)] == [(2, THREE)]      # 2 replaces 1

    staff.post('/spends/3/reverse', data={'notes': 'n'})
    merit, = _merits(app)
    assert (merit['level'], merit['powers']) == (1, ['Arms of Ahriman']) and 'powers_before' not in merit
    staff.post('/spends/2/reverse', data={'notes': 'n'})
    assert _merits(app) == []


def test_a_refused_request_is_not_stored(monkeypatch):
    page, pending = _ask(_roster_app(_sheet('Tremere'), monkeypatch), THREE, new=2)
    assert pending == [] and 'Hecata and Lasombra only' in page


@pytest.mark.parametrize('path, data', [('/spends/1/approve', {'verified_cost': 3, 'restrictions_checked': '1'}), ('/spends/bulk-approve', {'spend_ids': ['1']})])
def test_approval_checks_again(path, data, monkeypatch):
    app = _roster_app(_sheet(), monkeypatch)
    _ask(app, ['Arms of Ahriman'])
    sheet = _sheet(known=('Shadow Cloak', 'Arms of Ahriman'))       # learned meanwhile
    with app.app_context():
        from app.db import CharacterDraft, db
        CharacterDraft.query.one().character_data = json.dumps(sheet)
        db.session.commit()
    page = _staff(app).post(path, data=data, follow_redirects=True).get_data(as_text=True)
    assert 'already know Arms of Ahriman' in page and _merits(app) == [] and _state(app)['statuses'] == ['Pending']


def test_staff_are_told_what_to_look_at(monkeypatch):
    app = _roster_app(_sheet(known=()), monkeypatch)
    _ask(app, [])
    assert 'taken with no Oblivion dots' in _staff(app).get('/spends/1').get_data(as_text=True)


def test_the_dot_below_has_to_be_there_by_approval(monkeypatch):
    """Two dots are 6 XP: a request from a dot the character does not have may wait, not pass."""
    app = _roster_app(_sheet(), monkeypatch)
    _page, pending = _ask(app, THREE, current=1, new=2)
    assert len(pending) == 1
    page = _staff(app).post('/spends/1/approve', data={'verified_cost': 3, 'restrictions_checked': '1'},
                            follow_redirects=True).get_data(as_text=True)
    assert 'is 0 on the character sheet' in page and 'approve that one first' in page and _merits(app) == []


@pytest.mark.parametrize('level', ['x', [], {}, None])
def test_a_damaged_rating_is_no_error(level):
    assert 'on the character sheet' in mystic_spend_problem(_sheet(merits=[_held(level, [])]), MERIT, ', '.join(THREE), 1, 2, True)


def test_a_reversal_restores_the_powers_however_the_merit_is_capitalised(monkeypatch):
    held = {**_held(2, THREE), 'name': 'Mystic of the void', 'powers_before': ['Arms of Ahriman']}
    app = _roster_app(_sheet(merits=[held]), monkeypatch)
    _spend(app, ADVANTAGE, MERIT, 1, 2, power=', '.join(THREE))
    _staff(app).post('/spends/1/reverse', data={'notes': 'n'})
    merit, = _merits(app)
    assert (merit['level'], merit['powers']) == (1, ['Arms of Ahriman'])


def test_the_form_says_when_no_power_is_left():
    every = [name for name, _level in mystic_form_data(None)['powers']]
    assert mystic_form_data(_sheet(known=every))['none_left'] is True
    assert mystic_form_data(_sheet(known=()))['none_left'] is False and mystic_form_data(_sheet())['none_left'] is False
