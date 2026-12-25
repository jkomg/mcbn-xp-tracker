"""Staff restrictions on merits and flaws at character creation (#485).

Ban / cap / flag kinds, stored in cc_restrictions (no migration) as the types
``merit_ban``, ``merit_cap:<n>``, ``merit_flag`` and ``merit_allow``; defaults from
packages/rules/merit_restrictions.json apply with no rows at all. These cover the
staff CRUD (staff only), what the creator is sent, the submit and PUT refusals
(a real non-staff session: _player_client-style sessions count as staff), the staff
review page, and defaults versus overrides. The race binding of a save is in
test_cc_draft_atomic_save.py.
"""

import json
import os
from datetime import datetime, timezone

import pytest
from flask import Blueprint, Flask
from jinja2 import ChoiceLoader, DictLoader, FileSystemLoader

import app.blueprints.cc_admin as cc_admin_module
from app import cc_merit_restrictions as rules
from app.blueprints.cc_admin import bp as cc_admin_bp
from app.blueprints.character_creator import bp as character_creator_bp
from app.cc_background_stories import loresheet_grants
from app.db import CcRestriction, CharacterDraft, DbAuditLog, db
from app.db_service import DBService
from app.shared_contract import load_json
from tests.test_cc_draft_lifecycle import _real_player

_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')

# What the build's merit-flaw-catalog.json holds, trimmed to what these tests use.
_CATALOG = [
    {'name': 'Object of Power', 'kind': 'merit', 'category': 'Mythic', 'max': 3},
    {'name': 'Cursed Object', 'kind': 'flaw', 'category': 'Mythic', 'max': 1},
    {'name': 'Beautiful', 'kind': 'merit', 'category': 'Looks', 'max': 2},
    {'name': 'Stunning', 'kind': 'merit', 'category': 'Looks', 'max': 4},
    {'name': 'Gardener', 'kind': 'merit', 'category': 'Cult', 'max': 5},
    {'name': 'Empty', 'kind': 'flaw', 'category': 'Cult', 'max': 1},
    {'name': 'Contacts', 'kind': 'merit', 'category': 'Kindred', 'max': 3},
]

_fake_dashboard_bp = Blueprint('dashboard', __name__)


@_fake_dashboard_bp.route('/login')
def login():
    return 'login', 200


@_fake_dashboard_bp.route('/')
def index():
    return 'dashboard', 200


@pytest.fixture
def app(monkeypatch):
    app = Flask(__name__)
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SECRET_KEY'] = 'test'
    app.config['CHARACTER_CREATION_MODE'] = 'everyone'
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
    monkeypatch.setattr(cc_admin_module, '_merit_catalog', lambda: (list(_CATALOG), None))
    return app


def _staff(app):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['discord_name'] = 'teststaff'
    return client


def _set(client, name, kind, cap='', reason=''):
    return client.post('/cc-admin/merit-restrictions/set',
                       data={'name': name, 'kind': kind, 'cap': cap, 'reason': reason})


def _rows(app, name=None):
    with app.app_context():
        q = CcRestriction.query.filter(CcRestriction.component_type.like('merit\\_%', escape='\\'))
        if name:
            q = q.filter_by(component_id=name)
        return [(r.component_type, r.component_id, r.reason, r.updated_by) for r in q.order_by(CcRestriction.id)]


def _audits(app):
    with app.app_context():
        return [(r.action_type, r.target_character, r.details)
                for r in DbAuditLog.query.filter(DbAuditLog.action_type.like('cc\\_merit\\_restriction%', escape='\\'))
                                          .order_by(DbAuditLog.id)]


# ── The encoding ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize('kind,cap,expected', [
    ('ban', None, 'merit_ban'), ('flag', None, 'merit_flag'), ('allow', None, 'merit_allow'),
    ('cap', 2, 'merit_cap:2'), ('cap', 10, 'merit_cap:10'),
])
def test_a_kind_round_trips_through_its_component_type(kind, cap, expected):
    assert rules.component_type(kind, cap) == expected
    assert rules.parse_component_type(expected) == (kind, cap)


@pytest.mark.parametrize('bad', ['merit_cap:', 'merit_cap:0', 'merit_cap:abc', 'merit_cap:-1', 'merit_cap:02',
                                 'merit_cap:100', 'merit_cap: 2', 'merit_cap:2 ', 'merit_cap:2.5', 'merit_cap',
                                 'merit_banned', 'loresheet', '', None, 5, 'MERIT_BAN'])
def test_a_malformed_type_is_not_read_at_all(bad):
    assert rules.parse_component_type(bad) is None


