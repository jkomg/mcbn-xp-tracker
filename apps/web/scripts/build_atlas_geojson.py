#!/usr/bin/env python3
"""Regenerate the atlas GeoJSON from the reference KML (#497).

The KML in docs/reference/maps/ is the source of truth for the atlas's
geometry and descriptions. This script converts it to
apps/web/app/atlas_data/mcbn-domains-and-merits.geojson, which is what the
app serves. It reads one file and writes one file: no network, no database.

    python scripts/build_atlas_geojson.py            # rewrite the GeoJSON
    python scripts/build_atlas_geojson.py --check    # exit 1 if it is stale

Run from apps/web/. To update the map, replace the KML (and the checksum in
docs/reference/maps/README.md), rerun this, and commit both.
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
DEFAULT_OUT = (Path(__file__).resolve().parents[1] / 'app' / 'atlas_data'
               / 'mcbn-domains-and-merits.geojson')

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


def convert(kml_path: Path) -> dict:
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
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT)
    parser.add_argument('--check', action='store_true',
                        help='do not write; exit 1 if the output file differs')
    args = parser.parse_args(argv)
    text = render(convert(args.kml))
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
