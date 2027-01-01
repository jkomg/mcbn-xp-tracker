"""Mystic of the Void (#481): the Oblivion powers the merit counts as known.

The merit stores the powers it names in a ``powers`` list on its entry in the
sheet's ``merits``. A player's submit, and a player's save to a draft in review,
are refused while the entry is wrong (a real non-staff session: _player_client
counts as staff); staff saves and approval are not held to it, submit is. The
creator's side, with the same cases, is
apps/character-app/src/test/mysticOfTheVoid.test.tsx; the race binding of a save
is in test_cc_draft_atomic_save.py.
"""

import json
import re
import os
from datetime import datetime, timezone

import pytest
from flask import Blueprint, Flask
from jinja2 import ChoiceLoader, DictLoader, FileSystemLoader

import app.blueprints.cc_admin as cc_admin_module
from app.blueprints.cc_admin import bp as cc_admin_bp
from app.blueprints.character_creator import bp as character_creator_bp
import app.cc_mystic_of_the_void as mystic_module
from app.cc_mystic_of_the_void import (
    OBLIVION_POWERS,
    holds_mystic_problem,
    mystic_problems,
    mystic_review,
    mystic_staff_notes,
    mystic_submit_problem,
    pick_problems,
)
from app.db import CharacterDraft, db
from app.db_service import DBService
from tests.approve_helpers import approve_post
from tests.conftest import BUILT_POWER_CATALOG, require_built_power_catalog
from tests.test_cc_draft_lifecycle import (
    _DEFAULT_DATA,
    _player_client,
    _put,
    _real_player,
    _seed_draft,
    _staff_client,
)

# The table is the built catalogue's Oblivion powers (#545 item 4), and the sheets
# below are made from it when this file is imported, so a missing catalogue stops
# the file here: a failure in CI (REQUIRE_LORESHEET_CATALOG), a skip elsewhere.
# The missing-catalogue cases are in test_cc_mystic_catalogue.py.
if not os.path.exists(BUILT_POWER_CATALOG):
    try:
        require_built_power_catalog()
    except pytest.fail.Exception as exc:
        raise RuntimeError(str(exc)) from exc
    except pytest.skip.Exception as exc:
        pytest.skip(str(exc), allow_module_level=True)

_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')

# Anything that could break out of the page.
HOSTILE = '<script>alert(1)</script> **bold** @everyone'

_fake_dashboard_bp = Blueprint('dashboard', __name__)


@_fake_dashboard_bp.route('/login')
def login():
    return 'login', 200


@_fake_dashboard_bp.route('/')
def index():
    return 'dashboard', 200


@pytest.fixture
def app():
    app = Flask(__name__)
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
                      SQLALCHEMY_TRACK_MODIFICATIONS=False, SECRET_KEY='test',
                      CHARACTER_CREATION_MODE='everyone')
    app.jinja_loader = ChoiceLoader([
        DictLoader({'base.html': '{% block content %}{% endblock %}{% block scripts %}{% endblock %}'}),
        FileSystemLoader(_TEMPLATES_DIR),
    ])
    app.jinja_env.globals['csrf_token'] = lambda: 'token'
    db.init_app(app)
    app.register_blueprint(cc_admin_bp)
    app.register_blueprint(character_creator_bp)
    app.register_blueprint(_fake_dashboard_bp)
    with app.app_context():
        db.create_all()
        cc_admin_module.db_service = DBService()
    return app


def _held(*names):
    """Oblivion powers held, as the creator saves them."""
    return [{'name': n, 'level': OBLIVION_POWERS[n], 'discipline': 'oblivion'} for n in names]


THREE = ('Shadow Cloak', "Oblivion's Sight", 'Shadow Cast')   # Oblivion 3


def _mystic(level=1, powers=None, **extra):
    entry = {'name': 'Mystic of the Void', 'level': level, 'summary': '', 'excludes': [], 'type': 'merit'}
    if powers is not None:
        entry['powers'] = powers
    return {**entry, **extra}


def _sheet(merit=None, clan='Hecata', known=THREE, **extra):
    return {**_DEFAULT_DATA, 'clan': clan, 'disciplines': _held(*known),
            'merits': [merit] if merit is not None else [], 'flaws': [], **extra}


GOOD_1 = _sheet(_mystic(1, ['Ashes to Ashes']))
GOOD_2 = _sheet(_mystic(2, ['Ashes to Ashes', 'The Binding Fetter', 'Fatal Prediction']))


def _codes(data):
    return [code for code, _ in mystic_problems(data)]


def _status(app, draft_id):
    with app.app_context():
        return db.session.get(CharacterDraft, draft_id).status


# ── The rules ────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _built_catalogue():
    mystic_module._cached_table.cache_clear()
    yield
    mystic_module._cached_table.cache_clear()


