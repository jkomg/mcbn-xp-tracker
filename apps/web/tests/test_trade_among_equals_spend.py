"""Trade Among Equals on the post-approval spend path (#480).

Low Clan dot 4 lets the holder "select one Low Clan's Discipline and buy dots of
that Discipline, using experience points as if it was in-clan". Creation prices
the Discipline the player named (cc_xp.purchase_rows); an XP spend after
approval must read the same pick off the approved sheet. Driven through the real
routes: the player spend form, the wish list, and staff (bulk) approval.
"""

import json
import os
import shutil
import subprocess

import pytest
from flask import Blueprint, Flask
from flask_wtf.csrf import CSRFProtect

import app as app_module
from app.blueprints import api as api_module
from app.blueprints import cc_admin as cc_admin_module
from app.blueprints import player as player_module
from app.blueprints import spends as spends_module
from app.db import CharacterDraft, DbAuditLog, DbCharacter, DbSpendRequest, DbWishListItem, db
from app.db_service import DBService

_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')
_STATIC_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'static')
_BUILT_CATALOG = cc_admin_module._CATALOG_JSON
_REQUIRE_CATALOG = os.environ.get('REQUIRE_LORESHEET_CATALOG') == '1'

pytestmark = pytest.mark.skipif(
    not os.path.exists(_BUILT_CATALOG) and not _REQUIRE_CATALOG,
    reason='needs the catalogue (npm run catalog in apps/character-app)')

NAME = 'Low Lucia'
# The options of the pick on Low Clan dot 4, in the catalogue's order.
_OPTIONS = ['animalism', 'auspex', 'blood sorcery', 'celerity', 'dominate',
            'fortitude', 'obfuscate', 'potence', 'presence', 'protean']

_fake_dashboard_bp = Blueprint('dashboard', __name__)


@_fake_dashboard_bp.route('/login')
def login():
    return 'login', 200


@_fake_dashboard_bp.route('/')
def index():
    return 'home', 200


@pytest.fixture(autouse=True)
def _real_catalog(monkeypatch):
    assert os.path.exists(_BUILT_CATALOG), f'no catalogue at {_BUILT_CATALOG}: run npm run catalog'
    monkeypatch.setattr(cc_admin_module, '_CATALOG_JSON', _BUILT_CATALOG)
    cc_admin_module._read_loresheet_catalog.cache_clear()
    yield
    cc_admin_module._read_loresheet_catalog.cache_clear()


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
    app.register_blueprint(player_module.bp, url_prefix='/player')
    app.register_blueprint(spends_module.bp, url_prefix='/spends')
    app.register_blueprint(_fake_dashboard_bp)
    # The bot's service-token API, on the same database.
    app.config.update(WEB_APP_API_TOKEN='legacy-token', WEB_APP_API_READ_TOKEN='',
                      WEB_APP_API_WRITE_TOKEN='', BOT_API_REPLAY_PROTECTION_ENABLED=False)
    api_module.db_service = service
    api_module.sheets_sync = None
    api_module.limiter = None
    app.register_blueprint(api_module.bp, url_prefix='/api')
    app.url_build_error_handlers.append(lambda error, endpoint, values: '#')
    with app.app_context():
        db.create_all()
    return app


def _sheet(named='animalism', clan='Brujah', **extra):
    """An approved Brujah (Celerity, Potence, Presence) holding Trade Among Equals."""
    data = {
        'clan': clan,
        'loresheet_purchases': [{'loresheet_id': 'low-clan', 'dot': 4}],
        'disciplines': [],
    }
    if named:
        data['loresheet_choices'] = {'low-clan:4:1': {'pick': _OPTIONS.index(named)}}
    data.update(extra)
    return data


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


def _form(trait='Animalism', category='Discipline (Out-of-Clan)', current='1', new='2', **over):
    form = {'spend_category': category, 'trait_name': trait, 'power_name': 'Feral Whispers',
            'justification': 'Trade Among Equals', 'current_dots': current, 'new_dots': new}
    form.update(over)
    return form


def _submit(app, **kw):
    return _player(app).post(f'/player/{NAME}/spend', data=_form(**kw), follow_redirects=True)


def _rows(app):
    with app.app_context():
        return [(r.id, r.spend_category, r.trait_name, r.xp_cost, r.verified_cost, r.status)
                for r in DbSpendRequest.query.order_by(DbSpendRequest.id).all()]


def _cost(app, **kw):
    """The cost the server quoted for a request filed with these fields."""
    before = len(_rows(app))
    _submit(app, **kw)
    rows = _rows(app)
    assert len(rows) == before + 1, 'the request was refused'
    return rows[-1][3]


# Animalism 1 -> 2 costs 2 x 5 = 10 in-clan, 2 x 7 = 14 out-of-clan, 2 x 6 = 12 for a Caitiff.

