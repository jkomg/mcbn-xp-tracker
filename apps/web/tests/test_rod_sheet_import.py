"""Tests for _map_rod_to_cc's age_category mapping.

Regression: RoD sheet imports used to hardcode age_category to 'ancilla'
regardless of the character's actual roster age category.
"""

from app.blueprints.player import _map_rod_to_cc

_MINIMAL_ROD = {'name': 'Test Char', 'clan': 'Toreador', 'attributes': {}}


def test_uses_the_given_age_category():
    # Every category app.models.AGE_CATEGORIES actually contains (roster's
    # canonical list — includes 'elder'), plus 'ghoul' (a valid CC-approval
    # value not in AGE_CATEGORIES but reachable on DbCharacter.age_category).
    for age in ('mortal', 'fledgling', 'neonate', 'ancilla', 'elder', 'ghoul'):
        data = _map_rod_to_cc(_MINIMAL_ROD, age_category=age)
        assert data['age_category'] == age


def test_falls_back_to_ancilla_when_blank():
    data = _map_rod_to_cc(_MINIMAL_ROD, age_category='')
    assert data['age_category'] == 'ancilla'


def test_falls_back_to_ancilla_when_truly_unrecognized():
    data = _map_rod_to_cc(_MINIMAL_ROD, age_category='not-a-real-category')
    assert data['age_category'] == 'ancilla'


def test_default_parameter_is_ancilla_for_backward_compatibility():
    data = _map_rod_to_cc(_MINIMAL_ROD)
    assert data['age_category'] == 'ancilla'


# ── #596: a loresheet's rating is every dot up to it, not one dot ────────────
#
# A V5 loresheet is taken a dot at a time, and this app records one
# ``loresheet_purchases`` row per dot (creation and approved spends alike). The import used
# to record a rating-3 loresheet as the single row ``dot: 3``, so the repeat-purchase check
# (#590) did not know dots 1 and 2 were held and a player could pay for them again.

import json  # noqa: E402

import pytest  # noqa: E402


def _loresheets(*ratings, **kw):
    rod = dict(_MINIMAL_ROD, loresheets=[{'name': n, 'rating': r} for n, r in ratings])
    return _map_rod_to_cc(rod, **kw)['loresheet_purchases']


def test_an_imported_loresheet_holds_every_dot_up_to_its_rating():
    rows = _loresheets(('Stand-in a', 3), ('Stand-in b', 1))
    assert [(r['name'], r['dot']) for r in rows] == [
        ('Stand-in a', 1), ('Stand-in a', 2), ('Stand-in a', 3), ('Stand-in b', 1)]
    assert all(r['st_approved'] is False for r in rows)
    # 'Stand-in a' is in the test catalogue, so its rows carry the catalogue id (the ban and clan
    # checks read ids); the printed name stays beside it.
    assert [r['loresheet_id'] for r in rows] == ['a', 'a', 'a', 'b']


def test_a_loresheet_the_catalogue_lacks_is_kept_under_its_printed_name():
    rows = _loresheets(('Not In Catalogue', 2))
    assert [(r['loresheet_id'], r['name'], r['dot']) for r in rows] == [
        ('Not In Catalogue', 'Not In Catalogue', 1), ('Not In Catalogue', 'Not In Catalogue', 2)]


@pytest.mark.parametrize('name', [None, 5, ['x']])
def test_a_loresheet_name_that_is_not_text_is_kept_as_it_was(name):
    rod = dict(_MINIMAL_ROD, loresheets=[{'name': name, 'rating': 1}])
    assert _map_rod_to_cc(rod)['loresheet_purchases'][0]['loresheet_id'] == name