def test_the_table_has_the_creators_oblivion_powers():
    assert len(OBLIVION_POWERS) == 22
    assert OBLIVION_POWERS['Ashes to Ashes'] == 1 and OBLIVION_POWERS['Skuld Fulfilled'] == 5


def test_the_table_is_the_built_catalogues_oblivion_entries():
    """The module keeps no table of its own. What the catalogue lists as Oblivion is what it knows,
    in the catalogue's order; the creator's test holds those entries equal to Disciplines.ts."""
    with open(BUILT_POWER_CATALOG, encoding='utf-8') as f:
        built = [(e['name'], e['level']) for e in json.load(f) if e['discipline'] == 'oblivion']
    assert list(OBLIVION_POWERS.items()) == built
    assert len(built) == 22


def test_the_table_follows_the_catalogue_it_is_pointed_at(tmp_path, monkeypatch):
    path = tmp_path / 'discipline-power-catalog.json'
    path.write_text(json.dumps([
        {'discipline': 'oblivion', 'name': 'Made Up Power', 'level': 1},
        {'discipline': 'dominate', 'name': 'Compel', 'level': 1},
    ]), encoding='utf-8')
    monkeypatch.setattr(mystic_module, '_CATALOG_JSON', str(path))
    mystic_module._cached_table.cache_clear()
    assert dict(OBLIVION_POWERS) == {'Made Up Power': 1}
    assert 'Ashes to Ashes' not in OBLIVION_POWERS and 'Compel' not in OBLIVION_POWERS
    sheet = {**_sheet(_mystic(1, ['Made Up Power']), known=()),
             'disciplines': [{'name': 'Shadow Cloak', 'level': 1, 'discipline': 'oblivion'}]}
    assert pick_problems(sheet, ['Made Up Power']) == [None]
    assert pick_problems(sheet, ['Ashes to Ashes'])[0][0] == 'mystic_unknown_power'


def test_nothing_is_wrong_when_the_merit_is_not_taken():
    assert mystic_problems(_sheet()) == []
    assert mystic_submit_problem(_sheet()) is None


def test_one_power_at_one_dot_is_fine_for_any_clan():
    for clan in ('Hecata', 'Lasombra', 'Brujah', 'Thin-blood', ''):
        assert _codes(_sheet(_mystic(1, ['Ashes to Ashes']), clan=clan)) == [], clan


@pytest.mark.parametrize('clan', ['Hecata', 'Lasombra', 'hecata', ' LASOMBRA '])
def test_three_powers_at_two_dots_are_fine_for_hecata_and_lasombra(clan):
    assert _codes(_sheet(_mystic(2, GOOD_2['merits'][0]['powers']), clan=clan)) == []


@pytest.mark.parametrize('clan', ['Brujah', 'Tremere', 'Caitiff', 'Thin-blood', '', None, 5])
def test_two_dots_for_any_other_clan_is_refused(clan):
    assert _codes(_sheet(_mystic(2, GOOD_2['merits'][0]['powers']), clan=clan)) == ['mystic_clan_limit']


@pytest.mark.parametrize('powers,expected', [
    (None, 'mystic_wrong_count'), ([], 'mystic_wrong_count'),
    (['Ashes to Ashes', 'The Binding Fetter'], 'mystic_wrong_count'),
    ('Ashes to Ashes', 'mystic_wrong_count'), ({'a': 1}, 'mystic_wrong_count'), (5, 'mystic_wrong_count'),
])
def test_the_wrong_number_of_powers_at_one_dot(powers, expected):
    assert _codes(_sheet(_mystic(1, powers))) == [expected]


def test_the_wrong_number_of_powers_at_two_dots():
    assert _codes(_sheet(_mystic(2, ['Ashes to Ashes']))) == ['mystic_wrong_count']
    four = ['Ashes to Ashes', 'The Binding Fetter', 'Fatal Prediction', 'Arms of Ahriman']
    assert _codes(_sheet(_mystic(2, four))) == ['mystic_wrong_count']


def test_a_power_the_character_knows_is_refused():
    assert _codes(_sheet(_mystic(1, ['Shadow Cloak']))) == ['mystic_known_power']


def test_a_power_above_the_oblivion_dots_is_refused():
    # Oblivion 3: a level 4 power is out of reach.
    assert _codes(_sheet(_mystic(1, ['Necrotic Plague']))) == ['mystic_power_too_high']
    # Level equal to the dots is fine.
    assert _codes(_sheet(_mystic(1, ['Aura of Decay']))) == []


def test_a_power_chosen_twice_is_refused():
    assert _codes(_sheet(_mystic(2, ['Ashes to Ashes', 'Ashes to Ashes', 'The Binding Fetter']))) == [
        'mystic_duplicate_power']