@pytest.mark.parametrize('cap', [None, 0, -1, 100, 2.5, '2', True])
def test_a_cap_row_is_never_written_with_a_bad_cap(cap):
    with pytest.raises(ValueError):
        rules.component_type('cap', cap)


# ── Staff CRUD ───────────────────────────────────────────────────────────────

def test_the_page_lists_the_defaults_with_no_rows_stored(app):
    res = _staff(app).get('/cc-admin/merit-restrictions')
    body = res.get_data(as_text=True)
    assert res.status_code == 200
    assert 'Object of Power' in body and 'Capped at 2' in body
    assert 'Gardener' in body and 'Flagged' in body
    assert _rows(app) == []  # showing the defaults wrote nothing


@pytest.mark.parametrize('kind,cap,stored', [
    ('ban', '', 'merit_ban'), ('flag', '', 'merit_flag'), ('allow', '', 'merit_allow'),
    ('cap', '2', 'merit_cap:2'), ('cap', '3', 'merit_cap:3'), ('cap', '1', 'merit_cap:1'),
])
def test_staff_set_each_kind_and_it_is_audited(app, kind, cap, stored):
    res = _set(_staff(app), 'Object of Power', kind, cap, reason='Because')
    assert res.status_code == 302
    assert _rows(app) == [(stored, 'Object of Power', 'Because', 'teststaff')]
    (action, target, details), = _audits(app)
    assert (action, target) == ('cc_merit_restriction_set', 'Object of Power')
    assert 'Because' in details


def test_an_item_holds_one_restriction_so_saving_replaces_it(app):
    staff = _staff(app)
    _set(staff, 'Beautiful', 'ban', reason='old')
    _set(staff, 'Beautiful', 'cap', '1', reason='new')
    assert _rows(app, 'Beautiful') == [('merit_cap:1', 'Beautiful', 'new', 'teststaff')]
    _set(staff, 'beautiful ', 'flag')  # spelled loosely: still the same item, stored as the catalogue spells it
    assert _rows(app, 'Beautiful') == [('merit_flag', 'Beautiful', '', 'teststaff')]
    assert len(_rows(app)) == 1


@pytest.mark.parametrize('cap', ['', '0', '-1', '4', '99', '100', 'abc', '2.5', ' ', '1e1', '٢'])
def test_a_cap_must_be_a_whole_number_from_one_to_the_items_maximum(app, cap):
    # Object of Power tops out at 3.
    res = _set(_staff(app), 'Object of Power', 'cap', cap)
    assert res.status_code == 302
    assert _rows(app) == [] and _audits(app) == []


def test_a_cap_may_equal_the_items_maximum(app):
    _set(_staff(app), 'Contacts', 'cap', '3')
    assert _rows(app, 'Contacts')[0][0] == 'merit_cap:3'


def test_the_cap_is_checked_against_that_items_own_maximum(app):
    staff = _staff(app)
    _set(staff, 'Cursed Object', 'cap', '2')  # a one-dot flaw
    assert _rows(app) == []
    _set(staff, 'Gardener', 'cap', '5')
    assert _rows(app, 'Gardener')[0][0] == 'merit_cap:5'


@pytest.mark.parametrize('name,kind', [
    ('Not A Merit', 'ban'), ('', 'ban'), ('Beautiful', 'wat'), ('Beautiful', ''), ('Beautiful', 'BAN'),
    ('Beautiful; DROP TABLE', 'ban'),
])
def test_an_unknown_item_or_kind_is_refused_and_nothing_is_stored(app, name, kind):
    _set(_staff(app), name, kind)
    assert _rows(app) == [] and _audits(app) == []


def test_nothing_is_set_while_the_catalogue_is_unavailable(app, monkeypatch):
    monkeypatch.setattr(cc_admin_module, '_merit_catalog', lambda: ([], 'The merit and flaw catalogue is missing from this build.'))
    _set(_staff(app), 'Beautiful', 'ban')
    assert _rows(app) == []
    body = _staff(app).get('/cc-admin/merit-restrictions').get_data(as_text=True)
    assert 'catalogue is missing' in body


def test_reset_drops_the_staff_row_and_a_default_comes_back(app):
    staff = _staff(app)
    _set(staff, 'Object of Power', 'flag')
    with app.app_context():
        assert rules.public_payload()['Object of Power']['kind'] == 'flag'
    res = staff.post('/cc-admin/merit-restrictions/reset', data={'name': 'Object of Power'})
    assert res.status_code == 302
    assert _rows(app) == []
    with app.app_context():
        assert rules.public_payload()['Object of Power'] == {'kind': 'cap', 'cap': 2, 'reason': rules.DEFAULTS['object of power']['reason']}
    assert [a[0] for a in _audits(app)] == ['cc_merit_restriction_set', 'cc_merit_restriction_removed']


