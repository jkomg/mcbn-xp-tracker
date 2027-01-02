"""Two bugs found before the 4 January launch: a new character opening with a deleted one's sheet,
and Health and Willpower that stayed put when XP raised what they come from."""
import json

import pytest

from app.character_sheet import follow_derived_stats
from app.db import CharacterDraft, DbBoon, DbCharacter, db
from app.db_service import DBService
from app.models import Character
from app.spend_reversal import LOWER
from tests.approve_helpers import approve_post
from tests.test_cc_draft_lifecycle import _DEFAULT_DATA, _app as _creator_app, _seed_draft, _staff_client
from tests.test_spend_approval_atomic import NAME, _app, _approve, _player, _seed, _staff, _state
from tests.test_spend_reversal_atomic import _confirm, _reverse
from tests.test_spend_reversal_plan import _choose, _pick, _spend


# ── A deleted character's id is not given to the next one ────────────────────

def _approve_new(app, name):
    draft = _seed_draft(app, name=name, character_data=json.dumps({**_DEFAULT_DATA, 'name': name}))
    approve_post(_staff_client(app), f'/cc-admin/drafts/{draft}/approve', data={'restrictions_checked': '1'})


def test_the_next_character_does_not_open_with_a_deleted_ones_sheet():
    app = _creator_app()
    _approve_new(app, 'Ann')
    with app.app_context():
        DBService().delete_character('Ann')
    _approve_new(app, 'Bea')
    with app.app_context():
        bea = DbCharacter.query.one()
        assert [d.character_name for d in CharacterDraft.query.filter_by(roster_character_id=bea.id)] == ['Bea']


def test_an_id_only_another_table_still_holds_is_skipped_and_ids_go_on_from_there():
    app = _creator_app()
    with app.app_context():
        service = DBService()
        first = service.add_character(Character(character_name='Ann')).id
        db.session.add(DbBoon(creditor_character_id=first, debtor_character_id=first + 6, tier='minor'))
        db.session.commit()
        ids = [service.add_character(Character(character_name=name)).id for name in ('Bea', 'Cal')]
    assert ids == [first + 7, first + 8]


# ── Health and Willpower follow what they come from ──────────────────────────

def _sheet(**more):
    return {'clan': 'Ventrue', 'attributes': {'stamina': 2, 'composure': 2, 'resolve': 3, 'wits': 1}, 'skills': {},
            'merits': [], 'flaws': [], 'backgrounds': [], 'disciplines': [], 'maxHealth': 5, 'willpower': 5, **more}


def _power(name, level, **more):
    return {'name': name, 'discipline': 'fortitude', 'level': level, **more}


def _buy(app, category, trait, current, new, power=''):
    _player(app).post(f'/player/{NAME}/spend', data={
        'spend_category': category, 'trait_name': trait, 'power_name': power, 'justification': 'x',
        'current_dots': current, 'new_dots': new})
    return _approve(app, cost=1).get_data(as_text=True)


def _vitals(app):
    sheet = json.loads(_state(app)['sheet'])
    return sheet['maxHealth'], sheet['willpower']


FORTITUDE = 'Discipline (In-Clan)'


@pytest.mark.parametrize('sheet, buy, after', [
    (_sheet(), ('Attribute', 'Stamina', 2, 3), (6, 5)),
    (_sheet(), ('Attribute', 'Stamina', 2, 4), (7, 5)),
    (_sheet(), ('Attribute', 'Composure', 2, 3), (5, 6)),
    (_sheet(), ('Attribute', 'Resolve', 3, 4), (5, 6)),
    (_sheet(), ('Attribute', 'Wits', 1, 2), (5, 5)),
    (_sheet(maxHealth=8), ('Attribute', 'Stamina', 2, 3), (9, 5)),        # staff gave it 3 more
    (_sheet(maxHealth='5'), ('Attribute', 'Stamina', 2, 3), ('5', 5)),    # not a number: left alone
    (_sheet(), (FORTITUDE, 'Fortitude', 0, 1, 'Resilience'), (6, 5)),
    (_sheet(disciplines=[_power('Resilience', 1)], maxHealth=6), (FORTITUDE, 'Fortitude', 1, 2, 'Toughness'), (7, 5)),
    (_sheet(disciplines=[_power('Unswayable Mind', 1)]), (FORTITUDE, 'Fortitude', 1, 2, 'Toughness'), (5, 5)),
])
def test_an_approval_moves_them_and_its_reversal_moves_them_back(sheet, buy, after):
    app = _app()
    _seed(app, data=sheet)
    page = _buy(app, *buy)
    assert _vitals(app) == after, page
    _staff(app).post('/spends/1/reverse', data={'notes': 'n'})
    assert _vitals(app) == (sheet['maxHealth'], sheet['willpower'])


def test_reversals_out_of_order_move_them_too():
    """The first raise reversed under a later one, then the later one lowered."""
    app = _app()
    _seed(app, data=_sheet(attributes={'stamina': 4}, maxHealth=7))
    _spend(app, 'Attribute', 'Stamina', 2, 3)
    _spend(app, 'Attribute', 'Stamina', 3, 4)
    _confirm(app, _reverse(app, 1), acknowledge='yes')
    assert _vitals(app)[0] == 6
    _confirm(app, _choose(app, LOWER, 2), 2, entry=LOWER, acknowledge='yes')
    assert _vitals(app)[0] == 5


def test_a_renamed_power_staff_pick_moves_health():
    app = _app()
    _seed(app, data=_sheet(disciplines=[_power('Resilience', 1), _power('Tuffness', 2)], maxHealth=7))
    _spend(app, FORTITUDE, 'Fortitude', 1, 2, 'Toughness')
    page, key, _ = _pick(app, _reverse(app), 'Tuffness (level 2)')
    _confirm(app, page, entry=key)
    assert _vitals(app)[0] == 6


@pytest.mark.parametrize('stored, left', [(5, 5), (6, 5), (7, 6), (4, 4)])
def test_reversing_a_raise_never_takes_health_below_what_stamina_gives(stored, left):
    """5 is a sheet whose Stamina was raised before Health followed it."""
    after = _sheet(maxHealth=stored)
    follow_derived_stats(_sheet(attributes={'stamina': 3}), after)
    assert after['maxHealth'] == left


@pytest.mark.parametrize('attributes', [None, [], {'stamina': '2'}, {}])
def test_a_damaged_sheet_is_left_alone(attributes):
    after = _sheet(attributes=attributes)
    follow_derived_stats(_sheet(attributes=attributes), after)
    assert (after['maxHealth'], after['willpower']) == (5, 5)