@pytest.mark.parametrize('pick', ['Celerity', 'ashes to ashes', '', ' Ashes to Ashes', None, 7, ['x'], {'a': 1}])
def test_a_name_that_is_not_an_oblivion_power_is_refused(pick):
    assert _codes(_sheet(_mystic(1, [pick]))) == ['mystic_unknown_power']


def test_no_oblivion_at_all_allows_the_merit_with_nothing_chosen():
    """Owner ruling: no power can qualify, so it may be taken with an empty list."""
    assert _codes(_sheet(_mystic(1, []), known=())) == []
    assert _codes(_sheet(_mystic(2, []), known=(), disciplines=[])) == []
    assert _codes(_sheet(_mystic(1), known=())) == []


def test_a_power_held_with_no_oblivion_dots_is_still_refused_by_the_level_rule():
    assert _codes(_sheet(_mystic(1, ['Ashes to Ashes']), known=())) == ['mystic_power_too_high']
    assert _codes(_sheet(_mystic(1, ['Celerity']), known=())) == ['mystic_unknown_power']


def test_the_count_rule_applies_again_with_a_dot():
    assert _codes(_sheet(_mystic(1, []), known=('Shadow Cloak',))) == ['mystic_wrong_count']


def test_dots_in_another_discipline_are_not_oblivion_dots():
    data = _sheet(_mystic(1, []), known=())
    data['disciplines'] = [{'name': 'Shadow Cloak', 'level': 1, 'discipline': 'celerity'}]
    assert _codes(data) == []
    assert mystic_staff_notes(data) == ['Mystic of the Void taken with no Oblivion dots \u2014 check with staff.']


@pytest.mark.parametrize('level', [0, 3, -1, 1.5, '1', None, True, [1]])
def test_a_rating_that_is_not_one_or_two_is_refused(level):
    assert 'mystic_bad_level' in _codes(_sheet(_mystic(level, ['Ashes to Ashes'])))


def test_the_merit_twice_is_refused():
    data = _sheet(_mystic(1, ['Ashes to Ashes']))
    data['merits'].append(_mystic(1, ['The Binding Fetter']))
    assert _codes(data) == ['mystic_multiple']


def test_learning_a_chosen_power_makes_the_pick_invalid():
    """The pick is not kept silently: it fails, and has to be chosen again."""
    learned = {**GOOD_1, 'disciplines': GOOD_1['disciplines'] + _held('Ashes to Ashes')}
    assert _codes(GOOD_1) == [] and _codes(learned) == ['mystic_known_power']
    assert 'already know Ashes to Ashes' in mystic_problems(learned)[0][1]


def test_a_clan_change_under_a_two_dot_choice_makes_it_invalid():
    assert _codes({**GOOD_2, 'clan': 'Brujah'}) == ['mystic_clan_limit']


def test_every_problem_is_listed_and_the_first_one_names_the_code():
    code, message, problems = mystic_submit_problem(_sheet(_mystic(2, ['Shadow Cloak', 'Shadow Cloak']), clan='Brujah'))
    assert code == 'mystic_clan_limit'
    assert len(problems) >= 3 and all(p in message for p in problems)


# ── A Starting XP purchase must carry the powers (the creator rebuilds from it) ─

def _bought(powers, dots=1, frm=0):
    p = {'kind': 'merit', 'name': 'Mystic of the Void', 'dots': dots, 'from': frm}
    if powers is not None:
        p['powers'] = powers
    return p


def test_a_purchase_that_agrees_with_the_sheet_is_fine():
    data = {**GOOD_1, 'cc_xp_purchases': [_bought(['Ashes to Ashes'])]}
    assert _codes(data) == []
    two = {**GOOD_2, 'cc_xp_purchases': [_bought(GOOD_2['merits'][0]['powers'][::-1], 2)]}
    assert _codes(two) == []


@pytest.mark.parametrize('powers', [None, [], ['The Binding Fetter'], 'Ashes to Ashes', ['Ashes to Ashes', 'Ashes to Ashes']])
def test_a_purchase_that_disagrees_with_the_sheet_is_refused(powers):
    data = {**GOOD_1, 'cc_xp_purchases': [_bought(powers)]}
    assert _codes(data) == ['mystic_purchase_mismatch']


def test_one_bad_purchase_among_several_is_enough():
    data = {**GOOD_2, 'cc_xp_purchases': [_bought(GOOD_2['merits'][0]['powers']), _bought(['Ashes to Ashes'], 1, 1)]}
    assert _codes(data) == ['mystic_purchase_mismatch']


def test_other_purchases_are_not_asked():
    data = {**GOOD_1, 'cc_xp_purchases': [{'kind': 'merit', 'name': 'Beautiful', 'dots': 1}, 'junk', None]}
    assert _codes(data) == []


