"""Haven pins on the atlas (#497): ownership, visibility, staff paths, retirement,
audit, and cleanup when a character is deleted.

Entry-point tests: every pin here is placed through the real route, and every
read goes through /atlas/data.json or the page, with real sessions. A player
session is a Discord login that is not on the staff allowlist. Nothing touches a
real database: SQLite in memory only.
"""

import io
import json
import logging
import re
from pathlib import Path

import pytest
from flask import Blueprint, Flask
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

import app as app_module
import app.blueprints.api as api_module
import app.blueprints.cc_admin as cc_admin_module
import app.blueprints.roster as roster_module
from app import atlas_havens
from app.auth import is_logged_in, is_staff
from app.blueprints import atlas as atlas_module
from app.blueprints import wiki as wiki_module
from app.blueprints.api import bp as api_bp
from app.blueprints.cc_admin import bp as cc_admin_bp
from app.blueprints.roster import bp as roster_bp
from app.db import CharacterDraft, DbAuditLog, DbCharacter, DbHavenPin, db
from app.db_service import DBService
from app.sheets_sync import SheetsSyncWorker
from tests.fake_turso import FakeTurso
from tests.test_sheets_reconcile_pairing import FakeSheets

WEB = Path(__file__).resolve().parents[1]
STAFF_ID = '900'
OWNER_ID = '111'
OTHER_ID = '222'
LABEL = 'The Old Mill cellar'
DESCRIPTION = 'Behind the false wall.'
SPOT = {'lat': 36.1627, 'lng': -86.7816, 'label': LABEL, 'description': DESCRIPTION}


def _stub(name, routes):
    bp = Blueprint(name, __name__)
    for rule, endpoint in routes:
        bp.add_url_rule(rule, endpoint, lambda **kw: ('stub', 200))
    return bp


def _build_app(*, csrf=False, engine_options=None, database='sqlite:///:memory:'):
    app = Flask(__name__, template_folder=str(WEB / 'app' / 'templates'),
                static_folder=str(WEB / 'app' / 'static'))
    app.config.update(
        TESTING=True, SQLALCHEMY_DATABASE_URI=database,
        SQLALCHEMY_TRACK_MODIFICATIONS=False, SECRET_KEY='test', WTF_CSRF_ENABLED=csrf,
        ALLOWED_DISCORD_IDS={STAFF_ID}, WEB_APP_API_WRITE_TOKEN='write-token',
        WEB_APP_API_READ_TOKEN='read-token', WEB_APP_API_TOKEN='legacy-token',
        BOT_API_REPLAY_PROTECTION_ENABLED=False)
    if engine_options:
        app.config['SQLALCHEMY_ENGINE_OPTIONS'] = engine_options
    db.init_app(app)
    CSRFProtect().init_app(app)
    for bp in (_stub('dashboard', [('/login', 'login'), ('/', 'index'), ('/logout', 'logout'),
                                   ('/clear-view-as', 'clear_view_as')]),
               _stub('audit', [('/audit/log', 'log'), ('/audit/errors', 'errors')]),
               _stub('claims', [('/claims/pending', 'pending')]),
               _stub('spends', [('/spends/pending', 'pending')]),
               _stub('periods', [('/periods/', 'list_periods')]),
               _stub('player', [('/player/', 'my_characters')]),
               _stub('reports', [('/reports/', 'index')]),
               _stub('settings', [('/settings/', 'index')]),
               _stub('coteries', [('/coteries/', 'index')]),
               _stub('local_status', [('/local/status', 'status_page')])):
        app.register_blueprint(bp)
    app.register_blueprint(atlas_module.bp)
    app.register_blueprint(wiki_module.bp, url_prefix='/wiki')
    app.register_blueprint(roster_bp, url_prefix='/roster')
    app.register_blueprint(cc_admin_bp)
    app.register_blueprint(api_bp, url_prefix='/api')

    @app.context_processor
    def _auth():
        return {'is_staff': is_staff(), 'is_logged_in': is_logged_in(),
                'current_discord_name': '', 'view_as': None}

    with app.app_context():
        db.create_all()
    return app


def _wired(flask_app, monkeypatch):
    with flask_app.app_context():
        svc = DBService()
        monkeypatch.setattr(app_module, 'db_service', svc)
        for module in (roster_module, api_module, cc_admin_module):
            monkeypatch.setattr(module, 'db_service', svc)
        monkeypatch.setattr(roster_module, 'sheets_sync', None)
        monkeypatch.setattr(api_module, 'sheets_sync', None)
        yield flask_app


@pytest.fixture()
def app(monkeypatch):
    yield from _wired(_build_app(), monkeypatch)


@pytest.fixture()
def file_app(tmp_path, monkeypatch):
    """The app on a SQLite file, one connection per use, so a test can change the database
    from a second connection while the request's own session holds an older view."""
    path = tmp_path / 'havens.sqlite'
    yield from _wired(_build_app(database=f'sqlite:///{path}', engine_options={'poolclass': NullPool}),
                      monkeypatch)


@pytest.fixture()
def turso_app(tmp_path, monkeypatch):
    """The same app on the real Turso HTTP adapter, over the fake Turso server."""
    fake = FakeTurso(tmp_path / 'turso.sqlite')
    fake.install(monkeypatch)
    flask_app = _build_app(engine_options={'creator': fake.connect, 'poolclass': NullPool})
    flask_app.fake_turso = fake
    yield from _wired(flask_app, monkeypatch)


def _client(app, discord_id=None, *, staff=False, view_as=None):
    client = app.test_client()
    with client.session_transaction() as sess:
        if discord_id is not None:
            sess['discord_id'] = discord_id
            sess['discord_name'] = f'User{discord_id}'
        if staff:
            sess['authenticated'] = True
            sess['staff_user'] = 'Staff Tester'
        if view_as:
            sess['view_as'] = {'discord_id': view_as, 'display_name': 'Previewed'}
    return client


def _staff(app, **kw):
    return _client(app, STAFF_ID, staff=True, **kw)


def _character(app, name, owner=OWNER_ID, *, status='active'):
    with app.app_context():
        row = DbCharacter(character_name=name, player_discord=owner, status=status,
                          active=(status == 'active'))
        db.session.add(row)
        db.session.commit()
        return row.id


def _place(client, character_id, **override):
    body = {**SPOT, **override}
    return client.post(f'/atlas/havens/{character_id}', json=body)


def _data(client):
    resp = client.get('/atlas/data.json')
    assert resp.status_code == 200
    return resp.get_json()


def _pins(client):
    return _data(client)['havens']['pins']


def _rows(app):
    with app.app_context():
        return [(p.character_id, p.lat, p.lng, p.label, p.description)
                for p in DbHavenPin.query.order_by(DbHavenPin.id)]