def test_the_named_discipline_is_quoted_and_stored_at_the_in_clan_price():
    app = _app()
    _seed(app)
    assert _cost(app) == 10
    # The row keeps the category the player filed; only its price follows the pick.
    assert _rows(app)[0][1:4] == ('Discipline (Out-of-Clan)', 'Animalism', 10)


def test_the_trait_name_is_matched_whatever_its_case_or_spacing():
    app = _app()
    _seed(app)
    assert _cost(app, trait='  animalism ') == 10


def test_any_other_discipline_keeps_its_filed_price():
    app = _app()
    _seed(app)
    assert _cost(app, trait='Obfuscate') == 14
    assert _cost(app, trait='Auspex') == 14


def test_a_caitiff_with_the_pick_pays_the_in_clan_price_for_it_and_the_caitiff_price_for_the_rest():
    app = _app()
    _seed(app, _sheet(clan='Caitiff'))
    assert _cost(app, category='Caitiff Discipline') == 10
    assert _cost(app, category='Caitiff Discipline', trait='Obfuscate') == 12


def test_a_category_that_was_already_in_clan_is_unchanged():
    app = _app()
    _seed(app)
    assert _cost(app, category='Discipline (In-Clan)') == 10


def test_no_pick_no_dot_or_a_pick_that_no_longer_qualifies_gets_no_discount():
    # No pick recorded: a spend never takes the creator's "first bought" fallback.
    app = _app()
    _seed(app, _sheet(named=None))
    assert _cost(app) == 14
    # The dot is not held.
    app = _app()
    _seed(app, _sheet(loresheet_purchases=[{'loresheet_id': 'low-clan', 'dot': 3}]))
    assert _cost(app) == 14
    # The clan changed: Animalism is now the Gangrel's own, so it is not a pick any more
    # (and the player files the clan's own Discipline in-clan).
    app = _app()
    _seed(app, _sheet(clan='Gangrel'))
    assert _cost(app) == 14
    # Out of range or malformed.
    for bad in ({'pick': 99}, {'pick': -1}, {'pick': True}, {'pick': 'animalism'}, {}):
        app = _app()
        _seed(app, _sheet(loresheet_choices={'low-clan:4:1': bad}))
        assert _cost(app) == 14, bad


def test_a_pick_stored_as_a_whole_number_float_is_read_like_the_creator_reads_it():
    app = _app()
    _seed(app)
    with app.app_context():
        draft = CharacterDraft.query.one()
        draft.character_data = json.dumps(_sheet(named=None)).replace(
            '"disciplines"', '"loresheet_choices": {"low-clan:4:1": {"pick": 0.0}}, "disciplines"')
        assert '"pick": 0.0' in draft.character_data
        db.session.commit()
    assert _cost(app) == 10


def test_a_thin_blood_gets_no_discount():
    app = _app()
    _seed(app, _sheet(clan='Thin-blood'))
    assert _cost(app) == 14


def test_the_wish_list_quotes_the_same_price():
    app = _app()
    _seed(app)
    _player(app).post(f'/player/{NAME}/wishlist/add', data=_form(), follow_redirects=True)
    _player(app).post(f'/player/{NAME}/wishlist/add', data=_form(trait='Obfuscate'), follow_redirects=True)
    with app.app_context():
        costs = [i.xp_cost for i in DbWishListItem.query.order_by(DbWishListItem.id).all()]
    assert costs == [10, 14]


def test_the_spend_form_quotes_the_pick_to_the_player():
    app = _app()
    _seed(app)
    page = _player(app).get(f'/player/{NAME}').data.decode()
    assert 'const TRADE_DISCIPLINE = "animalism";' in page
    app = _app()
    _seed(app, _sheet(named=None))
    assert 'const TRADE_DISCIPLINE = null;' in _player(app).get(f'/player/{NAME}').data.decode()


def _legacy_pending(app, category='Discipline (Out-of-Clan)', trait='Animalism', cost=14,
                    power='Feral Whispers'):
    """A request filed before the quote knew about the pick: priced out-of-clan."""
    with app.app_context():
        db.session.add(DbSpendRequest(
            timestamp='20261201 00:00:00', character_name=NAME, spend_category=category,
            trait_name=trait, power_name=power, current_dots=1, new_dots=2, xp_cost=cost,
            is_in_clan=False, justification='older', status='Pending', verified_cost=0,
            reviewed_by='', review_date='', st_notes=''))
        db.session.commit()


def test_review_checks_a_pending_request_at_the_price_the_pick_gives():
    app = _app()
    _seed(app)
    _legacy_pending(app)
    page = _staff(app).get('/spends/1').data.decode()
    assert 'Should be 10 XP' in page
    assert 'name="verified_cost" value="10"' in page