# A purchase is judged on its own: the creator rebuilds the merit from it on replay.

def _purchase_only(**changes):
    purchase = {'kind': 'merit', 'name': 'Mystic of the Void', 'dots': 1, 'from': 0, 'powers': []}
    return {**_sheet(), 'cc_xp_purchases': [{**purchase, **changes}]}


def test_a_purchase_with_no_merit_on_the_sheet_is_refused():
    assert _codes(_purchase_only()) == ['mystic_purchase_mismatch']
    assert _codes(_purchase_only(powers=['Ashes to Ashes'])) == ['mystic_purchase_mismatch']


@pytest.mark.parametrize('merits_key', ['backgrounds', 'flaws'])
def test_a_purchase_whose_entry_is_in_the_wrong_list_is_refused(merits_key):
    data = {**_purchase_only(powers=['Ashes to Ashes']), merits_key: [_mystic(1, ['Ashes to Ashes'])]}
    assert _codes(data) == ['mystic_purchase_mismatch']


@pytest.mark.parametrize('kind', ['background', 'ritual', None, 5])
def test_a_purchase_of_the_wrong_kind_is_refused(kind):
    data = {**GOOD_1, 'cc_xp_purchases': [_bought(['Ashes to Ashes'])]}
    data['cc_xp_purchases'][0]['kind'] = kind
    assert _codes(data) == ['mystic_purchase_mismatch']
    assert 'wrong kind' in mystic_problems(data)[0][1]


def test_a_purchase_with_empty_powers_against_a_chosen_entry_is_refused():
    assert _codes({**GOOD_1, 'cc_xp_purchases': [_bought([])]}) == ['mystic_purchase_mismatch']


def _purchase_shapes():
    return [
        ('purchase-only', _purchase_only()),
        ('wrong-list', {**_purchase_only(powers=['Ashes to Ashes']), 'backgrounds': [_mystic(1, ['Ashes to Ashes'])]}),
        ('wrong-kind', {**GOOD_1, 'cc_xp_purchases': [{**_bought(['Ashes to Ashes']), 'kind': 'background'}]}),
        ('empty-powers', {**GOOD_1, 'cc_xp_purchases': [_bought([])]}),
    ]


@pytest.mark.parametrize('label', ['purchase-only', 'wrong-list', 'wrong-kind', 'empty-powers'])
def test_submit_refuses_each_purchase_shape(app, label):
    data = dict(_purchase_shapes())[label]
    draft_id, res = _submit(app, data)
    assert res.status_code == 422, res.get_data(as_text=True)
    assert res.get_json()['code'] == 'mystic_purchase_mismatch'
    assert _status(app, draft_id) == 'draft'
    # The same for a plain player, not just a session that counts as staff.
    draft_id, res = _submit(app, data, client=_real_player(app))
    assert res.status_code == 422 and res.get_json()['code'] == 'mystic_purchase_mismatch'


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
@pytest.mark.parametrize('label', ['purchase-only', 'wrong-list', 'wrong-kind', 'empty-powers'])
def test_player_put_refuses_each_purchase_shape(app, status, label):
    draft_id = _seed_draft(app, status=status, character_data=json.dumps(GOOD_1))
    res = _put(_real_player(app), draft_id, dict(_purchase_shapes())[label])
    assert res.status_code == 422, res.get_data(as_text=True)
    assert res.get_json()['code'] == 'mystic_purchase_mismatch'
    with app.app_context():
        assert json.loads(db.session.get(CharacterDraft, draft_id).character_data) == GOOD_1


def test_staff_save_of_a_purchase_only_sheet_is_exempt_and_a_plain_draft_autosaves(app):
    data = _purchase_only()
    draft_id = _seed_draft(app, character_data=json.dumps(GOOD_1))
    assert _put(_staff_client(app), draft_id, data).status_code == 200
    plain = _seed_draft(app, status='draft', character_data=json.dumps(GOOD_1))
    assert _put(_real_player(app), plain, data).status_code == 200


def test_a_purchase_only_sheet_holds_a_problem():
    assert holds_mystic_problem(_purchase_only())


# ── Odd shapes never raise ───────────────────────────────────────────────────

@pytest.mark.parametrize('data', [
    None, 5, 'x', [], {}, {'merits': 'x'}, {'merits': [None, 3, 'x', []]}, {'merits': {'name': 'Mystic of the Void'}},
    {'merits': [_mystic(1, [None, 3, {}])], 'disciplines': 'x'},
    {'merits': [_mystic(1, 'x')], 'disciplines': [None, 3, {'discipline': 'oblivion'}, {'discipline': 'oblivion', 'name': 5}]},
    {'merits': [_mystic(2, [[]])], 'clan': ['Hecata'], 'cc_xp_purchases': 'x'},
    {'merits': [_mystic(1, ['Ashes to Ashes'])], 'cc_xp_purchases': [_bought({'a': 1})]},
])
def test_malformed_sheets_do_not_raise(data):
    mystic_problems(data)
    mystic_submit_problem(data)
    mystic_review(data)


