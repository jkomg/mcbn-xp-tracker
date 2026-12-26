"""Powers bought with XP through the Ingrained Discipline flaw (#530).

Driven through the real routes: the player spend form, the bot API, staff
approve / bulk-approve / reverse, and the pages that show the sheet.
"""

import json
import os
from unittest.mock import MagicMock

import pytest
from flask import Blueprint, Flask
from flask_wtf.csrf import CSRFProtect

import app as app_module
from app import cc_ingrained_powers as ingrained
from app.blueprints import cc_admin as cc_admin_module
from app.blueprints import player as player_module
from app.blueprints import spends as spends_module
from app.db import CharacterDraft, DbAuditLog, DbCharacter, DbSpendRequest, db
from app.db_service import DBService

_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')
_STATIC_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'static')
_REAL_CATALOG = os.path.join(os.path.dirname(__file__), '..', 'app', 'static', 'character-app',
                             'discipline-power-catalog.json')

NAME = 'Iron Ivan'

# A stand-in catalogue, so the rules are tested whatever the build wrote.
_POWERS = [
    {'discipline': 'dominate', 'name': 'Cloud Memory', 'level': 1},
    {'discipline': 'dominate', 'name': 'Compel', 'level': 1},
    {'discipline': 'dominate', 'name': 'Mesmerize', 'level': 2},
    {'discipline': 'dominate', 'name': 'Dementation', 'level': 2,
     'amalgamPrerequisites': [{'discipline': 'obfuscate', 'level': 2}]},
    {'discipline': 'dominate', 'name': 'The Forgetful Mind', 'level': 3},
    {'discipline': 'dominate', 'name': 'Rationalize', 'level': 3},
    {'discipline': 'auspex', 'name': 'Sense the Unseen', 'level': 1},
]

_fake_dashboard_bp = Blueprint('dashboard', __name__)


@_fake_dashboard_bp.route('/login')
def login():
    return 'login', 200


@_fake_dashboard_bp.route('/')
def index():
    return 'home', 200


@pytest.fixture(autouse=True)
def _catalogue(tmp_path, monkeypatch):
    path = tmp_path / 'discipline-power-catalog.json'
    path.write_text(json.dumps(_POWERS), encoding='utf-8')
    monkeypatch.setattr(ingrained, '_CATALOG_JSON', str(path))
    ingrained._cached_catalog.cache_clear()
    yield
    ingrained._cached_catalog.cache_clear()


def _power(name, discipline, level, **extra):
    return {'name': name, 'discipline': discipline, 'level': level, 'summary': '', 'description': '',
            'dicePool': '', 'rouseChecks': 0, 'amalgamPrerequisites': [], **extra}


def _sheet(flaws=None, **extra):
    data = {
        'clan': 'Ventrue',
        'flaws': [{'name': 'Ingrained Discipline', 'level': 2, 'detail': 'Dominate'}] if flaws is None else flaws,
        # Four powers held: the rating the flaw needs (3+) and the book's example (Dominate 4).
        'disciplines': [_power('Hold One', 'dominate', 1), _power('Hold Two', 'dominate', 1),
                        _power('Hold Three', 'dominate', 2), _power('Hold Four', 'dominate', 2)],
    }
    data.update(extra)
    return data


def _app():
    app = Flask(__name__, template_folder=_TEMPLATES_DIR, static_folder=_STATIC_DIR)
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
                      SQLALCHEMY_TRACK_MODIFICATIONS=False, SECRET_KEY='test',
                      ALLOWED_DISCORD_IDS=set(), WTF_CSRF_ENABLED=False)
    db.init_app(app)
    CSRFProtect().init_app(app)
    service = DBService()
    app_module.db_service = service
    player_module.db_service = service
    player_module.sheets_sync = None
    spends_module.db_service = service
    spends_module.sheets_sync = None
    cc_admin_module.db_service = service
    app.register_blueprint(player_module.bp, url_prefix='/player')
    app.register_blueprint(spends_module.bp, url_prefix='/spends')
    app.register_blueprint(cc_admin_module.bp)
    app.register_blueprint(_fake_dashboard_bp)
    # The pages extend base.html, whose navigation links to blueprints this app lacks.
    app.url_build_error_handlers.append(lambda error, endpoint, values: '#')
    with app.app_context():
        db.create_all()
    return app


def _seed(app, data=None, creation_xp=100):
    with app.app_context():
        char = DbCharacter(character_name=NAME, player_discord='111', active=True, status='active',
                           creation_xp=creation_xp)
        db.session.add(char)
        db.session.flush()
        db.session.add(CharacterDraft(
            player_discord_id='111', character_name=NAME, status='approved',
            roster_character_id=char.id, character_data=json.dumps(_sheet() if data is None else data),
        ))
        db.session.commit()


def _player(app):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['discord_id'] = '111'
    return client


def _staff(app):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['staff_user'] = 'Tester'
    return client


def _form(power='Compel', level='1', trait='Dominate', **over):
    form = {'spend_category': 'Ingrained Discipline power', 'trait_name': trait, 'power_name': power,
            'justification': 'The book says so', 'current_dots': '0', 'new_dots': level}
    form.update(over)
    return form


