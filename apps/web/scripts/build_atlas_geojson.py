#!/usr/bin/env python3
"""Regenerate the atlas GeoJSON from the reference KML and the domain borders (#497, #639).

Two checked-in sources feed apps/web/app/atlas_data/mcbn-domains-and-merits.geojson,
which is what the app serves. The script reads them and writes that one file: no
network, no database, standard library only.

* docs/reference/maps/mcbn-domains-and-merits.kml (kept byte-for-byte) gives the
  names, descriptions, styles, merits and sewers, and the original hand-drawn
  domain polygons.
* docs/reference/maps/mcbn-domain-borders.geojson (owner-approved, derived from
  OpenStreetMap data under the ODbL) gives the nine domain polygons' geometry.
  It replaces ONLY the geometry of the nine domain features, matched by name; a
  rebuild therefore cannot bring the KML's old lines back.

The borders file is drawn at full detail (roughly 3,300 vertices). To keep the
served file small the script simplifies it as one shared topology, so that two
neighbouring domains keep exactly the same edge and no gap or overlap opens
between them (see "Simplification method" below).

    python scripts/build_atlas_geojson.py            # rewrite the GeoJSON
    python scripts/build_atlas_geojson.py --check    # exit 1 if it is stale

Run from apps/web/. To update the map, replace the KML or the borders file (and
its checksum in docs/reference/maps/README.md), rerun this, and commit them
together with the GeoJSON.

Simplification method
---------------------
Simplifying each polygon on its own would move the shared edge of two
neighbours differently in each, opening slivers. Instead (as TopoJSON does):

1. Every ring edge is keyed by its two end coordinates. An edge used by two
   domains is shared; one used by a single domain is on the outer edge (the
   county line).
2. Walking each ring, the vertices where the set of domains using the edge
   changes (or where three or more edges meet) are nodes. Runs of edges
   between two nodes are arcs. A shared arc is stored once.
3. Each arc is simplified once with Douglas-Peucker at SIMPLIFY_TOLERANCE_M,
   keeping its two nodes fixed. Nodes are never moved, so arcs still meet.
4. Each ring is rebuilt from the simplified arcs, so both neighbours get the
   same coordinates for their common edge.

Everything is deterministic: distances are in metres on a local flat grid with
fixed constants, ties break by index, and output is rounded to 6 decimals
(about 0.1 m). The tests check the result (valid rings, every shared edge used
by exactly two domains in opposite directions, one outer ring, equal area).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

KML_NS = {'k': 'http://www.opengis.net/kml/2.2'}
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_KML = REPO_ROOT / 'docs' / 'reference' / 'maps' / 'mcbn-domains-and-merits.kml'
DEFAULT_BORDERS = REPO_ROOT / 'docs' / 'reference' / 'maps' / 'mcbn-domain-borders.geojson'
DEFAULT_OUT = (Path(__file__).resolve().parents[1] / 'app' / 'atlas_data'
               / 'mcbn-domains-and-merits.geojson')

# Simplification (see the module docstring). 12 m is inside the 10-15 m the owner
# approved: it is invisible at the map's zoom range and drops the file to a
# fraction of the full-detail source.
SIMPLIFY_TOLERANCE_M = 12.0
# Local flat grid around Nashville, in metres per degree. Constants, not computed
# with cos(), so the output cannot differ between platforms.
M_PER_DEG_LAT = 110950.0
M_PER_DEG_LON = 89420.0          # 111320 * cos(36.16 deg), rounded
COORD_DECIMALS = 6

BORDERS_LICENSE = ('Domain borders derived from OpenStreetMap data, '
                   '\u00a9 OpenStreetMap contributors, ODbL 1.0 '
                   '(https://www.openstreetmap.org/copyright)')

# KML folder name -> atlas layer id. A folder not listed here is an error:
# a new folder in an updated KML needs a deliberate layer decision.
FOLDER_LAYERS = {
    'Domains': 'domains',
    'The Sewers': 'sewers',
    'Domain Merits': 'merits',
}


def _slug(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')


def _kml_color(value: str | None) -> tuple[str, float] | None:
    """KML colour is aabbggrr; return (#rrggbb, opacity)."""
    if not value or not re.fullmatch(r'[0-9a-fA-F]{8}', value):
        return None
    aa, bb, gg, rr = (value[i:i + 2] for i in (0, 2, 4, 6))
    return f'#{rr}{gg}{bb}'.lower(), round(int(aa, 16) / 255, 2)


def _styles(root: ET.Element) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for style in root.iter('{%s}Style' % KML_NS['k']):
        entry: dict = {}
        line = style.find('k:LineStyle', KML_NS)
        if line is not None:
            colour = _kml_color(line.findtext('k:color', namespaces=KML_NS))
            if colour:
                entry['stroke'], entry['strokeOpacity'] = colour
            width = line.findtext('k:width', namespaces=KML_NS)
            if width:
                entry['strokeWidth'] = float(width)
        poly = style.find('k:PolyStyle', KML_NS)
        if poly is not None:
            colour = _kml_color(poly.findtext('k:color', namespaces=KML_NS))
            if colour:
                entry['fill'], entry['fillOpacity'] = colour
        icon = style.find('k:IconStyle', KML_NS)
        if icon is not None:
            colour = _kml_color(icon.findtext('k:color', namespaces=KML_NS))
            if colour:
                entry['markerColor'] = colour[0]
            scale = icon.findtext('k:scale', namespaces=KML_NS)
            if scale:
                entry['markerScale'] = float(scale)
        out[style.get('id', '')] = entry
    return out


def _coords(text: str) -> list[list[float]]:
    pairs = []
    for token in text.split():
        lon, lat, *_ = (float(n) for n in token.split(','))
        pairs.append([lon, lat])
    return pairs


def _geometry(placemark: ET.Element) -> dict:
    poly = placemark.find('k:Polygon', KML_NS)
    if poly is not None:
        ring = poly.findtext('k:outerBoundaryIs/k:LinearRing/k:coordinates',
                             namespaces=KML_NS)
        return {'type': 'Polygon', 'coordinates': [_coords(ring)]}
    line = placemark.find('k:LineString', KML_NS)
    if line is not None:
        return {'type': 'LineString',
                'coordinates': _coords(line.findtext('k:coordinates', namespaces=KML_NS))}
    point = placemark.find('k:Point', KML_NS)
    if point is not None:
        return {'type': 'Point',
                'coordinates': _coords(point.findtext('k:coordinates', namespaces=KML_NS))[0]}
    raise ValueError(f'Placemark {placemark.findtext("k:name", namespaces=KML_NS)!r} '
                     'has no supported geometry')


def convert_kml(kml_path: Path) -> dict:
    """The KML as GeoJSON, with the KML's own (original, hand-drawn) domain polygons."""
    raw = kml_path.read_bytes()
    root = ET.fromstring(raw)
    document = root.find('k:Document', KML_NS)
    styles = _styles(root)
    features: list[dict] = []
    seen: set[str] = set()
    for folder in document.findall('k:Folder', KML_NS):
        folder_name = folder.findtext('k:name', namespaces=KML_NS)
        if folder_name not in FOLDER_LAYERS:
            raise ValueError(f'Unmapped KML folder {folder_name!r}: add it to FOLDER_LAYERS')
        layer = FOLDER_LAYERS[folder_name]
        for pm in folder.findall('k:Placemark', KML_NS):
            name = (pm.findtext('k:name', namespaces=KML_NS) or '').strip()
            fid = f'{layer}-{_slug(name)}'
            if fid in seen:
                raise ValueError(f'Duplicate feature id {fid!r}')
            seen.add(fid)
            style_ref = (pm.findtext('k:styleUrl', namespaces=KML_NS) or '').lstrip('#')
            features.append({
                'type': 'Feature',
                'id': fid,
                'properties': {
                    'id': fid,
                    'layer': layer,
                    'folder': folder_name,
                    'name': name,
                    'description': (pm.findtext('k:description', namespaces=KML_NS) or '').strip(),
                    'style': styles.get(style_ref, {}),
                },
                'geometry': _geometry(pm),
            })
    return {
        'type': 'FeatureCollection',
        'provenance': {
            'source_file': kml_path.relative_to(REPO_ROOT).as_posix(),
            'source_title': document.findtext('k:name', namespaces=KML_NS),
            'source_description': (document.findtext('k:description', namespaces=KML_NS) or '').strip(),
            'source_sha256': hashlib.sha256(raw).hexdigest(),
            'generator': 'apps/web/scripts/build_atlas_geojson.py',
        },
        'features': features,
    }


# ---------------------------------------------------------------------------
# Domain borders: shared-topology simplification (see the module docstring)
# ---------------------------------------------------------------------------

Point = tuple[float, float]


def _xy(c: Point) -> Point:
    return (c[0] * M_PER_DEG_LON, c[1] * M_PER_DEG_LAT)


def _signed_area(ring: list[Point]) -> float:
    """Shoelace area in square metres of an open ring; positive if counter-clockwise."""
    total = 0.0
    for i, a in enumerate(ring):
        b = ring[(i + 1) % len(ring)]
        ax, ay = _xy(a)
        bx, by = _xy(b)
        total += ax * by - bx * ay
    return total / 2.0


def _distance_to_segment(p: Point, a: Point, b: Point) -> float:
    px, py = _xy(p)
    ax, ay = _xy(a)
    bx, by = _xy(b)
    dx, dy = bx - ax, by - ay
    length_sq = dx * dx + dy * dy
    t = 0.0 if length_sq == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length_sq))
    return ((px - (ax + t * dx)) ** 2 + (py - (ay + t * dy)) ** 2) ** 0.5


