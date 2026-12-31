"""Staff record (or clear) the Trade Among Equals pick on an approved sheet (#582).

A character who buys Low Clan dot 4 with XP after approval has no pick on the
sheet, so a post-approval spend of the Discipline they meant is priced
out-of-clan (#480). The owner ruled on #528 that staff record it, with an audit
line. Driven through the real routes: the staff form, the player spend form (to
show the price follows), the edit page, and the Turso transport (tests/fake_turso.py).
"""

import json
import os

import pytest
from flask import Blueprint, Flask
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import update
from sqlalchemy.pool import NullPool

import app as app_module
from app import turso_http
from app import cc_xp
from app.blueprints import cc_admin as cc_admin_module
from app.blueprints import player as player_module
from app.blueprints import roster as roster_module
from app.blueprints import spends as spends_module
from app.db import CharacterDraft, DbAuditLog, DbCharacter, DbSpendRequest, db
from app.db_service import DBService
from tests.fake_turso import FakeTurso
from tests.sheet_editor_helpers import sheet_fields

_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')
_STATIC_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'static')
_BUILT_CATALOG = cc_admin_module._CATALOG_JSON
_REQUIRE_CATALOG = os.environ.get('REQUIRE_LORESHEET_CATALOG') == '1'

pytestmark = pytest.mark.skipif(
    not os.path.exists(_BUILT_CATALOG) and not _REQUIRE_CATALOG,
    reason='needs the catalogue (npm run catalog in apps/character-app)')

NAME = 'Low Lucia'
KEY = 'low-clan:4:1'
# The options of the pick on Low Clan dot 4, in the catalogue's order.
_OPTIONS = ['animalism', 'auspex', 'blood sorcery', 'celerity', 'dominate',
            'fortitude', 'obfuscate', 'potence', 'presence', 'protean']
ACTION = 'staff_trade_among_equals_pick'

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


def _app(**config):
    app = Flask(__name__, template_folder=_TEMPLATES_DIR, static_folder=_STATIC_DIR)
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
                      SQLALCHEMY_TRACK_MODIFICATIONS=False, SECRET_KEY='test',
                      ALLOWED_DISCORD_IDS=set(), WTF_CSRF_ENABLED=False)
    app.config.update(config)
    db.init_app(app)
    CSRFProtect().init_app(app)
    service = DBService()
    app_module.db_service = service
    for module in (roster_module, player_module, spends_module):
        module.db_service = service
    for module in (roster_module, player_module, spends_module):
        module.sheets_sync = None
    app.register_blueprint(roster_module.bp, url_prefix='/roster')
    app.register_blueprint(player_module.bp, url_prefix='/player')
    app.register_blueprint(spends_module.bp, url_prefix='/spends')
    app.register_blueprint(_fake_dashboard_bp)
    app.url_build_error_handlers.append(lambda error, endpoint, values: '#')
    with app.app_context():
        db.create_all()
    return app


def _sheet(clan='Brujah', purchase=None, **extra):
    """An approved Brujah (Celerity, Potence, Presence) that bought Low Clan dot 4 after approval."""
    data = {
        'clan': clan,
        'loresheet_purchases': [purchase if purchase is not None else {'loresheet_id': 'Low Clan', 'dot': 4}],
        'disciplines': [],
    }
    data.update(extra)
    return data


def _seed(app, data=None, raw=None):
    with app.app_context():
        char = DbCharacter(character_name=NAME, player_discord='111', active=True, status='active',
                           creation_xp=100)
        db.session.add(char)
        db.session.flush()
        db.session.add(CharacterDraft(
            player_discord_id='111', character_name=NAME, status='approved',
            roster_character_id=char.id,
            character_data=raw if raw is not None else json.dumps(_sheet() if data is None else data),
        ))
        db.session.commit()


def _staff(app):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['staff_user'] = 'Tester'
    return client


def _player(app):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['discord_id'] = '111'
    return client


def _flash_text(client):
    with client.session_transaction() as sess:
        return ' | '.join(msg for _cat, msg in sess.get('_flashes', []))