def _submit(client, **kw):
    return client.post(f'/player/{NAME}/spend', data=_form(**kw), follow_redirects=True)


def _rows(app):
    with app.app_context():
        return [(r.id, r.power_name, r.new_dots, r.xp_cost, r.status, r.trait_name, r.current_dots)
                for r in DbSpendRequest.query.order_by(DbSpendRequest.id).all()]


def _sheet_powers(app):
    with app.app_context():
        draft = CharacterDraft.query.filter_by(character_name=NAME, status='approved').first()
        return json.loads(draft.character_data)


# ── submit: what is allowed ──────────────────────────────────────────────────

def test_submit_charges_level_times_five_and_stores_the_canonical_names():
    app = _app()
    _seed(app)
    resp = _submit(_player(app), power='mesmerize', level='2', trait='dominate')
    assert b'Spend request submitted' in resp.data
    (row,) = _rows(app)
    assert row[1:] == ('Mesmerize', 2, 10, 'Pending', 'Dominate', 0)


def test_three_levels_in_total_are_allowed_in_every_combination():
    for picks in ([('Cloud Memory', '1'), ('Compel', '1')], [('Mesmerize', '2'), ('Compel', '1')],
                  [('The Forgetful Mind', '3')]):
        app = _app()
        _seed(app)
        client = _player(app)
        for power, level in picks:
            assert b'Spend request submitted' in _submit(client, power=power, level=level).data
        assert len(_rows(app)) == len(picks)


def test_a_fourth_level_is_refused_whether_the_others_are_pending_or_approved():
    app = _app()
    _seed(app)
    client = _player(app)
    _submit(client, power='Mesmerize', level='2')
    _submit(client, power='Compel', level='1')
    resp = _submit(client, power='Cloud Memory', level='1')
    assert b'allows 3 levels' in resp.data
    assert len(_rows(app)) == 2
    # Approving them changes nothing: the running total counts approved powers too.
    staff = _staff(app)
    for row_id, *_ in _rows(app):
        staff.post(f'/spends/{row_id}/approve', data={'verified_cost': '10' if row_id == 1 else '5'})
    assert b'allows 3 levels' in _submit(client, power='Cloud Memory', level='1').data
    assert len(_rows(app)) == 2


def test_a_level_three_power_cannot_follow_a_level_one():
    app = _app()
    _seed(app)
    client = _player(app)
    _submit(client, power='Compel', level='1')
    assert b'would make 4' in _submit(client, power='Rationalize', level='3').data


# ── submit: what is refused ──────────────────────────────────────────────────

@pytest.mark.parametrize('flaws', [[], [{'name': 'Ingrained Discipline', 'level': 2}],
                                   [{'name': 'Ingrained Discipline', 'level': 2, 'detail': 'Dominate'},
                                    {'name': 'Ingrained Discipline', 'level': 2, 'detail': 'Auspex'}]])
def test_refused_without_exactly_one_flaw_naming_a_discipline(flaws):
    app = _app()
    _seed(app, _sheet(flaws=flaws))
    resp = _submit(_player(app))
    assert b'exactly one Ingrained Discipline flaw' in resp.data
    assert _rows(app) == []


def test_refused_in_a_discipline_the_flaw_does_not_name():
    app = _app()
    _seed(app)
    resp = _submit(_player(app), power='Sense the Unseen', trait='Auspex')
    assert b'can only be bought in Dominate' in resp.data
    assert _rows(app) == []


@pytest.mark.parametrize('power,level,message', [
    ('Not A Power', '1', 'is not a Dominate power'),
    ('Sense the Unseen', '1', 'is not a Dominate power'),   # a real power, another Discipline
    ('Mesmerize', '1', 'is a level 2 power, not level 1'),   # wrong level for the power
    ('Compel', '4', 'must be level 1 to 3'),
    ('Compel', '0', 'must be level 1 to 3'),
    ('', '1', 'power name is required'),
])
def test_refused_for_a_power_that_does_not_exist_at_that_level(power, level, message):
    app = _app()
    _seed(app)
    resp = _submit(_player(app), power=power, level=level)
    assert message.encode() in resp.data
    assert _rows(app) == []


def test_refused_for_a_power_the_character_already_holds_or_has_requested():
    app = _app()
    data = _sheet()
    data['disciplines'].append(_power('Compel', 'dominate', 1))
    _seed(app, data)
    client = _player(app)
    assert b'already has Compel' in _submit(client, power='Compel').data
    _submit(client, power='Cloud Memory')
    assert b'already bought, or waiting' in _submit(client, power='Cloud Memory').data
    assert len(_rows(app)) == 1


def test_refused_without_an_approved_sheet():
    app = _app()
    with app.app_context():
        db.session.add(DbCharacter(character_name=NAME, player_discord='111', active=True, status='active'))
        db.session.commit()
    assert b'need an approved character sheet' in _submit(_player(app)).data
    assert _rows(app) == []


