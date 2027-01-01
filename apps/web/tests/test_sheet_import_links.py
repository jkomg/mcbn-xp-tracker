"""A re-imported sheet keeps the nicknames, links and Mystic powers of the one it replaces,
where it is certain which entry is which."""
import json
import re

import pytest

from app.db import CharacterDraft, db
from app.sheet_import_links import carry_links, links_not_carried
from tests.test_background_owners import _flaw, _item, _note
from tests.test_sheet_import_approval import (  # noqa: F401  (fixture)
    _app, _approve_import, _db_service, _seed_approved, _seed_character, _seed_sheet_review, _staff_client,
)


def _living(**more):
    return {'backgrounds': [_item('Haven', 2, nickname='Loft', uid='a1'), _item('Haven', 1, nickname='Crypt', uid='b2')],
            'merits': [_item('Library', belongs_to='a1', coterie='donated')],
            'flaws': [_flaw('Creepy', belongs_to='b2')], **more}


def _import(*havens, merits=('Library',), flaws=('Creepy',)):
    return {'backgrounds': [_item('Haven', n) for n in havens], 'merits': [_item(m) for m in merits],
            'flaws': [_flaw(f) for f in flaws]}


def _names(sheet):
    return [(b['level'], b.get('nickname')) for b in sheet['backgrounds']]


@pytest.mark.parametrize('havens, names', [
    ((2, 1), [(2, 'Loft'), (1, 'Crypt')]), ((1, 2), [(1, 'Crypt'), (2, 'Loft')]),      # in any order
    ((3, 1), [(3, 'Loft'), (1, 'Crypt')])])                                            # one was raised
def test_nicknames_and_links_come_along(havens, names):
    sheet = _import(*havens)
    assert carry_links(json.dumps(_living()), sheet) == []
    assert _names(sheet) == names
    assert _note(sheet, 'Library') == 'on Haven (Loft), coterie asset, donated' and _note(sheet, 'Creepy') == 'on Haven (Crypt)'


def test_what_cannot_be_told_apart_is_reported_not_guessed():
    sheet = _import(2, 2)
    lost = carry_links(_living(), sheet)
    assert _names(sheet) == [(2, None), (2, None)]
    assert [re.match(r'\w+ \d', line)[0] for line in lost] == ['Haven 2', 'Haven 1', 'Library 1', 'Creepy 1']
    assert sheet['merits'][0]['coterie'] == 'donated'


def test_what_belonged_to_a_haven_the_import_lacks_does_not_pass_to_another():
    sheet = _import(2)
    assert [re.match(r'\w+ \d', line)[0] for line in carry_links(_living(), sheet)] == ['Haven 1', 'Creepy 1']
    assert _names(sheet) == [(2, 'Loft')] and 'Loft' not in _note(sheet, 'Creepy')


def test_what_a_predator_type_gave_is_found_again():
    living = {'backgrounds': [], 'merits': [_item('Library', belongs_to='predator:haven')], 'flaws': [],
              'predator_type_grants': [{'name': 'Haven', 'level': 1}]}
    sheet = {**_import(1, flaws=())}        # an export lists it like any other
    assert carry_links(living, sheet) == [] and _note(sheet, 'Library').startswith('on Haven')


def test_the_creators_answers_contingent_advantages_and_mystic_powers_come_along():
    living = {'backgrounds': [_item('Retainer', 2)], 'background_nicknames': {'Retainer': 'Bob'}, 'flaws': [],
              'merits': [_item('Mystic of the Void', 1, powers=['Arms of Ahriman'])],
              'attached_backgrounds': [_item('Haven', 1, belongs_to='r1')]}
    living['backgrounds'][0]['uid'] = 'r1'
    sheet = {'backgrounds': [_item('Retainer', 2)], 'merits': [_item('Mystic of the Void', 1)], 'flaws': []}
    assert carry_links(living, sheet) == []
    assert sheet['backgrounds'][0]['nickname'] == 'Bob' and sheet['merits'][0]['powers'] == ['Arms of Ahriman']
    assert 'Retainer (Bob)' in _note(sheet, 'Haven')


@pytest.mark.parametrize('living', [None, '', '[]', '{"backgrounds": 5, "merits": [3], "flaws": null}'])
def test_nothing_to_carry_changes_nothing(living):
    sheet = _import(2)
    assert carry_links(living, sheet) == [] and sheet == _import(2)


def test_damage_never_stops_an_import():
    sheet = {**_import(2), 'flaws': [{'name': 'Creepy', 'level': {'x': 1}}]}
    before = json.dumps(sheet)
    links_not_carried('{not json', sheet)
    assert json.dumps(sheet) == before


def test_repeating_it_takes_the_newer_answers():
    sheet = _import(2, 1)
    carry_links(_living(), sheet)
    later = _living()
    later['backgrounds'][0]['nickname'] = 'Vault'
    del later['merits'][0]['coterie']
    carry_links(later, sheet)
    assert _note(sheet, 'Library') == 'on Haven (Vault)'


def test_approval_carries_them():
    app = _app()
    char = _seed_character(app)
    _seed_approved(app, char, character_data=json.dumps(_living()))
    review = _seed_sheet_review(app, char, character_data=json.dumps(_import(2)))
    _approve_import(app, review)
    with app.app_context():
        sheet = json.loads(db.session.get(CharacterDraft, review).character_data)
    assert _names(sheet) == [(2, 'Loft')] and _note(sheet, 'Library').startswith('on Haven (Loft)')


def test_the_review_says_what_it_cannot_carry():
    from tests.test_rod_import_detail import _app as page_app, _staff
    app = page_app()
    char = _seed_character(app)
    _seed_approved(app, char, character_data=json.dumps(_living()))
    review = _seed_sheet_review(app, char, character_data=json.dumps(_import(2)))
    page = _staff(app).get(f'/cc-admin/sheet-imports/{review}').get_data(as_text=True)
    warning = page.split('data-testid="lost-links"')[1].split('</div>')[0]
    assert 'Haven 1 (Crypt)' in warning and 'Creepy 1, on Haven (Crypt)' in warning and 'Library' not in warning
