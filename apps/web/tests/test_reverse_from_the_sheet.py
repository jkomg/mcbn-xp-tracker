"""Reverse is offered on the sheet and in XP Audit as well as in Spend History, and is the
same reversal from each (issue #589's follow-up)."""
import re

import pytest

from app.db import DbSpendRequest, db
from tests.test_background_owners import _item, _roster_app
from tests.test_spend_approval_atomic import (  # noqa: F401  (fixtures)
    NAME, _catalogue, _player, _staff, _state,
)
from tests.test_spend_reversal_plan import ADVANTAGE, _spend

SHEET = {'skills': {'firearms': 2}, 'skill_specialties': {}, 'backgrounds': [], 'flaws': [],
         'merits': [_item('Beautiful', 2)]}


@pytest.fixture
def app(monkeypatch):
    app = _roster_app(SHEET, monkeypatch)
    _spend(app, 'Skill', 'Firearms', 1, 2, cost=6)
    return app


def _get(app, path):
    return _staff(app).get(path).get_data(as_text=True)


def test_edit_sheet_lists_approved_purchases_only_newest_first(app):
    _spend(app, ADVANTAGE, 'Beautiful', 0, 2, cost=6)
    with app.app_context():
        db.session.add(DbSpendRequest(character_name=NAME, trait_name='Brawl', spend_category='Skill', status='Pending',
                                      current_dots=0, new_dots=1, xp_cost=3))
        db.session.add(DbSpendRequest(character_name='Someone Else', trait_name='Melee', spend_category='Skill',
                                      status='Approved', current_dots=0, new_dots=1, xp_cost=3))
        db.session.commit()
    panel = _get(app, f'/roster/{NAME}/edit-sheet').split('data-testid="reverse-panel"')[1].split('<script>')[0]
    assert re.findall(r'<summary>(\S+) ', panel) == ['Beautiful', 'Firearms']
    assert "Dots from character creation aren't listed, even ones bought with Starting XP" in panel


def test_the_sheet_says_when_there_is_nothing_to_reverse(monkeypatch):
    page = _get(_roster_app(SHEET, monkeypatch), f'/roster/{NAME}/edit-sheet')
    assert 'no approved XP purchases to reverse' in page


def test_the_roster_page_leads_to_it(app):
    assert 'edit-sheet#reverse-a-purchase' in _get(app, f'/roster/{NAME}')


@pytest.mark.parametrize('back, where', [
    ('sheet', '/roster/Iron%20Ivan/edit-sheet'), ('audit', '/roster/Iron%20Ivan/xp-audit'),
    ('', '/spends/history'), ('//evil.example', '/spends/history')])
def test_it_is_the_same_reversal_and_returns_to_where_it_began(back, where, app):
    res = _staff(app).post('/spends/1/reverse', data={'notes': 'oops', 'back': back})
    assert res.status_code == 302 and res.headers['Location'] == where
    after = _state(app)
    assert after['statuses'] == ['Pending'] and after['xp_spent'] == 0 and '"firearms": 1' in after['sheet']


@pytest.mark.parametrize('path, back', [('edit-sheet', 'sheet'), ('xp-audit', 'audit')])
def test_each_page_posts_to_it(path, back, app):
    page = _get(app, f'/roster/{NAME}/{path}')
    form = re.search(r'<form method="POST" action="/spends/1/reverse".*?</form>', page, re.S).group(0)
    assert f'name="back" value="{back}"' in form


def test_the_confirm_page_remembers_where_it_began(app):
    _spend(app, 'Skill', 'Firearms', 2, 3)      # not on the sheet: asks first
    page = _staff(app).post('/spends/2/reverse', data={'notes': 'n', 'back': 'sheet'}).get_data(as_text=True)
    assert 'id="reverse-confirm"' in page and page.count('name="back" value="sheet"') == page.count('action="/spends/2/reverse"')
    assert page.count('href="/roster/Iron%20Ivan/edit-sheet"') == 2


def test_a_player_cannot_reverse(app):
    before = _state(app)
    _player(app).post('/spends/1/reverse', data={'back': 'sheet'})
    assert _state(app) == before