def _audit(app, kind='haven_'):
    with app.app_context():
        return [(a.staff_user, a.action_type, a.target_character, a.details)
                for a in DbAuditLog.query.order_by(DbAuditLog.id)
                if a.action_type.startswith(kind)]


SECRETS = (LABEL, DESCRIPTION, '36.1627', '-86.7816')


def _assert_no_pin_data(body):
    text_ = body if isinstance(body, str) else json.dumps(body)
    for secret in SECRETS:
        assert secret not in text_


# ---------------------------------------------------------------------------
# Placing, moving, removing: the owner
# ---------------------------------------------------------------------------

def test_owner_places_a_pin_and_it_is_in_their_payload(app):
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    resp = _place(owner, cid)
    assert resp.status_code == 201
    body = resp.get_json()
    assert body['ok'] and body['action'] == 'placed'
    assert body['pin']['label'] == LABEL and body['pin']['mine'] is True
    assert _rows(app) == [(cid, 36.1627, -86.7816, LABEL, DESCRIPTION)]

    havens = _data(owner)['havens']
    assert [(p['character'], p['label'], p['description'], p['lat'], p['lng'])
            for p in havens['pins']] == [('Aludra', LABEL, DESCRIPTION, 36.1627, -86.7816)]
    assert havens['places'] == [{'id': cid, 'name': 'Aludra', 'has_pin': True}]
    assert havens['can_write'] is True and havens['staff'] is False


def test_a_second_placement_moves_the_one_pin(app):
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    assert _place(owner, cid).status_code == 201
    resp = _place(owner, cid, lat=36.2, lng=-86.7, label='New spot', description='')
    assert resp.status_code == 200 and resp.get_json()['action'] == 'moved'
    assert _rows(app) == [(cid, 36.2, -86.7, 'New spot', '')]
    assert [a[1] for a in _audit(app)] == ['haven_placed', 'haven_moved']


def test_owner_removes_the_pin(app):
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    _place(owner, cid)
    resp = owner.delete(f'/atlas/havens/{cid}')
    assert resp.status_code == 200 and resp.get_json() == {
        'ok': True, 'action': 'removed', 'character_id': cid}
    assert _rows(app) == []
    assert _pins(owner) == []
    assert owner.delete(f'/atlas/havens/{cid}').status_code == 404      # nothing left to remove


def test_a_pin_grants_nothing_in_play(app):
    """No column of the pin, and no write it makes, touches the character."""
    cid = _character(app, 'Aludra')
    before = _character_snapshot(app, cid)
    _place(_client(app, OWNER_ID), cid)
    assert _character_snapshot(app, cid) == before
    assert {c.name for c in DbHavenPin.__table__.columns} == {
        'id', 'character_id', 'lat', 'lng', 'label', 'description', 'created_at', 'updated_at'}


def _character_snapshot(app, cid):
    with app.app_context():
        row = db.session.get(DbCharacter, cid)
        return {c.name: getattr(row, c.name) for c in DbCharacter.__table__.columns}


# ---------------------------------------------------------------------------
# Ownership is checked on the server, on every write
# ---------------------------------------------------------------------------

def test_another_player_cannot_place_move_or_remove_by_submitting_the_id(app):
    cid = _character(app, 'Aludra')
    _place(_client(app, OWNER_ID), cid)
    before = _rows(app)
    intruder = _client(app, OTHER_ID)

    for resp in (_place(intruder, cid, label='Mine now', lat=36.3, lng=-86.6),
                 intruder.delete(f'/atlas/havens/{cid}'),
                 intruder.post(f'/atlas/havens/{cid}/remove')):
        assert resp.status_code == 404
        assert resp.get_json() == {'error': 'Character not found.'}
        _assert_no_pin_data(resp.get_data(as_text=True))
    assert _rows(app) == before
    assert [a[1] for a in _audit(app)] == ['haven_placed']


def test_a_refusal_for_a_missing_character_reads_the_same_as_for_someone_elses(app):
    cid = _character(app, 'Aludra')
    intruder = _client(app, OTHER_ID)
    mine = _place(intruder, cid)
    missing = _place(intruder, cid + 999)
    assert (mine.status_code, mine.get_json()) == (missing.status_code, missing.get_json())


def test_the_body_cannot_name_another_character_or_owner(app):
    mine = _character(app, 'Aludra')
    theirs = _character(app, 'Bastet', OTHER_ID)
    owner = _client(app, OWNER_ID)
    resp = owner.post(f'/atlas/havens/{mine}', json={
        **SPOT, 'character_id': theirs, 'character': 'Bastet', 'player_discord': OTHER_ID,
        'owner': OTHER_ID})
    assert resp.status_code == 201
    assert [r[0] for r in _rows(app)] == [mine]


def test_a_character_with_no_linked_player_matches_nobody(app):
    cid = _character(app, 'Unlinked', owner='')
    assert _place(_client(app, OWNER_ID), cid).status_code == 404
    assert _rows(app) == []


def test_logged_out_requests_get_401_and_nothing_changes(app):
    cid = _character(app, 'Aludra')
    _place(_client(app, OWNER_ID), cid)
    before = _rows(app)
    anon = app.test_client()
    for resp in (_place(anon, cid, label='x'), anon.delete(f'/atlas/havens/{cid}'),
                 anon.post(f'/atlas/havens/{cid}/remove')):
        assert resp.status_code == 401
        assert resp.get_json() == {'error': 'login required'}
    assert _rows(app) == before


def test_writes_need_the_csrf_token():
    app = _build_app(csrf=True)
    cid = _character(app, 'Aludra')
    client = _client(app, OWNER_ID)
    assert _place(client, cid).status_code == 400
    assert _rows(app) == []
    page = client.get('/atlas/').get_data(as_text=True)
    token = re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)
    ok = client.post(f'/atlas/havens/{cid}', json=SPOT, headers={'X-CSRFToken': token})
    assert ok.status_code == 201
    assert client.delete(f'/atlas/havens/{cid}').status_code == 400
    assert client.delete(f'/atlas/havens/{cid}', headers={'X-CSRFToken': token}).status_code == 200


# ---------------------------------------------------------------------------
# Staff
# ---------------------------------------------------------------------------

def test_staff_place_move_and_remove_for_any_active_character(app):
    cid = _character(app, 'Aludra')
    staff = _staff(app)
    assert _place(staff, cid).status_code == 201
    assert _place(staff, cid, lat=36.2, lng=-86.7).status_code == 200
    assert staff.delete(f'/atlas/havens/{cid}').status_code == 200
    assert _audit(app) == [
        ('Staff Tester', 'haven_placed', 'Aludra', 'placed'),
        ('Staff Tester', 'haven_moved', 'Aludra', 'moved'),
        ('Staff Tester', 'haven_removed', 'Aludra', 'removed'),
    ]