def test_refused_without_the_catalogue(monkeypatch, tmp_path):
    app = _app()
    _seed(app)
    monkeypatch.setattr(ingrained, '_CATALOG_JSON', str(tmp_path / 'missing.json'))
    ingrained._cached_catalog.cache_clear()
    assert b'catalogue is missing' in _submit(_player(app)).data
    assert _rows(app) == []


def test_a_stray_current_dots_is_zeroed_so_it_cannot_read_as_a_dependency():
    app = _app()
    _seed(app)
    _submit(_player(app), power='Mesmerize', level='2', current_dots='1')
    assert _rows(app)[0][6] == 0


def test_the_bot_api_is_held_to_the_same_rules(monkeypatch):
    from app.blueprints import api as api_module
    app = _app()
    _seed(app)
    app.register_blueprint(api_module.bp, url_prefix='/api')
    monkeypatch.setattr(api_module, '_requester_from_payload',
                        lambda payload: ('111', 'p', '111', 'p', False, None))
    monkeypatch.setattr(api_module, '_requester_can_access_character', lambda *a, **k: True)
    api_module.db_service = app_module.db_service
    api_module.sheets_sync = None
    view = api_module.submit_spend.__wrapped__ if hasattr(api_module.submit_spend, '__wrapped__') \
        else api_module.submit_spend
    with app.test_request_context(json={
            'characterName': NAME, 'spendCategory': 'Ingrained Discipline power', 'traitName': 'Auspex',
            'powerName': 'Sense the Unseen', 'currentDots': 0, 'newDots': 1, 'justification': 'x'}):
        resp = view()
    body, status = resp if isinstance(resp, tuple) else (resp, resp.status_code)
    assert status == 400
    assert 'can only be bought in Dominate' in body.get_json()['error']


# ── the spend form only offers it with the flaw ──────────────────────────────

def test_the_form_offers_the_category_only_with_the_flaw():
    with_flaw = _app()
    _seed(with_flaw)
    page = _player(with_flaw).get(f'/player/{NAME}').data.decode()
    assert '<option value="Ingrained Discipline power">' in page
    assert 'const INGRAINED_DISCIPLINE = "Dominate"' in page

    without = _app()
    _seed(without, _sheet(flaws=[]))
    page = _player(without).get(f'/player/{NAME}').data.decode()
    assert '<option value="Ingrained Discipline power">' not in page
    assert 'const INGRAINED_DISCIPLINE = null' in page


def test_a_wish_list_item_is_held_to_the_rules_and_converts_into_a_checked_spend():
    app = _app()
    _seed(app)
    client = _player(app)
    resp = client.post(f'/player/{NAME}/wishlist/add', data=_form(power='Not A Power'), follow_redirects=True)
    with app.app_context():
        from app.db import DbWishListItem
        assert DbWishListItem.query.count() == 0
    assert b'is not a Dominate power' in resp.data
    client.post(f'/player/{NAME}/wishlist/add', data=_form(power='Compel'), follow_redirects=True)
    with app.app_context():
        from app.db import DbWishListItem
        item = DbWishListItem.query.one()
        assert (item.xp_cost, item.current_dots) == (5, 0)
        item_id = item.id
    client.post(f'/player/{NAME}/wishlist/{item_id}/spend', follow_redirects=True)
    assert _rows(app)[0][1:5] == ('Compel', 1, 5, 'Pending')


# ── approval, the sheet and reversal ─────────────────────────────────────────

def _approve(app, row_id, cost):
    return _staff(app).post(f'/spends/{row_id}/approve', data={'verified_cost': str(cost)})


def test_approval_adds_a_marked_power_and_leaves_the_rating_alone():
    app = _app()
    _seed(app)
    _submit(_player(app), power='Mesmerize', level='2')
    before = _sheet_powers(app)
    assert _approve(app, 1, 10).status_code == 302
    after = _sheet_powers(app)
    added = [p for p in after['disciplines'] if p not in before['disciplines']]
    assert len(added) == 1 and added[0]['name'] == 'Mesmerize' and added[0]['level'] == 2
    assert added[0]['discipline'] == 'dominate' and added[0]['source'] == 'ingrained'
    # What the rating is worked out from: the same four powers as before.
    assert ingrained.rating_power_count(after, 'dominate') == ingrained.rating_power_count(before, 'dominate') == 4
    assert _rows(app)[0][4] == 'Approved'
    with app.app_context():
        assert app_module.db_service.get_xp_totals(NAME)['total_spends'] == 10


def test_the_next_dot_can_still_be_bought_normally_afterwards():
    app = _app()
    _seed(app)
    _submit(_player(app), power='Compel')
    _approve(app, 1, 5)
    resp = _player(app).post(f'/player/{NAME}/spend', data={
        'spend_category': 'Discipline (In-Clan)', 'trait_name': 'Dominate', 'power_name': 'Rationalize',
        'justification': 'next dot', 'current_dots': '4', 'new_dots': '5', 'is_in_clan': '1'},
        follow_redirects=True)
    assert b'for 25 XP' in resp.data


