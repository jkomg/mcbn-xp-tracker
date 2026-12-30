"""A Starting XP loresheet dot is named on the player's sheet pages (#625).

The creator stores the purchase as ``{loresheet_id, dot}`` with no name, and the sheet
page printed ``ls.get('name', '?')``, so the row read "?". It now reads
``"<Loresheet>: <Dot>"`` from the catalogue, like a Freebies merit of the same dot.
The catalogue is a file written per test, as in test_cc_loresheet_clan_check.py.
"""

import json
import os
from datetime import datetime, timezone

import pytest
from flask import Blueprint, Flask
from flask_wtf.csrf import CSRFProtect

import app as app_module
import app.blueprints.cc_admin as cc_admin_module
from app.blueprints import player as player_module
from app.cc_loresheet_effects import purchase_label
from app.db import CharacterDraft, DbCharacter, db
from app.db_service import DBService

_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')
_STATIC_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'static')

RELICS = {
    'id': 'relics-of-the-veil', 'name': 'Relics of the Veil', 'source': 'trails-of-ash-and-bone',
    'clanRestriction': None,
    'dots': [{'dot': n, 'name': name, 'clanRestriction': None, 'effects': []}
             for n, name in ((1, 'Torn Shroud'), (4, 'The Nails of Dismus'))],
}


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    path = tmp_path / 'loresheet-catalog.json'
    path.write_text(json.dumps([RELICS]), encoding='utf-8')
    monkeypatch.setattr(cc_admin_module, '_CATALOG_JSON', str(path))
    cc_admin_module._read_loresheet_catalog.cache_clear()
    yield path
    cc_admin_module._read_loresheet_catalog.cache_clear()


def _pages(purchases):
    app = Flask(__name__, template_folder=_TEMPLATES_DIR, static_folder=_STATIC_DIR)
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
                      SQLALCHEMY_TRACK_MODIFICATIONS=False, SECRET_KEY='test',
                      ALLOWED_DISCORD_IDS=set(), WTF_CSRF_ENABLED=False,
                      CHARACTER_CREATION_MODE='everyone')
    db.init_app(app)
    CSRFProtect().init_app(app)
    app_module.db_service = DBService(sheets_client=None)
    player_module.db_service = DBService(sheets_client=None)
    cc_admin_module.db_service = DBService(sheets_client=None)
    fake_dashboard = Blueprint('dashboard', __name__)
    fake_dashboard.add_url_rule('/login', 'login', lambda: ('login', 200))
    app.register_blueprint(player_module.bp, url_prefix='/player')
    app.register_blueprint(cc_admin_module.bp)
    app.register_blueprint(fake_dashboard)
    with app.app_context():
        db.create_all()
        char = DbCharacter(character_name='Alice', player_discord='111', active=True, status='active')
        db.session.add(char)
        db.session.commit()
        db.session.add(CharacterDraft(
            player_discord_id='111', character_name='Alice', status='approved',
            roster_character_id=char.id, character_data=json.dumps({'loresheet_purchases': purchases}),
            approved_at=datetime.now(timezone.utc)))
        db.session.commit()
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['discord_id'] = '111'
        sess['discord_name'] = 'alice-player'
    bodies = []
    for url in ('/player/Alice', '/player/Alice/sheet'):
        res = client.get(url)
        assert res.status_code == 200, url
        bodies.append(res.get_data(as_text=True))
    return bodies


def test_a_starting_xp_loresheet_dot_is_named_on_the_sheet_pages(catalog):
    for body in _pages([{'loresheet_id': 'relics-of-the-veil', 'dot': 4}]):
        assert 'Relics of the Veil: The Nails of Dismus' in body
        assert '>?<' not in body


def test_a_named_entry_keeps_its_name_on_the_sheet_pages(catalog):
    imported = {'loresheet_id': 'relics-of-the-veil', 'name': 'Relics of the Veil', 'dot': 1}
    for body in _pages([imported]):
        assert 'Relics of the Veil' in body
        assert 'Torn Shroud' not in body


def test_purchase_label_falls_back_without_the_catalogue_naming_the_dot(catalog):
    assert purchase_label({'loresheet_id': 'relics-of-the-veil', 'dot': 4}) == \
        'Relics of the Veil: The Nails of Dismus'
    assert purchase_label({'loresheet_id': 'relics-of-the-veil', 'dot': 3}) == 'Relics of the Veil'
    assert purchase_label({'loresheet_id': 'not-in-catalogue', 'dot': 1}) == 'not-in-catalogue'
    assert purchase_label({'dot': 1}) == '?'
    assert purchase_label('junk') == '?'


def test_a_hostile_loresheet_id_is_escaped_on_the_sheet_pages(catalog):
    for body in _pages([{'loresheet_id': '<script>alert(1)</script>', 'dot': 1}]):
        assert '<script>alert(1)</script>' not in body
        assert '&lt;script&gt;alert(1)&lt;/script&gt;' in body