def test_a_players_writes_are_audited_under_the_player(app):
    cid = _character(app, 'Aludra')
    _place(_client(app, OWNER_ID), cid)
    assert _audit(app) == [(f'player:User{OWNER_ID}', 'haven_placed', 'Aludra', 'placed')]


def test_staff_see_every_active_pin_and_can_place_for_every_active_character(app):
    a = _character(app, 'Aludra')
    b = _character(app, 'Bastet', OTHER_ID)
    _character(app, 'Cassius', OTHER_ID, status='retired')
    _place(_client(app, OWNER_ID), a, label='A haven')
    _place(_client(app, OTHER_ID), b, label='B haven')
    havens = _data(_staff(app))['havens']
    assert [p['label'] for p in havens['pins']] == ['A haven', 'B haven']
    assert [p['name'] for p in havens['places']] == ['Aludra', 'Bastet']      # not the retired one
    assert havens['staff'] is True


def test_a_player_is_offered_only_their_own_active_characters(app):
    _character(app, 'Aludra')
    _character(app, 'Bastet', OTHER_ID)
    _character(app, 'Cassius', OWNER_ID, status='retired')
    places = _data(_client(app, OWNER_ID))['havens']['places']
    assert [p['name'] for p in places] == ['Aludra']


# ---------------------------------------------------------------------------
# Visibility at the payload level
# ---------------------------------------------------------------------------

def test_no_other_viewer_gets_any_pin_data_anywhere(app):
    cid = _character(app, 'Aludra')
    _character(app, 'Bastet', OTHER_ID)
    _place(_client(app, OWNER_ID), cid)

    other = _client(app, OTHER_ID)
    resp = other.get('/atlas/data.json')
    assert resp.get_json()['havens']['pins'] == []
    _assert_no_pin_data(resp.get_data(as_text=True))
    assert 'Aludra' not in resp.get_data(as_text=True)
    _assert_no_pin_data(other.get('/atlas/').get_data(as_text=True))

    anon = app.test_client()
    assert anon.get('/atlas/data.json').status_code == 401
    _assert_no_pin_data(anon.get('/atlas/data.json').get_data(as_text=True))
    assert anon.get('/atlas/').status_code == 302


def test_the_layer_list_is_the_same_for_everyone_and_havens_is_never_missing(app):
    cid = _character(app, 'Aludra')
    _place(_client(app, OWNER_ID), cid)
    layers = {k: _data(c)['layers'] for k, c in (
        ('owner', _client(app, OWNER_ID)), ('other', _client(app, OTHER_ID)),
        ('staff', _staff(app)))}
    assert layers['owner'] == layers['other'] == layers['staff']
    assert 'havens' in [layer['id'] for layer in layers['other']]


def test_the_page_itself_never_carries_a_pin(app):
    cid = _character(app, 'Aludra')
    _place(_client(app, OWNER_ID), cid)
    for client in (_client(app, OWNER_ID), _staff(app)):
        _assert_no_pin_data(client.get('/atlas/').get_data(as_text=True))


def test_responses_stay_private_and_uncached(app):
    resp = _client(app, OWNER_ID).get('/atlas/data.json')
    assert resp.headers['Cache-Control'] == 'private, no-store'
    assert 'Cookie' in resp.headers['Vary']


def test_staff_in_player_preview_see_only_that_players_pins_and_write_nothing(app):
    a = _character(app, 'Aludra')
    b = _character(app, 'Bastet', OTHER_ID)
    _place(_client(app, OWNER_ID), a, label='A haven')
    _place(_client(app, OTHER_ID), b, label='B haven')
    before = _rows(app)

    preview = _staff(app, view_as=OWNER_ID)
    havens = _data(preview)['havens']
    assert [p['label'] for p in havens['pins']] == ['A haven']
    assert havens['staff'] is False and havens['can_write'] is False
    assert [p['name'] for p in havens['places']] == ['Aludra']

    for resp in (_place(preview, a, label='Edited'), _place(preview, b),
                 preview.delete(f'/atlas/havens/{a}'), preview.delete(f'/atlas/havens/{b}')):
        assert resp.status_code == 403
        assert resp.get_json() == {
            'error': 'Player preview is read-only: leave the preview to change a haven pin.'}
    assert preview.post(f'/atlas/havens/{a}/remove').status_code == 404
    assert _rows(app) == before


# ---------------------------------------------------------------------------
# Retired and deceased characters
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('status', ['retired', 'deceased'])
def test_an_inactive_characters_pin_is_hidden_kept_and_returns(app, status):
    cid = _character(app, 'Aludra')
    owner, staff = _client(app, OWNER_ID), _staff(app)
    _place(owner, cid)
    with app.app_context():
        DBService().set_character_status('Aludra', status)

    for client in (owner, staff):
        data = _data(client)
        assert data['havens']['pins'] == []
        assert data['havens']['places'] == []
        _assert_no_pin_data(json.dumps(data))
    assert len(_rows(app)) == 1, 'hidden, not deleted'

    with app.app_context():
        DBService().set_character_status('Aludra', 'active')
    assert [p['label'] for p in _pins(owner)] == [LABEL]
    assert [p['label'] for p in _pins(staff)] == [LABEL]


@pytest.mark.parametrize('status', ['retired', 'deceased'])
def test_nobody_can_place_or_move_an_inactive_characters_pin(app, status):
    cid = _character(app, 'Aludra')
    _place(_client(app, OWNER_ID), cid)
    with app.app_context():
        DBService().set_character_status('Aludra', status)
    before = _rows(app)
    for client in (_client(app, OWNER_ID), _staff(app)):
        resp = _place(client, cid, label='Edited')
        assert resp.status_code == 409
        assert resp.get_json() == {
            'error': 'That character is not active, so its haven pin cannot be changed.'}
        _assert_no_pin_data(resp.get_data(as_text=True))
    assert _rows(app) == before
    # Not even a first pin for an inactive character that has none.
    other = _character(app, 'Bastet', status=status)
    assert _place(_staff(app), other).status_code == 409


@pytest.mark.parametrize('flag,status', [(True, 'retired'), (True, 'deceased'), (False, 'active')])
def test_either_the_flag_or_the_status_makes_a_character_inactive(app, flag, status):
    """The roster keeps both an ``active`` flag and a ``status``; the app sets them together,
    but a row that disagrees with itself must still hide its pin and refuse writes."""
    cid = _character(app, 'Aludra')
    _place(_client(app, OWNER_ID), cid)
    with app.app_context():
        row = db.session.get(DbCharacter, cid)
        row.active, row.status = flag, status
        db.session.commit()
    for client in (_client(app, OWNER_ID), _staff(app)):
        assert _pins(client) == []
        assert _place(client, cid, label='Edited').status_code == 409
    assert len(_rows(app)) == 1