def test_approval_is_checked_again_when_the_flaw_has_gone_meanwhile():
    app = _app()
    _seed(app)
    _submit(_player(app), power='Compel')
    with app.app_context():
        draft = CharacterDraft.query.filter_by(character_name=NAME).first()
        draft.character_data = json.dumps(_sheet(flaws=[]))
        db.session.commit()
    resp = _approve(app, 1, 5)
    assert resp.status_code == 302
    assert _rows(app)[0][4] == 'Pending'
    with app.app_context():
        assert app_module.db_service.get_xp_totals(NAME)['total_spends'] == 0


def test_bulk_approve_skips_one_the_rules_no_longer_allow():
    app = _app()
    _seed(app)
    _submit(_player(app), power='Compel')
    with app.app_context():
        draft = CharacterDraft.query.filter_by(character_name=NAME).first()
        draft.character_data = json.dumps(_sheet(flaws=[]))
        db.session.commit()
    _staff(app).post('/spends/bulk-approve', data={'spend_ids': ['1']})
    assert _rows(app)[0][4] == 'Pending'
    assert not any(p.get('source') for p in _sheet_powers(app)['disciplines'])


def test_bulk_approve_approves_a_valid_one_and_patches_the_sheet():
    app = _app()
    _seed(app)
    _submit(_player(app), power='Compel')
    _staff(app).post('/spends/bulk-approve', data={'spend_ids': ['1']})
    assert _rows(app)[0][4] == 'Approved'
    assert [p['name'] for p in _sheet_powers(app)['disciplines'] if p.get('source') == 'ingrained'] == ['Compel']


def test_reversal_removes_only_the_power_and_the_rating_is_untouched():
    app = _app()
    _seed(app)
    _submit(_player(app), power='Compel')
    _approve(app, 1, 5)
    assert any(p.get('source') == 'ingrained' for p in _sheet_powers(app)['disciplines'])
    _staff(app).post('/spends/1/reverse', data={})
    after = _sheet_powers(app)
    assert not any(p.get('source') == 'ingrained' for p in after['disciplines'])
    assert after['disciplines'] == _sheet()['disciplines']
    assert _rows(app)[0][4] == 'Pending'


def test_reversal_never_removes_a_normally_bought_power_of_the_same_name():
    data = _sheet()
    app = _app()
    _seed(app, data)
    _submit(_player(app), power='Compel')
    _approve(app, 1, 5)
    with app.app_context():
        draft = CharacterDraft.query.filter_by(character_name=NAME).first()
        sheet = json.loads(draft.character_data)
        for p in sheet['disciplines']:
            if p['name'] == 'Compel':
                del p['source']      # staff re-marked it as an ordinary power
        draft.character_data = json.dumps(sheet)
        db.session.commit()
    _staff(app).post('/spends/1/reverse', data={})
    assert any(p['name'] == 'Compel' for p in _sheet_powers(app)['disciplines'])


def test_a_reversed_spend_still_counts_toward_the_three_levels():
    app = _app()
    _seed(app)
    client = _player(app)
    _submit(client, power='Mesmerize', level='2')
    _approve(app, 1, 10)
    _staff(app).post('/spends/1/reverse', data={})
    _submit(client, power='Compel')
    assert b'would make 6' in _submit(client, power='Rationalize', level='3').data
    # Re-approving the reversed one leaves it out of its own total.
    assert _approve(app, 1, 10).status_code == 302
    assert _rows(app)[0][4] == 'Approved'


# ── audit ────────────────────────────────────────────────────────────────────

def test_submit_approve_and_reverse_are_each_audited_and_name_the_power():
    app = _app()
    _seed(app)
    _submit(_player(app), power='Compel')
    _approve(app, 1, 5)
    _staff(app).post('/spends/1/reverse', data={})
    with app.app_context():
        entries = {(e.action_type, e.details) for e in app_module.db_service.get_audit_log(limit=50)}
    kinds = {k for k, _ in entries}
    assert {'player_spend_submitted', 'approve_spend', 'reverse_spend'} <= kinds
    assert any(k == 'approve_spend' and '[Compel]' in d for k, d in entries)
    assert any(k == 'reverse_spend' and '[Compel]' in d for k, d in entries)


# ── amalgam prerequisites ───────────────────────────────────────────────────

def _with_obfuscate(app, ordinary, ingrained=0):
    with app.app_context():
        draft = CharacterDraft.query.filter_by(character_name=NAME).first()
        sheet = json.loads(draft.character_data)
        sheet['disciplines'] += [_power(f'Obf {i}', 'obfuscate', 1) for i in range(ordinary)]
        sheet['disciplines'] += [_power(f'Obf Bought {i}', 'obfuscate', 1, source='ingrained')
                                 for i in range(ingrained)]
        draft.character_data = json.dumps(sheet)
        db.session.commit()


def test_an_amalgam_prerequisite_is_not_waived_by_the_flaw():
    app = _app()
    _seed(app)
    client = _player(app)
    resp = _submit(client, power='Dementation', level='2')
    assert b'needs Obfuscate 2' in resp.data and b'has 0' in resp.data
    assert _rows(app) == []
    _with_obfuscate(app, ordinary=1)
    assert b'needs Obfuscate 2' in _submit(client, power='Dementation', level='2').data
    _with_obfuscate(app, ordinary=1)
    assert b'Spend request submitted' in _submit(client, power='Dementation', level='2').data