def simplify_line(points: list[Point], tolerance_m: float) -> list[Point]:
    """Douglas-Peucker; the first and last points always stay. Ties keep the lowest index."""
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        lo, hi = stack.pop()
        far, far_at = -1.0, -1
        for i in range(lo + 1, hi):
            d = _distance_to_segment(points[i], points[lo], points[hi])
            if d > far:
                far, far_at = d, i
        if far_at >= 0 and far > tolerance_m:
            keep[far_at] = True
            stack.append((lo, far_at))
            stack.append((far_at, hi))
    return [p for p, k in zip(points, keep) if k]


def _open_ring(coords: list, name: str) -> list[Point]:
    """A closed GeoJSON ring as an open, counter-clockwise list of tuples, no repeats."""
    ring = [(float(c[0]), float(c[1])) for c in coords]
    if len(ring) < 4 or ring[0] != ring[-1]:
        raise ValueError(f'{name}: border ring must be closed and have at least 3 vertices')
    ring.pop()
    ring = [p for i, p in enumerate(ring) if p != ring[i - 1]]
    if len(ring) < 3 or len(set(ring)) != len(ring):
        raise ValueError(f'{name}: border ring repeats a vertex or is degenerate')
    if _signed_area(ring) < 0:
        ring.reverse()
    return ring