def test_staff_can_remove_an_inactive_characters_pin_and_the_owner_cannot(app):
    cid = _character(app, 'Aludra')
    _place(_client(app, OWNER_ID), cid)
    with app.app_context():
        DBService().set_character_status('Aludra', 'retired')

    owner = _client(app, OWNER_ID)
    resp = owner.delete(f'/atlas/havens/{cid}')
    assert resp.status_code == 409
    assert owner.post(f'/atlas/havens/{cid}/remove').status_code == 404
    assert len(_rows(app)) == 1

    other = _client(app, OTHER_ID)
    assert other.delete(f'/atlas/havens/{cid}').status_code == 404

    staff = _staff(app)
    assert staff.delete(f'/atlas/havens/{cid}').status_code == 200
    assert _rows(app) == []
    assert _audit(app)[-1] == ('Staff Tester', 'haven_removed', 'Aludra', 'removed')


def test_the_staff_character_page_removes_a_hidden_pin(app):
    cid = _character(app, 'Aludra')
    _place(_client(app, OWNER_ID), cid)
    staff = _staff(app)

    # An active character's pin is handled on the atlas: no control, no pin data.
    page = staff.get('/roster/Aludra').get_data(as_text=True)
    assert 'hidden-haven-pin' not in page

    with app.app_context():
        DBService().set_character_status('Aludra', 'retired')
    page = staff.get('/roster/Aludra').get_data(as_text=True)
    assert 'hidden-haven-pin' in page and LABEL in page
    assert f'/atlas/havens/{cid}/remove' in page
    for secret in (DESCRIPTION, '36.1627', '-86.7816'):
        assert secret not in page

    resp = staff.post(f'/atlas/havens/{cid}/remove')
    assert resp.status_code == 302 and resp.headers['Location'].endswith('/roster/Aludra')
    assert _rows(app) == []
    assert 'hidden-haven-pin' not in staff.get('/roster/Aludra').get_data(as_text=True)
    assert _audit(app)[-1][1:] == ('haven_removed', 'Aludra', 'removed')


def test_the_staff_page_control_is_absent_for_a_character_without_a_pin_and_in_preview(app):
    cid = _character(app, 'Aludra', status='retired')
    staff = _staff(app)
    assert 'hidden-haven-pin' not in staff.get('/roster/Aludra').get_data(as_text=True)
    # A pin that survived retirement; staff previewing as a player do not get the control.
    with app.app_context():
        db.session.execute(text(
            "INSERT INTO haven_pins (character_id, lat, lng, label, description, created_at, updated_at) "
            "VALUES (:c, 36.1, -86.7, 'Kept', '', '2026-12-30', '2026-12-30')"), {'c': cid})
        db.session.commit()
    assert 'hidden-haven-pin' in staff.get('/roster/Aludra').get_data(as_text=True)
    preview = _staff(app, view_as=OWNER_ID)
    assert 'hidden-haven-pin' not in preview.get('/roster/Aludra').get_data(as_text=True)


# ---------------------------------------------------------------------------
# Refused writes
# ---------------------------------------------------------------------------

BAD_BODIES = [
    ('not json', None),
    ('a list', [SPOT]),
    ('missing lat', {k: v for k, v in SPOT.items() if k != 'lat'}),
    ('lat as text', {**SPOT, 'lat': '36.16'}),
    ('lat as bool', {**SPOT, 'lat': True}),
    ('lng null', {**SPOT, 'lng': None}),
    ('lat too far north', {**SPOT, 'lat': 90}),
    ('another country', {**SPOT, 'lat': 51.5, 'lng': -0.12}),
    ('lng out of range', {**SPOT, 'lng': -200}),
    ('empty label', {**SPOT, 'label': '   '}),
    ('missing label', {k: v for k, v in SPOT.items() if k != 'label'}),
    ('label not text', {**SPOT, 'label': 7}),
    ('long label', {**SPOT, 'label': 'x' * 81}),
    ('control character in label', {**SPOT, 'label': 'a\x00b'}),
    ('newline in label', {**SPOT, 'label': 'a\nb'}),
    ('long description', {**SPOT, 'description': 'x' * 301}),
    ('description not text', {**SPOT, 'description': ['x']}),
    ('control character in description', {**SPOT, 'description': 'a\x07b'}),
]


@pytest.mark.parametrize('why,body', BAD_BODIES, ids=[b[0] for b in BAD_BODIES])
def test_a_bad_value_is_refused_with_nothing_stored_and_no_pin_data_in_the_error(app, why, body):
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    resp = owner.post(f'/atlas/havens/{cid}', json=body) if body is not None else \
        owner.post(f'/atlas/havens/{cid}', data='nope', content_type='text/plain')
    assert resp.status_code == 400
    assert set(resp.get_json()) == {'error'}
    assert _rows(app) == []
    assert _audit(app) == []


@pytest.mark.parametrize('literal', ['NaN', 'Infinity', '-Infinity'])
def test_nan_and_infinity_are_refused(app, literal):
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    raw = ('{"lat": %s, "lng": -86.78, "label": "x", "description": ""}' % literal)
    resp = owner.post(f'/atlas/havens/{cid}', data=raw, content_type='application/json')
    assert resp.status_code == 400
    assert _rows(app) == []


@pytest.mark.parametrize('why,body', BAD_BODIES, ids=[b[0] for b in BAD_BODIES])
def test_a_refused_move_leaves_the_existing_pin_alone_and_does_not_echo_it(app, why, body):
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    _place(owner, cid)
    before = _rows(app)
    resp = owner.post(f'/atlas/havens/{cid}', json=body) if body is not None else \
        owner.post(f'/atlas/havens/{cid}', data='nope', content_type='text/plain')
    assert resp.status_code == 400
    _assert_no_pin_data(resp.get_data(as_text=True))
    assert _rows(app) == before


def test_a_surrogate_that_cannot_be_stored_is_refused_not_a_500(app):
    """json.loads accepts a lone surrogate; binding it to the database raises. Reuses the
    character creator's check (#555) and answers a validation error, echoing nothing."""
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    for field in ('label', 'description'):
        body = json.dumps({**SPOT, field: 'Cellar \ud800'})       # the \u escape, in the JSON text
        resp = owner.post(f'/atlas/havens/{cid}', data=body, content_type='application/json')
        assert resp.status_code == 400, field
        assert 'cannot be saved' in resp.get_json()['error'] and field in resp.get_json()['error']
        assert 'ud800' not in resp.get_data(as_text=True)
    assert _rows(app) == [] and _audit(app) == []