def test_ingrained_powers_never_satisfy_an_amalgam_prerequisite():
    app = _app()
    _seed(app)
    _with_obfuscate(app, ordinary=1, ingrained=3)
    assert b'needs Obfuscate 2' in _submit(_player(app), power='Dementation', level='2').data


def test_the_amalgam_prerequisite_is_checked_again_at_approval():
    app = _app()
    _seed(app)
    _with_obfuscate(app, ordinary=2)
    _submit(_player(app), power='Dementation', level='2')
    with app.app_context():
        draft = CharacterDraft.query.filter_by(character_name=NAME).first()
        sheet = json.loads(draft.character_data)
        sheet['disciplines'] = [p for p in sheet['disciplines'] if p['discipline'] != 'obfuscate']
        draft.character_data = json.dumps(sheet)
        db.session.commit()
    _approve(app, 1, 10)
    assert _rows(app)[0][4] == 'Pending'


# ── requests that raced past the submit check ────────────────────────────────

def _race(app, levels_and_names):
    """Rows as two simultaneous submits leave them: each passed the check alone, so the
    route cannot produce this and the rows are written directly."""
    with app.app_context():
        for level, name in levels_and_names:
            db.session.add(DbSpendRequest(
                timestamp='20261226 12:00:00', character_name=NAME,
                spend_category='Ingrained Discipline power', trait_name='Dominate', power_name=name,
                current_dots=0, new_dots=level, xp_cost=level * 5, justification='x', status='Pending',
                verified_cost=0, reviewed_by='', review_date='', st_notes=''))
        db.session.commit()


def test_bulk_approval_approves_the_one_that_fits_and_refuses_only_the_one_that_exceeds():
    app = _app()
    _seed(app)
    _race(app, [(3, 'Rationalize'), (1, 'Compel')])
    # Posted newest first: the oldest is still processed first.
    _staff(app).post('/spends/bulk-approve', data={'spend_ids': ['2', '1']})
    assert [(r[1], r[4]) for r in _rows(app)] == [('Rationalize', 'Approved'), ('Compel', 'Pending')]
    names = [p['name'] for p in _sheet_powers(app)['disciplines'] if p.get('source') == 'ingrained']
    assert names == ['Rationalize']


def test_single_approval_of_each_in_turn_approves_the_first_and_refuses_the_second():
    app = _app()
    _seed(app)
    _race(app, [(3, 'Rationalize'), (1, 'Compel')])
    _approve(app, 2, 5)
    assert _rows(app)[1][4] == 'Approved'
    _approve(app, 1, 15)
    assert [r[4] for r in _rows(app)] == ['Pending', 'Approved']


def test_two_approvals_that_pass_the_check_before_either_writes_cannot_both_land():
    """The reviewer's interleaving: approval A validates, approval B runs to completion, then
    A writes. A's check is stale by then, so the write itself must refuse."""
    app = _app()
    _seed(app)
    _race(app, [(3, 'Rationalize'), (1, 'Compel')])
    real = spends_module.ingrained_power_problem
    nested = []

    def validate_then_let_the_other_approval_run(*args, **kwargs):
        problem = real(*args, **kwargs)
        if args[2] == 'Rationalize' and not nested:
            nested.append(_approve(app, 2, 5))
        return problem

    spends_module.ingrained_power_problem = validate_then_let_the_other_approval_run
    try:
        resp = _approve(app, 1, 15)
    finally:
        spends_module.ingrained_power_problem = real
    assert nested and nested[0].status_code == 302
    assert resp.status_code == 302
    assert [(r[1], r[4]) for r in _rows(app)] == [('Rationalize', 'Pending'), ('Compel', 'Approved')]
    with app.app_context():
        assert app_module.db_service.get_xp_totals(NAME)['total_spends'] == 5     # nothing charged for A
        assert db.session.get(DbSpendRequest, 1).verified_cost == 0
    assert [p['name'] for p in _sheet_powers(app)['disciplines'] if p.get('source')] == ['Compel']


def test_two_approvals_of_the_same_power_cannot_both_land():
    """Two pending requests for one power raced past submission. Approval A validates, B
    runs to completion, then A writes: 1 + 1 is within the limit, so only the duplicate
    rule in the write itself can refuse A."""
    app = _app()
    _seed(app)
    _race(app, [(1, 'Compel'), (1, ' compel ')])
    real = spends_module.ingrained_power_problem
    nested = []

    def validate_then_let_the_other_approval_run(*args, **kwargs):
        problem = real(*args, **kwargs)
        if not nested:
            nested.append(None)           # set first: the nested approval validates too
            nested[0] = _approve(app, 2, 5)
        return problem

    spends_module.ingrained_power_problem = validate_then_let_the_other_approval_run
    try:
        resp = _approve(app, 1, 5)
    finally:
        spends_module.ingrained_power_problem = real
    assert nested and nested[0].status_code == 302 and resp.status_code == 302
    assert [r[4] for r in _rows(app)] == ['Pending', 'Approved']
    with app.app_context():
        assert app_module.db_service.get_xp_totals(NAME)['total_spends'] == 5
        assert db.session.get(DbSpendRequest, 1).verified_cost == 0
        with pytest.raises(ValueError, match='already has this power'):
            app_module.db_service.approve_spend(1, 5, 'Tester')
    assert [p['name'] for p in _sheet_powers(app)['disciplines'] if p.get('source')] == ['Compel']