def test_reset_removes_a_row_for_an_item_the_catalogue_no_longer_has(app):
    with app.app_context():
        db.session.add(CcRestriction(component_type='merit_ban', component_id='Gone Merit', reason='', updated_by='x'))
        db.session.commit()
    _staff(app).post('/cc-admin/merit-restrictions/reset', data={'name': 'gone merit'})
    assert _rows(app) == []


def test_reset_with_nothing_to_remove_changes_nothing(app):
    _staff(app).post('/cc-admin/merit-restrictions/reset', data={'name': 'Beautiful'})
    assert _audits(app) == []


def test_reset_leaves_loresheet_bans_alone(app):
    with app.app_context():
        db.session.add(CcRestriction(component_type='loresheet', component_id='Beautiful', reason='', updated_by='x'))
        db.session.commit()
    _staff(app).post('/cc-admin/merit-restrictions/reset', data={'name': 'Beautiful'})
    with app.app_context():
        assert CcRestriction.query.filter_by(component_type='loresheet').count() == 1


def test_the_loresheet_ban_list_is_untouched_by_merit_rows(app):
    _set(_staff(app), 'Beautiful', 'ban')
    body = app.test_client().get('/api/cc/restrictions').get_json()
    assert body['loresheets'] == []
    assert body['merits']['Beautiful']['kind'] == 'ban'


@pytest.mark.parametrize('route,data', [
    ('/cc-admin/merit-restrictions/set', {'name': 'Beautiful', 'kind': 'ban'}),
    ('/cc-admin/merit-restrictions/reset', {'name': 'Beautiful'}),
])
def test_a_non_staff_session_cannot_change_anything(app, route, data):
    _set(_staff(app), 'Beautiful', 'flag')  # something there to lose
    before = _rows(app)
    player = _real_player(app)
    for client in (player, app.test_client()):  # a signed-in player, and nobody
        res = client.post(route, data=data)
        assert res.status_code == 302 and '/login' in res.headers['Location']
    assert _rows(app) == before
    assert len(_audits(app)) == 1


def test_a_non_staff_session_cannot_see_the_page(app):
    for client in (_real_player(app), app.test_client()):
        res = client.get('/cc-admin/merit-restrictions')
        assert res.status_code == 302 and '/login' in res.headers['Location']


def test_an_unreadable_row_is_ignored_listed_and_removable(app):
    with app.app_context():
        db.session.add_all([
            CcRestriction(component_type='merit_cap:abc', component_id='Object of Power', reason='', updated_by='x'),
            CcRestriction(component_type='merit_cap:0', component_id='Beautiful', reason='', updated_by='x'),
        ])
        db.session.commit()
        bad = [r.id for r in CcRestriction.query.all()]
        # Not read, so nothing is enforced from them, and Object of Power keeps its default.
        eff = rules.effective_rules()
        assert 'beautiful' not in eff
        assert eff['object of power']['source'] == 'default'
    staff = _staff(app)
    body = staff.get('/cc-admin/merit-restrictions').get_data(as_text=True)
    assert 'merit-unreadable-rows' in body and 'merit_cap:abc' in body
    for row_id in bad:
        assert staff.post(f'/cc-admin/merit-restrictions/unreadable/{row_id}/delete').status_code == 302
    assert _rows(app) == []
    assert len(_audits(app)) == 2


def test_the_unreadable_row_route_refuses_a_row_that_is_readable_or_not_ours(app):
    with app.app_context():
        db.session.add_all([
            CcRestriction(component_type='merit_ban', component_id='Beautiful', reason='', updated_by='x'),
            CcRestriction(component_type='loresheet', component_id='minneapolis', reason='', updated_by='x'),
        ])
        db.session.commit()
        ids = [r.id for r in CcRestriction.query.all()]
    for row_id in ids:
        _staff(app).post(f'/cc-admin/merit-restrictions/unreadable/{row_id}/delete')
    with app.app_context():
        assert CcRestriction.query.count() == 2


# ── Defaults versus overrides ────────────────────────────────────────────────

def test_the_defaults_apply_with_no_rows_at_all(app):
    with app.app_context():
        eff = rules.effective_rules()
        assert eff['object of power']['kind'] == 'cap' and eff['object of power']['cap'] == 2
        cult = [r for r in eff.values() if r['kind'] == 'flag']
        assert len(cult) == 22
        assert 'cursed object' not in eff
        assert CcRestriction.query.count() == 0