def test_the_staff_import_review_shows_each_imported_dot_escaped():
    from tests.test_ingrained_powers import NAME, _app, _player, _seed, _staff
    from app.db import CharacterDraft
    app = _app()
    _seed(app)
    rod = {'attributes': {'strength': 2}, 'loresheets': [
        {'name': 'Stand-in a', 'rating': 3}, {'name': '<script>alert(1)</script>', 'rating': 2}]}
    assert _player(app).post(f'/player/{NAME}/import-sheet',
                             data={'sheet_json': json.dumps(rod)}).status_code in (200, 302)
    with app.app_context():
        draft_id = CharacterDraft.query.filter_by(status='sheet_review').one().id
    page = _staff(app).get(f'/cc-admin/sheet-imports/{draft_id}').get_data(as_text=True)
    section = page[page.index('data-testid="import-loresheets"'):]
    section = section[:section.index('Flaws') if 'Flaws' in section else len(section)]
    assert section.count('Stand-in a') == 3
    assert [f'Dot {n}' for n in (1, 2, 3)] == [f'Dot {n}' for n in (1, 2, 3) if f'Dot {n}' in section]
    assert '<script>alert(1)</script>' not in page
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in page


@pytest.mark.parametrize('rating,dots', [(1, [1]), (5, [1, 2, 3, 4, 5]), (0, [1]), (None, [1]),
                                         ('3', [1, 2, 3]), (3.0, [1, 2, 3]), (-2, [1]),
                                         ('many', [1]), (True, [1]), (9, [1, 2, 3, 4, 5])])
def test_an_unusual_rating_is_read_as_the_import_always_read_a_missing_one(rating, dots):
    assert [r['dot'] for r in _loresheets(('Stand-in a', rating))] == dots


def test_a_loresheet_with_no_rating_is_one_dot_as_before():
    rod = dict(_MINIMAL_ROD, loresheets=[{'name': 'Stand-in a'}])
    assert [r['dot'] for r in _map_rod_to_cc(rod)['loresheet_purchases']] == [1]


def test_after_an_import_the_lower_dots_of_a_loresheet_are_refused_as_already_held():
    """Through the real routes: import, staff approve, then ask for dot 1 and dot 2."""
    from unittest import mock

    from app.db import CharacterDraft, DbSpendRequest, db
    from tests.approve_helpers import approve_post
    from tests.test_ingrained_powers import NAME, _app, _player, _seed, _staff

    app = _app()
    _seed(app)
    rod = {'attributes': {'strength': 2}, 'loresheets': [{'name': 'Stand-in a', 'rating': 3}]}
    assert _player(app).post(f'/player/{NAME}/import-sheet',
                             data={'sheet_json': json.dumps(rod)}).status_code in (200, 302)
    with app.app_context():
        draft_id = CharacterDraft.query.filter_by(status='sheet_review').one().id
    assert approve_post(_staff(app), f'/cc-admin/sheet-imports/{draft_id}/approve',
                        data={'ingrained_consent': '1'}).status_code == 302

    for dot, row_id in ((1, 1), (2, 2), (4, 3)):
        asked = {'spend_category': 'Loresheet', 'trait_name': 'Stand-in a', 'power_name': '',
                 'justification': 'More study', 'current_dots': '0', 'new_dots': str(dot)}
        if dot < 4:
            refused = _player(app).post(f'/player/{NAME}/spend', data=asked, follow_redirects=True)
            assert b'Spend request submitted' not in refused.data and b'already has dot' in refused.data
        # Approval refuses one sent before the import, too.
        with mock.patch('app.character_sheet.held_loresheet_dot', return_value=None):
            resp = _player(app).post(f'/player/{NAME}/spend', data=asked, follow_redirects=True)
        assert b'Spend request submitted' in resp.data
        text = _staff(app).post(f'/spends/{row_id}/approve',
                                data={'verified_cost': str(dot * 3)}, follow_redirects=True).data.decode()
        with app.app_context():
            status = db.session.get(DbSpendRequest, row_id).status
        if dot < 4:
            assert status == 'Pending' and 'already has' in text, f'dot {dot} is already held'
        else:
            assert status == 'Approved', 'a dot the import did not hold is still bought as usual'