def _posted(app, name=NAME, **form):
    """POST the staff form (a set of animalism unless told otherwise); return (response, flash text)."""
    client = _staff(app)
    data = {'action': 'set', 'discipline': 'animalism', **sheet_fields(app, name)}
    data.update(form)
    resp = client.post(f'/roster/{name}/trade-among-equals-pick', data=data)
    return resp, _flash_text(client)


def _sheet_now(app):
    with app.app_context():
        return json.loads(CharacterDraft.query.filter_by(status='approved').one().character_data)


def _raw_now(app):
    with app.app_context():
        return CharacterDraft.query.filter_by(status='approved').one().character_data


def _audits(app):
    with app.app_context():
        return [(r.staff_user, r.action_type, r.target_character, r.details)
                for r in DbAuditLog.query.filter_by(action_type=ACTION).order_by(DbAuditLog.id)]


def _spend_cost(app, trait='Animalism'):
    """The cost the server quotes for filing Animalism 1 -> 2 out-of-clan: 14 out-of-clan, 10 in-clan."""
    with app.app_context():
        before = DbSpendRequest.query.count()
    _player(app).post(f'/player/{NAME}/spend', data={
        'spend_category': 'Discipline (Out-of-Clan)', 'trait_name': trait, 'power_name': 'Feral Whispers',
        'justification': 'Trade Among Equals', 'current_dots': '1', 'new_dots': '2'})
    with app.app_context():
        assert DbSpendRequest.query.count() == before + 1, 'the request was refused'
        return DbSpendRequest.query.order_by(DbSpendRequest.id.desc()).first().xp_cost


# ── recording and clearing ─────────────────────────────────────────────────

def test_staff_recording_the_pick_makes_the_spend_price_in_clan_and_is_audited():
    app = _app()
    _seed(app)
    # Bought after approval as "Low Clan": nothing recorded, so the Discipline is out-of-clan.
    assert _spend_cost(app) == 14

    resp, flash = _posted(app)

    assert resp.status_code == 302 and resp.headers['Location'].endswith('/roster/Low%20Lucia/edit-sheet')
    assert 'Animalism' in flash
    assert _sheet_now(app)['loresheet_choices'] == {KEY: {'pick': _OPTIONS.index('animalism')}}
    assert _spend_cost(app) == 10
    # Another Discipline is still priced as filed.
    assert _spend_cost(app, trait='Obfuscate') == 14
    [(who, action, target, details)] = _audits(app)
    assert (who, action, target) == ('Tester', ACTION, NAME)
    assert 'Animalism' in details and 'none recorded' in details


def test_the_rest_of_the_sheet_is_kept_and_other_loresheet_choices_survive():
    app = _app()
    other = {'the-book-of-nod:1:0': {'pick': 2}}
    _seed(app, _sheet(loresheet_choices=dict(other), note='keep me', merits=[{'name': 'Resources', 'level': 2}]))

    _posted(app, discipline='Auspex')

    after = _sheet_now(app)
    assert after['loresheet_choices'] == {**other, KEY: {'pick': 1}}
    assert after['note'] == 'keep me' and after['merits'] == [{'name': 'Resources', 'level': 2}]
    assert after['loresheet_purchases'] == [{'loresheet_id': 'Low Clan', 'dot': 4}]


def test_the_name_may_be_typed_in_any_case_or_spacing():
    app = _app()
    _seed(app)
    _posted(app, discipline='  Blood   SORCERY ')
    assert _sheet_now(app)['loresheet_choices'][KEY] == {'pick': _OPTIONS.index('blood sorcery')}


def test_recording_another_pick_replaces_the_old_one_and_says_what_it_was():
    app = _app()
    _seed(app, _sheet(loresheet_choices={KEY: {'pick': 0}}))

    _posted(app, discipline='auspex')

    assert _sheet_now(app)['loresheet_choices'] == {KEY: {'pick': 1}}
    [(_u, _a, _t, details)] = _audits(app)
    assert 'Auspex' in details and '"pick": 0' in details


