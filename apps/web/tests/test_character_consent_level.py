"""PvP consent level: stored on the roster, set by the bot's approve/edit wizards
and the staff roster forms, shown on the staff character page."""

import time
from pathlib import Path

import pytest
from flask import Flask
from flask_migrate import Migrate, downgrade, stamp, upgrade
from sqlalchemy import text

import app as app_module
import app.blueprints.api as api_module
from app.blueprints import roster as roster_module
from app.blueprints.api import bp as api_bp
from app.blueprints.roster import bp as roster_bp
from app.db import DbCharacter, db
from app.db_service import DBService
from app.models import CONSENT_BASELINE, CONSENT_LEVEL_DESCRIPTIONS, CONSENT_LEVELS, Character
from tests.test_roster_blanks_view import _staff
from tests.test_roster_blanks_view import app as roster_page_app  # noqa: F401  (pytest fixture)

STAFF = '999999999999999999'


@pytest.fixture()
def app_ctx():
    app = Flask(__name__)
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['WEB_APP_API_TOKEN'] = 'legacy-token'
    app.config['WEB_APP_API_READ_TOKEN'] = 'read-token'
    app.config['WEB_APP_API_WRITE_TOKEN'] = 'write-token'
    app.config['BOT_API_REPLAY_PROTECTION_ENABLED'] = True
    app.config['BOT_API_REPLAY_WINDOW_SECONDS'] = 300
    app.config['BOT_API_NONCE_TTL_SECONDS'] = 600
    app.config['BOT_API_NONCE_CACHE_SIZE'] = 1000
    app.config['ALLOWED_DISCORD_IDS'] = {STAFF}
    db.init_app(app)
    app.register_blueprint(api_bp, url_prefix='/api')
    with app.app_context():
        db.create_all()
        app_module.db_service = DBService()
        api_module.db_service = app_module.db_service
        api_module.sheets_sync = None
        yield app


_nonce = iter(range(1, 10_000))


def _write_headers():
    return {
        'Authorization': 'Bearer write-token',
        'X-Request-Timestamp': str(int(time.time())),
        'X-Request-Nonce': f'consent-{next(_nonce)}',
    }


def _read_headers():
    return {'Authorization': 'Bearer read-token'}


def _create(client, **extra):
    body = {
        'character_name': 'Mara Vex',
        'clan': 'Brujah',
        'age_category': 'Neonate',
        'sect': 'Anarch',
        'requesterDiscordId': STAFF,
        'requesterDiscordName': 'storyteller',
        **extra,
    }
    return client.post('/api/roster/character', headers=_write_headers(), json=body)


def test_contract_lists_the_three_house_rule_levels():
    assert CONSENT_LEVELS == ['Level 1', 'Level 2']
    assert CONSENT_BASELINE['value'] == 'No Consent Required'
    assert 'torpor' in CONSENT_LEVEL_DESCRIPTIONS['Level 1']


def test_create_stores_consent_level_and_get_returns_it(app_ctx):
    client = app_ctx.test_client()
    res = _create(client, consent_level='Level 2')
    assert res.status_code == 201, res.get_json()
    assert DbCharacter.query.filter_by(character_name='Mara Vex').one().consent_level == 'Level 2'

    got = client.get('/api/roster/character/Mara Vex', headers=_read_headers())
    assert got.status_code == 200
    assert got.get_json()['consent_level'] == 'Level 2'


def test_create_without_consent_level_stays_blank(app_ctx):
    client = app_ctx.test_client()
    assert _create(client).status_code == 201
    got = client.get('/api/roster/character/Mara Vex', headers=_read_headers())
    assert got.get_json()['consent_level'] == ''


def test_create_rejects_unknown_consent_level(app_ctx):
    client = app_ctx.test_client()
    res = _create(client, consent_level='Level 3')
    assert res.status_code == 400
    assert DbCharacter.query.count() == 0


def test_patch_updates_and_validates_consent_level(app_ctx):
    client = app_ctx.test_client()
    assert _create(client, consent_level='Level 1').status_code == 201

    bad = client.patch('/api/roster/character/Mara Vex', headers=_write_headers(),
                       json={'consent_level': 'Anything goes', 'requesterDiscordName': 'st'})
    assert bad.status_code == 400

    ok = client.patch('/api/roster/character/Mara Vex', headers=_write_headers(),
                      json={'consent_level': 'Level 2', 'requesterDiscordName': 'st'})
    assert ok.status_code == 200
    assert DbCharacter.query.filter_by(character_name='Mara Vex').one().consent_level == 'Level 2'


def test_no_consent_required_is_the_baseline_not_a_storable_level(app_ctx):
    client = app_ctx.test_client()
    assert _create(client, consent_level='No Consent Required').status_code == 400
    assert _create(client, consent_level='Level 1').status_code == 201
    res = client.patch('/api/roster/character/Mara Vex', headers=_write_headers(),
                       json={'consent_level': 'No Consent Required', 'requesterDiscordName': 'st'})
    assert res.status_code == 400


