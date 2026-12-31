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
import shutil
import subprocess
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
BORDERS = REPO / 'docs' / 'reference' / 'maps' / 'mcbn-domain-borders.geojson'
BUILD_SCRIPT = WEB / 'scripts' / 'build_atlas_geojson.py'
GEOJSON = WEB / 'app' / 'atlas_data' / 'mcbn-domains-and-merits.geojson'
ATLAS_JS = WEB / 'app' / 'static' / 'atlas' / 'atlas.js'
KML_NS = {'k': 'http://www.opengis.net/kml/2.2'}

ORIGINAL_KML_SHA256 = '1691631ccd72958e1fb03f90f351e366957677d90ffbaff0afef6bf1b7bb9511'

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
    assert '/static/vendor/maplibre-gl/maplibre-gl.js' in html      # vendored, not a CDN
    assert '/static/vendor/maplibre-gl/maplibre-gl.css' in html
    assert 'unpkg.com' not in html
    assert 'leaflet' not in html.lower()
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
# Basemap: OpenFreeMap, keyless. The page names the tile host; nothing else is
# configured, vendored files are served from this site, and both failure
# states have a notice on the page.
# ---------------------------------------------------------------------------

def _page(client=None):
    resp = (client or _client(_app(), PLAYER_ID)).get('/atlas/')
    assert resp.status_code == 200
    return resp.get_data(as_text=True)


def test_page_names_the_openfreemap_tile_source_and_needs_no_key():
    html = _page()
    assert 'data-tiles-url="https://tiles.openfreemap.org/planet"' in html
    assert atlas_module.TILES_URL == 'https://tiles.openfreemap.org/planet'
    assert 'key=' not in html


def test_carto_basemap_is_gone():
    app = _app()
    assert 'CARTO_BASEMAP_KEY' not in app.config
    app.config['CARTO_BASEMAP_KEY'] = 'ignored-leftover'          # a stale env var must do nothing
    client = _client(app, PLAYER_ID)
    for body in (client.get('/atlas/').get_data(as_text=True),
                 client.get('/atlas/data.json').get_data(as_text=True),
                 ATLAS_JS.read_text(encoding='utf-8')):
        assert 'cartocdn' not in body.lower()
        assert 'ignored-leftover' not in body
    assert not hasattr(atlas_module, '_tile_url')
    assert 'CARTO_BASEMAP_KEY' not in (WEB / 'config.py').read_text(encoding='utf-8')


def test_page_has_both_failure_notices_and_they_start_hidden():
    html = _page()
    tiles = re.search(r'<div id="atlas-tiles-warning" class="([^"]*)"[^>]*>(.*?)</div>', html, re.S)
    nomap = re.search(r'<div id="atlas-nomap-warning" class="([^"]*)"[^>]*>(.*?)</div>', html, re.S)
    assert tiles and nomap
    assert 'd-none' in tiles.group(1) and 'd-none' in nomap.group(1)
    assert 'street map could not be loaded' in tiles.group(2)
    assert 'domains, merits and the list still work' in tiles.group(2)
    assert 'no WebGL' in nomap.group(2)
    assert 'list below still work' in nomap.group(2)
    assert 'id="atlas-list"' in html                              # the keyboard list is in the page itself


def test_page_has_the_search_chips_and_card_the_script_drives():
    html = _page()
    for marker in ('id="atlas-search"', 'id="atlas-chips"', 'id="atlas-results"',
                   'id="atlas-detail"', 'id="atlas-layers"', 'id="atlas-legend"'):
        assert marker in html


@pytest.mark.parametrize('path', [
    'vendor/maplibre-gl/maplibre-gl.js',
    'vendor/maplibre-gl/maplibre-gl.css',
    'vendor/maplibre-gl/LICENSE',
    'vendor/bootstrap-icons/LICENSE',
    'vendor/noto-sans-glyphs/LICENSE',
    'vendor/noto-sans-glyphs/Noto Sans Regular/0-255.pbf',
    'vendor/noto-sans-glyphs/Noto Sans Bold/0-255.pbf',
    'atlas/atlas.js',
    'atlas/atlas.css',
])
def test_vendored_assets_are_served_from_this_site(path):
    app = _app()
    resp = _client(app, PLAYER_ID).get('/static/' + path)
    assert resp.status_code == 200, path
    assert len(resp.get_data()) > 500
    resp.close()