def test_bulk_approval_refuses_the_duplicate_power():
    app = _app()
    _seed(app)
    _race(app, [(1, 'Compel'), (1, 'Compel')])
    _staff(app).post('/spends/bulk-approve', data={'spend_ids': ['1', '2']})
    assert [r[4] for r in _rows(app)] == ['Approved', 'Pending']
    with app.app_context():
        assert app_module.db_service.get_xp_totals(NAME)['total_spends'] == 5


def test_a_rename_between_the_load_and_the_write_cannot_slip_past_the_limit():
    """Approval A loaded the pending level 3 row under the old name. Before it writes, the
    character is renamed and a level 1 approved. A's write must count under the name the
    database holds now, not the one A loaded."""
    app = _app()
    _seed(app)
    _race(app, [(3, 'Rationalize'), (1, 'Compel')])
    with app.app_context():
        table = DbSpendRequest.__table__
        loaded = db.session.get(DbSpendRequest, 1)
        assert loaded.character_name == NAME          # A's view, now about to go stale
        db.session.execute(table.update().values(character_name='Renamed Ivan'))
        db.session.execute(table.update().where(table.c.id == 2).values(status='Approved'))
        db.session.flush()
        assert loaded.character_name == NAME          # still stale in A's session
        with pytest.raises(ValueError, match='past 3 levels'):
            app_module.db_service.approve_spend(1, 15, 'Tester')
        db.session.rollback()
        assert db.session.get(DbSpendRequest, 1).status == 'Pending'
        assert db.session.get(DbSpendRequest, 1).verified_cost == 0


def test_the_refusal_at_approval_says_why_and_the_request_stays_pending():
    app = _app()
    _seed(app)
    _race(app, [(3, 'Rationalize'), (1, 'Compel')])
    _approve(app, 2, 5)
    page = _staff(app).post('/spends/1/approve', data={'verified_cost': '15'}, follow_redirects=True)
    assert b'would make 4' in page.data
    assert _rows(app)[0][4] == 'Pending'


def test_the_stale_write_reports_the_limit():
    app = _app()
    _seed(app)
    _race(app, [(3, 'Rationalize'), (1, 'Compel')])
    _approve(app, 2, 5)
    with app.app_context():
        with pytest.raises(ValueError, match='past 3 levels'):
            app_module.db_service.approve_spend(1, 15, 'Tester')   # past the route's own check


def test_the_write_is_refused_for_a_request_no_longer_pending():
    app = _app()
    _seed(app)
    _race(app, [(1, 'Compel')])
    _approve(app, 1, 5)
    with app.app_context():
        with pytest.raises(ValueError):
            app_module.db_service.approve_spend(1, 5, 'Tester')


def test_two_that_fit_together_are_both_approved_in_bulk():
    app = _app()
    _seed(app)
    _race(app, [(2, 'Mesmerize'), (1, 'Compel')])
    _staff(app).post('/spends/bulk-approve', data={'spend_ids': ['1', '2']})
    assert [r[4] for r in _rows(app)] == ['Approved', 'Approved']


# ── the Sheets mirror carries the same audit text ───────────────────────────

def test_every_audit_text_names_the_power_in_the_database_and_in_the_sheets_mirror():
    app = _app()
    _seed(app)
    mirror = MagicMock()
    spends_module.sheets_sync = mirror
    client = _staff(app)
    try:
        _race(app, [(1, 'Compel'), (1, 'Cloud Memory')])
        client.post('/spends/bulk-approve', data={'spend_ids': ['1']})            # bulk approve
        client.post('/spends/1/reverse', data={})                                  # reverse
        client.post('/spends/2/approve', data={'verified_cost': '5'})              # approve
        client.post('/spends/2/reverse', data={})
        client.post('/spends/2/deny', data={'notes': 'no'})                        # deny
    finally:
        spends_module.sheets_sync = None
    with app.app_context():
        db_rows = {r.action_type: r.details for r in DbAuditLog.query.all()}
    mirrored = {c.kwargs['action_type']: c.kwargs['details'] for c in mirror.sync_log_action.call_args_list}
    for action, power in (('approve_spend', '[Cloud Memory]'), ('reverse_spend', '[Cloud Memory]'),
                          ('deny_spend', '[Cloud Memory]')):
        assert power in db_rows[action], (action, db_rows[action])
        assert power in mirrored[action], (action, mirrored[action])
    # Bulk approve's own audit entry is distinguished by its wording.
    with app.app_context():
        bulk = [r.details for r in DbAuditLog.query.filter_by(action_type='approve_spend') if 'Bulk' in r.details]
    assert bulk and '[Compel]' in bulk[0]
    assert any('Bulk approved spend' in c.kwargs['details'] and '[Compel]' in c.kwargs['details']
               for c in mirror.sync_log_action.call_args_list)