@pytest.mark.parametrize('value', [10 ** 400, -(10 ** 400), 10 ** 309])
def test_an_integer_too_big_for_a_float_is_a_validation_error_not_a_500(app, value):
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    for field in ('lat', 'lng'):
        raw = json.dumps({**SPOT, field: value})       # an exact huge integer in the JSON text
        resp = owner.post(f'/atlas/havens/{cid}', data=raw, content_type='application/json')
        assert resp.status_code == 400, field
        assert 'finite number' in resp.get_json()['error']
    assert _rows(app) == []


class _CountingStream(io.BytesIO):
    """A request body that records how much of it the app read."""
    consumed = 0

    def read(self, size=-1):
        chunk = super().read(size)
        self.consumed += len(chunk)
        return chunk


def _post_without_a_length(app, monkeypatch, client, cid, payload: bytes):
    """A body with no Content-Length, as a chunked request arrives (wsgi.input_terminated).

    The test client works out a length for any stream it is given, so the header is
    stripped on the way into the app and the body replaced by one that counts its reads."""
    stream = _CountingStream(payload)
    def without_a_length(environ, start_response):
        environ.pop('CONTENT_LENGTH', None)
        environ['wsgi.input'] = stream
        environ['wsgi.input_terminated'] = True
        return Flask.wsgi_app(app, environ, start_response)

    monkeypatch.setattr(app, 'wsgi_app', without_a_length)
    resp = client.post(f'/atlas/havens/{cid}', data=b'x', content_type='application/json')
    return resp, stream


def test_the_body_limit_holds_for_a_request_with_no_content_length(app, monkeypatch):
    """The old check read Content-Length (absent: 0), then parsed whatever followed."""
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    big = json.dumps({**SPOT, 'description': 'x' * 200_000}).encode()
    resp, stream = _post_without_a_length(app, monkeypatch, owner, cid, big)
    assert resp.status_code == 413 and resp.get_json() == {'error': 'That request is too large.'}
    assert stream.consumed <= atlas_havens.MAX_BODY_BYTES + 1       # cut off, never read whole
    assert _rows(app) == []
    # Just under the limit still works the same way, so the bounded read is not what broke it.
    small, _ = _post_without_a_length(app, monkeypatch, owner, cid, json.dumps(SPOT).encode())
    assert small.status_code == 201
    assert len(_rows(app)) == 1


def test_the_body_limit_holds_when_content_length_understates(app):
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    big = json.dumps({**SPOT, 'description': 'x' * 20_000}).encode()
    resp = owner.post(f'/atlas/havens/{cid}', data=big, content_type='application/json',
                      environ_overrides={'CONTENT_LENGTH': '100', 'wsgi.input_terminated': True})
    assert resp.status_code in (400, 413)        # the server may cut the body short at the stated length
    assert _rows(app) == []


@pytest.mark.parametrize('raw', [b'{"lat": 36.1,', b'\xff\xfe not utf-8', b'[' * 1900 + b']' * 1900])
def test_a_body_that_is_not_parseable_json_is_a_400(app, raw):
    cid = _character(app, 'Aludra')
    resp = _client(app, OWNER_ID).post(f'/atlas/havens/{cid}', data=raw, content_type='application/json')
    assert resp.status_code == 400 and set(resp.get_json()) == {'error'}
    assert _rows(app) == []


def test_an_oversized_body_is_refused(app):
    cid = _character(app, 'Aludra')
    resp = _place(_client(app, OWNER_ID), cid, description='x' * 10_000)
    assert resp.status_code == 413
    assert _rows(app) == []


def test_the_edges_of_the_allowed_area_are_accepted_and_just_outside_is_not(app):
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    bounds = _data(owner)['havens']['bounds']
    assert set(bounds) == {'west', 'south', 'east', 'north'}
    assert _place(owner, cid, lat=bounds['south'], lng=bounds['west']).status_code == 201
    assert _place(owner, cid, lat=bounds['north'], lng=bounds['east']).status_code == 200
    assert _place(owner, cid, lat=bounds['north'] + 0.001, lng=bounds['east']).status_code == 400
    assert _place(owner, cid, lat=bounds['south'], lng=bounds['west'] - 0.001).status_code == 400


def test_the_bounds_surround_the_atlas_geojson(app):
    source = atlas_module._source()
    bounds = atlas_havens.bounds_from_geojson(source)
    for feature in source['features']:
        stack = [feature['geometry']['coordinates']]
        while stack:
            item = stack.pop()
            if isinstance(item[0], (int, float)):
                assert bounds['west'] < item[0] < bounds['east']
                assert bounds['south'] < item[1] < bounds['north']
            else:
                stack.extend(item)


def test_markup_in_a_label_is_stored_and_served_as_inert_text(app):
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    hostile = '<img src=x onerror=alert(1)>'
    _place(owner, cid, label=hostile, description='<script>alert(2)</script>')
    resp = owner.get('/atlas/data.json')
    assert resp.mimetype == 'application/json'
    assert resp.headers['X-Content-Type-Options'] == 'nosniff'
    assert resp.get_json()['havens']['pins'][0]['label'] == hostile
    assert hostile not in owner.get('/atlas/').get_data(as_text=True)


# ---------------------------------------------------------------------------
# Atomicity: the pin and its audit row are one commit
# ---------------------------------------------------------------------------

def test_a_failed_audit_row_leaves_no_unaudited_pin(app, monkeypatch):
    cid = _character(app, 'Aludra')

    def boom(self, *a, **k):
        raise RuntimeError('audit failed')

    monkeypatch.setattr(DBService, 'stage_audit_row', boom)
    app.config['PROPAGATE_EXCEPTIONS'] = False
    app.testing = False
    assert _place(_client(app, OWNER_ID), cid).status_code == 500
    assert _rows(app) == []


def test_the_pin_and_its_audit_row_are_one_commit(app, monkeypatch):
    """One commit per write, and both rows are already in the session when it runs."""
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    seen = []
    real = db.session.commit

    def counting_commit():
        seen.append(sorted((type(o).__name__, getattr(o, 'action_type', '')) for o in db.session.new))
        return real()

    monkeypatch.setattr(db.session, 'commit', counting_commit)
    assert _place(owner, cid).status_code == 201
    assert seen == [[('DbAuditLog', 'haven_placed'), ('DbHavenPin', '')]]
    seen.clear()
    assert _place(owner, cid, label='Moved').status_code == 200
    assert seen == [[('DbAuditLog', 'haven_moved')]]               # the pin is an update, same commit
    seen.clear()
    assert owner.delete(f'/atlas/havens/{cid}').status_code == 200
    assert seen == [[('DbAuditLog', 'haven_removed')]]