def test_page_links_resolve_to_served_files():
    app = _app()
    client = _client(app, PLAYER_ID)
    html = client.get('/atlas/').get_data(as_text=True)
    for url in re.findall(r'(?:src|href)="(/static/[^"]+)"', html):
        resp = client.get(url)
        assert resp.status_code == 200, url
        resp.close()
    glyphs = re.search(r'data-glyphs-url="([^"]+)"', html).group(1)
    assert glyphs.endswith('/') and glyphs.startswith('/static/')
    # The style asks for glyphs as <fontstack>/<range>.pbf under that base.
    for stack in ('Noto Sans Regular', 'Noto Sans Bold'):
        resp = client.get(f'{glyphs}{stack}/0-255.pbf')
        assert resp.status_code == 200, stack
        resp.close()
    icons = re.search(r'data-icons-url="([^"]+)"', html).group(1)
    resp = client.get(icons + 'star-fill.svg')
    assert resp.status_code == 200
    assert b'<svg' in resp.get_data()


def test_vendored_maplibre_matches_the_pinned_version():
    vendor = WEB / 'app' / 'static' / 'vendor'
    readme = (vendor / 'README.md').read_text(encoding='utf-8')
    version = re.search(r'\| 5\.\d+\.\d+ \(npm `maplibre-gl`\)', readme)
    assert version, 'record the MapLibre version in app/static/vendor/README.md'
    pinned = re.search(r'\d+\.\d+\.\d+', version.group(0)).group(0)
    js = (vendor / 'maplibre-gl' / 'maplibre-gl.js').read_text(encoding='utf-8')
    assert f'maplibre-gl-js/blob/v{pinned}/LICENSE' in js
    assert 'sourceMappingURL' not in js[-200:]                    # no 404 for a map we do not ship
    assert '3-Clause BSD' in js[:300]
    assert 'Redistribution and use in source and binary forms' in (
        vendor / 'maplibre-gl' / 'LICENSE').read_text(encoding='utf-8')
    assert 'MIT License' in (vendor / 'bootstrap-icons' / 'LICENSE').read_text(encoding='utf-8')
    assert 'SIL OPEN FONT LICENSE' in (vendor / 'noto-sans-glyphs' / 'LICENSE').read_text(encoding='utf-8').upper()
    assert not (vendor / 'leaflet').exists()


def _js_icon_map():
    block = re.search(r'var MERIT_ICONS = \{(.*?)\};', ATLAS_JS.read_text(encoding='utf-8'), re.S).group(1)
    return dict(re.findall(r"'([^']+)':\s*'([^']+)'", block))


def test_every_merit_type_has_a_vendored_icon_and_none_is_a_cdn_font():
    icons = _js_icon_map()
    merit_types = set()
    for f in json.loads(GEOJSON.read_text(encoding='utf-8'))['features']:
        if f['properties']['layer'] == 'merits':
            merit_types.add(re.search(r'^Merit: (.+?) (•+)', f['properties']['description'], re.M).group(1))
    assert merit_types and merit_types <= set(icons), merit_types - set(icons)
    vendored = {p.stem for p in (WEB / 'app' / 'static' / 'vendor' / 'bootstrap-icons').glob('*.svg')}
    assert set(icons.values()) | {'geo-alt-fill'} == vendored     # the fallback pin, and nothing unused


def test_client_reads_its_hosts_from_the_page_not_from_code():
    code = ATLAS_JS.read_text(encoding='utf-8')
    assert "getAttribute('data-tiles-url')" in code
    assert 'tiles.openfreemap.org' not in code
    assert 'http://' not in code
    # The only absolute URLs in the script are the attribution links.
    hosts = set(re.findall(r'https://([^/"\']+)', code))
    assert hosts == {'openfreemap.org', 'www.openmaptiles.org', 'www.openstreetmap.org'}, hosts


def test_attribution_names_openfreemap_openmaptiles_and_openstreetmap_and_is_not_collapsed():
    code = ATLAS_JS.read_text(encoding='utf-8')
    for name in ('OpenFreeMap', 'OpenMapTiles', 'OpenStreetMap'):
        assert name in code
    # Our own always-open line, with safe links; MapLibre's control (collapsible,
    # HTML strings, and a second copy from the TileJSON) is off.
    assert 'attributionControl: false' in code
    assert 'AttributionControl' not in code and 'customAttribution' not in code
    assert "rel: 'noopener noreferrer'" in code