# ── a Realm of Darkness import keeps the mark ────────────────────────────────

def _rod(powers):
    """A Realm of Darkness export: one Dominate power per level, {level: name}."""
    return {
        'attributes': {'strength': 2},
        'disciplines': {'dominate': {'name': 'Dominate',
                                     'powers': {str(level): {'name': n, 'description': 'd'}
                                                for level, n in powers.items()}}},
    }


_HELD = {1: 'Hold One', 2: 'Hold Two'}
_HELD_PLUS_BOUGHT = {**_HELD, 3: 'The Forgetful Mind'}


def _import(app, powers):
    resp = _player(app).post(f'/player/{NAME}/import-sheet', data={'sheet_json': json.dumps(_rod(powers))})
    assert resp.status_code in (200, 302)
    with app.app_context():
        return CharacterDraft.query.filter_by(character_name=NAME, status='sheet_review') \
            .order_by(CharacterDraft.submitted_at.desc()).first().id


def _approve_import(app, draft_id):
    from tests.approve_helpers import approve_post
    return approve_post(_staff(app), f'/cc-admin/sheet-imports/{draft_id}/approve')


def _flags(sheet):
    return [(p['name'], p.get('source')) for p in sheet['disciplines']]


def test_an_import_keeps_the_mark_on_a_bought_power_so_the_rating_reversal_and_warning_still_work():
    app = _app()
    _seed(app)
    _submit(_player(app), power='The Forgetful Mind', level='3')
    _approve(app, 1, 15)
    draft_id = _import(app, _HELD_PLUS_BOUGHT)
    with app.app_context():
        stored = json.loads(db.session.get(CharacterDraft, draft_id).character_data)
    assert ('The Forgetful Mind', 'ingrained') in _flags(stored)          # marked as soon as it is imported
    assert _approve_import(app, draft_id).status_code == 302
    sheet = _sheet_powers(app)
    assert ('The Forgetful Mind', 'ingrained') in _flags(sheet)
    assert ingrained.rating_power_count(sheet, 'dominate') == 2     # the two ordinary powers
    # Reversal can still find it ...
    _staff(app).post('/spends/1/reverse', data={})
    assert 'The Forgetful Mind' not in [n for n, _ in _flags(_sheet_powers(app))]


def test_an_import_with_the_flaw_gone_still_warns_about_the_bought_power():
    app = _app()
    _seed(app)
    _submit(_player(app), power='The Forgetful Mind', level='3')
    _approve(app, 1, 15)
    draft_id = _import(app, _HELD_PLUS_BOUGHT)
    _approve_import(app, draft_id)          # the import carries no flaw
    assert ingrained.ingrained_orphan_flags(_sheet_powers(app))
    page = _player(app).get(f'/player/{NAME}/sheet').data.decode()
    assert 'data-testid="ingrained-power-warning"' in page


def test_the_import_review_warns_when_a_bought_power_is_missing_from_the_import():
    app = _app()
    _seed(app)
    _submit(_player(app), power='The Forgetful Mind', level='3')
    _approve(app, 1, 15)
    draft_id = _import(app, _HELD)
    page = _staff(app).get(f'/cc-admin/sheet-imports/{draft_id}').data.decode()
    assert 'data-testid="ingrained-missing-warning"' in page
    assert 'The Forgetful Mind (Dominate) was bought through Ingrained Discipline' in page


def test_a_power_bought_after_the_import_was_made_is_marked_when_the_import_is_approved():
    app = _app()
    _seed(app)
    draft_id = _import(app, _HELD_PLUS_BOUGHT)
    _submit(_player(app), power='The Forgetful Mind', level='3')   # the living sheet lacks it, so allowed
    _approve(app, 1, 15)
    _approve_import(app, draft_id)
    assert ('The Forgetful Mind', 'ingrained') in _flags(_sheet_powers(app))


def test_an_unreversed_spend_only_marks_powers_it_bought():
    app = _app()
    _seed(app)
    _submit(_player(app), power='The Forgetful Mind', level='3')
    _approve(app, 1, 15)
    _staff(app).post('/spends/1/reverse', data={})            # no longer bought
    draft_id = _import(app, _HELD_PLUS_BOUGHT)
    with app.app_context():
        stored = json.loads(db.session.get(CharacterDraft, draft_id).character_data)
    assert ('The Forgetful Mind', None) in _flags(stored)


def test_an_import_approval_drops_the_mark_of_a_purchase_reversed_after_the_import_was_made():
    app = _app()
    _seed(app)
    _submit(_player(app), power='The Forgetful Mind', level='3')
    _approve(app, 1, 15)
    draft_id = _import(app, _HELD_PLUS_BOUGHT)            # made while the purchase stood: marked
    with app.app_context():
        stored = json.loads(db.session.get(CharacterDraft, draft_id).character_data)
    assert ('The Forgetful Mind', 'ingrained') in _flags(stored)
    _staff(app).post('/spends/1/reverse', data={})        # then the purchase is reversed
    _approve_import(app, draft_id)
    sheet = _sheet_powers(app)
    assert ('The Forgetful Mind', None) in _flags(sheet)  # an ordinary power now, with no stale mark
    assert ingrained.rating_power_count(sheet, 'dominate') == 3