def test_the_cult_defaults_are_the_catalogues_cult_category():
    """The creator's side of this (every Cult item flagged) is in meritRestrictions.test.tsx;
    here the shared file names exactly 22 flagged items and one cap."""
    groups = load_json('packages/rules/merit_restrictions.json')['defaults']
    assert [g['kind'] for g in groups] == ['cap', 'flag']
    assert groups[0]['names'] == ['Object of Power'] and groups[0]['cap'] == 2
    assert len(groups[1]['names']) == 22 and len(set(groups[1]['names'])) == 22


def test_a_staff_row_replaces_the_default_for_that_item_only(app):
    staff = _staff(app)
    _set(staff, 'Object of Power', 'cap', '1')
    _set(staff, 'Gardener', 'ban')
    with app.app_context():
        eff = rules.effective_rules()
        assert eff['object of power']['cap'] == 1 and eff['object of power']['source'] == 'staff'
        assert eff['gardener']['kind'] == 'ban'
        assert eff['fixer']['source'] == 'default'  # another cult item, untouched


def test_allow_lifts_a_default_and_reset_brings_it_back(app):
    staff = _staff(app)
    _set(staff, 'Object of Power', 'allow')
    _set(staff, 'Gardener', 'allow')
    with app.app_context():
        eff = rules.effective_rules()
        assert 'object of power' not in eff and 'gardener' not in eff
        assert 'Object of Power' not in rules.public_payload()
        assert rules.restriction_problems({'merits': [{'name': 'Object of Power', 'level': 3}]}) == ([], [])
    staff.post('/cc-admin/merit-restrictions/reset', data={'name': 'Object of Power'})
    with app.app_context():
        assert 'object of power' in rules.effective_rules()


def test_the_strictest_row_wins_when_an_item_somehow_has_several(app):
    with app.app_context():
        db.session.add_all([
            CcRestriction(component_type='merit_flag', component_id='Beautiful', reason='', updated_by='x'),
            CcRestriction(component_type='merit_cap:2', component_id='Beautiful', reason='', updated_by='x'),
            CcRestriction(component_type='merit_cap:1', component_id='Beautiful', reason='', updated_by='x'),
            CcRestriction(component_type='merit_allow', component_id='Beautiful', reason='', updated_by='x'),
        ])
        db.session.commit()
        assert rules.effective_rules()['beautiful']['cap'] == 1
        db.session.add(CcRestriction(component_type='merit_ban', component_id='beautiful', reason='', updated_by='x'))
        db.session.commit()
        assert rules.effective_rules()['beautiful']['kind'] == 'ban'


def test_the_creator_is_sent_the_rules_in_force(app):
    _set(_staff(app), 'Beautiful', 'ban', reason='Nope')
    _set(_staff(app), 'Gardener', 'allow')
    body = app.test_client().get('/api/cc/restrictions').get_json()
    assert body['merits']['Beautiful'] == {'kind': 'ban', 'reason': 'Nope'}
    assert body['merits']['Object of Power']['cap'] == 2
    assert 'Gardener' not in body['merits'] and 'Fixer' in body['merits']
    assert 'cap' not in body['merits']['Fixer']


def test_the_real_catalogue_has_every_name_the_defaults_use():
    """The generated merit-flaw-catalog.json (npm run catalog) agrees with the defaults:
    names are spelled as the catalogue spells them, and the cap fits the item."""
    path = cc_admin_module._MERIT_CATALOG_JSON
    if not os.path.exists(path):
        if os.environ.get('REQUIRE_LORESHEET_CATALOG') == '1':
            pytest.fail('run npm run catalog in apps/character-app')
        pytest.skip('needs the catalogue (npm run catalog in apps/character-app)')
    entries, problem = rules.read_merit_catalog(path)
    assert problem is None
    by_name = {e['name']: e for e in entries}
    for group in load_json('packages/rules/merit_restrictions.json')['defaults']:
        for name in group['names']:
            assert name in by_name, name
            if group['kind'] == 'cap':
                assert 1 <= group['cap'] <= by_name[name]['max']
    assert {e['name'] for e in entries if e['category'] == 'Cult'} == \
        set(load_json('packages/rules/merit_restrictions.json')['defaults'][1]['names'])


# ── Submitting and saving ────────────────────────────────────────────────────

def _mf(name, level, kind='merit', **extra):
    return {'name': name, 'level': level, 'type': kind, 'summary': '', 'excludes': [], **extra}


