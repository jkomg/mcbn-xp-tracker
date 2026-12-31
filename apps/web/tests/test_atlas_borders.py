"""The atlas's nine domain borders (#639): drawn along real streets, rivers and the
county line (OpenStreetMap, ODbL), simplified as one shared topology.

What these tests guard:

* each domain is one valid polygon, and neighbours share their common edge exactly:
  no gap, no overlap (checked on the topology and again by scanning the map);
* all 44 merit pins and the named places the owner checked sit in the right domain;
* the smoothed Midtown / West Nashville line near Belle Meade;
* the simplification keeps every dropped vertex within the stated tolerance;
* the same checks FAIL for the original hand-drawn KML polygons, so they bite.

The geometry helpers are plain Python on purpose: the web app has no GIS library
and the check should not need one.
"""

import importlib.util
import json
import math
import re
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
WEB = HERE.parent
REPO = WEB.parent.parent
KML = REPO / 'docs' / 'reference' / 'maps' / 'mcbn-domains-and-merits.kml'
BORDERS = REPO / 'docs' / 'reference' / 'maps' / 'mcbn-domain-borders.geojson'
GEOJSON = WEB / 'app' / 'atlas_data' / 'mcbn-domains-and-merits.geojson'
BUILD_SCRIPT = WEB / 'scripts' / 'build_atlas_geojson.py'

# Local flat grid, metres per degree around Nashville (independent of the build script).
M_LAT = 110950.0
M_LON = 89420.0

DOMAINS = ['Antioch', 'Donelson', 'Downtown', 'East Nashville', 'Madison', 'Midtown',
           'North Nashville', 'South Nashville', 'West Nashville']

# (lon, lat) from OpenStreetMap place and building records. Each must lie in its domain.
PLACES = {
    'Crieve Hall': (-86.7589, 36.0720, 'South Nashville'),
    'Glencliff': (-86.7183, 36.1226, 'South Nashville'),
    'Chestnut Hill': (-86.7601, 36.1449, 'South Nashville'),
    'Wedgewood-Houston': (-86.7690, 36.1384, 'Downtown'),
    'Nashville airport, terminal': (-86.6658, 36.1306, 'Donelson'),
    'Nashville airport, runways': (-86.6827, 36.1196, 'Donelson'),
    'Neelys Bend Road': (-86.7106, 36.2559, 'Madison'),
    'Neelys Bend Road at Forest Park Road': (-86.7039, 36.2553, 'Madison'),
    'Neelys Bend Road at Cheyenne Boulevard': (-86.6734, 36.2411, 'Madison'),
    'Bells Bend Park': (-86.9259, 36.1494, 'North Nashville'),
    'Cockrill Bend': (-86.8897, 36.1898, 'West Nashville'),
    'Belle Meade': (-86.8569, 36.0959, 'West Nashville'),
    'Belle Meade Country Club': (-86.8583, 36.0947, 'West Nashville'),
    'Saint Thomas West Hospital': (-86.8446, 36.1297, 'West Nashville'),
    'Green Hills': (-86.8167, 36.1037, 'Midtown'),
    'Forest Hills': (-86.8453, 36.0687, 'Midtown'),
}


# ---------------------------------------------------------------------------
# Plain-Python geometry on a local metre grid
# ---------------------------------------------------------------------------

def _m(c):
    return (c[0] * M_LON, c[1] * M_LAT)


def _ring_m(ring):
    """Open ring of (x, y) metres from a closed GeoJSON ring."""
    assert ring[0] == ring[-1], 'ring is not closed'
    return [_m(c) for c in ring[:-1]]


def _area(ring):
    """Signed shoelace area of an open ring; positive when counter-clockwise."""
    return sum(a[0] * b[1] - b[0] * a[1]
               for a, b in zip(ring, ring[1:] + ring[:1])) / 2.0