def test_two_first_placements_that_race_end_as_one_pin_and_a_move(app, monkeypatch):
    """The unique key lets one insert in; the other is redone as a move."""
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    _place(owner, cid)
    real = atlas_havens.pin_of
    calls = {'n': 0}

    def stale_first_read(character_id):
        calls['n'] += 1
        return None if calls['n'] == 1 else real(character_id)

    monkeypatch.setattr(atlas_havens, 'pin_of', stale_first_read)
    resp = _place(owner, cid, label='Second', lat=36.2, lng=-86.7)
    assert resp.status_code == 200 and resp.get_json()['action'] == 'moved'
    assert _rows(app) == [(cid, 36.2, -86.7, 'Second', DESCRIPTION)]
    assert [a[1] for a in _audit(app)] == ['haven_placed', 'haven_moved']


def _race_with_a_change_between_attempts(app, monkeypatch, cid, change):
    """The first read says "no pin" (stale), so the insert fails on the unique key; on the
    look again for the retry, ``change`` runs first (what another request did in between).
    ``change`` writes through its own connection, never the request's session."""
    _place(_client(app, OWNER_ID), cid)
    real = atlas_havens.pin_of
    calls = {'n': 0}

    def stale_then_changed(character_id):
        calls['n'] += 1
        if calls['n'] == 1:
            return None
        found = real(character_id)
        change()
        return found

    monkeypatch.setattr(atlas_havens, 'pin_of', stale_then_changed)


def _other_connection_updates(app, cid, **columns):
    """Another request's committed change, from a separate connection."""
    sets = ', '.join(f'{name} = :{name}' for name in columns)
    with app.app_context(), db.engine.begin() as conn:
        conn.execute(text(f'UPDATE characters SET {sets} WHERE id = :cid'), {**columns, 'cid': cid})


def test_a_retry_after_an_ownership_transfer_does_not_let_the_former_owner_move_the_pin(file_app, monkeypatch):
    app = file_app
    cid = _character(app, 'Aludra')
    _race_with_a_change_between_attempts(
        app, monkeypatch, cid, lambda: _other_connection_updates(app, cid, player_discord=OTHER_ID))
    resp = _place(_client(app, OWNER_ID), cid, label='Hijack', lat=36.2, lng=-86.7)
    assert resp.status_code == 404
    assert _rows(app) == [(cid, SPOT['lat'], SPOT['lng'], SPOT['label'], DESCRIPTION)]
    assert [a[1] for a in _audit(app)] == ['haven_placed']


def test_a_retry_after_the_character_retired_does_not_move_its_pin(file_app, monkeypatch):
    app = file_app
    cid = _character(app, 'Aludra')
    _race_with_a_change_between_attempts(
        app, monkeypatch, cid, lambda: _other_connection_updates(app, cid, status='retired', active=False))
    resp = _place(_client(app, OWNER_ID), cid, label='Late', lat=36.2, lng=-86.7)
    assert resp.status_code == 409
    assert _rows(app) == [(cid, SPOT['lat'], SPOT['lng'], SPOT['label'], DESCRIPTION)]
    assert [a[1] for a in _audit(app)] == ['haven_placed']


def test_the_database_allows_one_pin_per_character(app):
    from sqlalchemy.exc import IntegrityError
    cid = _character(app, 'Aludra')
    _place(_client(app, OWNER_ID), cid)
    with app.app_context():
        db.session.add(DbHavenPin(character_id=cid, lat=36.1, lng=-86.7, label='Second'))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


# ---------------------------------------------------------------------------
# Audit entries and the Sheets backup
# ---------------------------------------------------------------------------

def test_audit_entries_carry_no_coordinates_label_or_description(app):
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    _place(owner, cid)
    _place(owner, cid, label='Different label', description='Different note', lat=36.2, lng=-86.7)
    owner.delete(f'/atlas/havens/{cid}')
    entries = _audit(app)
    assert [e[1:] for e in entries] == [
        ('haven_placed', 'Aludra', 'placed'),
        ('haven_moved', 'Aludra', 'moved'),
        ('haven_removed', 'Aludra', 'removed'),
    ]
    blob = json.dumps(entries)
    for secret in SECRETS + ('Different', '36.2', '-86.7'):
        assert secret not in blob


def test_the_sheets_audit_reconcile_copies_only_who_and_when(app):
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    _place(owner, cid)
    _place(owner, cid, label='Different label', lat=36.2, lng=-86.7)
    owner.delete(f'/atlas/havens/{cid}')

    sheets = FakeSheets()
    worker = SheetsSyncWorker(sheets)
    with app.app_context():
        worker._reconcile_audit(DBService(), {'audit_appended': 0, 'errors': []})
    pin_rows = [e for e in sheets.appended_audit if e.action_type.startswith('haven_')]
    assert [(e.action_type, e.target_character, e.details) for e in pin_rows] == [
        ('haven_placed', 'Aludra', 'placed'), ('haven_moved', 'Aludra', 'moved'),
        ('haven_removed', 'Aludra', 'removed')]
    blob = json.dumps([vars(e) for e in sheets.appended_audit], default=str)
    for secret in SECRETS + ('Different', '36.2', '-86.7'):
        assert secret not in blob
    # And nothing in the Sheets client has a place to put a pin.
    assert not [n for n in dir(FakeSheets) if 'pin' in n.lower() or 'haven' in n.lower()]


def test_no_pin_write_goes_through_the_sheets_mirror():
    """log_action only, never sync_log_action, and no sheets_sync call in the pin code."""
    for path in (WEB / 'app' / 'atlas_havens.py', WEB / 'app' / 'blueprints' / 'atlas.py'):
        source = path.read_text(encoding='utf-8')
        assert 'sync_log_action' not in source
        assert 'sheets_sync' not in source.replace('# ', '')


def test_a_renamed_character_keeps_its_pin_and_its_history_follows_the_name(app):
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    _place(owner, cid)
    owner.delete(f'/atlas/havens/{cid}')
    _place(owner, cid, label='Again')
    with app.app_context():
        DBService().rename_character('Aludra', 'Aludra Vex')
    assert [(p['character'], p['label']) for p in _pins(owner)] == [('Aludra Vex', 'Again')]
    assert {a[2] for a in _audit(app)} == {'Aludra Vex'}


# ---------------------------------------------------------------------------
# Stale and removed characters
# ---------------------------------------------------------------------------

def test_writes_for_a_character_that_no_longer_exists_are_404(app):
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    _place(owner, cid)
    _delete_via_staff_route(app, 'Aludra')
    assert _place(owner, cid).status_code == 404
    assert owner.delete(f'/atlas/havens/{cid}').status_code == 404
    assert _staff(app).delete(f'/atlas/havens/{cid}').status_code == 404