def _sheet(**over):
    return {'clan': 'Toreador', 'age_category': 'neonate', 'cc_xp_budget': 60, 'sect': 'Camarilla',
            'merits': [], 'flaws': [], 'backgrounds': [], **over}


def _draft(app, data, status='draft', discord_id='111'):
    with app.app_context():
        d = CharacterDraft(player_discord_id=discord_id, character_name='Fiona Vale', status=status,
                           character_data=json.dumps(data),
                           submitted_at=datetime.now(timezone.utc) if status == 'submitted' else None)
        db.session.add(d)
        db.session.commit()
        return d.id


def _stored(app, draft_id):
    with app.app_context():
        return json.loads(db.session.get(CharacterDraft, draft_id).character_data)


def _status(app, draft_id):
    with app.app_context():
        return db.session.get(CharacterDraft, draft_id).status


def _submit(app, data, client=None):
    draft_id = _draft(app, data)
    return draft_id, (client or _real_player(app)).post(f'/api/cc/characters/{draft_id}/submit')


OOP = lambda level: _mf('Object of Power', level, detail='Lucky dice')  # noqa: E731


def test_submit_refuses_a_rating_over_a_cap_with_its_code(app):
    draft_id, res = _submit(app, _sheet(merits=[OOP(3)]))
    body = res.get_json()
    assert res.status_code == 422 and body['code'] == 'merit_over_cap'
    assert body['problems'] == ['Object of Power is limited to 2 dots at character creation, and you have 3 '
                                '(House rule for this chronicle.)']
    assert 'Object of Power' in body['error']
    assert _status(app, draft_id) == 'draft'


@pytest.mark.parametrize('level', [1, 2])
def test_submit_accepts_a_rating_up_to_the_cap(app, level):
    draft_id, res = _submit(app, _sheet(merits=[OOP(level)]))
    assert res.status_code == 200, res.get_json()
    assert _status(app, draft_id) == 'submitted'


def test_submit_refuses_a_banned_item_with_its_code_and_staffs_reason(app):
    _set(_staff(app), 'Beautiful', 'ban', reason='Not in this chronicle')
    draft_id, res = _submit(app, _sheet(merits=[_mf('Beautiful', 1)]))
    body = res.get_json()
    assert res.status_code == 422 and body['code'] == 'merit_banned'
    assert 'Not in this chronicle' in body['problems'][0]
    assert _status(app, draft_id) == 'draft'


def test_a_ban_outranks_a_cap_for_the_code_and_both_are_listed(app):
    _set(_staff(app), 'Beautiful', 'ban')
    _, res = _submit(app, _sheet(merits=[_mf('Beautiful', 1), OOP(3)]))
    body = res.get_json()
    assert body['code'] == 'merit_banned' and len(body['problems']) == 2


def test_a_flagged_item_is_allowed(app):
    draft_id, res = _submit(app, _sheet(merits=[_mf('Gardener', 3)], flaws=[_mf('Empty', 1, 'flaw')]))
    assert res.status_code == 200, res.get_json()


def test_a_flaw_can_be_banned_or_capped_like_a_merit(app):
    _set(_staff(app), 'Cursed Object', 'ban')
    _, res = _submit(app, _sheet(flaws=[_mf('Cursed Object', 1, 'flaw', detail='x')]))
    assert res.status_code == 422 and res.get_json()['code'] == 'merit_banned'


@pytest.mark.parametrize('where', ['backgrounds', 'merits', 'flaws'])
def test_every_list_on_the_sheet_is_checked(app, where):
    _, res = _submit(app, _sheet(**{where: [OOP(3)]}))
    assert res.status_code == 422 and res.get_json()['code'] == 'merit_over_cap'


def test_a_predator_type_pick_is_a_choice_and_is_checked(app):
    sheet = _sheet(predatorType={'name': 'Osiris', 'pickedMeritsAndFlaws': [OOP(3)]})
    _, res = _submit(app, sheet)
    assert res.status_code == 422 and res.get_json()['code'] == 'merit_over_cap'


def test_a_starting_xp_purchase_is_checked_by_the_rating_it_reaches(app):
    # The sheet and its purchase agree, as the creator saves them: 1 dot at Freebies, 2 more bought.
    purchase = {'kind': 'merit', 'name': 'Object of Power', 'dots': 2, 'from': 1, 'detail': 'Lucky dice'}
    _, res = _submit(app, _sheet(merits=[OOP(3)], cc_xp_purchases=[purchase]))
    assert res.status_code == 422 and res.get_json()['code'] == 'merit_over_cap'
    ok = {**purchase, 'dots': 1}
    _, res = _submit(app, _sheet(merits=[OOP(2)], cc_xp_purchases=[ok]))
    assert res.status_code == 200, res.get_json()