def _orient(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(p, a, b):
    return (min(a[0], b[0]) - 1e-6 <= p[0] <= max(a[0], b[0]) + 1e-6
            and min(a[1], b[1]) - 1e-6 <= p[1] <= max(a[1], b[1]) + 1e-6)


def _touch_or_cross(a, b, c, d):
    """True if segments ab and cd cross or touch anywhere but at a shared vertex."""
    if a in (c, d) or b in (c, d):
        return False
    o1, o2, o3, o4 = _orient(a, b, c), _orient(a, b, d), _orient(c, d, a), _orient(c, d, b)
    if ((o1 > 1e-6 and o2 < -1e-6) or (o1 < -1e-6 and o2 > 1e-6)) and \
       ((o3 > 1e-6 and o4 < -1e-6) or (o3 < -1e-6 and o4 > 1e-6)):
        return True
    return ((abs(o1) <= 1e-6 and _on_segment(c, a, b)) or (abs(o2) <= 1e-6 and _on_segment(d, a, b))
            or (abs(o3) <= 1e-6 and _on_segment(a, c, d)) or (abs(o4) <= 1e-6 and _on_segment(b, c, d)))


def _crossings(edges):
    """Pairs of the given segments that cross or touch away from a shared vertex."""
    edges = sorted(edges, key=lambda e: min(e[0][0], e[1][0]))
    bad = []
    for i, (a, b) in enumerate(edges):
        right = max(a[0], b[0])
        for c, d in edges[i + 1:]:
            if min(c[0], d[0]) > right:
                break
            if max(c[1], d[1]) < min(a[1], b[1]) or min(c[1], d[1]) > max(a[1], b[1]):
                continue
            if _touch_or_cross(a, b, c, d):
                bad.append(((a, b), (c, d)))
    return bad


def _point_in_ring(pt, ring):
    x, y = pt
    inside = False
    for a, b in zip(ring, ring[1:] + ring[:1]):
        if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]:
            inside = not inside
    return inside


def _dist_to_segment(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length_sq = dx * dx + dy * dy
    t = 0.0 if length_sq == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length_sq))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def _dist_to_ring(p, ring):
    return min(_dist_to_segment(p, a, b) for a, b in zip(ring, ring[1:] + ring[:1]))


def _domain_features(collection):
    return {f['properties']['name']: f for f in collection['features']
            if f['properties']['layer'] == 'domains'}


def _domain_rings(collection):
    """name -> open counter-clockwise ring in metres (single Polygon, no holes assumed)."""
    out = {}
    for name, feature in _domain_features(collection).items():
        geometry = feature['geometry']
        assert geometry['type'] == 'Polygon' and len(geometry['coordinates']) == 1, name
        ring = _ring_m(geometry['coordinates'][0])
        out[name] = ring if _area(ring) > 0 else ring[::-1]
    return out


def _domain_at(rings, lon, lat):
    pt = _m((lon, lat))
    return sorted(n for n, r in rings.items() if _point_in_ring(pt, r))


# ---------------------------------------------------------------------------
# The checks, as functions that return what is wrong, so that they can also be
# run against the original polygons to prove they catch something.
# ---------------------------------------------------------------------------

def shape_problems(rings):
    problems = []
    if sorted(rings) != DOMAINS:
        problems.append(f'domains are {sorted(rings)}')
    for name, ring in rings.items():
        if len(ring) < 3:
            problems.append(f'{name}: fewer than 3 vertices')
        edges = list(zip(ring, ring[1:] + ring[:1]))
        if _crossings(edges):
            problems.append(f'{name}: ring crosses or touches itself')
    return problems


def topology_problems(rings):
    """Neighbours must share an edge exactly: every edge is used by one domain (the
    outer edge) or by two, walking opposite ways; the outer edges make one closed
    loop; and the nine areas add up to that loop's area (no gap, no overlap)."""
    problems = []
    uses = {}
    for name, ring in rings.items():
        for a, b in zip(ring, ring[1:] + ring[:1]):
            uses.setdefault(frozenset((a, b)), []).append((name, a, b))
    outer = []
    for key, users in uses.items():
        if len(users) > 2:
            problems.append(f'edge used by {len(users)} domains')
        elif len(users) == 2:
            (n1, a1, b1), (n2, a2, b2) = users
            if n1 == n2 or (a1, b1) != (b2, a2):
                problems.append(f'{n1}/{n2} share an edge but not in opposite directions')
        else:
            outer.append(users[0])
    # Walk the outer edges: they must close into exactly one loop.
    nxt = {}
    for name, a, b in outer:
        if a in nxt:
            problems.append('outer edges meet at a vertex more than once')
        nxt[a] = b
    if not nxt:
        return problems + ['no outer edge']
    seen, loops = set(), []
    for start in nxt:
        if start in seen:
            continue
        loop, cur = [], start
        while cur not in seen and cur in nxt:
            seen.add(cur)
            loop.append(cur)
            cur = nxt[cur]
        loops.append(loop)
    if len(loops) != 1:
        problems.append(f'outer edge forms {len(loops)} loops (gaps between domains?)')
    else:
        total = sum(_area(r) for r in rings.values())
        if abs(total - _area(loops[0])) > 1.0:
            problems.append(f'areas add up to {total:.0f} m2 but the outline encloses {_area(loops[0]):.0f} m2')
    return problems