def _edge(a: Point, b: Point) -> tuple[Point, Point]:
    return (a, b) if a <= b else (b, a)


def build_arcs(rings: dict[str, list[Point]]) -> tuple[list[list[Point]], dict[str, list[tuple[int, bool]]]]:
    """Split rings into arcs shared between domains.

    Returns (arcs, ring_arcs): ``arcs[i]`` is a list of points in a canonical
    direction; ``ring_arcs[name]`` lists ``(arc index, reversed)`` in ring order.
    """
    users: dict[tuple[Point, Point], list[str]] = {}
    neighbours: dict[Point, set[Point]] = {}
    for name, ring in rings.items():
        for i, a in enumerate(ring):
            b = ring[(i + 1) % len(ring)]
            users.setdefault(_edge(a, b), []).append(name)
            neighbours.setdefault(a, set()).add(b)
            neighbours.setdefault(b, set()).add(a)
    for edge, owners in users.items():
        if len(owners) > 2 or len(set(owners)) != len(owners):
            raise ValueError(f'Border edge {edge} is used by {owners}: a border edge may '
                             'belong to at most two different domains')

    arcs: list[list[Point]] = []
    index: dict[tuple[Point, ...], int] = {}
    ring_arcs: dict[str, list[tuple[int, bool]]] = {}
    for name, ring in rings.items():
        n = len(ring)
        owners = [frozenset(users[_edge(ring[i], ring[(i + 1) % n])]) for i in range(n)]
        # Vertex i joins edge i-1 and edge i: a node if the owners change there,
        # or if more than two distinct edges meet there.
        nodes = [i for i in range(n) if owners[i - 1] != owners[i] or len(neighbours[ring[i]]) != 2]
        if len(nodes) < 2:                       # an unshared ring: split it at two far-apart points
            first = nodes[0] if nodes else 0
            ax, ay = _xy(ring[first])
            farthest = max((i for i in range(n) if i != first),
                           key=lambda i: ((_xy(ring[i])[0] - ax) ** 2 + (_xy(ring[i])[1] - ay) ** 2, -i))
            nodes = sorted({first, farthest})
        refs: list[tuple[int, bool]] = []
        for k, start in enumerate(nodes):
            end = nodes[(k + 1) % len(nodes)]
            path = [ring[(start + t) % n] for t in range(((end - start) % n or n) + 1)]
            forward, backward = tuple(path), tuple(reversed(path))
            canon, is_reversed = (forward, False) if forward <= backward else (backward, True)
            if canon not in index:
                index[canon] = len(arcs)
                arcs.append(list(canon))
            refs.append((index[canon], is_reversed))
        ring_arcs[name] = refs
    used: dict[int, int] = {}
    for refs in ring_arcs.values():
        for arc_id, _ in refs:
            used[arc_id] = used.get(arc_id, 0) + 1
    if any(count > 2 for count in used.values()):
        raise ValueError('An arc is used by more than two rings')
    return arcs, ring_arcs