def test_a_held_power_with_no_name_still_counts_as_a_dot():
    data = {'clan': 'Hecata', 'merits': [_mystic(1, ['Ashes to Ashes'])],
            'disciplines': [{'discipline': 'oblivion'}]}
    assert _codes(data) == []


# ── Submit ───────────────────────────────────────────────────────────────────

def _submit(app, data, client=None):
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(data))
    return draft_id, (client or _player_client(app)).post(f'/api/cc/characters/{draft_id}/submit')


@pytest.mark.parametrize('data,code', [
    (_sheet(_mystic(1)), 'mystic_wrong_count'),
    (_sheet(_mystic(1, ['Ashes to Ashes', 'The Binding Fetter'])), 'mystic_wrong_count'),
    (_sheet(_mystic(2, ['Ashes to Ashes']), clan='Lasombra'), 'mystic_wrong_count'),
    (_sheet(_mystic(2, GOOD_2['merits'][0]['powers']), clan='Brujah'), 'mystic_clan_limit'),
    (_sheet(_mystic(1, ['Celerity'])), 'mystic_unknown_power'),
    (_sheet(_mystic(1, [4])), 'mystic_unknown_power'),
    (_sheet(_mystic(1, 'Ashes to Ashes')), 'mystic_wrong_count'),
    (_sheet(_mystic(1, ['Shadow Cloak'])), 'mystic_known_power'),
    (_sheet(_mystic(1, ['Necrotic Plague'])), 'mystic_power_too_high'),
    (_sheet(_mystic(2, ['Ashes to Ashes', 'Ashes to Ashes', 'The Binding Fetter'])), 'mystic_duplicate_power'),
    (_sheet(_mystic(1, ['Ashes to Ashes']), known=()), 'mystic_power_too_high'),
    ({**GOOD_1, 'cc_xp_purchases': [_bought([])]}, 'mystic_purchase_mismatch'),
], ids=['none', 'two-at-one', 'one-at-two', 'clan-limit', 'unknown', 'non-string', 'non-list', 'known',
        'too-high', 'duplicate', 'no-oblivion-with-power', 'purchase'])
def test_submit_refuses_with_a_specific_code(app, data, code):
    draft_id, res = _submit(app, data, client=_real_player(app))
    assert res.status_code == 422, res.get_data(as_text=True)
    body = res.get_json()
    assert body['code'] == code and body['error'] and body['problems']
    assert _status(app, draft_id) == 'draft'


def test_submit_names_every_problem(app):
    _, res = _submit(app, _sheet(_mystic(2, ['Shadow Cloak', 'Necrotic Plague']), clan='Brujah'))
    body = res.get_json()
    assert body['code'] == 'mystic_clan_limit'
    assert len(body['problems']) == 3          # clan, known, too high
    assert 'Hecata and Lasombra only' in body['error']


@pytest.mark.parametrize('data', [
    GOOD_1, GOOD_2, _sheet(_mystic(2, GOOD_2['merits'][0]['powers']), clan='Lasombra'),
    _sheet(_mystic(1, ['Ashes to Ashes']), clan='Brujah'), _sheet(),
], ids=['one-dot', 'two-dots-hecata', 'two-dots-lasombra', 'one-dot-other-clan', 'not-taken'])
def test_submit_accepts_a_valid_sheet(app, data):
    draft_id, res = _submit(app, data)
    assert res.status_code == 200, res.get_data(as_text=True)
    assert _status(app, draft_id) == 'submitted'


def test_submit_applies_to_a_staff_member_and_a_plain_player_alike(app):
    # _player_client's session counts as staff (it sets `authenticated`) and owns the draft.
    for client in (_player_client(app), _real_player(app)):
        draft_id, res = _submit(app, _sheet(_mystic(1)), client=client)
        assert res.status_code == 422 and res.get_json()['code'] == 'mystic_wrong_count'
        assert _status(app, draft_id) == 'draft'


def test_a_revision_requested_draft_is_checked_on_resubmit(app):
    draft_id = _seed_draft(app, status='revision_requested', character_data=json.dumps(_sheet(_mystic(1))))
    res = _player_client(app).post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 422 and res.get_json()['code'] == 'mystic_wrong_count'


# ── A player's later save of a draft in review ───────────────────────────────

