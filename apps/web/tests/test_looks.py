"""Stunning bought with XP takes Beautiful's place for the 2 dots between them, 6 XP."""
import json

import pytest

from app.cc_xp import purchase_rows
from app.character_sheet import _with_predator_entries, plan_sheet_reversal
from app.db import DbSpendRequest, DbWishListItem, db
from app.looks import request_problem
from tests.test_background_owners import _roster_app
from tests.test_spend_approval_atomic import (  # noqa: F401  (fixtures)
    NAME, _catalogue, _player, _staff, _state,
)
from tests.test_spend_reversal_atomic import _confirm
from tests.test_spend_reversal_plan import ADVANTAGE, _choose, _spend

SIREN = [{'name': 'Beautiful', 'level': 2, 'type': 'merit', 'background': False}]


def _look(name, level, **more):
    return {'name': name, 'level': level, 'type': 'merit', 'summary': 's', 'excludes': [], **more}


def _sheet(*merits, **more):
    return {'clan': 'Toreador', 'skills': {}, 'skill_specialties': {}, 'backgrounds': [], 'flaws': [],
            'merits': list(merits), 'disciplines': [], **more}


def _merits(app):
    return [(m['name'], m['level']) for m in json.loads(_state(app)['sheet'])['merits']]


def _ask(app, trait, current, new, category=ADVANTAGE):
    page = _player(app).post(f'/player/{NAME}/spend', follow_redirects=True, data={
        'spend_category': category, 'trait_name': trait, 'current_dots': current, 'new_dots': new,
        'justification': 'x'}).get_data(as_text=True)
    with app.app_context():
        return page, [(r.trait_name, r.current_dots, r.new_dots, r.xp_cost)
                      for r in DbSpendRequest.query.filter_by(status='Pending')]


def _approve(app, number, cost):
    return _staff(app).post(f'/spends/{number}/approve', data={'verified_cost': cost}, follow_redirects=True).get_data(as_text=True)


def test_stunning_replaces_beautiful_for_six_xp_and_a_reversal_gives_it_back(monkeypatch):
    app = _roster_app(_sheet(_look('Beautiful', 2, uid='b'), _look('Linguistics', 1)), monkeypatch)
    _spend(app, 'Claim', 'x', 0, 0, cost=0)
    page, pending = _ask(app, 'stunning', 2, 4)
    assert pending == [('stunning', 2, 4, 6)], page
    _approve(app, 2, 6)
    assert _merits(app) == [('Stunning', 4), ('Linguistics', 1)]
    assert json.loads(_state(app)['sheet'])['merits'][0]['excludes'] == ['Beautiful', 'Ugly', 'Repulsive']
    _staff(app).post('/spends/2/reverse', data={'notes': 'n'})
    assert _merits(app) == [('Beautiful', 2), ('Linguistics', 1)]
    assert json.loads(_state(app)['sheet'])['merits'][0] == {
        **_look('Beautiful', 2, uid='b'), 'summary': '+1 die in Social rolls', 'excludes': ['Stunning', 'Ugly', 'Repulsive']}


def test_a_sirens_beautiful_counts_and_comes_back_by_itself(monkeypatch):
    app = _roster_app(_sheet(predator_type_grants=SIREN), monkeypatch)
    _spend(app, 'Claim', 'x', 0, 0, cost=0)
    assert _ask(app, 'Stunning', 2, 4)[1] == [('Stunning', 2, 4, 6)]
    _approve(app, 2, 6)
    sheet = json.loads(_state(app)['sheet'])
    assert [m['name'] for m in _with_predator_entries(sheet, sheet['merits'], [])[0]] == ['Stunning']
    _staff(app).post('/spends/2/reverse', data={'notes': 'n'})
    sheet = json.loads(_state(app)['sheet'])
    assert sheet['merits'] == [] and [m['name'] for m in _with_predator_entries(sheet, [], [])[0]] == ['Beautiful']


def test_reversing_the_beautiful_under_a_stunning_takes_two_dots_not_four(monkeypatch):
    app = _roster_app(_sheet(_look('Stunning', 4)), monkeypatch)
    _spend(app, ADVANTAGE, 'Beautiful', 0, 2)
    page = _staff(app).post('/spends/1/reverse', data={'notes': 'n'}, follow_redirects=True).get_data(as_text=True)
    assert _merits(app) == [('Stunning', 4)]          # staff are asked first
    assert 'Stunning 4 to 2' in page


def test_reversing_both_out_of_order_leaves_no_free_beautiful(monkeypatch):
    app = _roster_app(_sheet(_look('Stunning', 4)), monkeypatch)
    _spend(app, ADVANTAGE, 'Beautiful', 0, 2, cost=6)
    _spend(app, ADVANTAGE, 'Stunning', 2, 4, cost=6)
    page = _staff(app).post('/spends/1/reverse', data={'notes': 'n'})
    assert b'Stunning 2 to 4 was bought later with XP' in page.data
    _confirm(app, page, 1, acknowledge='yes')
    assert _merits(app) == [('Beautiful', 2)]
    page = _choose(app, 'lower', 2)
    assert b'Beautiful 2 to 0' in page.data
    _confirm(app, page, 2, entry='lower', acknowledge='yes')
    assert _merits(app) == [] and _state(app)['statuses'] == ['Pending', 'Pending']