def test_a_mark_nothing_backs_is_dropped_whatever_the_sheet_says():
    app = _app()
    _seed(app)
    sheet = {'disciplines': [_power('The Forgetful Mind', 'dominate', 3, source='ingrained')]}
    with app.app_context():
        assert ingrained.reconcile_imported_sheet(sheet, NAME) == []
    assert 'source' not in sheet['disciplines'][0]


# ── the flaw is gone ─────────────────────────────────────────────────────────

def test_staff_and_sheet_pages_warn_when_the_flaw_is_gone_but_the_power_stays():
    app = _app()
    _seed(app)
    _submit(_player(app), power='Compel')
    _approve(app, 1, 5)
    for flaws in ([], [{'name': 'Ingrained Discipline', 'level': 2, 'detail': 'Auspex'}]):
        with app.app_context():
            draft = CharacterDraft.query.filter_by(character_name=NAME).first()
            sheet = json.loads(draft.character_data)
            sheet['flaws'] = flaws
            draft.character_data = json.dumps(sheet)
            db.session.commit()
            assert ingrained.ingrained_orphan_flags(sheet)
        sheet_page = _player(app).get(f'/player/{NAME}/sheet').data.decode()
        assert 'data-testid="ingrained-power-warning"' in sheet_page
        assert 'The power stays on the sheet' in sheet_page
        assert 'Ingrained</span>' in sheet_page
        char_page = _player(app).get(f'/player/{NAME}').data.decode()
        assert 'data-testid="ingrained-power-warning"' in char_page
    assert _sheet_powers(app)['disciplines'][-1]['name'] == 'Compel'


def test_no_warning_while_the_flaw_still_names_the_discipline():
    app = _app()
    _seed(app)
    _submit(_player(app), power='Compel')
    _approve(app, 1, 5)
    assert 'data-testid="ingrained-power-warning"' not in _player(app).get(f'/player/{NAME}/sheet').data.decode()
    assert ingrained.ingrained_orphan_flags(_sheet_powers(app)) == []


# ── the rating, wherever the server works it out ─────────────────────────────

def test_rating_counts_skip_ingrained_powers():
    from app.cc_merit_detail import ingrained_review_flags, ingrained_submit_problem
    data = _sheet()
    data['disciplines'] = [_power('A', 'dominate', 1), _power('B', 'dominate', 1),
                           _power('C', 'dominate', 2, source='ingrained')]
    assert ingrained.rating_power_count(data, 'dominate') == 2
    # Two real powers is under the flaw's three-dot minimum, however many it was given.
    assert ingrained_submit_problem(data)[0] == 'ingrained_discipline_too_low'
    assert any('which has 2 dots' in f for f in ingrained_review_flags(data))


def test_oblivion_dots_for_a_ceremony_skip_ingrained_powers():
    from app.cc_mystic_of_the_void import _oblivion_known
    data = {'disciplines': [_power('A', 'oblivion', 1), _power('B', 'oblivion', 2, source='ingrained')]}
    dots, names = _oblivion_known(data)
    assert dots == 1 and names == {'A', 'B'}


def test_wiki_stats_mark_the_power():
    from app.character_sheet import _generate_stats_markdown
    data = _sheet()
    data['disciplines'].append(_power('Compel', 'dominate', 1, source='ingrained'))
    assert 'Compel [Ingrained] (L1)' in _generate_stats_markdown(data)


# ── the real catalogue ───────────────────────────────────────────────────────

# REQUIRE_LORESHEET_CATALOG=1 (set in CI) makes a missing catalogue fail here instead of
# skipping; it guards the discipline-power catalogue as well as the loresheet one.
@pytest.mark.skipif(not os.path.exists(_REAL_CATALOG) and os.environ.get('REQUIRE_LORESHEET_CATALOG') != '1',
                    reason='run `npm run catalog` in apps/character-app')
def test_the_built_catalogue_has_the_powers_the_book_example_needs(monkeypatch):
    assert os.path.exists(_REAL_CATALOG), 'run npm run catalog'
    monkeypatch.setattr(ingrained, '_CATALOG_JSON', _REAL_CATALOG)
    ingrained._cached_catalog.cache_clear()
    entries, problem = ingrained.power_catalog()
    assert problem is None
    dominate = {e['level'] for e in entries if e['discipline'] == 'dominate'}
    assert {1, 2, 3} <= dominate
    assert all(e['level'] >= 1 for e in entries)
    # The amalgam data is in the built catalogue, so the prerequisite check has something to read.
    dementation = next(e for e in entries if e['discipline'] == 'dominate' and e['name'] == 'Dementation')
    assert {'discipline': 'obfuscate', 'level': 2} in dementation['amalgamPrerequisites']