def test_recording_the_pick_already_there_changes_nothing_and_logs_nothing():
    app = _app()
    _seed(app, _sheet(loresheet_choices={KEY: {'pick': 0}}))
    before = _raw_now(app)

    resp, flash = _posted(app, discipline='animalism')

    assert resp.status_code == 302 and 'already' in flash
    assert _raw_now(app) == before and _audits(app) == []


def test_staff_clearing_the_pick_removes_it_and_is_audited():
    app = _app()
    _seed(app, _sheet(loresheet_choices={KEY: {'pick': 0}, 'x:1:0': {'pick': 1}}))

    resp, flash = _posted(app, action='clear', discipline='')

    assert resp.status_code == 302 and 'cleared' in flash
    assert _sheet_now(app)['loresheet_choices'] == {'x:1:0': {'pick': 1}}
    [(_u, action, target, details)] = _audits(app)
    assert action == ACTION and target == NAME and 'cleared' in details


def test_clearing_the_only_choice_leaves_no_empty_loresheet_choices():
    app = _app()
    _seed(app, _sheet(loresheet_choices={KEY: {'pick': 0}}))
    _posted(app, action='clear')
    assert 'loresheet_choices' not in _sheet_now(app)


def test_clearing_when_nothing_is_recorded_changes_nothing_and_logs_nothing():
    app = _app()
    _seed(app)
    before = _raw_now(app)

    resp, flash = _posted(app, action='clear')

    assert resp.status_code == 302 and 'No Trade Among Equals pick' in flash
    assert _raw_now(app) == before and _audits(app) == []


def test_a_stale_pick_can_be_replaced():
    app = _app()
    # Potence is the clan's own Discipline, so the saved pick no longer qualifies.
    _seed(app, _sheet(loresheet_choices={KEY: {'pick': _OPTIONS.index('potence')}}))
    _posted(app, discipline='animalism')
    assert _sheet_now(app)['loresheet_choices'][KEY] == {'pick': 0}


# ── what the sheet holds ──────────────────────────────────────────────────

@pytest.mark.parametrize('purchase', [
    {'loresheet_id': 'low-clan', 'dot': 4},
    {'loresheet_id': 'Low Clan', 'dot': 4},
    {'loresheet_id': ' the low_clan ', 'dot': 4},
    {'loresheet_id': 'LOW CLAN', 'dot': 4},
    {'loresheet_id': 'Whatever', 'name': 'Low Clan', 'dot': 4},
])
def test_a_low_clan_dot_4_however_it_was_typed_is_held(purchase):
    app = _app()
    _seed(app, _sheet(purchase=purchase))
    _posted(app)
    assert _sheet_now(app)['loresheet_choices'][KEY] == {'pick': 0}


def test_a_merit_that_names_low_clan_dot_4_is_held():
    app = _app()
    _seed(app, _sheet(purchase={'loresheet_id': 'other', 'dot': 1},
                      merits=[{'name': 'Low Clan: Trade Among Equals', 'level': 4}]))
    _posted(app)
    assert _sheet_now(app)['loresheet_choices'][KEY] == {'pick': 0}


@pytest.mark.parametrize('purchase', [
    {'loresheet_id': 'Low Clan', 'dot': 3},
    {'loresheet_id': 'Low Clans', 'dot': 4},
    {'loresheet_id': 'Lowest Clan', 'dot': 4},
    {'loresheet_id': 'The Bahari', 'dot': 4},
    {'loresheet_id': None, 'dot': 4},
    'Low Clan',
])
def test_a_sheet_without_low_clan_dot_4_is_refused_and_nothing_changes(purchase):
    app = _app()
    _seed(app, _sheet(purchase=purchase))
    before = _raw_now(app)

    resp, flash = _posted(app)

    assert resp.status_code == 302 and 'does not hold Low Clan dot 4' in flash
    assert _raw_now(app) == before and _audits(app) == []