# ── Staff roster forms ──────────────────────────────────────────────────────


class FakeDb:
    def __init__(self, consent_level=''):
        self.char = Character(character_name='Tulip Miller', consent_level=consent_level)
        self.updates = []
        self.logs = []

    def get_character(self, name):
        return self.char if name == self.char.character_name else None

    def update_character(self, _name, updates):
        self.updates.append(updates)
        for key, value in updates.items():
            setattr(self.char, key, value)

    def stage_audit_row(self, *_args):
        pass

    def log_action(self, **kwargs):
        self.logs.append(kwargs)


def _roster_app(fake):
    app = Flask(__name__)
    app.config['TESTING'] = True
    app.secret_key = 'test-secret'
    app.register_blueprint(roster_bp, url_prefix='/roster')
    roster_module.db_service = fake
    roster_module.sheets_sync = None
    return app


def _edit_form(**overrides):
    form = {
        'player_discord': '', 'player_discord_name': '', 'clan': '', 'age_category': '',
        'sect': '', 'consent_level': '', 'enemy': '', 'notes': '', 'creation_xp': '0',
    }
    form.update(overrides)
    return form


def _staff_client(app):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['staff_user'] = 'Tester'
    return client


def test_roster_edit_sets_consent_level():
    fake = FakeDb()
    res = _staff_client(_roster_app(fake)).post(
        '/roster/Tulip Miller/edit', data=_edit_form(consent_level='Level 1'))
    assert res.status_code == 302
    assert fake.updates == [{'consent_level': 'Level 1'}]


def test_roster_edit_rejects_unknown_consent_level():
    fake = FakeDb(consent_level='Level 1')
    res = _staff_client(_roster_app(fake)).post(
        '/roster/Tulip Miller/edit', data=_edit_form(consent_level='Level 7'))
    assert res.status_code == 302
    assert '/edit' in res.headers['Location']
    assert fake.updates == []
    assert fake.char.consent_level == 'Level 1'


# ── Staff character page ────────────────────────────────────────────────────



@pytest.mark.parametrize('level', CONSENT_LEVELS)
def test_character_page_shows_consent_level_and_its_rule(roster_page_app, level):  # noqa: F811
    db.session.add(DbCharacter(character_name='Mara Vex', active=True, status='active', consent_level=level))
    db.session.commit()
    client = roster_page_app.test_client()
    _staff(client)
    body = client.get('/roster/Mara Vex').get_data(as_text=True)
    assert 'PvP Consent' in body
    assert f'>{level}</span>' in body
    assert CONSENT_LEVEL_DESCRIPTIONS[level].replace("'", '&#39;') in body
    assert 'cannot refuse Level 2' in body
    assert 'Baseline for everyone (No Consent Required)' in body


def test_character_page_flags_missing_consent_level(roster_page_app):  # noqa: F811
    db.session.add(DbCharacter(character_name='Old Timer', active=True, status='active'))
    db.session.commit()
    client = roster_page_app.test_client()
    _staff(client)
    body = client.get('/roster/Old Timer').get_data(as_text=True)
    assert '>Not recorded</span>' in body


# ── Migration a6c2e8f4b1d3 ──────────────────────────────────────────────────

_MIGRATIONS = str(Path(__file__).resolve().parents[1] / 'migrations')
_BEFORE_CONSENT = '5d7e9a1c3b42'
_CONSENT = 'a6c2e8f4b1d3'


def _migration_app(tmp_path):
    flask_app = Flask(__name__)
    flask_app.config.update(
        SQLALCHEMY_DATABASE_URI=f'sqlite:///{tmp_path / "consent.sqlite"}',
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(flask_app)
    Migrate(flask_app, db, directory=_MIGRATIONS)
    return flask_app


def _character_columns():
    with db.engine.connect() as conn:
        return {r[1] for r in conn.execute(text("PRAGMA table_info('characters')"))}


def test_migration_adds_consent_level_to_an_existing_roster(tmp_path):
    flask_app = _migration_app(tmp_path)
    with flask_app.app_context():
        db.create_all()
        with db.engine.begin() as conn:
            conn.execute(text('ALTER TABLE characters DROP COLUMN consent_level'))
            conn.execute(text("INSERT INTO characters (character_name, active) VALUES ('Legacy', 1)"))
        stamp(revision=_BEFORE_CONSENT)

        upgrade(revision=_CONSENT)
        assert 'consent_level' in _character_columns()
        with db.engine.connect() as conn:
            assert conn.execute(text("SELECT consent_level FROM characters")).scalar() == ''

        downgrade(revision=_BEFORE_CONSENT)
        assert 'consent_level' not in _character_columns()


def test_migration_is_a_no_op_when_create_all_already_added_the_column(tmp_path):
    flask_app = _migration_app(tmp_path)
    with flask_app.app_context():
        db.create_all()
        stamp(revision=_BEFORE_CONSENT)
        upgrade(revision=_CONSENT)
        assert 'consent_level' in _character_columns()