def overlap_problems(rings, spacing_m=100.0, tolerance_m=1.0):
    """Independent of the topology check: scan the map in rows; two domains may share
    a row's stretch of ground by at most ``tolerance_m``."""
    problems = []
    ys = [p[1] for r in rings.values() for p in r]
    y = min(ys) + spacing_m / 2
    while y < max(ys):
        spans = []
        for name, ring in rings.items():
            xs = sorted(a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
                        for a, b in zip(ring, ring[1:] + ring[:1]) if (a[1] > y) != (b[1] > y))
            spans += [(name, lo, hi) for lo, hi in zip(xs[0::2], xs[1::2])]
        spans.sort(key=lambda s: s[1])
        for (n1, lo1, hi1), (n2, lo2, hi2) in zip(spans, spans[1:]):
            if n1 != n2 and lo2 < hi1 - tolerance_m:
                problems.append(f'{n1}/{n2} overlap by {hi1 - lo2:.0f} m at y={y:.0f}')
        y += spacing_m
    return problems


def place_problems(rings):
    problems = []
    for label, (lon, lat, want) in PLACES.items():
        got = _domain_at(rings, lon, lat)
        if got != [want]:
            problems.append(f'{label}: want {want}, got {got}')
    return problems


def merit_problems(collection, rings):
    problems = []
    merits = [f for f in collection['features'] if f['properties']['layer'] == 'merits']
    assert len(merits) == 44
    for f in merits:
        want = re.search(r'^Domain: (.+)$', f['properties']['description'], re.M).group(1).strip()
        lon, lat = f['geometry']['coordinates'][:2]
        got = _domain_at(rings, lon, lat)
        if got != [want]:
            problems.append(f"{f['properties']['name']}: want {want}, got {got}")
    return problems


# ---------------------------------------------------------------------------
# Data under test
# ---------------------------------------------------------------------------

@pytest.fixture(scope='module')
def build():
    spec = importlib.util.spec_from_file_location('build_atlas_geojson', BUILD_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope='module')
def served():
    return json.loads(GEOJSON.read_text(encoding='utf-8'))


@pytest.fixture(scope='module')
def rings(served):
    return _domain_rings(served)


@pytest.fixture(scope='module')
def old_collection(build):
    """The reference KML as it was before #639: the original hand-drawn polygons."""
    return build.convert_kml(KML)


@pytest.fixture(scope='module')
def old_rings(old_collection):
    return _domain_rings(old_collection)


# ---------------------------------------------------------------------------
# The served borders
# ---------------------------------------------------------------------------

def test_nine_valid_single_polygons(served, rings):
    domains = _domain_features(served)
    assert sorted(domains) == DOMAINS
    for name, feature in domains.items():
        assert feature['geometry']['type'] == 'Polygon', name
        assert len(feature['geometry']['coordinates']) == 1, f'{name} has a hole or a second part'
    assert shape_problems(rings) == []


def test_neighbours_share_their_common_edge_exactly(rings):
    assert topology_problems(rings) == []


def test_no_overlap_between_neighbours_when_scanning_the_map(rings):
    assert overlap_problems(rings) == []


def test_the_nine_domains_form_one_unbroken_area(rings):
    # 1,300 km2 of Davidson County, no hole in the middle: the outline is one loop.
    total_km2 = sum(_area(r) for r in rings.values()) / 1e6
    assert 1290 < total_km2 < 1320


def test_all_44_merits_are_inside_their_listed_domain(served, rings):
    assert merit_problems(served, rings) == []


@pytest.mark.parametrize('label', sorted(PLACES))
def test_named_place_is_in_the_right_domain(rings, label):
    lon, lat, want = PLACES[label]
    assert _domain_at(rings, lon, lat) == [want]


# ---------------------------------------------------------------------------
# The smoothed Midtown / West Nashville line near Belle Meade
# ---------------------------------------------------------------------------

def _midtown_west_line(rings):
    west, midtown = rings['West Nashville'], set(rings['Midtown'])
    return [p for p in west if p in midtown]