def test_a_sheet_with_no_loresheet_at_all_is_refused():
    app = _app()
    _seed(app, {'clan': 'Brujah'})
    before = _raw_now(app)
    resp, flash = _posted(app)
    assert resp.status_code == 302 and 'does not hold Low Clan dot 4' in flash
    assert _raw_now(app) == before and _audits(app) == []


@pytest.mark.parametrize('clan, discipline', [
    ('Brujah', 'potence'),          # the clan's own Discipline
    ('Brujah', 'presence'),
    ('Brujah', 'thaumaturgy'),      # not one of the options
    ('Brujah', 'nonsense'),
    ('Brujah', ''),
    ('Brujah', 'animalism; DROP TABLE'),
    ('Thin-blood', 'animalism'),    # Thin-bloods have no Disciplines to trade
])
def test_a_discipline_trade_among_equals_cannot_price_is_refused_and_nothing_changes(clan, discipline):
    app = _app()
    _seed(app, _sheet(clan=clan))
    before = _raw_now(app)

    resp, flash = _posted(app, discipline=discipline)

    assert resp.status_code == 302 and 'Nothing was saved' in flash
    assert _raw_now(app) == before and _audits(app) == []


def test_a_caitiff_may_pick_any_low_clan_discipline():
    app = _app()
    _seed(app, _sheet(clan='Caitiff'))
    _posted(app, discipline='potence')
    assert _sheet_now(app)['loresheet_choices'][KEY] == {'pick': _OPTIONS.index('potence')}


# ── bad input ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize('data', [
    {},
    {'action': 'delete', 'discipline': 'animalism'},
    {'action': '', 'discipline': 'animalism'},
    {'action': 'set', 'discipline': 'x' * 100_000},
    {'action': 'set', 'discipline': 'a' * 65},
    {'action': 'set', 'discipline': '\x00\x01'},
    {'action': 'set', 'discipline': '９' * 5},
])
def test_bad_or_huge_form_values_are_refused_plainly(data):
    app = _app()
    _seed(app)
    before = _raw_now(app)

    resp = _staff(app).post(f'/roster/{NAME}/trade-among-equals-pick', data={**data, **sheet_fields(app, NAME)})

    assert resp.status_code == 302
    assert _raw_now(app) == before and _audits(app) == []


def test_a_huge_value_is_not_echoed_back():
    app = _app()
    _seed(app)
    client = _staff(app)
    client.post(f'/roster/{NAME}/trade-among-equals-pick', data={'action': 'set', 'discipline': 'q' * 5000,
                                                                    **sheet_fields(app, NAME)})
    assert 'qqqq' not in _flash_text(client)


@pytest.mark.parametrize('drop', [('draft_id',), ('reviewed_fingerprint',), ('draft_id', 'reviewed_fingerprint')],
                         ids='+'.join)
@pytest.mark.parametrize('action', ['set', 'clear'])
@pytest.mark.parametrize('has_sheet', [True, False], ids=['sheet', 'no-sheet'])
def test_a_request_with_a_sheet_field_absent_is_refused_and_writes_nothing(has_sheet, action, drop):
    """Absent is not empty: a no-sheet page posts draft_id="", so leaving the field out must not match (#644)."""
    app = _app()
    if has_sheet:
        _seed(app, _sheet(loresheet_choices={'Low Clan': {'discipline': 'protean'}}))
    else:
        with app.app_context():
            db.session.add(DbCharacter(character_name=NAME, active=True, status='active'))
            db.session.commit()
    before = (_raw_now(app) if has_sheet else None, _audits(app))
    client = _staff(app)
    data = {'action': action, 'discipline': 'animalism',
            **{k: v for k, v in sheet_fields(app, NAME).items() if k not in drop}}

    resp = client.post(f'/roster/{NAME}/trade-among-equals-pick', data=data)

    assert resp.status_code == 409
    assert (_raw_now(app) if has_sheet else None, _audits(app)) == before


