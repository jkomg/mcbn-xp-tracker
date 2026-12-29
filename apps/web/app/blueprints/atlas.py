"""The MCbN atlas: a read-only, layered map of domains and coteries (#497).

First slice: logged-in players only. The page draws it with MapLibre GL over
OpenFreeMap tiles (#627); this module only serves the page and the data.
Geometry and descriptions come from the checked-in GeoJSON (regenerated from the reference KML by
scripts/build_atlas_geojson.py). Coteries come from the existing coterie
records, are shown only when they already have a public Chronicle Wiki page,
and carry no geometry, because no record ties a coterie to a place.

Nothing here writes to the database, and the JSON is built from explicit field
allowlists so a field added to a model or to the GeoJSON later cannot reach the
browser by accident.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from flask import Blueprint, jsonify, render_template, url_for

from app.auth import is_logged_in, require_login
from app.blueprints.wiki import WIKI_PUBLIC_STATUSES
from app.db import Coterie, WikiPage

bp = Blueprint('atlas', __name__)

GEOJSON_PATH = Path(__file__).resolve().parents[1] / 'atlas_data' / 'mcbn-domains-and-merits.geojson'

# What a browser may receive. Anything else in the source is dropped.
FEATURE_FIELDS = ('id', 'layer', 'name', 'description', 'style')
PROVENANCE_FIELDS = ('source_file', 'source_title', 'source_sha256')

LAYERS = [
    {'id': 'domains', 'label': 'Domains', 'kind': 'polygon',
     'blurb': 'Approximate domain boundaries.'},
    {'id': 'sewers', 'label': 'The Sewers', 'kind': 'line',
     'blurb': 'Storm and combined-sewer tunnels, and their outfalls.'},
    {'id': 'merits', 'label': 'Domain Merits', 'kind': 'point',
     'blurb': 'Places that carry a Domain merit.'},
    {'id': 'coteries', 'label': 'Coteries', 'kind': 'list',
     'blurb': 'Active coteries with a Chronicle Wiki page. '
              'No coterie has a mapped location yet, so they appear in the list only.'},
]


@lru_cache(maxsize=1)
def _source() -> dict:
    return json.loads(GEOJSON_PATH.read_text(encoding='utf-8'))


def _public_features() -> list[dict]:
    features = []
    for feature in _source()['features']:
        props = feature['properties']
        features.append({
            'type': 'Feature',
            'id': feature['id'],
            'properties': {k: props[k] for k in FEATURE_FIELDS if k in props},
            'geometry': feature['geometry'],
        })
    return features


def _visible_coteries() -> list[dict]:
    """Active coteries whose Chronicle Wiki page a player can already read.

    The coterie sheet itself is private to members and staff, so the wiki page
    is the thing that is public. The sync titles each page with the coterie's
    name, which is how the two are paired. A coterie with no such page is left
    out rather than named here for the first time. Only the name, the page's
    own summary and the link leave this function: no members, ratings, notes
    or Discord ids.
    """
    pages = {}
    for page in (WikiPage.query
                 .filter(WikiPage.category == 'coteries',
                         WikiPage.status.in_(WIKI_PUBLIC_STATUSES))
                 .order_by(WikiPage.slug)):
        pages.setdefault(page.title, page)
    out = []
    for coterie in Coterie.query.filter_by(status='active').order_by(Coterie.name):
        page = pages.get(coterie.name)
        if page is None:
            continue
        out.append({
            'name': coterie.name,
            'summary': page.summary or '',
            'wiki_url': url_for('wiki.page', slug=page.slug),
        })
    return out


@bp.after_request
def _private_cache(response):
    # Both the page and the data depend on who is asking.
    response.headers['Cache-Control'] = 'private, no-store'
    response.headers['Vary'] = 'Cookie'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


# The one external host the map talks to: OpenFreeMap vector tiles (no key).
# It goes to the page as a data attribute so the script holds no host, and the
# CSP note in docs/ATLAS.md has one place to name. Glyphs (label fonts), icons,
# MapLibre and its CSS are all vendored under /static/vendor/.
TILES_URL = 'https://tiles.openfreemap.org/planet'


@bp.route('/atlas/')
@require_login
def index():
    def static_dir(path):
        return url_for('static', filename=path).rstrip('/') + '/'
    return render_template('atlas/index.html',
                           tiles_url=TILES_URL,
                           data_url=url_for('atlas.data'),
                           maplibre_base=url_for('static', filename='vendor/maplibre-gl'),
                           glyphs_base=static_dir('vendor/noto-sans-glyphs'),
                           icons_base=static_dir('vendor/bootstrap-icons'))


@bp.route('/atlas/data.json')
def data():
    # Not require_login: a script wants a status, not a redirect to an HTML page.
    if not is_logged_in():
        return jsonify({'error': 'login required'}), 401
    source = _source()
    return jsonify({
        'layers': LAYERS,
        'geojson': {'type': 'FeatureCollection', 'features': _public_features()},
        'coteries': _visible_coteries(),
        'provenance': {k: source['provenance'][k] for k in PROVENANCE_FIELDS},
    })