def test_an_orphan_pin_row_is_never_served(app):
    """A pin whose character row is gone (deleted behind the ORM's back) shows nowhere."""
    cid = _character(app, 'Aludra')
    _place(_client(app, OWNER_ID), cid)
    with app.app_context():
        db.session.execute(text('DELETE FROM characters WHERE id = :i'), {'i': cid})
        db.session.commit()
        assert DbHavenPin.query.count() == 1
    for client in (_client(app, OWNER_ID), _staff(app)):
        data = _data(client)
        assert data['havens']['pins'] == []
        _assert_no_pin_data(json.dumps(data))


# ---------------------------------------------------------------------------
# Deleting a character deletes its pin: every path, through the real route
# ---------------------------------------------------------------------------

def _delete_via_staff_route(app, name):
    staff = _staff(app)
    with app.app_context():
        DBService().set_character_status(name, 'retired')
    resp = staff.post(f'/roster/{name}/delete', data={'confirm_name': name})
    assert resp.status_code == 302 and '/roster/' in resp.headers['Location']
    return resp


def _delete_via_bot_route(app, name):
    resp = app.test_client().delete(f'/api/roster/character/{name}', json={},
                                    headers={'Authorization': 'Bearer write-token'})
    assert resp.status_code == 200, resp.get_data(as_text=True)


def _delete_via_draft_route(app, name):
    with app.app_context():
        row = DbCharacter.query.filter_by(character_name=name).one()
        row.active, row.status = False, 'retired'
        draft = CharacterDraft(id='draft-1', status='approved', character_name=name,
                               roster_character_id=row.id, character_data='{}',
                               player_discord_id=OWNER_ID)
        db.session.add(draft)
        db.session.commit()
    resp = _staff(app).post('/cc-admin/drafts/draft-1/delete',
                            data={'delete_roster': '1', 'confirm_name': name})
    assert resp.status_code == 302


PATHS = [('roster-delete', _delete_via_staff_route), ('bot-delete', _delete_via_bot_route),
         ('draft-delete', _delete_via_draft_route)]


@pytest.mark.parametrize('why,delete', PATHS, ids=[p[0] for p in PATHS])
def test_deleting_a_character_deletes_its_pin_and_an_id_reused_later_has_none(app, why, delete):
    first = _character(app, 'Aludra')
    keeper = _character(app, 'Keeper', OTHER_ID)
    doomed = _character(app, 'Doomed')
    assert doomed > keeper > first
    _place(_client(app, OWNER_ID), first, label='Aludra haven')
    _place(_client(app, OTHER_ID), keeper, label='Keeper haven')
    _place(_client(app, OWNER_ID), doomed, label='Doomed haven')

    delete(app, 'Doomed')

    assert sorted(r[3] for r in _rows(app)) == ['Aludra haven', 'Keeper haven'], \
        'only the deleted character\'s pin went'
    # SQLite hands the freed id to the next character: it must not inherit the pin.
    reused = _character(app, 'Newcomer')
    assert reused == doomed, 'the test needs the id to be reused'
    assert _pins(_client(app, OWNER_ID)) != [] and all(
        p['character'] != 'Newcomer' for p in _pins(_staff(app)))
    assert _data(_client(app, OWNER_ID))['havens']['places'][-1] == {
        'id': reused, 'name': 'Newcomer', 'has_pin': False}
    with app.app_context():
        assert DbHavenPin.query.filter_by(character_id=reused).count() == 0


def test_the_pin_goes_first_even_where_the_database_enforces_foreign_keys(app):
    cid = _character(app, 'Aludra', status='retired')
    with app.app_context():
        db.session.execute(text(
            "INSERT INTO haven_pins (character_id, lat, lng, label, description, created_at, updated_at) "
            "VALUES (:c, 36.1, -86.7, 'Kept', '', '2026-12-30', '2026-12-30')"), {'c': cid})
        db.session.commit()
        db.session.execute(text('PRAGMA foreign_keys = ON'))
        try:
            db.session.delete(db.session.get(DbCharacter, cid))
            db.session.commit()
            assert DbHavenPin.query.count() == 0
        finally:
            db.session.execute(text('PRAGMA foreign_keys = OFF'))


def test_refused_deletions_leave_the_pin_alone(app):
    cid = _character(app, 'Aludra')
    _place(_client(app, OWNER_ID), cid)
    staff = _staff(app)

    # Staff roster delete: still active, then the wrong confirmation name.
    assert staff.post('/roster/Aludra/delete', data={'confirm_name': 'Aludra'}).status_code == 302
    with app.app_context():
        assert DbCharacter.query.count() == 1
    with app.app_context():
        DBService().set_character_status('Aludra', 'retired')
    staff.post('/roster/Aludra/delete', data={'confirm_name': 'someone else'})

    # Bot route: a character with history is refused with 409.
    from app.db import DbLedgerEntry
    with app.app_context():
        db.session.add(DbLedgerEntry(character_name='Aludra', date='20261201', awarded=1,
                                     spent=0, reason='x', entered_by='s'))
        db.session.commit()
    resp = app.test_client().delete('/api/roster/character/Aludra', json={},
                                    headers={'Authorization': 'Bearer write-token'})
    assert resp.status_code == 409

    # Draft route: an active character, then the wrong confirmation name.
    with app.app_context():
        row = DbCharacter.query.one()
        row.active, row.status = True, 'active'
        db.session.add(CharacterDraft(id='d1', status='approved', character_name='Aludra',
                                      roster_character_id=row.id, character_data='{}',
                                      player_discord_id=OWNER_ID))
        db.session.commit()
    staff.post('/cc-admin/drafts/d1/delete', data={'delete_roster': '1', 'confirm_name': 'Aludra'})
    with app.app_context():
        row = DbCharacter.query.one()
        db.session.add(CharacterDraft(id='d2', status='approved', character_name='Aludra',
                                      roster_character_id=row.id, character_data='{}',
                                      player_discord_id=OWNER_ID))
        row.active, row.status = False, 'retired'
        db.session.commit()
    staff.post('/cc-admin/drafts/d2/delete', data={'delete_roster': '1', 'confirm_name': 'nope'})

    with app.app_context():
        assert DbCharacter.query.count() == 1
    assert len(_rows(app)) == 1


def test_no_code_deletes_characters_in_bulk_around_the_pin_cleanup():
    """The cleanup rides on the ORM's before_delete event, which a bulk
    ``Query.delete()`` or ``delete(DbCharacter)`` skips. None may exist in the app."""
    pattern = re.compile(r'DbCharacter\.query[^\n]*\.delete\(|delete\(\s*DbCharacter\b'
                         r'|query\(\s*DbCharacter\s*\)[^\n]*\.delete\(|DELETE\s+FROM\s+characters',
                         re.IGNORECASE)
    hits = []
    for path in (WEB / 'app').rglob('*.py'):
        for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
            if pattern.search(line):
                hits.append(f'{path.relative_to(WEB)}:{number}')
    assert hits == []