def test_midtown_west_line_near_belle_meade_is_smooth(rings):
    band = [p for p in _midtown_west_line(rings)
            if 36.0937 * M_LAT <= p[1] <= 36.1315 * M_LAT]            # I-440 down to Harding Place
    assert len(band) >= 5
    west = rings['West Nashville']
    for i, p in enumerate(west):
        if p not in band:
            continue
        a, b = west[i - 1], west[(i + 1) % len(west)]
        v1, v2 = (a[0] - p[0], a[1] - p[1]), (b[0] - p[0], b[1] - p[1])
        cos = (v1[0] * v2[0] + v1[1] * v2[1]) / (math.hypot(*v1) * math.hypot(*v2))
        turn = 180 - math.degrees(math.acos(max(-1.0, min(1.0, cos))))
        assert turn <= 45, f'a {turn:.0f} degree kink at {p[0] / M_LON:.4f}, {p[1] / M_LAT:.4f}'
    # The staircase used to reach -86.845 (and -86.857 at Belle Meade itself).
    assert min(p[0] for p in band) / M_LON > -86.842


def test_belle_meade_and_saint_thomas_west_have_clear_room_inside_west_nashville(rings):
    midtown = rings['Midtown']
    for label, clear_m in (('Saint Thomas West Hospital', 600), ('Belle Meade', 200),
                           ('Belle Meade Country Club', 100)):
        lon, lat, want = PLACES[label]
        assert want == 'West Nashville'
        assert _domain_at(rings, lon, lat) == ['West Nashville']
        assert _dist_to_ring(_m((lon, lat)), midtown) >= clear_m, label
    for label in ('Green Hills', 'Forest Hills'):
        lon, lat, _ = PLACES[label]
        assert _dist_to_ring(_m((lon, lat)), rings['West Nashville']) >= 1000, label


# ---------------------------------------------------------------------------
# The simplification (a shared topology, not nine separate polygons)
# ---------------------------------------------------------------------------

def test_every_source_vertex_is_within_the_tolerance_of_the_served_border(build, rings):
    source = json.loads(BORDERS.read_text(encoding='utf-8'))
    tolerance = build.SIMPLIFY_TOLERANCE_M
    assert 10 <= tolerance <= 15
    worst = 0.0
    for feature in source['features']:
        name = feature['properties']['name']
        for c in feature['geometry']['coordinates'][0]:
            worst = max(worst, _dist_to_ring(_m(c), rings[name]))
    assert worst <= tolerance + 0.5, f'a vertex moved {worst:.1f} m'


def test_simplified_borders_are_much_smaller_than_the_source(build, served):
    prov = served['provenance']
    source = json.loads(BORDERS.read_text(encoding='utf-8'))
    n_source = sum(len(f['geometry']['coordinates'][0]) - 1 for f in source['features'])
    n_served = sum(len(f['geometry']['coordinates'][0]) - 1 for f in _domain_features(served).values())
    assert prov['borders_source_vertices'] == n_source
    assert prov['borders_vertices'] == n_served
    assert n_served < 0.55 * n_source


def test_simplifying_nine_polygons_one_by_one_would_open_gaps_and_overlaps(build):
    """Why the build script works on shared arcs: Douglas-Peucker per polygon moves a
    shared edge differently in each neighbour."""
    source = json.loads(BORDERS.read_text(encoding='utf-8'))
    alone = {}
    for feature in source['features']:
        ring = [tuple(c) for c in feature['geometry']['coordinates'][0][:-1]]
        alone[feature['properties']['name']] = build.simplify_line(ring + ring[:1], build.SIMPLIFY_TOLERANCE_M)[:-1]
    rings = {n: [_m(c) for c in r] for n, r in alone.items()}
    rings = {n: (r if _area(r) > 0 else r[::-1]) for n, r in rings.items()}
    assert topology_problems(rings), 'independent simplification should break the shared edges'


def test_shared_arcs_come_out_identical_for_both_neighbours(build):
    # Two squares sharing a jagged edge: simplified together they still match.
    jag = [(1.0, 0.0), (1.00002, 0.00003), (0.99999, 0.00006), (1.00001, 0.00009), (1.0, 0.0001)]
    left = [(0.0, 0.0), *jag, (0.0, 0.0001)]
    right = [(2.0, 0.0), (2.0, 0.0001), *reversed(jag)]
    out = build.simplify_rings({'L': left, 'R': right}, 12.0)
    shared_l = [p for p in out['L'] if p[0] in (1.0, 1.00002, 0.99999, 1.00001)]
    shared_r = [p for p in out['R'] if p[0] in (1.0, 1.00002, 0.99999, 1.00001)]
    assert set(shared_l) == set(shared_r)
    assert (1.0, 0.0) in out['L'] and (1.0, 0.0001) in out['L']        # the nodes never move
    assert len(shared_l) <= 3                                          # and the jag was thinned