def test_an_unknown_character_is_a_404():
    app = _app()
    _seed(app)
    assert _posted(app, name='Nobody At All')[0].status_code == 404


def test_a_roster_character_with_no_living_sheet_is_refused():
    app = _app()
    with app.app_context():
        db.session.add(DbCharacter(character_name=NAME, active=True, status='active'))
        db.session.commit()
    resp, flash = _posted(app)
    assert resp.status_code == 302 and 'No living sheet' in flash
    assert _audits(app) == []


@pytest.mark.parametrize('raw', ['{not json', '[1, 2]', '"text"', 'null'])
def test_an_unreadable_sheet_is_refused_and_left_alone(raw):
    app = _app()
    _seed(app, raw=raw)
    resp, flash = _posted(app)
    assert resp.status_code == 302 and 'invalid' in flash
    assert _raw_now(app) == raw and _audits(app) == []


@pytest.mark.parametrize('choices', [[], 'x', 7, [{'low-clan:4:1': {'pick': 0}}]])
def test_unreadable_saved_loresheet_choices_are_refused_not_overwritten(choices):
    app = _app()
    _seed(app, _sheet(loresheet_choices=choices))
    before = _raw_now(app)
    resp, flash = _posted(app)
    assert resp.status_code == 302 and 'not readable' in flash
    assert _raw_now(app) == before and _audits(app) == []


def test_only_staff_may_record_a_pick():
    app = _app()
    _seed(app)
    before = _raw_now(app)
    form = {'action': 'set', 'discipline': 'animalism'}

    anonymous = app.test_client().post(f'/roster/{NAME}/trade-among-equals-pick', data=form)
    player = _player(app).post(f'/roster/{NAME}/trade-among-equals-pick', data=form)

    assert anonymous.status_code in (302, 401, 403) and player.status_code in (302, 401, 403)
    assert _raw_now(app) == before and _audits(app) == []


def test_without_the_catalogue_the_pick_is_refused(monkeypatch):
    app = _app()
    _seed(app)
    before = _raw_now(app)
    monkeypatch.setattr(roster_module, 'trade_among_equals_pick_options', lambda data: (None, []))

    resp, flash = _posted(app)

    assert resp.status_code == 302 and 'catalogue' in flash
    assert _raw_now(app) == before and _audits(app) == []


# ── the write ─────────────────────────────────────────────────────────────

def _another_save_lands(monkeypatch):
    """After the route has checked the sheet it loaded, someone else saves it."""
    real = roster_module.trade_among_equals_pick_options

    def lands(data):
        result = real(data)
        db.session.execute(update(CharacterDraft).values(
            character_data=json.dumps({**data, 'note': 'someone else'})))
        db.session.commit()
        return result

    monkeypatch.setattr(roster_module, 'trade_among_equals_pick_options', lands)


def test_a_save_landing_mid_request_is_not_overwritten(monkeypatch):
    app = _app()
    _seed(app)
    _another_save_lands(monkeypatch)

    resp, _flash = _posted(app)

    # Refused with a 409 and the editor drawn again (#644): the flash is shown, not left in the session.
    assert resp.status_code == 409 and 'changed since you opened the editor' in resp.get_data(as_text=True)
    after = _sheet_now(app)
    assert after['note'] == 'someone else' and 'loresheet_choices' not in after
    assert _audits(app) == []


def test_the_sheet_and_its_audit_row_are_saved_together_or_not_at_all(monkeypatch):
    app = _app()
    _seed(app)
    before = _raw_now(app)

    def boom(*args, **kwargs):
        raise RuntimeError('audit write failed')

    monkeypatch.setattr(DBService, 'stage_audit_row', boom)
    resp, flash = _posted(app)

    assert resp.status_code == 302 and 'nothing was changed' in flash
    assert _raw_now(app) == before


def _turso_app(server):
    return _app(SQLALCHEMY_DATABASE_URI='sqlite+pysqlite:///:memory:',
                SQLALCHEMY_ENGINE_OPTIONS={'creator': server.connect, 'poolclass': NullPool})