def test_a_purchase_over_the_cap_is_caught_even_when_the_sheet_entry_is_not(app):
    purchase = {'kind': 'merit', 'name': 'Object of Power', 'dots': 3, 'from': 0, 'detail': 'Lucky dice'}
    with app.app_context():
        bans, over = rules.restriction_problems({'cc_xp_purchases': [purchase]})
    assert bans == [] and len(over) == 1 and 'you have 3' in over[0]


def test_what_a_predator_type_or_loresheet_grants_outright_is_exempt(app):
    """Grants are the rules' doing, not a choice: a banned or over-cap item granted is not refused."""
    _set(_staff(app), 'Beautiful', 'ban')
    sheet = _sheet(
        predator_type_grants=[{'name': 'Object of Power', 'level': 3, 'type': 'merit', 'background': False},
                              {'name': 'Beautiful', 'level': 1, 'type': 'merit', 'background': False}],
        loresheet_grants=[{'kind': 'merit', 'name': 'Object of Power', 'level': 3, 'loresheet': 'x',
                           'dot': 1, 'dot_name': 'd'}])
    draft_id, res = _submit(app, sheet)
    assert res.status_code == 200, res.get_json()


def _staff_owner(app, discord_id='111'):
    """A staff session that also owns the draft (a staff member's own character)."""
    client = _staff(app)
    with client.session_transaction() as sess:
        sess['discord_id'] = discord_id
    return client


def test_a_staff_member_submitting_their_own_character_is_held_to_the_rules(app):
    """Submit applies to anyone submitting, like the Ingrained and detail checks; only staff
    saves and approval are exempt (the next tests)."""
    draft_id, res = _submit(app, _sheet(merits=[OOP(3)]), client=_staff_owner(app))
    assert res.status_code == 422 and res.get_json()['code'] == 'merit_over_cap'
    assert _status(app, draft_id) == 'draft'
    within, ok = _submit(app, _sheet(merits=[OOP(2)]), client=_staff_owner(app))
    assert ok.status_code == 200 and _status(app, within) == 'submitted'


def test_staff_save_and_approval_are_exempt_while_staff_submit_is_not(app):
    from tests.approve_helpers import approve_post
    over = _sheet(merits=[OOP(3)])
    draft_id = _draft(app, _sheet(merits=[OOP(2)]), status='submitted')
    assert _put(_staff_owner(app), draft_id, over).status_code == 200
    assert approve_post(_staff(app), f'/cc-admin/drafts/{draft_id}/approve').status_code == 302
    assert _status(app, draft_id) == 'approved'


@pytest.mark.parametrize('level', ['²', '³', '٣', '３', '²3', '1²'])
def test_a_non_ascii_digit_is_an_unreadable_rating_not_a_crash(app, level):
    """str.isdigit() is true for these but int() raises: an unrestricted item must not 500."""
    plain = _sheet(merits=[{'name': 'Beautiful', 'level': level}])
    draft_id, res = _submit(app, plain)
    assert res.status_code == 200, res.get_data(as_text=True)
    capped = _sheet(merits=[{'name': 'Object of Power', 'level': level, 'detail': 'x'}])
    _, res = _submit(app, capped)
    assert res.status_code == 422 and res.get_json()['code'] == 'merit_over_cap'
    assert 'cannot be read' in ' '.join(res.get_json()['problems'])


@pytest.mark.parametrize('status', ['draft', 'submitted'])
def test_a_non_ascii_digit_does_not_crash_a_save(app, status):
    draft_id = _draft(app, _sheet(), status=status)
    res = _put(_real_player(app), draft_id, _sheet(merits=[{'name': 'Beautiful', 'level': '²'}]))
    assert res.status_code == 200, res.get_data(as_text=True)


def test_a_non_ascii_digit_in_a_purchase_is_unreadable_too(app):
    sheet = _sheet(cc_xp_purchases=[{'kind': 'merit', 'name': 'Object of Power', 'dots': '²', 'from': 0,
                                     'detail': 'Lucky dice'}],
                   merits=[OOP(1)])
    _, res = _submit(app, sheet)
    assert res.status_code == 422 and res.get_json()['code'] == 'merit_over_cap'


