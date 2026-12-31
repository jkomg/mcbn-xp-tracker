"""The MCbN atlas: a layered map of domains, coteries and haven pins (#497).

Logged-in players only. The page draws it with MapLibre GL over OpenFreeMap tiles
(#627); this module serves the page and the data. Geometry and descriptions come
from the checked-in GeoJSON (regenerated from the reference KML by
scripts/build_atlas_geojson.py). Coteries come from the existing coterie
records, are shown only when they already have a public Chronicle Wiki page,
and carry no geometry, because no record ties a coterie to a place.

The one thing that writes is the haven pin: a character's private note on the map
(app/atlas_havens.py holds its rules). Everything else is read-only, and the JSON is
built from explicit field allowlists so a field added to a model or to the GeoJSON
later cannot reach the browser by accident. Pins are the one per-viewer part of the
payload: a viewer is sent only the pins they may see.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for

from app import atlas_havens
from app.atlas_havens import PinError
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
    {'id': 'havens', 'label': 'Havens', 'kind': 'point',
     'blurb': 'Haven pins you may see: your own characters\u2019 (staff see every active '
              'character\u2019s). A pin is a note on a map and grants nothing in play.'},
    {'id': 'coteries', 'label': 'Coteries', 'kind': 'list',
     'blurb': 'Active coteries with a Chronicle Wiki page. '
              'No coterie has a mapped location yet, so they appear in the list only.'},
]


@lru_cache(maxsize=1)
def _source() -> dict:
    return json.loads(GEOJSON_PATH.read_text(encoding='utf-8'))


@lru_cache(maxsize=1)
def _bounds() -> dict:
    return atlas_havens.bounds_from_geojson(_source())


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
                           # The write endpoints, with 0 standing for a character id.
                           haven_url=url_for('atlas.haven_save', character_id=0),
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
        # Per viewer: only the pins this viewer may see (never anyone else's).
        'havens': atlas_havens.havens_payload(atlas_havens.current_viewer(), _bounds()),
        'provenance': {k: source['provenance'][k] for k in PROVENANCE_FIELDS},
    })


# ── Haven pins: place or move, and remove (#497) ─────────────────────────────
#
# POST and DELETE only, under the same CSRF protection as every other form (the
# page sends the token in X-CSRFToken). The character is named by the id in the
# URL and is checked against the session on every call (atlas_havens.target_character):
# nothing in the body says who owns anything, and a refusal carries no pin data.

def _error(err: PinError):
    body = {'error': err.message}
    if err.reload:
        body['reload'] = True
    return jsonify(body), err.status


def _writer():
    """The viewer, or a JSON 401: these are called by a script, not a browser page."""
    if not is_logged_in():
        return None
    return atlas_havens.current_viewer()


def _bounded_json():
    """The request's JSON body, or None if it is not JSON; PinError 413 past the limit.

    The limit is enforced on the bytes actually read, not on Content-Length: a request
    with no length (chunked) or a wrong one is cut off at the limit all the same, and
    never read whole."""
    limit = atlas_havens.MAX_BODY_BYTES
    if (request.content_length or 0) > limit:
        raise PinError('That request is too large.', 413)
    raw = request.stream.read(limit + 1)
    if len(raw) > limit:
        raise PinError('That request is too large.', 413)
    if not request.is_json:
        return None
    try:
        return json.loads(raw)
    except (ValueError, RecursionError):   # not UTF-8, not JSON, or nested absurdly deep
        return None


@bp.route('/atlas/havens/<int:character_id>', methods=['POST'])
def haven_save(character_id):
    """Place the character's haven pin, or move the one it has. One pin per character."""
    viewer = _writer()
    if viewer is None:
        return jsonify({'error': 'login required'}), 401
    try:
        row = atlas_havens.target_character(character_id, viewer)
        fields = atlas_havens.clean_fields(_bounded_json(), _bounds())
        action, pin = atlas_havens.place_pin(row, fields, viewer)
    except PinError as err:
        return _error(err)
    return jsonify({'ok': True, 'action': action,
                    'pin': atlas_havens.pin_json(pin, row, viewer)}), (201 if action == 'placed' else 200)


@bp.route('/atlas/havens/<int:character_id>', methods=['DELETE'])
def haven_remove(character_id):
    """Remove the character's pin. Staff may also remove an inactive character's."""
    viewer = _writer()
    if viewer is None:
        return jsonify({'error': 'login required'}), 401
    try:
        row = atlas_havens.target_character(character_id, viewer, removing=True)
        atlas_havens.remove_pin(row, viewer)
    except PinError as err:
        return _error(err)
    return jsonify({'ok': True, 'action': 'removed', 'character_id': row.id})


@bp.route('/atlas/havens/<int:character_id>/remove', methods=['POST'])
def haven_remove_from_staff_page(character_id):
    """The same removal for the staff character page's button (a form cannot send
    DELETE). Staff only: a player, or staff previewing as one, is told nothing."""
    viewer = _writer()
    if viewer is None:
        return jsonify({'error': 'login required'}), 401
    if not viewer.staff:
        return jsonify({'error': 'Character not found.'}), 404
    try:
        row = atlas_havens.target_character(character_id, viewer, removing=True)
        atlas_havens.remove_pin(row, viewer)
    except PinError as err:
        flash(err.message, 'warning')
        row = None
    else:
        flash(f'Removed the haven pin of {row.character_name}.', 'success')
    if row is None:
        return redirect(url_for('roster.list_characters'))
    return redirect(url_for('roster.detail', name=row.character_name))
