import json
import time
import pytest
from flask import Flask
from app.db import db, DbCharacter, CharacterDraft, DbAuditLog
from app.blueprints.api import bp


@pytest.fixture()
def client():
    from pathlib import Path
    app = Flask(__name__, template_folder=str(Path(__file__).parents[1] / 'app/templates'))
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite://',
        SQLALCHEMY_TRACK_MODIFICATIONS=False, WEB_APP_API_WRITE_TOKEN='write',
        WEB_APP_API_READ_TOKEN='read', BOT_API_REPLAY_PROTECTION_ENABLED=True,
        ALLOWED_DISCORD_IDS={'999999999999999999'})
    db.init_app(app)
    app.register_blueprint(bp, url_prefix='/api')
    with app.app_context():
        db.create_all()
        char = DbCharacter(character_name='Éva', player_discord='111111111111111111')
        db.session.add(char)
        db.session.flush()
        db.session.add(CharacterDraft(roster_character_id=char.id, status='approved',
            player_discord_id=char.player_discord,
            character_data=json.dumps(dict(humanity=7, willpower=5, name='Éva'))))
        db.session.commit()
        yield app.test_client()
        db.session.remove()
        db.drop_all()


def post(client, **changes):
    payload = dict(operationId='setup', revision=0, kind='edit', hunger=1,
        superficial=0, aggravated=0, stains=2, humanity=7, previousHumanity=7,
        requesterDiscordId='111111111111111111')
    payload.update(changes)
    return client.post('/api/characters/Éva/resources', json=payload, headers={
        'Authorization': 'Bearer write', 'X-Request-Timestamp': str(int(time.time())),
        'X-Request-Nonce': str(time.time_ns())})


def test_setup_and_rouse_replay_charge_once(client, monkeypatch):
    assert post(client).status_code == 200
    monkeypatch.setattr('app.character_resources.secrets.randbelow', lambda _: 0)
    result = post(client, operationId='rouse', revision=1, kind='rouse')
    assert result.status_code == 200
    assert result.json['resources']['hunger'] == 2
    assert post(client, operationId='rouse', revision=1, kind='rouse').json == result.json
    assert DbAuditLog.query.count() == 2


def test_ownership_and_stale_write(client):
    assert post(client, requesterDiscordId='222222222222222222').status_code == 403
    assert post(client).status_code == 200
    assert post(client, operationId='stale').status_code == 409
    assert DbAuditLog.query.count() == 1


def test_remorse_updates_existing_humanity(client, monkeypatch):
    assert post(client).status_code == 200
    monkeypatch.setattr('app.character_resources.secrets.randbelow', lambda _: 0)
    result = post(client, operationId='remorse', revision=1, kind='remorse')
    assert result.json['resources']['humanity'] == 6
    assert result.json['resources']['stains'] == 0
    assert json.loads(CharacterDraft.query.one().character_data)['humanity'] == 6


def test_requires_setup_and_valid_damage(client):
    assert post(client, kind='rouse').status_code == 409
    assert post(client, superficial=4, aggravated=2).status_code == 400
    assert DbAuditLog.query.count() == 0


def test_willpower_reroll_is_bound_and_charged_once(client, monkeypatch):
    assert post(client).status_code == 200
    monkeypatch.setattr('app.character_resources.secrets.randbelow', lambda _: 0)
    rolled = post(client, operationId='pool', revision=1, kind='roll', pool=3)
    assert rolled.status_code == 200
    assert len(rolled.json['outcome']['blackDice']) == 2
    reroll = dict(operationId='pool:reroll', revision=2, kind='reroll', rollId='pool', indices=[0])
    result = post(client, **reroll)
    assert result.status_code == 200
    assert result.json['resources']['superficial'] == 1
    assert post(client, **reroll).json == result.json
    assert post(client, **dict(reroll, operationId='second', revision=3)).status_code == 400
    assert post(client, **dict(reroll, operationId='pool:reroll', indices=[1])).status_code == 409