@pytest.mark.parametrize('flip', [False, True])
@pytest.mark.parametrize('trait, current, new, left, says', [
    ('Stunning', 0, 4, 'Beautiful', 'Stunning 4 to 0'), ('Stunning', 2, 4, 'Beautiful', 'Stunning 4 to 2'),
    ('Beautiful', 0, 2, 'Stunning', 'Beautiful 2 to 0')])
def test_an_older_sheet_holding_both_loses_only_the_one_reversed(trait, current, new, left, says, flip, monkeypatch):
    both = [_look('Beautiful', 2), _look('Stunning', 4)]
    app = _roster_app(_sheet(*(both[::-1] if flip else both)), monkeypatch)
    _spend(app, ADVANTAGE, trait, current, new)
    with app.app_context():
        assert plan_sheet_reversal(DbSpendRequest.query.one()).change == says
    _staff(app).post('/spends/1/reverse', data={'notes': 'n'})
    assert [name for name, _level in _merits(app)] == [left]


@pytest.mark.parametrize('merits', [5, [5], [{'name': 5, 'level': 2}], None])
def test_a_damaged_sheet_is_no_error(merits, monkeypatch):
    app = _roster_app({**_sheet(), 'merits': merits}, monkeypatch)
    _spend(app, ADVANTAGE, 'Stunning', 2, 4)
    assert _staff(app).post('/spends/1/reverse', data={'notes': 'n'}).status_code < 500


@pytest.mark.parametrize('sheet, trait, current, new, says', [
    (_sheet(_look('Beautiful', 2)), 'Stunning', 0, 4, 'Current Dots is 2, not 0'),
    (_sheet(), 'Stunning', 2, 4, 'no Beautiful to raise'),
    (_sheet(), 'Beautiful', 1, 2, 'Current Dots is 0, not 1'),
    (_sheet(_look('Beautiful', 2)), 'Stunning', 2, 3, 'Stunning is 4 dots, and this request says 3'),
    (_sheet(_look('Beautiful', 2)), 'Beautiful', 2, 4, 'ask for Stunning'),
    (_sheet(_look('Stunning', 4)), 'Beautiful', 0, 2, 'takes the place of Beautiful'),
    (_sheet(_look('Stunning', 4)), 'Stunning', 4, 4, 'already has Stunning'),
    (_sheet(predator_type_grants=SIREN), 'Beautiful', 0, 2, 'already has Beautiful'),
    (_sheet(predator_type_grants=SIREN, lost_grants=['predator:beautiful']), 'Stunning', 2, 4, 'no Beautiful'),
    (None, 'Stunning', 2, 3, 'is 4 dots')])
def test_what_is_refused(sheet, trait, current, new, says, app_context):
    assert says in request_problem(sheet, trait, current, new)


@pytest.mark.parametrize('sheet, trait, current, new', [
    (_sheet(), 'Stunning', 0, 4), (_sheet(), 'Beautiful', 0, 2), (None, 'Stunning', 2, 4),
    (_sheet(predator_type_grants=SIREN, lost_grants=5), 'Stunning', 2, 4), (_sheet(), 'Resources', 1, 2)])
def test_what_is_allowed(sheet, trait, current, new, app_context):
    assert request_problem(sheet, trait, current, new) == ''


@pytest.fixture
def app_context(monkeypatch):
    with _roster_app(_sheet(), monkeypatch).app_context():
        yield


def test_approval_checks_again(monkeypatch):
    app = _roster_app(_sheet(), monkeypatch)
    _spend(app, ADVANTAGE, 'Stunning', 2, 4, cost=6)
    with app.app_context():
        DbSpendRequest.query.one().status = 'Pending'
        db.session.commit()
    assert 'no Beautiful to raise' in _approve(app, 1, 6) and _merits(app) == []


def test_the_form_refuses_a_loresheet_dot_already_held(monkeypatch):
    app = _roster_app(_sheet(loresheet_purchases=[{'loresheet_id': 'theo-bell', 'dot': 1}]), monkeypatch)
    page, pending = _ask(app, 'Theo Bell', 0, 1, 'Loresheet')
    assert pending == [] and 'already has' in page
    assert len(_ask(app, 'Theo Bell', 0, 2, 'Loresheet')[1]) == 1


def test_staff_review_knows_a_bought_beautiful_became_stunning():
    rows = purchase_rows(_sheet(_look('Stunning', 4), cc_xp_purchases=[
        {'kind': 'merit', 'name': 'Beautiful', 'dots': 2, 'from': 0}, {'kind': 'merit', 'name': 'Stunning', 'dots': 2, 'from': 2}]))
    assert [(r['cost'], r['mismatch']) for r in rows] == [(6, None), (6, None)]


def test_a_wish_for_stunning_opens_the_form_when_its_dots_are_off(monkeypatch):
    app = _roster_app(_sheet(_look('Beautiful', 2)), monkeypatch)
    with app.app_context():
        db.session.add(DbWishListItem(character_name=NAME, spend_category=ADVANTAGE, trait_name='Stunning', power_name='',
                                      current_dots=0, new_dots=1, xp_cost=3))
        db.session.commit()
    sent = _player(app).post(f'/player/{NAME}/wishlist/1/spend')
    assert 'wish=1' in sent.location