def test_the_three_audit_actions_follow_a_renamed_character():
    import inspect
    source = inspect.getsource(DBService.rename_character)
    for action in atlas_havens.AUDIT_ACTIONS:
        assert f"'{action}'" in source


def test_the_save_button_opts_out_of_the_site_wide_submit_spinner():
    # static/js/app.js disables a form's submit button for 8 seconds on every submit event
    # unless it has `no-spinner`. This form is sent by script and stays on the page, so
    # without the opt-out the button sat disabled and spinning after a successful save.
    app = _build_app()
    page = _client(app, OWNER_ID).get('/atlas/').get_data(as_text=True)
    button = re.search(r'<button[^>]*id="atlas-haven-save"[^>]*>', page).group(0)
    assert 'no-spinner' in button


# ---------------------------------------------------------------------------
# Database failures on a write (Codex review of #638)
# ---------------------------------------------------------------------------

def _no_app_traceback_handling(app):
    app.config['PROPAGATE_EXCEPTIONS'] = False
    app.testing = False


def test_a_database_error_on_a_write_is_a_clean_503_that_logs_no_pin_data(app, monkeypatch, caplog):
    """Anything but an IntegrityError used to reach the generic handler, which logs the
    exception with its traceback and bound parameters (the label, description and
    coordinates), and may escalate it to Discord."""
    _no_app_traceback_handling(app)
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    real = db.session.commit

    def failing_commit():
        raise OperationalError('INSERT INTO haven_pins ...', {'label': LABEL, 'lat': 36.1627,
                                                              'description': DESCRIPTION},
                               Exception(f'disk I/O error near {LABEL}'))

    monkeypatch.setattr(db.session, 'commit', failing_commit)
    with caplog.at_level(logging.DEBUG):
        resp = _place(owner, cid)
    assert resp.status_code == 503
    assert set(resp.get_json()) == {'error'}
    _assert_no_pin_data(resp.get_data(as_text=True))
    logged = '\n'.join(r.getMessage() for r in caplog.records) + ''.join(
        str(r.exc_info) + str(r.exc_text) for r in caplog.records)
    assert 'OperationalError' in logged                      # the class is kept: staff can see what happened
    for secret in SECRETS:
        assert secret not in logged
    assert all(r.exc_info is None for r in caplog.records if r.name == atlas_havens.logger.name)
    monkeypatch.setattr(db.session, 'commit', real)
    assert _rows(app) == [] and _audit(app) == []            # rolled back: nothing half-written
    assert _place(owner, cid).status_code == 201             # and the session is usable again


def test_a_database_error_on_a_removal_is_a_clean_503_and_keeps_the_pin(app, monkeypatch, caplog):
    _no_app_traceback_handling(app)
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    _place(owner, cid)
    real = db.session.commit

    def failing_commit():
        raise OperationalError('DELETE FROM haven_pins WHERE id = :id', {'id': 1}, Exception('boom'))

    monkeypatch.setattr(db.session, 'commit', failing_commit)
    with caplog.at_level(logging.DEBUG):
        resp = owner.delete(f'/atlas/havens/{cid}')
    assert resp.status_code == 503
    assert all(r.exc_info is None for r in caplog.records if r.name == atlas_havens.logger.name)
    monkeypatch.setattr(db.session, 'commit', real)
    assert len(_rows(app)) == 1
    assert [a[1] for a in _audit(app)] == ['haven_placed']


def test_a_commit_that_may_have_applied_is_not_reported_as_a_failure(app, monkeypatch):
    from app.turso_http import TursoUnavailableError
    _no_app_traceback_handling(app)
    cid = _character(app, 'Aludra')
    lost = TursoUnavailableError('Turso connection error: reset')
    lost.may_have_applied = True

    def failing_commit():
        raise OperationalError('COMMIT', {}, lost)

    monkeypatch.setattr(db.session, 'commit', failing_commit)
    resp = _place(_client(app, OWNER_ID), cid)
    assert resp.status_code == 503 and 'may have been saved' in resp.get_json()['error']
    assert resp.get_json()['reload'] is True     # the page locks itself until it is reloaded


def test_a_failure_that_is_no_race_is_not_retried_into_a_second_write(app, monkeypatch):
    """A first placement that fails with no pin there afterwards is a failure, not a loop."""
    _no_app_traceback_handling(app)
    cid = _character(app, 'Aludra')
    commits = []

    def failing_commit():
        commits.append(1)
        raise OperationalError('INSERT', {}, Exception('boom'))

    monkeypatch.setattr(db.session, 'commit', failing_commit)
    assert _place(_client(app, OWNER_ID), cid).status_code == 503
    assert len(commits) == 1


def test_two_first_placements_that_race_recover_through_the_turso_adapter(turso_app, monkeypatch):
    """The Turso HTTP adapter reports a unique-key failure as an OperationalError, not an
    IntegrityError, so the loser of the race 500'd. The same stale read as the SQLite test
    above, through the real adapter."""
    app = turso_app
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    assert _place(owner, cid).status_code == 201

    # The premise: through this adapter a duplicate is an OperationalError.
    with app.app_context():
        db.session.add(DbHavenPin(character_id=cid, lat=36.1, lng=-86.7, label='Second'))
        with pytest.raises(OperationalError, match='UNIQUE'):
            db.session.commit()
        db.session.rollback()

    real = atlas_havens.pin_of
    calls = {'n': 0}

    def stale_first_read(character_id):
        calls['n'] += 1
        return None if calls['n'] == 1 else real(character_id)

    monkeypatch.setattr(atlas_havens, 'pin_of', stale_first_read)
    _no_app_traceback_handling(app)
    resp = _place(owner, cid, label='Second', lat=36.2, lng=-86.7)
    assert resp.status_code == 200 and resp.get_json()['action'] == 'moved'
    assert calls['n'] == 2                                   # the stale read, then the look again
    assert _rows(app) == [(cid, 36.2, -86.7, 'Second', DESCRIPTION)]
    assert [a[1] for a in _audit(app)] == ['haven_placed', 'haven_moved']


def test_a_database_error_through_the_turso_adapter_is_a_503_not_a_loop(turso_app, caplog):
    app = turso_app
    cid = _character(app, 'Aludra')
    owner = _client(app, OWNER_ID)
    _no_app_traceback_handling(app)
    app.fake_turso.fail_on = lambda sql: 'database is locked' if sql.startswith('INSERT INTO haven_pins') else None
    with caplog.at_level(logging.DEBUG):
        resp = _place(owner, cid)
    assert resp.status_code == 503
    _assert_no_pin_data(resp.get_data(as_text=True))
    assert all(r.exc_info is None for r in caplog.records if r.name == atlas_havens.logger.name)
    assert _rows(app) == []