def test_limits_staff_and_missing_sheet(client):
    assert post(client, requesterDiscordId='999999999999999999', hunger=5).status_code == 200
    assert post(client, kind='rouse', revision=1, operationId='full').status_code == 400
    assert post(client, kind='rouse', revision=True, operationId='invalid-revision').status_code == 400
    assert post(client, operationId='wrong', hunger=True, revision=1).status_code == 400


def test_migration_handles_create_all_and_existing_schema(client):
    import importlib.util
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    path = Path(__file__).parents[1] / 'migrations/versions/d636a001b002_character_resources.py'
    spec = importlib.util.spec_from_file_location('resource_migration', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with db.engine.begin() as conn:
        module.op = Operations(MigrationContext.configure(conn))
        module.upgrade()
        module.downgrade()
        module.upgrade()
        module.upgrade()


def test_stale_sheet_write_rolls_back_resource_receipt(client, monkeypatch):
    from sqlalchemy import update
    from app.character_resources import operate, ResourceError
    assert post(client).status_code == 200
    char = DbCharacter.query.one()
    sheet = CharacterDraft.query.one()
    original = db.session.execute
    raced = False

    def race(statement, *args, **kwargs):
        nonlocal raced
        if getattr(statement, 'is_update', False) and statement.table.name == 'character_drafts' and not raced:
            raced = True
            current = json.loads(sheet.character_data)
            current['unrelated'] = 'a concurrent edit'
            original(update(CharacterDraft).where(CharacterDraft.id == sheet.id).values(
                character_data=json.dumps(current)), execution_options={'synchronize_session': False})
        return original(statement, *args, **kwargs)

    monkeypatch.setattr(db.session, 'execute', race)
    with pytest.raises(ResourceError, match='Sheet changed'):
        operate(char, char.player_discord, dict(kind='rouse', operationId='race', revision=1), 'test')
    from app.db import CharacterResourceOperation, CharacterResources
    assert db.session.get(CharacterResourceOperation, 'race') is None
    assert db.session.get(CharacterResources, char.id).revision == 1


def test_web_resource_form_renders_and_saves(client):
    from app.blueprints.player import bp as player_bp
    from app.db_service import DBService
    import app.blueprints.player as player_module
    app = client.application
    app.secret_key = 'test-only'
    app.jinja_env.globals['csrf_token'] = lambda: 'test-token'
    app.register_blueprint(player_bp, url_prefix='/player')
    import app as app_module
    app_module.db_service = DBService()
    player_module.db_service = app_module.db_service
    from jinja2 import ChoiceLoader, DictLoader
    app.jinja_loader = ChoiceLoader([DictLoader({'player/base.html': '{% block content %}{% endblock %}'}), app.jinja_loader])
    with client.session_transaction() as session:
        session['discord_id'] = '111111111111111111'
        session['discord_name'] = 'Fiora'
    response = client.get('/player/Éva/resources')
    assert response.status_code == 200
    assert b'Confirm your current tracks' in response.data
    response = client.post('/player/Éva/resources', data=dict(kind='edit', operationId='web-setup',
        revision='0', previousHumanity='7', hunger='2', superficial='1', aggravated='0', stains='1', humanity='7'))
    assert response.status_code == 302
    from app.character_resources import state
    assert state(DbCharacter.query.one().id)['hunger'] == 2
    assert DbAuditLog.query.filter_by(action_type='character_resources').one().staff_user == 'player:Fiora'


def test_edit_cannot_undo_a_newer_sheet_humanity(client):
    assert post(client).status_code == 200
    draft = CharacterDraft.query.one()
    data = json.loads(draft.character_data)
    data['humanity'] = 8
    draft.character_data = json.dumps(data)
    db.session.commit()
    response = post(client, operationId='stale-humanity', revision=1)
    assert response.status_code == 409
    assert json.loads(CharacterDraft.query.one().character_data)['humanity'] == 8


def test_resource_state_and_audit_follow_real_rename_route(client):
    import app.blueprints.api as api_module
    from app.db_service import DBService
    from app.db import CharacterResources
    api_module.db_service = DBService()
    assert post(client).status_code == 200
    character_id = DbCharacter.query.one().id
    response = client.post('/api/roster/character/Éva/rename', json=dict(
        new_name='Ångström', requesterDiscordName='Staff'), headers={'Authorization': 'Bearer write'})
    assert response.status_code == 200
    response = client.get('/api/characters/ångström/resources?requesterDiscordId=111111111111111111',
                          headers={'Authorization': 'Bearer read'})
    assert response.status_code == 200
    assert response.json['hunger'] == 1
    assert db.session.get(CharacterResources, character_id) is not None
    assert DbAuditLog.query.filter_by(action_type='character_resources').one().target_character == 'Ångström'


def test_audit_failure_rolls_back_resource_and_receipt(client, monkeypatch):
    from app.db import CharacterResources, CharacterResourceOperation
    assert post(client).status_code == 200
    original = db.session.add

    def fail_audit(row):
        if isinstance(row, DbAuditLog):
            raise RuntimeError('audit failure')
        original(row)

    monkeypatch.setattr(db.session, 'add', fail_audit)
    with pytest.raises(RuntimeError, match='audit failure'):
        post(client, operationId='failed-audit', revision=1, kind='rouse')
    assert db.session.get(CharacterResourceOperation, 'failed-audit') is None
    assert CharacterResources.query.one().revision == 1


def test_api_requires_token_and_replay_headers(client):
    assert client.get('/api/characters/Éva/resources?requesterDiscordId=111111111111111111').status_code == 401
    assert client.post('/api/characters/Éva/resources', json={},
                       headers={'Authorization': 'Bearer read'}).status_code == 403
    assert client.post('/api/characters/Éva/resources', json={},
                       headers={'Authorization': 'Bearer write'}).status_code == 400


def test_real_import_approval_preserves_play_humanity():
    from tests.test_ingrained_powers import _app, _seed, _sheet, _player, _staff, NAME
    from tests.approve_helpers import approve_post
    from app.db import CharacterResources
    app = _app()
    _seed(app, _sheet(flaws=[], humanity=7, willpower=5))
    player = _player(app)
    response = _staff(app).post(f'/player/{NAME}/resources', data=dict(kind='edit',
        operationId='setup-import', revision='0', previousHumanity='7', hunger='2',
        superficial='1', aggravated='0', stains='0', humanity='5'))
    assert response.status_code == 302
    response = player.post(f'/player/{NAME}/import-sheet', data={'sheet_json': json.dumps({
        'attributes': {'strength': 2}, 'humanity': 9, 'willpower': {'total': 5}})})
    assert response.status_code == 302
    with app.app_context():
        draft_id = CharacterDraft.query.filter_by(status='sheet_review').one().id
    response = approve_post(_staff(app), f'/cc-admin/sheet-imports/{draft_id}/approve')
    assert response.status_code == 302
    with app.app_context():
        live = CharacterDraft.query.filter_by(status='approved').one()
        assert json.loads(live.character_data)['humanity'] == 5
        assert CharacterResources.query.one().hunger == 2


def test_remorse_humanity_change_is_visible_in_sheet_changelog(client, monkeypatch):
    from app.changelog import get_changelog
    assert post(client).status_code == 200
    monkeypatch.setattr('app.character_resources.secrets.randbelow', lambda _: 0)
    assert post(client, operationId='visible-remorse', revision=1, kind='remorse').status_code == 200
    entries, _ = get_changelog(DbCharacter.query.one())
    assert 'Humanity changed from 7 to 6' in json.dumps(entries)


@pytest.mark.parametrize('enforce_fks', [False, True])
def test_draft_roster_delete_clears_resources_and_receipts(client, monkeypatch, enforce_fks):
    from app.blueprints import cc_admin
    from app.db_service import DBService
    from app.db import CharacterResources, CharacterResourceOperation
    app = client.application
    app.secret_key = 'test-only'
    app.register_blueprint(cc_admin.bp)
    monkeypatch.setattr(cc_admin, 'db_service', DBService())
    if enforce_fks:
        from sqlalchemy import text
        db.session.execute(text('PRAGMA foreign_keys=ON'))
        assert db.session.execute(text('PRAGMA foreign_keys')).scalar() == 1
    assert post(client).status_code == 200
    character = DbCharacter.query.one()
    character.active = False
    draft_id = CharacterDraft.query.one().id
    db.session.commit()
    with client.session_transaction() as session:
        session['authenticated'] = True
    response = client.post(f'/cc-admin/drafts/{draft_id}/delete',
                           data={'delete_roster': '1', 'confirm_name': 'Éva'})
    assert response.status_code == 302
    assert CharacterResources.query.count() == 0
    assert CharacterResourceOperation.query.count() == 0
    assert DbCharacter.query.count() == 0


@pytest.mark.parametrize('humanity', [0, 6, 8, 10])
def test_players_cannot_directly_change_humanity(client, humanity):
    from app.db import CharacterResources, CharacterResourceOperation
    response = post(client, humanity=humanity, allowHumanityEdit=True, isStaff=True)
    assert response.status_code == 403
    assert json.loads(CharacterDraft.query.one().character_data)['humanity'] == 7
    assert CharacterResources.query.count() == 0
    assert CharacterResourceOperation.query.count() == 0
    assert DbAuditLog.query.count() == 0


def test_staff_can_correct_humanity_and_change_is_visible(client):
    from app.changelog import get_changelog
    response = post(client, humanity=9, requesterDiscordId='999999999999999999')
    assert response.status_code == 200
    assert json.loads(CharacterDraft.query.one().character_data)['humanity'] == 9
    entries, _ = get_changelog(DbCharacter.query.one())
    assert 'Humanity changed from 7 to 9' in json.dumps(entries)


def test_web_humanity_is_readonly_and_forged_change_is_refused():
    from tests.test_ingrained_powers import _app, _seed, _sheet, _player, _staff, NAME
    import re
    app = _app()
    _seed(app, _sheet(flaws=[], humanity=7, willpower=5))
    player = _player(app)
    page = player.get(f'/player/{NAME}/resources').get_data(as_text=True)
    field = re.search(r'<input[^>]*name="humanity"[^>]*>', page).group()
    assert 'readonly' in field
    player.post(f'/player/{NAME}/resources', data=dict(kind='edit', operationId='forged',
        revision='0', previousHumanity='7', hunger='2', superficial='0', aggravated='0', stains='0', humanity='10'))
    with app.app_context():
        assert json.loads(CharacterDraft.query.one().character_data)['humanity'] == 7
    staff_page = _staff(app).get(f'/player/{NAME}/resources').get_data(as_text=True)
    assert 'readonly' not in re.search(r'<input[^>]*name="humanity"[^>]*>', staff_page).group()


def test_unsaved_roll_explains_setup_and_anonymous_alternative(client):
    response = post(client, kind='rouse')
    assert response.status_code == 409
    assert 'Current resources' in response.json['error']
    assert 'save them once' in response.json['error']
    assert 'leave character blank' in response.json['error']


def test_resource_history_uses_readable_cached_name_without_changing_receipt_actor(client, monkeypatch):
    from app.db import DiscordDisplayName, CharacterResourceOperation
    from app.changelog import get_changelog
    actor = '111111111111111111'
    db.session.add(DiscordDisplayName(discord_id=actor, display_name='Fiora'))
    db.session.commit()
    assert post(client).status_code == 200
    monkeypatch.setattr('app.character_resources.secrets.randbelow', lambda _: 0)
    assert post(client, operationId='named-remorse', revision=1, kind='remorse').status_code == 200
    entries, _ = get_changelog(DbCharacter.query.one())
    assert 'player:Fiora' in json.dumps(entries)
    assert db.session.get(CharacterResourceOperation, 'named-remorse').actor == actor