def test_bulk_approval_charges_the_pick_price_and_audits_it():
    app = _app()
    _seed(app)
    _legacy_pending(app)
    # A real Obfuscate power: a repeat of a power the sheet holds is refused at approval (#590),
    # and a power is the same power by name, whatever Discipline the request names.
    _legacy_pending(app, trait='Obfuscate', power='Cloak of Shadows')
    _staff(app).post('/spends/bulk-approve', data={'spend_ids': ['1', '2']})
    rows = _rows(app)
    assert [(r[2], r[3], r[4], r[5]) for r in rows] == [
        ('Animalism', 14, 10, 'Approved'), ('Obfuscate', 14, 14, 'Approved')]
    with app.app_context():
        details = [e.details for e in DbAuditLog.query.filter_by(action_type='approve_spend')]
    assert any('Animalism' in d and '10 XP' in d for d in details)


def test_single_approval_accepts_the_prefilled_pick_price():
    app = _app()
    _seed(app)
    _legacy_pending(app)
    resp = _staff(app).post('/spends/1/approve', data={'verified_cost': '10'})
    assert resp.status_code == 302
    assert _rows(app)[0][4:] == (10, 'Approved')


def test_submit_is_audited_at_the_price_charged():
    app = _app()
    _seed(app)
    _submit(app)
    with app.app_context():
        entry = DbAuditLog.query.filter_by(action_type='player_spend_submitted').one()
    assert 'Animalism (1→2) for 10 XP' in entry.details


def test_a_sheet_with_no_recorded_pick_keeps_the_creation_fallback_first_bought():
    # Creation prices the first eligible Discipline bought when no pick was recorded;
    # the approved sheet keeps those purchases, so a spend does the same.
    bought = [{'kind': 'discipline', 'discipline': 'animalism', 'name': 'Bonding'},
              {'kind': 'discipline', 'discipline': 'obfuscate', 'name': 'Cloak of Shadows'}]
    app = _app()
    _seed(app, _sheet(named=None, cc_xp_purchases=bought))
    assert _cost(app) == 10
    assert _cost(app, trait='Obfuscate') == 14
    # Nothing bought, nothing recorded: no discount.
    app = _app()
    _seed(app, _sheet(named=None, cc_xp_purchases=[]))
    assert _cost(app) == 14
    # A recorded pick still wins over the first bought.
    app = _app()
    _seed(app, _sheet(named='obfuscate', cc_xp_purchases=bought))
    assert (_cost(app), _cost(app, trait='Obfuscate')) == (14, 10)


def test_the_bot_submit_route_quotes_and_stores_the_pick_price():
    app = _app()
    _seed(app)
    with app.app_context():  # the bot API wants a Discord snowflake
        DbCharacter.query.one().player_discord = '111111111111111111'
        db.session.commit()
    resp = app.test_client().post('/api/spends', headers={'Authorization': 'Bearer legacy-token'}, json={
        'characterName': NAME, 'spendCategory': 'Discipline (Out-of-Clan)', 'traitName': 'Animalism',
        'powerName': 'Feral Whispers', 'currentDots': 1, 'newDots': 2, 'justification': 'Bot flow',
        'isInClan': False, 'requesterDiscordId': '111111111111111111', 'requesterDiscordName': 'lucia'})
    assert resp.status_code == 201, resp.get_data(as_text=True)
    assert resp.get_json()['xpCost'] == 10
    assert _rows(app)[0][1:4] == ('Discipline (Out-of-Clan)', 'Animalism', 10)
    with app.app_context():
        entry = DbAuditLog.query.filter_by(action_type='bot_spend_submitted').one()
    assert 'for 10 XP' in entry.details


def test_the_wish_list_script_can_reach_the_pricing_helper():
    # The spend form lives in a DOMContentLoaded callback and the wish list in its own
    # function; the helper both call must be defined outside both, or the wish list
    # throws a ReferenceError on load and its Add button never enables.
    app = _app()
    _seed(app)
    page = _player(app).get(f'/player/{NAME}').data.decode()
    script = page[page.index('const TRADE_DISCIPLINE'):]
    helper = script.index('function pricedCategory')
    assert helper < script.index("document.addEventListener('DOMContentLoaded'")
    assert helper < script.index('function wlCost')
    # Every use of the helper is after its definition, at script scope.
    assert page.count('function pricedCategory') == 1


@pytest.mark.skipif(shutil.which('node') is None, reason='needs node')
def test_the_pricing_helper_runs_as_the_page_defines_it():
    app = _app()
    _seed(app)
    page = _player(app).get(f'/player/{NAME}').data.decode()
    start = page.index('const TRADE_DISCIPLINE')
    code = page[start:page.index("document.addEventListener('DOMContentLoaded'", start)]
    probe = code + (
        "\nconsole.log(JSON.stringify(["
        "pricedCategory('Discipline (Out-of-Clan)', ' Animalism '),"
        "pricedCategory('Caitiff Discipline', 'animalism'),"
        "pricedCategory('Discipline (Out-of-Clan)', 'Obfuscate'),"
        "pricedCategory('Skill', 'Animalism')]));")
    out = subprocess.run(['node', '-e', probe], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == ['Discipline (In-Clan)', 'Discipline (In-Clan)',
                               'Discipline (Out-of-Clan)', 'Skill']
