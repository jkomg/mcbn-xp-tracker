"""The atlas (#497, first slice): who can reach it, what the payload may carry,
and that the checked-in GeoJSON is really the reference KML.

Entry-point tests: they go through the routes with real sessions. A player
session is a Discord login that is not on the staff allowlist, matching
test_coteries.py.
"""

import hashlib
import importlib.util
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from flask import Blueprint, Flask
from flask_wtf.csrf import CSRFProtect

from app.auth import is_logged_in, is_staff
from app.blueprints import atlas as atlas_module
from app.blueprints import wiki as wiki_module
from app.db import Coterie, CoterieMember, DbCharacter, WikiPage, db

HERE = Path(__file__).resolve().parent
WEB = HERE.parent
REPO = WEB.parent.parent
KML = REPO / 'docs' / 'reference' / 'maps' / 'mcbn-domains-and-merits.kml'
README = REPO / 'docs' / 'reference' / 'maps' / 'README.md'
GEOJSON = WEB / 'app' / 'atlas_data' / 'mcbn-domains-and-merits.geojson'
ATLAS_JS = WEB / 'app' / 'static' / 'atlas' / 'atlas.js'
KML_NS = {'k': 'http://www.opengis.net/kml/2.2'}

STAFF_ID = '900'
PLAYER_ID = '111'


# ---------------------------------------------------------------------------
# App scaffolding
# ---------------------------------------------------------------------------

def _stub(name, routes):
    bp = Blueprint(name, __name__)
    for rule, endpoint in routes:
        bp.add_url_rule(rule, endpoint, lambda **kw: ('stub', 200))
    return bp


_STUBS = [
    _stub('dashboard', [('/login', 'login'), ('/', 'index'), ('/logout', 'logout'),
                        ('/clear-view-as', 'clear_view_as')]),
    _stub('audit', [('/audit/log', 'log'), ('/audit/errors', 'errors')]),
    _stub('cc_admin', [('/cc/drafts', 'draft_list')]),
    _stub('claims', [('/claims/pending', 'pending')]),
    _stub('spends', [('/spends/pending', 'pending')]),
    _stub('periods', [('/periods/', 'list_periods')]),
    _stub('player', [('/player/', 'my_characters')]),
    _stub('reports', [('/reports/', 'index')]),
    _stub('roster', [('/roster/', 'list_characters'), ('/roster/blanks', 'blanks')]),
    _stub('settings', [('/settings/', 'index')]),
    _stub('coteries', [('/coteries/', 'index')]),
    _stub('local_status', [('/local/status', 'status_page')]),
]


def _app():
    app = Flask(__name__,
                template_folder=str(WEB / 'app' / 'templates'),
                static_folder=str(WEB / 'app' / 'static'))
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
                      SQLALCHEMY_TRACK_MODIFICATIONS=False, SECRET_KEY='test',
                      WTF_CSRF_ENABLED=False, ALLOWED_DISCORD_IDS={STAFF_ID})
    db.init_app(app)
    CSRFProtect().init_app(app)
    app.register_blueprint(atlas_module.bp)
    app.register_blueprint(wiki_module.bp, url_prefix='/wiki')
    for bp in _STUBS:
        app.register_blueprint(bp)

    @app.context_processor
    def _auth():
        return {'is_staff': is_staff(), 'is_logged_in': is_logged_in(),
                'current_discord_name': '', 'view_as': None}

    with app.app_context():
        db.create_all()
    return app


def _client(app, discord_id=None):
    client = app.test_client()
    if discord_id is not None:
        with client.session_transaction() as sess:
            sess['discord_id'] = discord_id
            if discord_id == STAFF_ID:
                sess['authenticated'] = True
                sess['staff_user'] = 'Staff Tester'
    return client


def _coterie(app, name, *, status='active', page_status='active', page=True,
             description='', slug=None, notes=None):
    with app.app_context():
        slug = slug or name.lower().replace(' ', '-')
        c = Coterie(name=name, slug=slug, status=status, description=description,
                    discord_channel_id='123456789012345678', creation_notes=notes,
                    chasse=3, lien=2, portillon=1)
        db.session.add(c)
        db.session.flush()
        char = DbCharacter(character_name=f'{name} Member', player_discord='424242',
                           active=True, status='active')
        db.session.add(char)
        db.session.flush()
        db.session.add(CoterieMember(coterie_id=c.id, roster_character_id=char.id,
                                     free_dots_remaining=2, role='leader'))
        if page:
            db.session.add(WikiPage(slug=f'coteries-{slug}', title=name,
                                    category='coteries', status=page_status,
                                    summary=f'About {name}'))
        db.session.commit()