@pytest.mark.parametrize('name', ['object of power', 'OBJECT OF POWER', '  Object of Power ', 'Object   of Power'])
def test_names_are_matched_loosely_so_spacing_and_case_do_not_slip_past(app, name):
    _, res = _submit(app, _sheet(merits=[_mf(name, 3)]))
    assert res.status_code == 422 and res.get_json()['code'] == 'merit_over_cap'


@pytest.mark.parametrize('level', ['3', 3.0, None, 'three', [3], True])
def test_a_rating_that_is_not_a_plain_number_cannot_hide_an_over_cap_item(app, level):
    _, res = _submit(app, _sheet(merits=[{'name': 'Object of Power', 'level': level, 'detail': 'x'}]))
    assert res.status_code == 422 and res.get_json()['code'] == 'merit_over_cap'


def test_a_sheet_with_junk_in_its_lists_is_not_an_error(app):
    sheet = _sheet(merits=[None, 5, 'Object of Power', {'level': 3}, {'name': 7, 'level': 3}], flaws='x',
                   predatorType='Osiris', cc_xp_purchases=[None, {'kind': 'merit'}, 3])
    draft_id, res = _submit(app, sheet)
    assert res.status_code == 200, res.get_json()


def test_the_submit_check_changes_nothing_for_a_sheet_with_no_restricted_items(app):
    draft_id, res = _submit(app, _sheet(merits=[_mf('Beautiful', 2)]))
    assert res.status_code == 200


# ── A later save to a draft in review ────────────────────────────────────────

def _put(client, draft_id, data):
    return client.put(f'/api/cc/characters/{draft_id}', json={'character_data': data})


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_players_save_to_a_draft_in_review_cannot_add_an_over_cap_item(app, status):
    stored = _sheet(merits=[OOP(2)])
    draft_id = _draft(app, stored, status=status)
    res = _put(_real_player(app), draft_id, _sheet(merits=[OOP(3)]))
    assert res.status_code == 422 and res.get_json()['code'] == 'merit_over_cap'
    assert _stored(app, draft_id) == stored


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_players_save_to_a_draft_in_review_cannot_add_a_banned_item(app, status):
    _set(_staff(app), 'Beautiful', 'ban')
    stored = _sheet()
    draft_id = _draft(app, stored, status=status)
    res = _put(_real_player(app), draft_id, _sheet(merits=[_mf('Beautiful', 1)]))
    assert res.status_code == 422 and res.get_json()['code'] == 'merit_banned'
    assert _stored(app, draft_id) == stored


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_players_save_that_stays_within_the_rules_still_lands(app, status):
    draft_id = _draft(app, _sheet(merits=[OOP(1)]), status=status)
    changed = _sheet(merits=[OOP(2), _mf('Gardener', 1)])
    assert _put(_real_player(app), draft_id, changed).status_code == 200
    assert _stored(app, draft_id) == changed


def test_a_plain_drafts_autosave_is_not_held_to_it(app):
    draft_id = _draft(app, _sheet(), status='draft')
    over = _sheet(merits=[OOP(3)])
    assert _put(_real_player(app), draft_id, over).status_code == 200
    assert _stored(app, draft_id) == over


def test_staff_may_save_what_players_may_not(app):
    _set(_staff(app), 'Beautiful', 'ban')
    draft_id = _draft(app, _sheet(), status='submitted')
    over = _sheet(merits=[OOP(3), _mf('Beautiful', 1)])
    assert _put(_staff(app), draft_id, over).status_code == 200
    assert _stored(app, draft_id) == over


def test_a_rule_staff_set_after_a_draft_was_submitted_holds_a_later_player_save(app):
    draft_id = _draft(app, _sheet(merits=[_mf('Beautiful', 2)]), status='submitted')
    _set(_staff(app), 'Beautiful', 'ban')
    res = _put(_real_player(app), draft_id, _sheet(merits=[_mf('Beautiful', 2)]))
    assert res.status_code == 422 and res.get_json()['code'] == 'merit_banned'


# ── The staff review page ────────────────────────────────────────────────────

def _review(app, data, status='submitted'):
    draft_id = _draft(app, data, status=status)
    res = _staff(app).get(f'/cc-admin/drafts/{draft_id}')
    assert res.status_code == 200
    return res.get_data(as_text=True)


def test_the_review_page_flags_cult_items_with_their_reason(app):
    body = _review(app, _sheet(merits=[_mf('Gardener', 3)], flaws=[_mf('Empty', 1, 'flaw')]))
    assert 'merit-restriction-flags' in body
    assert 'Gardener' in body and '3 dots' in body and 'Empty' in body
    assert 'confirm the cult and its faction' in body
    assert 'merit-restriction-violations' not in body