def _committed(server):
    conn = server.sqlite()
    return (conn.execute('SELECT character_data FROM character_drafts').fetchone()[0],
            conn.execute('SELECT count(*) FROM audit_log WHERE action_type = ?', (ACTION,)).fetchone()[0])


def test_on_turso_the_pick_and_its_audit_row_are_one_commit(tmp_path, monkeypatch):
    server = FakeTurso(tmp_path / 'turso.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _seed(app)
    server.calls.clear()

    resp, _flash = _posted(app)

    assert resp.status_code == 302
    sheet, audits = _committed(server)
    assert json.loads(sheet)['loresheet_choices'] == {KEY: {'pick': 0}} and audits == 1
    assert server.open_streams == 0


def test_on_turso_a_failure_after_the_first_write_saves_nothing(tmp_path, monkeypatch):
    server = FakeTurso(tmp_path / 'turso.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _seed(app)
    before = _committed(server)

    def boom(*args, **kwargs):
        raise RuntimeError('audit write failed')

    monkeypatch.setattr(DBService, 'stage_audit_row', boom)
    resp, flash = _posted(app)

    assert resp.status_code == 302 and 'nothing was changed' in flash
    assert any(sql.startswith('UPDATE character_drafts') for sql in server.sql_sent()), \
        'the sheet write did happen before the failure'
    assert _committed(server) == before
    assert server.open_streams == 0


def test_on_turso_a_save_that_landed_first_is_not_overwritten(tmp_path, monkeypatch):
    server = FakeTurso(tmp_path / 'turso.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _seed(app)
    _another_save_lands(monkeypatch)

    resp, _flash = _posted(app)

    assert resp.status_code == 409 and 'changed since you opened the editor' in resp.get_data(as_text=True)
    sheet, audits = _committed(server)
    assert json.loads(sheet)['note'] == 'someone else' and 'loresheet_choices' not in json.loads(sheet)
    assert audits == 0
    assert server.open_streams == 0


# ── the edit page ─────────────────────────────────────────────────────────

def _page(app):
    return _staff(app).get(f'/roster/{NAME}/edit-sheet').get_data(as_text=True)


def test_the_edit_page_offers_the_eligible_disciplines_and_what_is_priced_now():
    app = _app()
    _seed(app)
    page = _page(app)
    assert 'data-testid="trade-pick-card"' in page
    assert 'No pick recorded, so no Discipline is priced in-clan yet.' in page
    # Brujah's own Disciplines are not offered; the rest of the options are.
    assert '<option value="animalism"' in page and '<option value="protean"' in page
    assert '<option value="potence"' not in page and '<option value="presence"' not in page
    assert 'Clear pick' not in page


def test_the_edit_page_shows_a_recorded_pick_and_a_clear_button():
    app = _app()
    _seed(app, _sheet(loresheet_choices={KEY: {'pick': 1}}))
    page = _page(app)
    assert 'Pick recorded: <strong>Auspex</strong>' in page
    assert '<option value="auspex" selected>' in page
    assert 'Clear pick' in page


def test_the_edit_page_says_when_the_saved_pick_no_longer_qualifies():
    app = _app()
    _seed(app, _sheet(loresheet_choices={KEY: {'pick': _OPTIONS.index('potence')}}))
    page = _page(app)
    assert 'no longer qualifies' in page and 'Clear pick' in page


def test_the_edit_page_has_no_card_for_a_sheet_without_low_clan_dot_4():
    app = _app()
    _seed(app, {'clan': 'Brujah'})
    assert 'trade-pick-card' not in _page(app)


# ── the matching rule, as pricing reads it ────────────────────────────────

def test_pricing_takes_a_recorded_pick_on_a_free_text_low_clan_purchase():
    assert cc_xp.trade_among_equals_spend_discipline(_sheet(loresheet_choices={KEY: {'pick': 0}})) == 'animalism'


def test_pricing_gives_a_free_text_low_clan_purchase_with_no_recorded_pick_nothing_even_with_a_bought_discipline():
    # An approved sheet nobody has touched prices as it did before #582: the older
    # first-bought fallback belongs only to the catalogue's own id.
    bought = {'cc_xp_purchases': [{'kind': 'discipline', 'discipline': 'animalism', 'name': 'Bond Resilience'}]}
    assert cc_xp.trade_among_equals_spend_discipline(_sheet(**bought)) is None
    exact = _sheet(purchase={'loresheet_id': 'low-clan', 'dot': 4}, **bought)
    assert cc_xp.trade_among_equals_spend_discipline(exact) == 'animalism'


def test_the_edit_page_card_for_a_thin_blood_with_a_saved_pick_can_clear_it():
    app = _app()
    _seed(app, _sheet(clan='Thin-blood', loresheet_choices={KEY: {'pick': 0}}))
    page = _page(app)
    assert 'A pick is saved, but nothing is priced in-clan from it' in page and 'Clear pick' in page
    resp, _flash = _posted(app, action='clear')
    assert resp.status_code == 302 and 'loresheet_choices' not in _sheet_now(app)
    assert len(_audits(app)) == 1


def test_on_turso_a_commit_whose_reply_is_lost_is_not_reported_as_nothing_changed(tmp_path, monkeypatch):
    """COMMIT reached Turso, the answer did not come back: the pick IS saved."""
    server = FakeTurso(tmp_path / 'lost.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _seed(app)
    delivered = server._urlopen
    dropped = []

    def lose_the_commit_reply(req, timeout=None):
        body = json.loads(req.data)
        response = delivered(req, timeout)
        if not dropped and any(r.get('stmt', {}).get('sql') == 'COMMIT' for r in body['requests']):
            dropped.append(True)
            raise ConnectionResetError('COMMIT applied but the response was lost')
        return response

    monkeypatch.setattr(turso_http.urllib.request, 'urlopen', lose_the_commit_reply)
    resp, flash = _posted(app)

    assert dropped and resp.status_code == 302
    assert 'It may have been saved' in flash
    assert 'nothing was changed' not in flash
    sheet, audits = _committed(server)
    assert json.loads(sheet)['loresheet_choices'] == {KEY: {'pick': 0}} and audits == 1


# ── the form names the sheet it was drawn from (#644) ──────────────────────

def test_the_pick_forms_carry_the_sheet_they_were_drawn_from():
    from tests.sheet_editor_helpers import page_fields
    app = _app()
    _seed(app, _sheet(loresheet_choices={KEY: {'pick': 1}}))
    page = _page(app)
    expected = sheet_fields(app, NAME)
    assert page_fields(page, 'name="action" value="set"') == expected
    assert page_fields(page, 'name="action" value="clear"') == expected


@pytest.mark.parametrize('action', ['set', 'clear'])
def test_a_pick_is_refused_when_the_sheet_changed_while_the_editor_was_open(action):
    app = _app()
    _seed(app, _sheet(loresheet_choices={KEY: {'pick': 1}}))
    opened = sheet_fields(app, NAME)           # what the page carried when it was opened
    with app.app_context():
        draft = CharacterDraft.query.filter_by(status='approved').one()
        draft.character_data = json.dumps({**json.loads(draft.character_data), 'note': 'a dot added'})
        db.session.commit()
    before = _raw_now(app)

    resp = _staff(app).post(f'/roster/{NAME}/trade-among-equals-pick',
                            data={'action': action, 'discipline': 'animalism', **opened})

    assert resp.status_code == 409
    assert 'changed since you opened the editor' in resp.get_data(as_text=True)
    assert _raw_now(app) == before and _audits(app) == []


def test_a_pick_without_the_sheet_it_was_drawn_from_is_refused():
    app = _app()
    _seed(app)
    before = _raw_now(app)
    resp = _staff(app).post(f'/roster/{NAME}/trade-among-equals-pick',
                            data={'action': 'set', 'discipline': 'animalism'})
    assert resp.status_code == 409
    assert _raw_now(app) == before and _audits(app) == []
