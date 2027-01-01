"""The spend form asks nothing twice: a Discipline's category says whether it is in-clan, and
New Dots starts one above what the sheet holds."""
import re

import pytest

from app.db import DbSpendRequest, DbWishListItem
from tests.test_background_owners import _roster_app
from tests.test_spend_approval_atomic import NAME, _player, _staff

SHEET = {'clan': 'Toreador', 'skills': {'performance': 3}, 'skill_specialties': {}, 'backgrounds': [], 'merits': [], 'flaws': []}


@pytest.mark.parametrize('category, in_clan', [('Discipline (In-Clan)', True), ('Discipline (Out-of-Clan)', False)])
@pytest.mark.parametrize('route, model', [('spend', DbSpendRequest), ('wishlist/add', DbWishListItem)])
def test_the_category_says_whether_it_is_in_clan(route, model, category, in_clan, monkeypatch):
    app = _roster_app(SHEET, monkeypatch)
    _player(app).post(f'/player/{NAME}/{route}', data={
        'spend_category': category, 'trait_name': 'Presence', 'power_name': 'Awe', 'justification': 'j',
        'current_dots': '0', 'new_dots': '1', 'is_in_clan': '1'})       # an open page may still send the old tick
    with app.app_context():
        assert [row.is_in_clan for row in model.query] == [in_clan]


def test_the_page_has_no_in_clan_tick(monkeypatch):
    page = _player(_roster_app(SHEET, monkeypatch)).get(f'/player/{NAME}').get_data(as_text=True)
    assert 'name="is_in_clan"' not in page and 'raiseNewDots()' in page


def test_staff_see_the_specialties_chosen_at_creation_and_a_damaged_list_still_opens(monkeypatch):
    for listed, shown in (([{'skill': 'performance', 'name': 'Dance'}], True), ([{'skill': 'performance', 'name': 7}], False), (7, False)):
        sheet = {key: value for key, value in SHEET.items() if key != 'skill_specialties'} | {'skillSpecialties': listed}
        res = _staff(_roster_app(sheet, monkeypatch)).get(f'/roster/{NAME}/edit-sheet')
        page = res.get_data(as_text=True)
        assert res.status_code == 200 and ('No specialties on file' not in page) is shown
        assert ('<strong>Performance</strong>: Dance' in page) is shown


def test_the_roster_page_links_to_the_sheet(monkeypatch):
    page = _staff(_roster_app(SHEET, monkeypatch)).get(f'/roster/{NAME}').get_data(as_text=True)
    assert re.search(r'href="/player/[^"]+/sheet" class="dp-btn">[^<]*View Sheet', page)
