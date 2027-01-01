"""Turning a wish list item into a spend request asks for what the spend form would: a
nickname, whose it is, or Mystic of the Void's powers."""
import json

import pytest

from app.db import DbSpendRequest, DbWishListItem, db
from tests.test_background_owners import _item, _roster_app
from tests.test_spend_approval_atomic import NAME, _player
from tests.test_spend_reversal_plan import ADVANTAGE

LOFT, CRYPT = _item('Haven', 2, nickname='Loft', uid='a1b2c3d4'), _item('Haven', 1, nickname='Crypt', uid='b1b2c3d4')


def _wishing(monkeypatch, trait, *havens, category=ADVANTAGE):
    app = _roster_app({'clan': 'Toreador', 'skills': {}, 'skill_specialties': {}, 'backgrounds': list(havens),
                       'merits': [], 'flaws': []}, monkeypatch)
    with app.app_context():
        db.session.add(DbWishListItem(character_name=NAME, spend_category=category, trait_name=trait, current_dots=0,
                                      new_dots=1, xp_cost=3, justification='planned'))
        db.session.commit()
    return app, _player(app)


def _stored(app):
    with app.app_context():
        return [(s.trait_name, s.power_name.split(' [')[0]) for s in DbSpendRequest.query], DbWishListItem.query.count()


@pytest.mark.parametrize('trait, havens', [('Haven', ()), ('Library', (LOFT, CRYPT)), ('Mystic of the Void', ())])
def test_an_item_that_needs_an_answer_opens_the_form_filled_in(trait, havens, monkeypatch):
    app, player = _wishing(monkeypatch, trait, *havens)
    res = player.post(f'/player/{NAME}/wishlist/1/spend')
    assert res.headers['Location'].endswith('?wish=1#spend-form') and _stored(app) == ([], 1)
    page = player.get(f'/player/{NAME}?wish=1').get_data(as_text=True)
    assert 'name="wish" value="1"' in page and json.dumps(trait) in page.split('const WISH = ')[1].split(';')[0]


def test_submitting_it_takes_the_item_off_the_list(monkeypatch):
    app, player = _wishing(monkeypatch, 'Haven')
    asked = {'spend_category': ADVANTAGE, 'trait_name': 'Haven', 'current_dots': 0, 'new_dots': 1, 'justification': 'x', 'wish': '1'}
    player.post(f'/player/{NAME}/spend', data=asked)
    assert _stored(app) == ([], 1)          # no nickname: refused, still listed
    player.post(f'/player/{NAME}/spend', data={**asked, 'nickname': 'Loft'})
    spends, left = _stored(app)
    assert left == 0 and len(spends) == 1 and 'Loft' in spends[0][1]


@pytest.mark.parametrize('trait, havens, says', [('Bloodhound', (), ''), ('Library', (LOFT,), 'Haven (Loft)')])
def test_any_other_item_is_requested_at_once(trait, havens, says, monkeypatch):
    app, player = _wishing(monkeypatch, trait, *havens)
    player.post(f'/player/{NAME}/wishlist/1/spend')
    (stored, power), = _stored(app)[0]
    assert stored == trait and says in power and _stored(app)[1] == 0


def test_another_request_leaves_the_list_alone(monkeypatch):
    app, player = _wishing(monkeypatch, 'Haven')
    for wish in ('1', '99', 'x'):
        player.post(f'/player/{NAME}/spend', data={'spend_category': ADVANTAGE, 'trait_name': 'Bloodhound', 'current_dots': 0,
                                                   'new_dots': 1, 'justification': 'x', 'wish': wish})
    assert _stored(app)[1] == 1