def simplify_rings(rings: dict[str, list[Point]], tolerance_m: float) -> dict[str, list[Point]]:
    """Simplify all rings as one topology: shared edges stay identical, nodes never move."""
    arcs, ring_arcs = build_arcs(rings)
    simple = [simplify_line(arc, tolerance_m) for arc in arcs]
    out: dict[str, list[Point]] = {}
    for name, refs in ring_arcs.items():
        ring: list[Point] = []
        for arc_id, is_reversed in refs:
            path = list(reversed(simple[arc_id])) if is_reversed else list(simple[arc_id])
            ring.extend(path[:-1])               # the next arc starts at this one's last node
        if len(ring) < 3:
            raise ValueError(f'{name}: simplification left fewer than 3 vertices')
        out[name] = ring
    return out


def _rounded(c: Point) -> list[float]:
    return [round(c[0], COORD_DECIMALS), round(c[1], COORD_DECIMALS)]


def load_borders(borders_path: Path) -> dict[str, list[Point]]:
    """Read the nine domain rings from the borders file, by feature name."""
    data = json.loads(borders_path.read_text(encoding='utf-8'))
    rings: dict[str, list[Point]] = {}
    for feature in data['features']:
        name = feature['properties']['name']
        geometry = feature['geometry']
        if geometry['type'] != 'Polygon' or len(geometry['coordinates']) != 1:
            raise ValueError(f'{name}: a domain border must be one Polygon with no holes')
        if name in rings:
            raise ValueError(f'{name}: listed twice in the borders file')
        rings[name] = _open_ring(geometry['coordinates'][0], name)
    return rings


def apply_borders(collection: dict, borders_path: Path) -> dict:
    """Replace ONLY the geometry of the domain features with the simplified borders."""
    raw = borders_path.read_bytes()
    source = load_borders(borders_path)
    domains = [f for f in collection['features'] if f['properties']['layer'] == 'domains']
    if {f['properties']['name'] for f in domains} != set(source):
        raise ValueError('The borders file and the KML disagree about the domain names: '
                         f'{sorted(set(source) ^ {f["properties"]["name"] for f in domains})}')
    simple = simplify_rings(source, SIMPLIFY_TOLERANCE_M)
    for feature in domains:
        ring = simple[feature['properties']['name']]
        feature['geometry'] = {'type': 'Polygon',
                               'coordinates': [[_rounded(c) for c in ring] + [_rounded(ring[0])]]}
    collection['provenance'].update({
        'borders_file': borders_path.relative_to(REPO_ROOT).as_posix(),
        'borders_sha256': hashlib.sha256(raw).hexdigest(),
        'borders_license': BORDERS_LICENSE,
        'borders_simplify_tolerance_m': SIMPLIFY_TOLERANCE_M,
        'borders_source_vertices': sum(len(r) for r in source.values()),
        'borders_vertices': sum(len(r) for r in simple.values()),
    })
    return collection


def convert(kml_path: Path, borders_path: Path = DEFAULT_BORDERS) -> dict:
    """The atlas data: the KML, with the owner-approved borders in place of its domain polygons."""
    return apply_borders(convert_kml(kml_path), borders_path)


def render(collection: dict) -> str:
    """One feature per line: stable, diff-friendly, and compact."""
    head = {k: v for k, v in collection.items() if k != 'features'}
    lines = [json.dumps(head, ensure_ascii=False)[:-1] + ',']
    lines.append('"features": [')
    feats = [json.dumps(f, ensure_ascii=False, separators=(',', ':'))
             for f in collection['features']]
    lines.append(',\n'.join(feats))
    lines.append(']}')
    return '\n'.join(lines) + '\n'


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--kml', type=Path, default=DEFAULT_KML)
    parser.add_argument('--borders', type=Path, default=DEFAULT_BORDERS)
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT)
    parser.add_argument('--check', action='store_true',
                        help='do not write; exit 1 if the output file differs')
    args = parser.parse_args(argv)
    text = render(convert(args.kml, args.borders))
    if args.check:
        if not args.out.exists() or args.out.read_text(encoding='utf-8') != text:
            print(f'{args.out} is out of date; rerun without --check', file=sys.stderr)
            return 1
        return 0
    args.out.write_text(text, encoding='utf-8')
    print(f'Wrote {args.out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