# ---------------------------------------------------------------------------
# Access: logged-in players only, enforced on the page and the data
# ---------------------------------------------------------------------------

def test_logged_out_visitor_is_redirected_from_the_page():
    app = _app()
    resp = _client(app).get('/atlas/')
    assert resp.status_code == 302
    assert '/login' in resp.headers['Location']


def test_logged_out_visitor_gets_no_data():
    app = _app()
    _coterie(app, 'The Night Choir')
    resp = _client(app).get('/atlas/data.json')
    assert resp.status_code == 401
    body = resp.get_data(as_text=True)
    assert 'features' not in body
    assert 'Night Choir' not in body
    assert 'Downtown' not in body


def test_logged_in_player_gets_the_page():
    app = _app()
    resp = _client(app, PLAYER_ID).get('/atlas/')
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'id="atlas-map"' in html
    assert '/static/vendor/leaflet/leaflet.js' in html     # vendored, not a CDN
    assert 'unpkg.com' not in html
    assert resp.headers['Cache-Control'] == 'private, no-store'


def test_logged_in_player_gets_the_data():
    app = _app()
    client = _client(app, PLAYER_ID)
    with client.session_transaction() as sess:
        assert 'authenticated' not in sess         # a genuine non-staff session
    resp = client.get('/atlas/data.json')
    assert resp.status_code == 200
    assert resp.headers['Cache-Control'] == 'private, no-store'
    assert resp.is_json
    data = resp.get_json()
    layers = [f['properties']['layer'] for f in data['geojson']['features']]
    assert {k: layers.count(k) for k in set(layers)} == {'domains': 9, 'sewers': 6, 'merits': 44}


def test_staff_session_also_gets_the_data():
    app = _app()
    assert _client(app, STAFF_ID).get('/atlas/data.json').status_code == 200


def test_staff_session_also_gets_the_page():
    app = _app()
    resp = _client(app, STAFF_ID).get('/atlas/')
    assert resp.status_code == 200
    assert 'id="atlas-map"' in resp.get_data(as_text=True)


def test_client_only_links_coteries_to_wiki_paths():
    js = (Path(__file__).resolve().parents[1] / 'app' / 'static' / 'atlas' / 'atlas.js').read_text()
    assert 'if (sameOriginPath(c.wiki_url))' in js
    assert "url.charAt(1) === '/'" in js                       # no //host
    assert 'origin === window.location.origin' in js           # same site only


# ---------------------------------------------------------------------------
# Basemap key: page config only, never the data, never a logged-out visitor
# ---------------------------------------------------------------------------

FAKE_KEY = 'fake-key-for-tests-0123'


def _keyed_app(key=FAKE_KEY):
    app = _app()
    app.config['CARTO_BASEMAP_KEY'] = key
    return app


def test_page_carries_the_keyed_tile_template_when_a_key_is_set():
    app = _keyed_app()
    html = _client(app, PLAYER_ID).get('/atlas/').get_data(as_text=True)
    assert ('data-tile-url="https://basemaps.cartocdn.com/rastertiles/dark_all/'
            '{z}/{x}/{y}.png?key=' + FAKE_KEY + '"') in html
    assert 'Street map unavailable' not in html
    assert '{s}' not in html


@pytest.mark.parametrize('key', [None, '', '   '])
def test_page_has_no_tile_url_and_shows_a_note_without_a_key(key):
    app = _keyed_app(key)
    html = _client(app, PLAYER_ID).get('/atlas/').get_data(as_text=True)
    assert 'data-tile-url' not in html
    assert 'cartocdn' not in html
    assert 'Street map unavailable' in html


def test_data_endpoint_never_contains_the_key():
    app = _keyed_app()
    _coterie(app, 'The Night Choir')
    resp = _client(app, PLAYER_ID).get('/atlas/data.json')
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert FAKE_KEY not in body
    assert 'cartocdn' not in body
    assert 'key=' not in body


def test_logged_out_visitor_never_sees_the_key():
    app = _keyed_app()
    client = _client(app)
    for path in ('/atlas/', '/atlas/data.json'):
        resp = client.get(path, follow_redirects=True)
        assert FAKE_KEY not in resp.get_data(as_text=True)
        assert FAKE_KEY not in str(resp.headers)