@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
@pytest.mark.parametrize('data,code', [
    (_sheet(_mystic(1)), 'mystic_wrong_count'),
    (_sheet(_mystic(2, GOOD_2['merits'][0]['powers']), clan='Brujah'), 'mystic_clan_limit'),
    (_sheet(_mystic(1, ['Shadow Cloak'])), 'mystic_known_power'),
    (_sheet(_mystic(1, ['Necrotic Plague'])), 'mystic_power_too_high'),
    (_sheet(_mystic(1, [None])), 'mystic_unknown_power'),
    (_sheet(_mystic(2, ['Ashes to Ashes', 'Ashes to Ashes', 'The Binding Fetter'])), 'mystic_duplicate_power'),
], ids=['none', 'clan-limit', 'known', 'too-high', 'non-string', 'duplicate'])
def test_player_put_to_a_draft_in_review_refuses_it(app, status, data, code):
    draft_id = _seed_draft(app, status=status, character_data=json.dumps(GOOD_1))
    res = _put(_real_player(app), draft_id, data)
    assert res.status_code == 422, res.get_data(as_text=True)
    assert res.get_json()['code'] == code and res.get_json()['problems']
    with app.app_context():
        stored = json.loads(db.session.get(CharacterDraft, draft_id).character_data)
        assert stored['merits'][0]['powers'] == ['Ashes to Ashes']


def test_player_put_to_a_draft_in_review_passes_with_valid_powers(app):
    draft_id = _seed_draft(app, character_data=json.dumps(GOOD_1))
    changed = _sheet(_mystic(1, ['The Binding Fetter']))
    assert _put(_real_player(app), draft_id, changed).status_code == 200
    with app.app_context():
        stored = json.loads(db.session.get(CharacterDraft, draft_id).character_data)
        assert stored['merits'][0]['powers'] == ['The Binding Fetter']


def test_replacing_a_learned_power_is_how_a_stale_draft_is_fixed(app):
    """A draft whose pick became known is saved with a new pick; saving it unchanged is refused."""
    stale = {**GOOD_1, 'disciplines': GOOD_1['disciplines'] + _held('Ashes to Ashes')}
    draft_id = _seed_draft(app, status='revision_requested', character_data=json.dumps(stale))
    player = _real_player(app)
    assert _put(player, draft_id, stale).status_code == 422
    fixed = {**stale, 'merits': [_mystic(1, ['The Binding Fetter'])]}
    assert _put(player, draft_id, fixed).status_code == 200


def test_player_put_without_the_merit_is_unchanged(app):
    draft_id = _seed_draft(app, character_data=json.dumps(GOOD_1))
    assert _put(_real_player(app), draft_id, _sheet()).status_code == 200


def test_autosave_of_a_plain_draft_is_not_held_to_it(app):
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(GOOD_1))
    assert _put(_real_player(app), draft_id, _sheet(_mystic(2, []))).status_code == 200


def test_staff_save_of_a_draft_in_review_is_not_held_to_it(app):
    draft_id = _seed_draft(app, character_data=json.dumps(GOOD_1))
    res = _put(_staff_client(app), draft_id, _sheet(_mystic(2, ['Shadow Cloak']), clan='Brujah'))
    assert res.status_code == 200
    with app.app_context():
        stored = json.loads(db.session.get(CharacterDraft, draft_id).character_data)
        assert stored['merits'][0]['powers'] == ['Shadow Cloak']


def test_approval_is_not_blocked_by_it(app):
    draft_id = _seed_draft(app, status='submitted', character_data=json.dumps(_sheet(_mystic(2, ['Shadow Cloak']), clan='Brujah')))
    res = approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve',
                       data={'restrictions_checked': '1'})      # the tick every cult merit asks for
    assert res.status_code == 302
    assert _status(app, draft_id) == 'approved'


# ── Staff review page ────────────────────────────────────────────────────────

def _review(app, data, status='submitted'):
    with app.app_context():
        draft = CharacterDraft(player_discord_id='111', character_name='Fiona Vale', status=status,
                               character_data=json.dumps(data), submitted_at=datetime.now(timezone.utc))
        db.session.add(draft)
        db.session.commit()
        draft_id = draft.id
    res = _staff_client(app).get(f'/cc-admin/drafts/{draft_id}')
    assert res.status_code == 200
    return res.get_data(as_text=True)


def test_review_page_shows_the_chosen_powers(app):
    body = _review(app, GOOD_2)
    assert 'data-testid="mystic-powers"' in body
    for name in GOOD_2['merits'][0]['powers']:
        assert f'{name} (level {OBLIVION_POWERS[name]})' in body
    assert '3 chosen, 3 expected' in body
    assert 'mystic-warning' not in body and 'mystic-power-invalid' not in body