def test_a_border_edge_shared_by_three_domains_is_refused(build):
    square = [(0.0, 0.0), (0.001, 0.0), (0.001, 0.001), (0.0, 0.001)]
    with pytest.raises(ValueError, match='at most two'):
        build.build_arcs({'A': square, 'B': square[::-1], 'C': square})


def test_borders_file_with_a_wrong_name_is_refused(build, tmp_path):
    data = json.loads(BORDERS.read_text(encoding='utf-8'))
    data['features'][0]['properties']['name'] = 'Not A Domain'
    path = tmp_path / 'borders.geojson'
    path.write_text(json.dumps(data), encoding='utf-8')
    with pytest.raises(ValueError, match='disagree about the domain names'):
        build.apply_borders(build.convert_kml(KML), path)


# ---------------------------------------------------------------------------
# The same checks must fail for the original hand-drawn polygons
# ---------------------------------------------------------------------------

def test_place_checks_fail_for_the_original_kml_polygons(old_collection, old_rings):
    """The hand-drawn polygons shared their edges cleanly but put real places in the
    wrong domain. The same place checks must catch that."""
    wrong = place_problems(old_rings)
    assert any(p.startswith('Crieve Hall') for p in wrong)          # was in Midtown
    assert any(p.startswith('Glencliff') for p in wrong)            # was in Antioch
    assert any(p.startswith('Wedgewood-Houston') for p in wrong)    # was in South Nashville
    assert len(wrong) == 3, wrong                                   # and nothing else was wrong


def _shift_shared_vertex(rings, name, other, dx_m, dy_m):
    """Move one vertex that ``name`` shares with ``other``, in ``name`` only."""
    ring = list(rings[name])
    shared = [i for i, p in enumerate(ring) if p in set(rings[other])]
    i = shared[len(shared) // 2]
    ring[i] = (ring[i][0] + dx_m, ring[i][1] + dy_m)
    return {**rings, name: ring}


def test_the_topology_and_overlap_checks_catch_a_gap_and_an_overlap(rings):
    assert topology_problems(rings) == [] and overlap_problems(rings) == []
    # Pull Midtown's end of the shared edge 150 m into West Nashville: a sliver of overlap.
    overlapped = _shift_shared_vertex(rings, 'Midtown', 'West Nashville', -150.0, 0.0)
    assert topology_problems(overlapped)
    # Pull it 150 m the other way, away from West Nashville: a sliver of gap.
    gapped = _shift_shared_vertex(rings, 'Midtown', 'West Nashville', 150.0, 0.0)
    assert topology_problems(gapped)
    assert any('loops' in p or 'opposite' in p or 'outline' in p for p in topology_problems(gapped))


def test_the_overlap_scan_sees_a_domain_pushed_over_its_neighbour(rings):
    # Slide all of Downtown 400 m east over East Nashville and Midtown.
    pushed = {**rings, 'Downtown': [(x + 400.0, y) for x, y in rings['Downtown']]}
    assert overlap_problems(pushed)


def test_the_belle_meade_checks_fail_for_the_unsmoothed_line():
    """The owner-approved draft, before smoothing, had a staircase, a 232 m margin at
    Saint Thomas West and the Belle Meade pin 9 m from the line. A staircase like that
    must trip the kink check."""
    west = [(-86.8403, 36.1294), (-86.8439, 36.1276), (-86.8420, 36.1252), (-86.8353, 36.1245),
            (-86.8374, 36.1096), (-86.8431, 36.1101), (-86.8450, 36.1107), (-86.8450, 36.1038),
            (-86.8395, 36.1034), (-86.8398, 36.0928)]
    turns = []
    for a, p, b in zip(west, west[1:], west[2:]):
        v1, v2 = (_m(a)[0] - _m(p)[0], _m(a)[1] - _m(p)[1]), (_m(b)[0] - _m(p)[0], _m(b)[1] - _m(p)[1])
        cos = (v1[0] * v2[0] + v1[1] * v2[1]) / (math.hypot(*v1) * math.hypot(*v2))
        turns.append(180 - math.degrees(math.acos(max(-1.0, min(1.0, cos)))))
    assert max(turns) > 45
    assert min(p[0] for p in west) < -86.842