def test_tile_and_webgl_failures_are_handled_in_the_client():
    code = ATLAS_JS.read_text(encoding='utf-8')
    # No WebGL, or no library: no map, a notice, and the list still renders.
    assert "typeof maplibregl === 'undefined' || !webglAvailable()" in code
    assert "els.nomapWarning.classList.remove('d-none')" in code
    assert "root.classList.add('no-map')" in code
    # A failing tile host only raises the notice; it never removes the GeoJSON layers.
    assert "e.sourceId !== 'o'" in code
    assert 'e.tile && (status === 404 || status === 204)' in code   # only an empty tile is ignored
    assert 'showTilesWarning(true)' in code
    assert "glyphs: absolute(cfg.glyphsUrl)" in code             # labels do not need the tile host


# ---------------------------------------------------------------------------
# Content-Security-Policy. The app sets none today, so nothing blocks MapLibre
# (a blob: worker, data:/blob: images, tile and font fetches). If a policy is
# ever added to the atlas, these are the directives it must grant, narrowly.
# ---------------------------------------------------------------------------

def _csp_sources(csp, directive):
    parts = {}
    for chunk in csp.split(';'):
        tokens = chunk.split()
        if tokens:
            parts[tokens[0]] = tokens[1:]
    return set(parts.get(directive) or parts.get('default-src') or [])


def test_atlas_responses_either_set_no_csp_or_allow_what_maplibre_needs():
    app = _app()
    client = _client(app, PLAYER_ID)
    for path in ('/atlas/', '/atlas/data.json'):
        resp = client.get(path)
        csp = resp.headers.get('Content-Security-Policy')
        if csp is None:
            continue
        if path == '/atlas/':
            assert "'self'" in _csp_sources(csp, 'script-src')
            assert 'blob:' in _csp_sources(csp, 'worker-src') or 'blob:' in _csp_sources(csp, 'script-src')
            assert {'data:', 'blob:'} <= _csp_sources(csp, 'img-src')
            assert 'https://tiles.openfreemap.org' in _csp_sources(csp, 'connect-src')
            for directive in ('script-src', 'img-src', 'connect-src', 'worker-src'):
                assert '*' not in _csp_sources(csp, directive)          # narrowest: no wildcard
                assert 'https:' not in _csp_sources(csp, directive)


# ---------------------------------------------------------------------------
# Behaviour in a DOM (jsdom, with MapLibre faked): focus, filters, notices.
# tests/atlas_dom/harness.mjs runs the real template and the real atlas.js.
# ---------------------------------------------------------------------------

HARNESS = HERE / 'atlas_dom' / 'harness.mjs'
JSDOM_DIR = REPO / 'apps' / 'character-app' / 'node_modules' / 'jsdom'


@pytest.fixture(scope='module')
def dom_results(tmp_path_factory):
    node = shutil.which('node')
    if not node or not JSDOM_DIR.exists():
        # Same rule as the loresheet catalogue: CI sets this and must not skip.
        import os
        message = 'needs node and jsdom (npm ci in apps/character-app)'
        if os.environ.get('REQUIRE_LORESHEET_CATALOG') == '1':
            pytest.fail(message)
        pytest.skip(message)
    app = _app()
    client = _client(app, PLAYER_ID)
    out = tmp_path_factory.mktemp('atlas_dom')
    (out / 'page.html').write_text(client.get('/atlas/').get_data(as_text=True), encoding='utf-8')
    (out / 'data.json').write_text(client.get('/atlas/data.json').get_data(as_text=True), encoding='utf-8')
    proc = subprocess.run([node, str(HARNESS), str(out / 'page.html'), str(ATLAS_JS), str(out / 'data.json')],
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    return {r['name']: r for r in json.loads(proc.stdout)}


DOM_SCENARIOS = [
    'focus_moves_to_the_card_after_a_list_pick',
    'closing_returns_focus_to_the_list_item',
    'escape_returns_focus_to_the_list_item',
    'a_search_pick_focuses_the_card_and_closing_returns_to_search',
    'a_map_click_pick_returns_focus_to_the_canvas_when_closed_by_button',
    'a_map_click_pick_returns_focus_to_the_canvas_when_closed_by_escape',
    'a_search_pick_outside_the_active_chip_widens_the_filter',
    'the_selection_ring_never_draws_on_a_hidden_pin',
    'a_missing_tilejson_shows_the_outage_notice',
    'an_empty_tile_404_does_not_show_the_notice',
    'a_failing_tile_request_shows_the_notice_and_a_later_tile_clears_it',
    'errors_from_other_sources_do_not_show_the_tile_notice',
    'attribution_is_visible_and_its_links_are_safe',
    'without_webgl_there_is_a_notice_no_map_and_a_working_list',
]


def test_every_dom_scenario_ran(dom_results):
    assert set(dom_results) == set(DOM_SCENARIOS)


@pytest.mark.parametrize('name', DOM_SCENARIOS)
def test_atlas_dom_scenario(dom_results, name):
    result = dom_results[name]
    assert result['ok'], result.get('error')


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
                 'setHTML', 'setDOMContent', 'bindPopup', 'bindTooltip', 'setContent',
                 'DOMParser', 'createContextualFragment', 'eval(', 'new Function'):
        assert sink not in code, f'atlas.js uses {sink}'
    # A hover tip takes text, not markup; the card and list are built with textContent.
    assert '.setText(r.name)' in code
    assert re.search(r"if \(k === 'text'\) node\.textContent = props\[k\]", code)
    # No HTML string reaches MapLibre at all: the attribution is built from nodes.
    assert 'customAttribution' not in code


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
    """Everything but the nine domain outlines is the KML's, unchanged (#639)."""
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
            if layer != 'domains':             # the borders file draws the domains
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