def test_review_page_flags_a_pick_the_character_has_since_learned(app):
    stale = {**GOOD_1, 'disciplines': GOOD_1['disciplines'] + _held('Ashes to Ashes')}
    body = _review(app, stale)
    assert 'data-testid="mystic-warning"' in body
    assert 'data-testid="mystic-power-invalid"' in body
    assert 'You already know Ashes to Ashes' in body


def test_review_page_flags_a_missing_choice_and_a_clan_that_may_not(app):
    body = _review(app, _sheet(_mystic(2, []), clan='Brujah'))
    assert 'data-testid="mystic-power-none"' in body
    assert 'Hecata and Lasombra only' in body and 'data-testid="mystic-warning"' in body


def test_review_page_keeps_the_invalid_badge_but_not_the_warning_once_decided(app):
    stale = {**GOOD_1, 'disciplines': GOOD_1['disciplines'] + _held('Ashes to Ashes')}
    body = _review(app, stale, status='approved')
    assert 'mystic-warning' not in body
    assert 'data-testid="mystic-power-invalid"' in body


def test_review_page_shows_nothing_without_the_merit(app):
    body = _review(app, _sheet())
    assert 'mystic-powers' not in body and 'mystic-warning' not in body


def test_review_page_escapes_hostile_names(app):
    body = _review(app, _sheet(_mystic(2, [HOSTILE, '<img src=x onerror=1>', 'Ashes to Ashes'])))
    assert '<script>' not in body and 'alert(1)</script>' not in body
    assert '<img src=x' not in body and '@everyone' not in body and '**bold**' not in body
    assert 'is not an Oblivion power' in body


@pytest.mark.parametrize('powers', ['Ashes to Ashes', 5, {'a': 1}, [None, 3, {}, ['x']], [HOSTILE] * 3, None])
def test_review_page_survives_odd_shapes(app, powers):
    body = _review(app, _sheet(_mystic(2, powers)))
    assert 'data-testid="mystic-powers"' in body
    assert '<script>' not in body


def test_review_data_for_a_sheet_with_no_oblivion():
    review = mystic_review(_sheet(_mystic(1, ['Ashes to Ashes']), known=()))
    assert review['need'] == 0 and review['picks'][0]['problem']
    assert mystic_review(_sheet()) is None


# ── Owner rulings: no Oblivion dots, Umbrous Clutch, amalgam powers ──────────

ZERO = _sheet(_mystic(1, []), known=())
CLUTCH = _sheet(_mystic(1, ['Umbrous Clutch']), known=THREE + ('Necrotic Plague',))
ZERO_NOTE = 'Mystic of the Void taken with no Oblivion dots \u2014 check with staff.'
CLUTCH_NOTE = 'Mystic of the Void names Umbrous Clutch (Sabbat-restricted) \u2014 check with staff.'


def test_the_staff_notes():
    assert mystic_staff_notes(ZERO) == [ZERO_NOTE]
    assert mystic_staff_notes(CLUTCH) == [CLUTCH_NOTE]
    assert mystic_staff_notes(GOOD_1) == [] and mystic_staff_notes(_sheet()) == []
    assert mystic_staff_notes(_sheet(_mystic(1, [['Umbrous Clutch']]), known=())) == [ZERO_NOTE]
    assert mystic_staff_notes('x') == []


@pytest.mark.parametrize('data', [ZERO, CLUTCH], ids=['no-oblivion', 'umbrous-clutch'])
def test_a_real_player_submits_it_and_saves_it_in_review(app, data):
    draft_id, res = _submit(app, data, client=_real_player(app))
    assert res.status_code == 200, res.get_data(as_text=True)
    assert _status(app, draft_id) == 'submitted'
    assert _put(_real_player(app), draft_id, data).status_code == 200


def test_a_zero_dot_character_holding_a_power_is_still_refused_on_submit(app):
    draft_id, res = _submit(app, _sheet(_mystic(1, ['Ashes to Ashes']), known=()), client=_real_player(app))
    assert res.status_code == 422 and res.get_json()['code'] == 'mystic_power_too_high'
    assert _status(app, draft_id) == 'draft'


@pytest.mark.parametrize('power', ['Arms of Ahriman', 'Fatal Prediction', 'Passion Feast'])
def test_an_amalgam_power_is_allowed_with_no_prerequisite_check(power):
    # Needs Oblivion 3 for Passion Feast; no Potence, Auspex or Fortitude held.
    assert _codes(_sheet(_mystic(1, [power]))) == []


def test_review_page_flags_a_zero_dot_merit_and_umbrous_clutch(app):
    body = _review(app, ZERO)
    assert 'data-testid="mystic-notes"' in body and 'taken with no Oblivion dots' in body
    body = _review(app, CLUTCH)
    assert 'data-testid="mystic-notes"' in body
    assert 'Mystic of the Void names Umbrous Clutch (Sabbat-restricted)' in body
    assert 'mystic-warning' not in body