def test_client_adds_no_tile_layer_without_a_tile_url():
    code = ATLAS_JS.read_text(encoding='utf-8')
    assert 'cartocdn' not in code          # the URL is the server's to supply
    assert "getAttribute('data-tile-url')" in code
    assert re.search(r'if \(tileUrl\)\s*\{\s*var tileLayer = L\.tileLayer\(tileUrl', code)


# ---------------------------------------------------------------------------
# Payload: no private fields
# ---------------------------------------------------------------------------

def test_payload_has_no_private_fields():
    app = _app()
    _coterie(app, 'The Night Choir', description='SECRET-DESCRIPTION-MARKER',
             notes='SECRET-STAFF-NOTE')
    resp = _client(app, PLAYER_ID).get('/atlas/data.json')
    body = resp.get_data(as_text=True)
    data = resp.get_json()

    assert set(data) == {'layers', 'geojson', 'coteries', 'provenance'}
    assert set(data['provenance']) == set(atlas_module.PROVENANCE_FIELDS)
    for feature in data['geojson']['features']:
        assert set(feature['properties']) <= set(atlas_module.FEATURE_FIELDS)
        assert 'folder' not in feature['properties']

    (entry,) = data['coteries']
    assert set(entry) == {'name', 'summary', 'wiki_url'}
    assert entry['name'] == 'The Night Choir'
    assert entry['wiki_url'] == '/wiki/coteries-the-night-choir'
    for secret in ('SECRET-DESCRIPTION-MARKER', 'SECRET-STAFF-NOTE', '123456789012345678',
                   'Night Choir Member', '424242', 'chasse', 'portillon', 'discord'):
        assert secret not in body


def test_only_publicly_visible_coteries_are_listed():
    app = _app()
    _coterie(app, 'Visible Court')
    _coterie(app, 'No Page Yet', page=False)
    _coterie(app, 'Still Forming', status='pending')
    _coterie(app, 'Drafted Court', page_status='draft')
    _coterie(app, 'Archived Court', page_status='archived')
    _coterie(app, 'Upcoming Court', page_status='upcoming')
    data = _client(app, PLAYER_ID).get('/atlas/data.json').get_json()
    assert [c['name'] for c in data['coteries']] == ['Upcoming Court', 'Visible Court']


def test_coterie_without_a_structured_location_gets_no_coordinates():
    app = _app()
    # Names that read like places must not be geocoded from free text.
    _coterie(app, 'The Downtown Set', description='Meets at Lower Broadway, Downtown.')
    data = _client(app, PLAYER_ID).get('/atlas/data.json').get_json()
    (entry,) = data['coteries']
    assert not {'geometry', 'coordinates', 'lat', 'lng', 'lon', 'latitude',
                'longitude', 'domain'} & set(entry)
    features = data['geojson']['features']
    assert len(features) == 59                                  # same as with no coteries
    assert all(f['properties']['layer'] != 'coteries' for f in features)
    assert 'The Downtown Set' not in json.dumps(features)
    layer = next(x for x in data['layers'] if x['id'] == 'coteries')
    assert layer['kind'] == 'list'


# ---------------------------------------------------------------------------
# Escaping: KML text is data, never markup
# ---------------------------------------------------------------------------

def test_client_never_writes_server_text_as_html():
    src = ATLAS_JS.read_text(encoding='utf-8')
    code = re.sub(r'/\*.*?\*/', '', src, flags=re.S)
    code = re.sub(r'(?m)^\s*//.*$', '', code)
    for sink in ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'document.write',
                 'bindPopup', 'setContent', 'DOMParser', 'createContextualFragment',
                 'eval(', 'new Function'):
        assert sink not in code, f'atlas.js uses {sink}'
    # Leaflet treats a string tooltip as HTML; the node helper is the only way in.
    assert 'bindTooltip(tooltipNode(' in code
    assert not re.search(r'bindTooltip\(\s*[\'"`f]', code)