def test_the_review_page_flags_a_granted_item_too_and_says_it_is_granted(app):
    body = _review(app, _sheet(predator_type_grants=[{'name': 'Fixer', 'level': 2, 'type': 'merit', 'background': False}]))
    assert 'merit-restriction-flags' in body and 'Fixer' in body and 'granted' in body


_BUILT_CATALOG = cc_admin_module._CATALOG_JSON
_ANGEL_DOT_2 = {'loresheet_purchases': [{'loresheet_id': 'child-of-the-angel-michael', 'dot': 2}]}


@pytest.fixture
def real_loresheets(monkeypatch):
    """The built loresheet catalogue (npm run catalog), in place of conftest's stand-in."""
    if not os.path.exists(_BUILT_CATALOG):
        if os.environ.get('REQUIRE_LORESHEET_CATALOG') == '1':
            pytest.fail(f'no catalogue at {_BUILT_CATALOG}: run npm run catalog')
        pytest.skip('needs the catalogue (npm run catalog in apps/character-app)')
    monkeypatch.setattr(cc_admin_module, '_CATALOG_JSON', _BUILT_CATALOG)
    cc_admin_module._read_loresheet_catalog.cache_clear()
    yield
    cc_admin_module._read_loresheet_catalog.cache_clear()


def test_a_loresheet_grant_is_flagged_from_the_dots_held_with_no_grants_array(app, real_loresheets):
    """Child of the Angel Michael dot 2 grants Stunning 4; the server works that out itself."""
    _set(_staff(app), 'Stunning', 'flag', reason='Cult look')
    body = _review(app, _sheet(**_ANGEL_DOT_2))
    assert 'merit-restriction-flags' in body
    assert 'Stunning' in body and '4 dots' in body and 'granted' in body and 'Cult look' in body


def test_a_forged_loresheet_grants_array_flags_and_exempts_nothing(app, real_loresheets):
    _set(_staff(app), 'Stunning', 'flag')
    forged = [{'kind': 'merit', 'name': 'Stunning', 'level': 4, 'loresheet': 'x', 'dot': 2, 'dot_name': 'd'}]
    assert 'merit-restriction' not in _review(app, _sheet(loresheet_grants=forged))
    # ...and listing a banned or over-cap item there does not excuse choosing it.
    _set(_staff(app), 'Beautiful', 'ban')
    sheet = _sheet(merits=[_mf('Beautiful', 1), OOP(3)],
                   loresheet_grants=[{'kind': 'merit', 'name': 'Beautiful', 'level': 1},
                                     {'kind': 'merit', 'name': 'Object of Power', 'level': 3}])
    _, res = _submit(app, sheet)
    assert res.status_code == 422 and res.get_json()['code'] == 'merit_banned'
    assert len(res.get_json()['problems']) == 2


def test_a_banned_item_a_loresheet_dot_grants_is_not_refused(app, real_loresheets):
    """Grants are the rules' doing: ban Stunning and the dot that gives it still submits."""
    _set(_staff(app), 'Stunning', 'ban')
    sheet = _sheet(**_ANGEL_DOT_2)
    assert [g['name'] for g in loresheet_grants(sheet) if g['kind'] == 'merit'] == ['Stunning']
    _, res = _submit(app, sheet)
    assert res.status_code == 200, res.get_json()


def test_the_review_page_shows_what_a_players_submit_would_be_refused_for(app):
    _set(_staff(app), 'Beautiful', 'ban', reason='Closed')
    body = _review(app, _sheet(merits=[OOP(3), _mf('Beautiful', 1)]))
    assert 'merit-restriction-violations' in body
    assert 'Object of Power is limited to 2 dots' in body
    assert 'Beautiful is not allowed at character creation. Closed' in body
    assert 'does not block approval' in body


def test_the_review_page_is_quiet_for_a_sheet_with_nothing_restricted(app):
    body = _review(app, _sheet(merits=[_mf('Beautiful', 2)]))
    assert 'merit-restriction' not in body


def test_the_review_page_is_quiet_once_a_draft_is_approved(app):
    body = _review(app, _sheet(merits=[_mf('Gardener', 3), OOP(3)]), status='approved')
    assert 'merit-restriction' not in body


def test_an_over_cap_draft_can_still_be_approved(app):
    from tests.approve_helpers import approve_post
    draft_id = _draft(app, _sheet(merits=[OOP(3)]), status='submitted')
    res = approve_post(_staff(app), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code == 302
    assert _status(app, draft_id) == 'approved'
