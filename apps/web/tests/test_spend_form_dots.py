"""The spend form asks nothing twice: a Discipline's category says whether it is in-clan, and
New Dots starts one above what the sheet holds."""
import pytest

from app.db import DbSpendRequest, DbWishListItem
from tests.test_background_owners import _roster_app
from tests.test_spend_approval_atomic import NAME, _player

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