def test_kml_is_still_the_original_file_byte_for_byte():
    # The reference KML is never edited: the redrawn borders live in their own file (#639).
    assert hashlib.sha256(KML.read_bytes()).hexdigest() == ORIGINAL_KML_SHA256
    assert f'Original SHA-256: `{ORIGINAL_KML_SHA256}`' in README.read_text(encoding='utf-8')


def test_geojson_records_the_borders_source_licence_and_checksum():
    prov = json.loads(GEOJSON.read_text(encoding='utf-8'))['provenance']
    digest = hashlib.sha256(BORDERS.read_bytes()).hexdigest()
    assert prov['borders_sha256'] == digest
    assert prov['borders_file'] == BORDERS.relative_to(REPO).as_posix()
    assert digest in README.read_text(encoding='utf-8')
    # The lines follow OpenStreetMap roads, rivers and the county line (ODbL).
    for text in (prov['borders_license'], README.read_text(encoding='utf-8')):
        assert 'OpenStreetMap' in text and 'ODbL' in text
    assert 'openstreetmap.org/copyright' in prov['borders_license']
    assert 10 <= prov['borders_simplify_tolerance_m'] <= 15
    assert prov['borders_vertices'] < prov['borders_source_vertices'] / 2


def test_the_page_shows_the_openstreetmap_licence_for_the_borders_next_to_the_map():
    app = _app()
    data = _client(app, PLAYER_ID).get('/atlas/data.json').get_json()
    assert 'OpenStreetMap contributors' in data['provenance']['borders_license']
    assert 'ODbL' in data['provenance']['borders_license']
    assert 'borders_sha256' not in data['provenance']            # only the licence line is public
    code = ATLAS_JS.read_text(encoding='utf-8')
    assert 'data.provenance.borders_license' in code
    # ...and the always-visible map credit still names OpenStreetMap and links its copyright page.
    assert "{ text: 'OpenStreetMap', href: 'https://www.openstreetmap.org/copyright' }" in code


def test_only_the_domain_geometry_differs_from_a_plain_kml_conversion():
    module = _build_module()
    plain = module.convert_kml(KML)['features']
    built = json.loads(GEOJSON.read_text(encoding='utf-8'))['features']
    assert [f['id'] for f in built] == [f['id'] for f in plain]
    for old, new in zip(plain, built):
        assert new['properties'] == old['properties']             # names, descriptions, styles, ids
        if old['properties']['layer'] == 'domains':
            assert new['geometry'] != old['geometry']
        else:
            assert new['geometry'] == old['geometry']             # merits and sewers untouched


def _build_module():
    spec = importlib.util.spec_from_file_location('build_atlas_geojson', BUILD_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_geojson_is_what_the_build_script_produces():
    module = _build_module()
    assert module.render(module.convert(KML, BORDERS)) == GEOJSON.read_text(encoding='utf-8'), \
        'Stale GeoJSON: run `python scripts/build_atlas_geojson.py` from apps/web'


def test_a_rebuild_cannot_bring_the_old_kml_polygons_back():
    module = _build_module()
    built = {f['properties']['name']: f['geometry']
             for f in module.convert(KML, BORDERS)['features'] if f['properties']['layer'] == 'domains'}
    old = {f['properties']['name']: f['geometry']
           for f in module.convert_kml(KML)['features'] if f['properties']['layer'] == 'domains'}
    assert set(built) == set(old) and len(built) == 9
    assert all(built[name] != old[name] for name in built)
    assert module.DEFAULT_BORDERS == BORDERS                  # the script reads the checked-in file by default