def test_hostile_text_is_served_as_inert_json(monkeypatch):
    payload = '<img src=x onerror=alert(1)><script>alert(2)</script>'
    source = json.loads(json.dumps(atlas_module._source()))
    source['features'][0]['properties']['name'] = payload
    source['features'][0]['properties']['description'] = payload
    monkeypatch.setattr(atlas_module, '_source', lambda: source)
    app = _app()
    _coterie(app, payload, slug='hostile')
    client = _client(app, PLAYER_ID)

    resp = client.get('/atlas/data.json')
    assert resp.mimetype == 'application/json'                  # never rendered as a page
    assert resp.headers['X-Content-Type-Options'] == 'nosniff'
    data = resp.get_json()
    assert data['geojson']['features'][0]['properties']['name'] == payload   # carried as data
    assert data['coteries'][0]['name'] == payload

    page = client.get('/atlas/').get_data(as_text=True)         # and never inlined in the page
    assert 'onerror' not in page
    assert '<script>alert' not in page


# ---------------------------------------------------------------------------
# Seed data: the GeoJSON is the KML
# ---------------------------------------------------------------------------

def _kml_placemarks():
    root = ET.parse(KML).getroot()
    out = {}
    for folder in root.find('k:Document', KML_NS).findall('k:Folder', KML_NS):
        name = folder.findtext('k:name', namespaces=KML_NS)
        out[name] = folder.findall('k:Placemark', KML_NS)
    return out


def _kml_geom(pm):
    for tag, kind in (('Polygon', 'Polygon'), ('LineString', 'LineString'), ('Point', 'Point')):
        node = pm.find(f'.//k:{tag}', KML_NS)
        if node is not None:
            text = ' '.join(c.text for c in node.iter('{%s}coordinates' % KML_NS['k']))
            pairs = [[float(n) for n in t.split(',')[:2]] for t in text.split()]
            return kind, pairs
    raise AssertionError('no geometry')


def _flatten(coords):
    if coords and isinstance(coords[0], (int, float)):
        return [coords]
    out = []
    for c in coords:
        out.extend(_flatten(c))
    return out


FOLDER_TO_LAYER = {'Domains': 'domains', 'The Sewers': 'sewers', 'Domain Merits': 'merits'}


def test_geojson_matches_kml_counts_and_names_per_folder():
    kml = _kml_placemarks()
    assert {k: len(v) for k, v in kml.items()} == {'Domains': 9, 'The Sewers': 6, 'Domain Merits': 44}
    features = json.loads(GEOJSON.read_text(encoding='utf-8'))['features']
    for folder, layer in FOLDER_TO_LAYER.items():
        in_layer = [f for f in features if f['properties']['layer'] == layer]
        assert [f['properties']['name'] for f in in_layer] == \
               [pm.findtext('k:name', namespaces=KML_NS).strip() for pm in kml[folder]]
        assert {f['properties']['folder'] for f in in_layer} == {folder}
    assert len(features) == 59
    assert len({f['id'] for f in features}) == 59


def test_geojson_matches_kml_geometry_and_descriptions():
    kml = _kml_placemarks()
    features = json.loads(GEOJSON.read_text(encoding='utf-8'))['features']
    by_layer = {}
    for f in features:
        by_layer.setdefault(f['properties']['layer'], []).append(f)
    kinds = []
    for folder, layer in FOLDER_TO_LAYER.items():
        for pm, feature in zip(kml[folder], by_layer[layer]):
            kind, pairs = _kml_geom(pm)
            kinds.append(kind)
            assert feature['geometry']['type'] == kind
            assert _flatten(feature['geometry']['coordinates']) == pairs
            assert feature['properties']['description'] == \
                   (pm.findtext('k:description', namespaces=KML_NS) or '').strip()
    assert (kinds.count('Polygon'), kinds.count('Point'), kinds.count('LineString')) == (9, 47, 3)


def test_geojson_records_provenance_matching_the_kml_and_readme():
    prov = json.loads(GEOJSON.read_text(encoding='utf-8'))['provenance']
    digest = hashlib.sha256(KML.read_bytes()).hexdigest()
    assert prov['source_sha256'] == digest
    assert digest in README.read_text(encoding='utf-8')
    assert prov['source_file'] == KML.relative_to(REPO).as_posix()
    assert prov['source_title'] == 'Music City by Night: Domains and Merits'


def test_geojson_is_what_the_build_script_produces():
    spec = importlib.util.spec_from_file_location('build_atlas_geojson',
                                                  WEB / 'scripts' / 'build_atlas_geojson.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.render(module.convert(KML)) == GEOJSON.read_text(encoding='utf-8'), \
        'Stale GeoJSON: run `python scripts/build_atlas_geojson.py` from apps/web'