def test_review_page_shows_no_flag_for_an_ordinary_sheet_or_once_decided(app):
    assert 'mystic-notes' not in _review(app, GOOD_1)
    assert 'mystic-notes' not in _review(app, ZERO, status='approved')


def test_review_page_escapes_a_hostile_name_beside_the_flags(app):
    body = _review(app, _sheet(_mystic(2, [HOSTILE, 'Umbrous Clutch', 'Ashes to Ashes']), known=THREE + ('Necrotic Plague',)))
    assert '<script>' not in body and 'alert(1)</script>' not in body
    assert 'Umbrous Clutch (Sabbat-restricted)' in body


# ── The sheets and the wiki's stats block (#545) ─────────────────────────────

def _sheet_pages(data):
    from tests.test_cc_merit_detail import _approved_sheet_pages
    return _approved_sheet_pages(data)


def test_approved_sheet_pages_list_the_chosen_powers():
    for body in _sheet_pages(GOOD_2):
        assert 'data-testid="mystic-sheet-powers"' in body
        assert ('Mystic of the Void powers: Ashes to Ashes (L1), The Binding Fetter (L1), '
                'Fatal Prediction (L2)') in body


def test_approved_sheet_pages_list_nothing_without_the_merit_or_the_picks():
    for data in (_sheet(), _sheet(_mystic(1, [])), _sheet(_mystic(1))):
        for body in _sheet_pages(data):
            assert 'mystic-sheet-powers' not in body


def test_approved_sheet_pages_escape_hostile_and_odd_picks():
    data = _sheet(_mystic(2, [HOSTILE, '<img src=x onerror=1>', 7, None, {'x': 1}, 'Ashes to Ashes', '\ud800x']))
    for body in _sheet_pages(data):
        assert 'data-testid="mystic-sheet-powers"' in body
        assert 'Ashes to Ashes (L1)' in body and '(not a power name)' in body
        markup = re.sub(r'<script\b.*?</script>', '', body, flags=re.DOTALL)
        assert '<img src=x' not in markup and '@everyone' not in markup and '**bold**' not in markup
        assert '<script>alert' not in markup


@pytest.mark.parametrize('powers', ['Ashes to Ashes', {'0': 'Ashes to Ashes'}, 7, None, True, [[]], [{}]])
def test_approved_sheet_pages_survive_a_powers_field_of_any_shape(powers):
    for body in _sheet_pages(_sheet(_mystic(1, powers))):
        assert 'Mystic of the Void' in body


def test_staff_sheet_import_review_lists_the_chosen_powers(app):
    with app.app_context():
        draft = CharacterDraft(player_discord_id='111', character_name='Fiona Vale', status='sheet_review',
                               character_data=json.dumps(GOOD_2), submitted_at=datetime.now(timezone.utc))
        db.session.add(draft)
        db.session.commit()
        draft_id = draft.id
    body = _staff_client(app).get(f'/cc-admin/sheet-imports/{draft_id}').get_data(as_text=True)
    assert 'Mystic of the Void powers: Ashes to Ashes (L1)' in body


def test_stats_markdown_lists_the_chosen_powers_cleaned():
    from app.character_sheet import _generate_stats_markdown
    markdown = _generate_stats_markdown(GOOD_2)
    assert '**Mystic of the Void:** Ashes to Ashes (L1), The Binding Fetter (L1), Fatal Prediction (L2)' in markdown
    hostile = _generate_stats_markdown(_sheet(_mystic(1, ['<!-- /CHARACTER_SHEET --> **x** @everyone [a](b)'])))
    for bad in ('<', '>', '@', '*x*', '[', ']', 'CHARACTER_SHEET -->'):
        assert bad not in hostile.replace('**Mystic of the Void:**', '').replace('**Merits', '')


def test_stats_markdown_has_no_line_without_the_merit_or_the_picks():
    from app.character_sheet import _generate_stats_markdown
    for data in (_sheet(), _sheet(_mystic(1, [])), _sheet(_mystic(1))):
        assert '**Mystic of the Void:**' not in _generate_stats_markdown(data)


@pytest.mark.parametrize('powers', ['Ashes to Ashes', 7, None, [None, 3, {'a': 1}, ['x']], '\ud800'])
def test_stats_markdown_survives_a_powers_field_of_any_shape(powers):
    from app.character_sheet import _generate_stats_markdown
    _generate_stats_markdown(_sheet(_mystic(1, powers))).encode('utf-8')


@pytest.mark.parametrize('data', [None, [], 'x', 7, {'merits': 'x'}, {'merits': [None, 7, 'x']}])
def test_the_display_helper_never_raises(data):
    from app.cc_mystic_of_the_void import mystic_powers_display
    assert mystic_powers_display(data) == []
