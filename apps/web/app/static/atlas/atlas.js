/* MCbN atlas: MapLibre GL over OpenFreeMap vector tiles (#627), plus haven pins (#497).
 *
 * Everything from the server is data. Names and descriptions only ever reach
 * the page through textContent (and Popup.setText), never as markup. The one
 * HTML string in this file is the attribution line, a constant of this file.
 * A haven pin's label and description are typed by a player: they are set with
 * textContent (or the value property of a form field) and nothing else.
 *
 * Failure states are deliberate:
 *  - tiles fail to load: the domains, sewers and merits are GeoJSON layers on a
 *    plain background and the label glyphs are vendored, so they still draw;
 *    a notice says the street map is missing.
 *  - no WebGL (or the library did not load): no map at all, a notice, and the
 *    search, the filters and the list work as before.
 */
(function () {
  'use strict';

  var root = document.getElementById('atlas');
  if (!root) return;

  var els = {
    status: document.getElementById('atlas-status'),
    tilesWarning: document.getElementById('atlas-tiles-warning'),
    nomapWarning: document.getElementById('atlas-nomap-warning'),
    layers: document.getElementById('atlas-layers'),
    legend: document.getElementById('atlas-legend'),
    list: document.getElementById('atlas-list'),
    detail: document.getElementById('atlas-detail'),
    search: document.getElementById('atlas-search'),
    count: document.getElementById('atlas-count'),
    results: document.getElementById('atlas-results'),
    chips: document.getElementById('atlas-chips'),
    toolbar: document.getElementById('atlas-toolbar'),
    haven: document.getElementById('atlas-haven'),
    havenForm: document.getElementById('atlas-haven-form'),
    havenChar: document.getElementById('atlas-haven-char'),
    havenLabel: document.getElementById('atlas-haven-label'),
    havenDesc: document.getElementById('atlas-haven-desc'),
    havenPos: document.getElementById('atlas-haven-pos'),
    havenLat: document.getElementById('atlas-haven-lat'),
    havenLng: document.getElementById('atlas-haven-lng'),
    havenPick: document.getElementById('atlas-haven-pick'),
    havenCentre: document.getElementById('atlas-haven-centre'),
    havenSave: document.getElementById('atlas-haven-save'),
    havenRemove: document.getElementById('atlas-haven-remove'),
    havenNote: document.getElementById('atlas-haven-note'),
    havenReadonly: document.getElementById('atlas-haven-readonly'),
    havenNone: document.getElementById('atlas-haven-none'),
    havenArm: document.getElementById('atlas-haven-arm'),
    wrap: document.getElementById('atlas-wrap'),
    stage: document.getElementById('atlas-stage'),
    map: document.getElementById('atlas-map'),
    prov: document.getElementById('atlas-provenance')
  };
  var cfg = {
    dataUrl: root.getAttribute('data-data-url'),
    tilesUrl: root.getAttribute('data-tiles-url'),
    glyphsUrl: root.getAttribute('data-glyphs-url'),
    iconsUrl: root.getAttribute('data-icons-url'),
    havenUrl: root.getAttribute('data-haven-url')
  };

  // ---- Look ---------------------------------------------------------------

  var DOMAIN_COLOURS = {
    'Downtown': '#e5535b', 'Midtown': '#c77dff', 'East Nashville': '#4cc9b0',
    'North Nashville': '#f2a65a', 'South Nashville': '#5aa9e6', 'West Nashville': '#8bc34a',
    'Madison': '#ff8fab', 'Donelson': '#ffd166', 'Antioch': '#9aa5ff'
  };
  var SPARE_COLOURS = ['#e0e0e0', '#ffadad', '#caffbf', '#9bf6ff', '#bdb2ff'];
  var NEUTRAL = '#cfd2da';
  var SEWER_COLOUR = '#d9a441';
  var HAVEN_COLOUR = '#ffe27a';
  var INK = '#12141a';

  // Merit type -> Bootstrap Icons file (vendored, MIT). Unknown types get the pin.
  var MERIT_ICONS = {
    'Nightlife': 'music-note-beamed', 'Shelter': 'house-heart-fill', 'City Hall': 'bank2',
    'Cultural Landmark': 'star-fill', 'Police Station': 'shield-fill', 'Transit': 'bus-front-fill',
    'Hospital': 'hospital-fill', 'Campus': 'mortarboard-fill', 'Back Alleys': 'signpost-split-fill',
    'Transitions': 'arrow-repeat', 'Prison': 'lock-fill', 'Funerary': 'flower1',
    'Marketplace': 'shop', 'Gated Community': 'gem', 'Members Only': 'key-fill',
    'Abandoned Building': 'building-fill-slash', 'Firehouse': 'fire', 'Apartment Towers': 'buildings-fill'
  };
  var FALLBACK_ICON = 'geo-alt-fill';

  // Attribution is required by OpenFreeMap, OpenMapTiles and OpenStreetMap, and
  // stays visible (not collapsed behind an (i) button), including when the tiles
  // fail. MapLibre's own control is off: it would also show the TileJSON's copy
  // of this line, and it builds links from HTML strings. This one is built from
  // nodes, so its links can carry rel="noopener noreferrer".
  var ATTRIBUTION = [
    { text: 'OpenFreeMap', href: 'https://openfreemap.org' }, ' ',
    { text: '\u00a9 OpenMapTiles', href: 'https://www.openmaptiles.org/' }, ' Data from ',
    { text: 'OpenStreetMap', href: 'https://www.openstreetmap.org/copyright' }
  ];

  var HOME = [-86.78, 36.16];
  var REDUCED_MOTION = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ---- Small helpers --------------------------------------------------------

  // A wiki link must stay on this site (also under a mount prefix).
  function sameOriginPath(url) {
    if (typeof url !== 'string' || url.charAt(0) !== '/' || url.charAt(1) === '/') return false;
    try { return new URL(url, window.location.href).origin === window.location.origin; }
    catch (e) { return false; }
  }

  function el(tag, props, children) {
    var node = document.createElement(tag);
    Object.keys(props || {}).forEach(function (k) {
      if (k === 'text') node.textContent = props[k];
      else if (k === 'class') node.className = props[k];
      else node.setAttribute(k, props[k]);
    });
    (children || []).forEach(function (c) { node.appendChild(c); });
    return node;
  }

  function swatch(colour, cls) {
    var s = el('span', { class: 'atlas-swatch ' + (cls || ''), 'aria-hidden': 'true' });
    s.style.background = colour;
    return s;
  }

  function absolute(path) { return new URL(path, window.location.href).href; }

  // ---- Records: the data endpoint's features, parsed once ---------------------

  var state = {
    records: [], byId: {}, layers: [], coteries: [],
    enabled: {}, query: '', kind: 'All', selectedId: null, hoverDomain: null, origin: null,
    // Haven pins: what this viewer may see and do (from the data endpoint), the
    // street map's state (a spot can only be chosen when it has loaded) and the
    // form's draft position.
    havens: null, street: 'unknown', placing: false, draft: null, confirmRemove: null
  };

  function colourForDomain(name, index) {
    return DOMAIN_COLOURS[name] || SPARE_COLOURS[index % SPARE_COLOURS.length];
  }

  function buildRecords(data) {
    var domainIndex = 0;
    state.records = data.geojson.features.map(function (f) {
      var p = f.properties, desc = String(p.description || '');
      var dm = /^Domain: (.+)$/m.exec(desc);
      var mm = /^Merit: (.+?) (•+)/m.exec(desc);
      var rec = {
        id: p.id, layer: p.layer, feature: f,
        name: String(p.name || '').replace(/^The Sewers: /, ''),
        // The Domain/Merit/Territory lines are shown in the card's subtitle.
        body: desc.split('\n').filter(function (l) { return !/^(Merit|Domain|Territory): /.test(l); }).join('\n'),
        domain: dm ? dm[1].trim() : '', merit: mm ? mm[1] : '', dots: mm ? mm[2] : '',
        colour: NEUTRAL, icon: FALLBACK_ICON
      };
      if (rec.layer === 'domains') { rec.colour = colourForDomain(rec.name, domainIndex); domainIndex += 1; }
      else if (rec.layer === 'sewers') rec.colour = SEWER_COLOUR;
      else if (rec.layer === 'merits') {
        rec.icon = MERIT_ICONS[rec.merit] || FALLBACK_ICON;
      }
      return rec;
    });
    var domainColour = {};
    state.records.forEach(function (r) { if (r.layer === 'domains') domainColour[r.name] = r.colour; });
    state.records.forEach(function (r) {
      if (r.layer === 'merits') r.colour = domainColour[r.domain] || NEUTRAL;
      state.byId[r.id] = r;
    });
    state.records.forEach(function (r) {
      if (r.layer === 'domains') {
        r.meritCount = state.records.filter(function (m) { return m.layer === 'merits' && m.domain === r.name; }).length;
      }
    });
  }

  function recordsOf(layer) {
    return state.records.filter(function (r) { return r.layer === layer; });
  }

  function haystack(r) {
    return (r.name + ' ' + r.merit + ' ' + r.domain + ' ' + r.body + ' ' + (r.character || '')).toLowerCase();
  }
  function matchesQuery(r) { return !state.query || haystack(r).indexOf(state.query) !== -1; }
  function matchesKind(r) { return r.layer !== 'merits' || state.kind === 'All' || (r.merit || 'Other') === state.kind; }
  // What the viewer asked to see. Domains are context: they stay on the map
  // (and in the list) while a search or merit filter narrows the pins.
  function shown(r) {
    if (r.layer === 'domains') return true;
    return matchesQuery(r) && matchesKind(r);
  }
  function listShown(r) {
    if (r.layer === 'domains') return matchesQuery(r);
    return shown(r);
  }

  function layerLabel(id) {
    var l = state.layers.filter(function (x) { return x.id === id; })[0];
    return l ? l.label : id;
  }

  function subtitle(r) {
    if (r.layer === 'domains') return 'Domain, ' + r.meritCount + (r.meritCount === 1 ? ' merit' : ' merits');
    if (r.layer === 'merits') return (r.merit ? r.merit + ' ' + r.dots : 'Merit') + (r.domain ? ', ' + r.domain : '');
    if (r.layer === 'havens') return 'Haven, ' + r.character;
    return layerLabel('sewers');
  }

  // ---- Map geometry helpers ---------------------------------------------------

  function outerRing(f) {
    var g = f.geometry;
    if (g.type === 'Polygon') return g.coordinates[0];
    if (g.type === 'MultiPolygon') return g.coordinates[0][0];
    return [];
  }

  function boundsOf(f) {
    var b = new maplibregl.LngLatBounds();
    (function add(c) {
      if (typeof c[0] === 'number') b.extend([c[0], c[1]]); else c.forEach(add);
    })(f.geometry.coordinates);
    return b;
  }

  // Where to write a domain's name: the point inside the border that is
  // farthest from the border and from every merit pin, so a label is not
  // written across a cluster of pins. Grid search; the polygons are small.
  function labelPoint(ring, pins, otherLabels) {
    var k = Math.cos(HOME[1] * Math.PI / 180);
    var P = ring.map(function (c) { return [c[0] * k, c[1]]; });
    var Q = pins.map(function (c) { return [c[0] * k, c[1]]; });
    var L = (otherLabels || []).map(function (c) { return [c[0] * k, c[1]]; });
    var minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    P.forEach(function (c) {
      minX = Math.min(minX, c[0]); maxX = Math.max(maxX, c[0]);
      minY = Math.min(minY, c[1]); maxY = Math.max(maxY, c[1]);
    });
    var step = Math.max(maxX - minX, maxY - minY) / 70, best = null, bestScore = -1;
    function inside(x, y) {
      var yes = false;
      for (var i = 0, j = P.length - 1; i < P.length; j = i++) {
        if ((P[i][1] > y) !== (P[j][1] > y) &&
            x < (P[j][0] - P[i][0]) * (y - P[i][1]) / (P[j][1] - P[i][1]) + P[i][0]) yes = !yes;
      }
      return yes;
    }
    function edgeDistance(x, y) {
      var d = Infinity;
      for (var i = 0, j = P.length - 1; i < P.length; j = i++) {
        var ax = P[j][0], ay = P[j][1], bx = P[i][0], by = P[i][1];
        var dx = bx - ax, dy = by - ay, len = dx * dx + dy * dy;
        var t = len ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / len)) : 0;
        d = Math.min(d, Math.hypot(x - (ax + t * dx), y - (ay + t * dy)));
      }
      return d;
    }
    for (var x = minX; x <= maxX; x += step) {
      for (var y = minY; y <= maxY; y += step) {
        if (!inside(x, y)) continue;
        var score = edgeDistance(x, y);
        for (var q = 0; q < Q.length && score > bestScore; q++) {
          score = Math.min(score, Math.hypot(x - Q[q][0], y - Q[q][1]));
        }
        // A name is wide, so count another name as closer than it is.
        for (var l = 0; l < L.length && score > bestScore; l++) {
          score = Math.min(score, Math.hypot(x - L[l][0], y - L[l][1]) * 0.3);
        }
        if (score > bestScore) { bestScore = score; best = [x / k, y]; }
      }
    }
    return best || ring[0];
  }

  function featureCollection(features) { return { type: 'FeatureCollection', features: features }; }

  function mapSources() {
    var pins = recordsOf('merits').map(function (r) { return r.feature.geometry.coordinates; });
    var domains = recordsOf('domains');
    // Two passes: place each name away from the pins, then again away from the
    // other names' first positions so neighbours' names do not touch.
    var rings = domains.map(function (r) { return outerRing(r.feature); });
    var first = rings.map(function (ring) { return labelPoint(ring, pins, []); });
    var labelAt = rings.map(function (ring, i) {
      return labelPoint(ring, pins, first.filter(function (_, j) { return j !== i; }));
    });
    var sewerLines = [], outfalls = [];
    recordsOf('sewers').forEach(function (r) {
      var f = { type: 'Feature', properties: { id: r.id, name: r.name }, geometry: r.feature.geometry };
      (r.feature.geometry.type === 'Point' ? outfalls : sewerLines).push(f);
    });
    return {
      domains: featureCollection(domains.map(function (r) {
        return { type: 'Feature', properties: { id: r.id, name: r.name, colour: r.colour }, geometry: r.feature.geometry };
      })),
      labels: featureCollection(domains.map(function (r, i) {
        return { type: 'Feature', properties: { name: r.name },
          geometry: { type: 'Point', coordinates: labelAt[i] } };
      })),
      lines: featureCollection(sewerLines),
      outfalls: featureCollection(outfalls),
      merits: featureCollection(recordsOf('merits').map(function (r) {
        return { type: 'Feature', properties: { id: r.id, name: r.name, colour: r.colour, icon: r.icon },
          geometry: r.feature.geometry };
      })),
      havens: havenCollection(),
      draft: draftCollection()
    };
  }

  // Haven pins and the unsaved spot being chosen. Both are built from records and
  // state the page holds; neither carries a label or description to the map.
  function havenCollection() {
    return featureCollection(recordsOf('havens').map(function (r) {
      return { type: 'Feature', properties: { id: r.id, name: r.name }, geometry: r.feature.geometry };
    }));
  }
  function draftCollection() {
    return featureCollection(state.draft ? [{ type: 'Feature', properties: {},
      geometry: { type: 'Point', coordinates: [state.draft.lng, state.draft.lat] } }] : []);
  }
  function pushHavenSources() {
    if (!map || !mapReady) return;
    var h = map.getSource && map.getSource('havens'), d = map.getSource && map.getSource('haven-draft');
    if (h) h.setData(havenCollection());
    if (d) d.setData(draftCollection());
  }

  // ---- The map ----------------------------------------------------------------

  var map = null, mapReady = false, popup = null, tileErrors = 0, attribution = null;
  var LAYER_GROUPS = {
    domains: ['dom-fill', 'dom-fill-hover', 'dom-fill-sel', 'dom-casing', 'dom-line',
              'dom-sel-casing', 'dom-sel', 'dom-label'],
    sewers: ['sewer-line', 'sewer-sel', 'outfall'],
    merits: ['merit-dot', 'merit-sel', 'merit-icon'],
    havens: ['haven-dot', 'haven-sel']
  };

  function road(id, classes, colour, width, minzoom) {
    return {
      id: id, type: 'line', source: 'o', 'source-layer': 'transportation', minzoom: minzoom || 0,
      filter: ['in', ['get', 'class'], ['literal', classes]],
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: {
        'line-color': colour,
        'line-width': ['interpolate', ['exponential', 1.5], ['zoom'], 9, width * 0.4, 13, width * 1.6, 17, width * 9]
      }
    };
  }

  function buildStyle(src) {
    var none = ['==', ['get', 'id'], ''];
    return {
      version: 8,
      glyphs: absolute(cfg.glyphsUrl) + '{fontstack}/{range}.pbf',
      sources: {
        o: { type: 'vector', url: cfg.tilesUrl },
        domains: { type: 'geojson', data: src.domains },
        labels: { type: 'geojson', data: src.labels },
        lines: { type: 'geojson', data: src.lines },
        outfalls: { type: 'geojson', data: src.outfalls },
        merits: { type: 'geojson', data: src.merits },
        havens: { type: 'geojson', data: src.havens },
        'haven-draft': { type: 'geojson', data: src.draft }
      },
      layers: [
        { id: 'bg', type: 'background', paint: { 'background-color': '#171a21' } },
        { id: 'park', type: 'fill', source: 'o', 'source-layer': 'park', paint: { 'fill-color': '#1b2822' } },
        { id: 'wood', type: 'fill', source: 'o', 'source-layer': 'landcover',
          filter: ['in', ['get', 'class'], ['literal', ['wood', 'grass']]],
          paint: { 'fill-color': '#1a231f', 'fill-opacity': 0.7 } },
        // Domain tint sits under water and roads so the street map stays crisp.
        { id: 'dom-fill', type: 'fill', source: 'domains',
          paint: { 'fill-color': ['get', 'colour'], 'fill-opacity': 0.13 } },
        { id: 'dom-fill-hover', type: 'fill', source: 'domains', filter: none,
          paint: { 'fill-color': ['get', 'colour'], 'fill-opacity': 0.12 } },
        { id: 'dom-fill-sel', type: 'fill', source: 'domains', filter: none,
          paint: { 'fill-color': ['get', 'colour'], 'fill-opacity': 0.17 } },
        { id: 'water', type: 'fill', source: 'o', 'source-layer': 'water', paint: { 'fill-color': '#2b4a63' } },
        { id: 'waterway', type: 'line', source: 'o', 'source-layer': 'waterway', minzoom: 11,
          paint: { 'line-color': '#2b4a63', 'line-width': 1.2 } },
        { id: 'building', type: 'fill', source: 'o', 'source-layer': 'building', minzoom: 13.5,
          paint: { 'fill-color': '#2a2e39' } },
        road('road-minor', ['minor', 'service'], '#2d323e', 0.8, 12.5),
        road('road-mid', ['secondary', 'tertiary'], '#3a404e', 1, 10.5),
        road('road-major', ['primary', 'trunk'], '#4b5263', 1.4),
        road('road-motorway', ['motorway'], '#77706a', 2),
        // Borders: every domain first, then the selected one on top, so a
        // neighbour's border never hides it.
        { id: 'dom-casing', type: 'line', source: 'domains', layout: { 'line-join': 'round' },
          paint: { 'line-color': INK, 'line-width': 6, 'line-opacity': 0.7 } },
        { id: 'dom-line', type: 'line', source: 'domains', layout: { 'line-join': 'round' },
          paint: { 'line-color': ['get', 'colour'], 'line-width': 2.2 } },
        { id: 'dom-sel-casing', type: 'line', source: 'domains', filter: none, layout: { 'line-join': 'round' },
          paint: { 'line-color': INK, 'line-width': 8 } },
        { id: 'dom-sel', type: 'line', source: 'domains', filter: none, layout: { 'line-join': 'round' },
          paint: { 'line-color': ['get', 'colour'], 'line-width': 4.5 } },
        { id: 'sewer-line', type: 'line', source: 'lines',
          layout: { 'line-cap': 'butt', 'line-join': 'round' },
          paint: { 'line-color': SEWER_COLOUR, 'line-width': 3, 'line-dasharray': [2, 1.5] } },
        { id: 'sewer-sel', type: 'line', source: 'lines', filter: none,
          layout: { 'line-cap': 'butt', 'line-join': 'round' },
          paint: { 'line-color': '#fff', 'line-width': 4.5, 'line-dasharray': [2, 1.5] } },
        { id: 'outfall', type: 'circle', source: 'outfalls',
          paint: { 'circle-radius': 5, 'circle-color': SEWER_COLOUR, 'circle-stroke-color': INK, 'circle-stroke-width': 2 } },
        { id: 'road-names', type: 'symbol', source: 'o', 'source-layer': 'transportation_name', minzoom: 12.5,
          layout: { 'symbol-placement': 'line', 'text-field': ['coalesce', ['get', 'name:en'], ['get', 'name']],
                    'text-font': ['Noto Sans Regular'], 'text-size': 11 },
          paint: { 'text-color': '#a9adb8', 'text-halo-color': '#171a21', 'text-halo-width': 1.5 } },
        { id: 'place-names', type: 'symbol', source: 'o', 'source-layer': 'place', minzoom: 12,
          filter: ['in', ['get', 'class'], ['literal', ['suburb', 'neighbourhood', 'quarter']]],
          layout: { 'text-field': ['get', 'name'], 'text-font': ['Noto Sans Regular'], 'text-size': 12 },
          paint: { 'text-color': '#c4c7d0', 'text-halo-color': '#171a21', 'text-halo-width': 1.5 } },
        // Pins: small dots zoomed out, bigger with the merit's icon zoomed in.
        { id: 'merit-dot', type: 'circle', source: 'merits',
          paint: {
            'circle-color': ['get', 'colour'], 'circle-stroke-color': INK, 'circle-stroke-width': 2,
            'circle-radius': ['interpolate', ['linear'], ['zoom'], 9, 3, 11, 4.5, 11.6, 5, 12.2, 11, 14, 14, 16, 15]
          } },
        { id: 'merit-sel', type: 'circle', source: 'merits', filter: none,
          paint: {
            'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2.5,
            'circle-radius': ['interpolate', ['linear'], ['zoom'], 9, 7, 11.6, 8, 12.2, 15, 14, 18, 16, 19]
          } },
        // Haven pins sit above the merits: larger, pale yellow, with a dark outline.
        { id: 'haven-dot', type: 'circle', source: 'havens',
          paint: {
            'circle-color': HAVEN_COLOUR, 'circle-stroke-color': INK, 'circle-stroke-width': 3,
            'circle-radius': ['interpolate', ['linear'], ['zoom'], 9, 6, 11, 7.5, 12.2, 11, 14, 15, 16, 18]
          } },
        { id: 'haven-sel', type: 'circle', source: 'havens', filter: none,
          paint: {
            'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': '#fff', 'circle-stroke-width': 3,
            'circle-radius': ['interpolate', ['linear'], ['zoom'], 9, 10, 12.2, 16, 14, 20, 16, 23]
          } },
        // The spot being chosen, before it is saved: a ring, not a pin.
        { id: 'haven-draft', type: 'circle', source: 'haven-draft',
          paint: {
            'circle-color': 'rgba(255,226,122,0.35)', 'circle-stroke-color': HAVEN_COLOUR,
            'circle-stroke-width': 3, 'circle-radius': 13
          } },
        // Domain names go on top of the pins, at the spot farthest from them.
        { id: 'dom-label', type: 'symbol', source: 'labels', maxzoom: 13.5,
          layout: {
            'text-field': ['upcase', ['get', 'name']], 'text-font': ['Noto Sans Bold'],
            'text-size': ['interpolate', ['linear'], ['zoom'], 9, 11, 12, 17],
            'text-letter-spacing': 0.1, 'text-max-width': 7,
            'text-allow-overlap': true, 'text-ignore-placement': true
          },
          paint: {
            'text-color': '#fff', 'text-halo-color': INK, 'text-halo-width': 2,
            'text-opacity': ['interpolate', ['linear'], ['zoom'], 12.5, 1, 13.5, 0]
          } }
      ]
    };
  }

  function webglAvailable() {
    try {
      var c = document.createElement('canvas');
      return !!(c.getContext('webgl2') || c.getContext('webgl'));
    } catch (e) { return false; }
  }

  function noMap(reasonShown) {
    root.classList.remove('has-map');
    root.classList.add('no-map');
    els.map.hidden = true;
    if (reasonShown !== false) els.nomapWarning.classList.remove('d-none');
    if (map) { try { map.remove(); } catch (e) { /* already gone */ } }
    if (attribution && attribution.parentNode) attribution.parentNode.removeChild(attribution);
    attribution = null;
    map = null; mapReady = false;
    state.street = 'none'; state.placing = false;
    updateHaven();
  }

  function showTilesWarning(on) { els.tilesWarning.classList.toggle('d-none', !on); }

  function loadIcons() {
    var names = {};
    state.records.forEach(function (r) { if (r.layer === 'merits') names[r.icon] = true; });
    var pending = Object.keys(names).map(function (name) {
      return new Promise(function (resolve) {
        var img = new Image();
        img.onload = function () {
          try {
            var c = document.createElement('canvas');
            c.width = c.height = 48;
            var g = c.getContext('2d');
            g.drawImage(img, 0, 0, 48, 48);
            if (map && !map.hasImage(name)) map.addImage(name, g.getImageData(0, 0, 48, 48), { pixelRatio: 2 });
          } catch (e) { /* the pin stays a plain dot */ }
          resolve();
        };
        img.onerror = resolve;
        img.src = cfg.iconsUrl + name + '.svg';
      });
    });
    Promise.all(pending).then(function () {
      if (!map || map.getLayer('merit-icon')) return;
      map.addLayer({
        id: 'merit-icon', type: 'symbol', source: 'merits', minzoom: 12.2,
        layout: {
          'icon-image': ['get', 'icon'], 'icon-allow-overlap': true, 'icon-ignore-placement': true,
          'icon-size': ['interpolate', ['linear'], ['zoom'], 12.2, 0.42, 14, 0.62, 16, 0.7]
        }
      }, 'dom-label');
      applyToMap();
    });
  }

  function createMap(src) {
    if (typeof maplibregl === 'undefined' || !webglAvailable()) { noMap(); return; }
    try {
      map = new maplibregl.Map({
        container: els.map,
        style: buildStyle(src),
        center: HOME, zoom: 10,
        minZoom: 8, maxZoom: 18,
        attributionControl: false,
        dragRotate: false, pitchWithRotate: false, touchPitch: false
      });
    } catch (e) { noMap(); return; }
    map.touchZoomRotate.disableRotation();
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');
    attribution = el('div', { class: 'atlas-attrib' });
    ATTRIBUTION.forEach(function (part) {
      if (typeof part === 'string') attribution.appendChild(document.createTextNode(part));
      else attribution.appendChild(el('a', { text: part.text, href: part.href, target: '_blank', rel: 'noopener noreferrer' }));
    });
    els.stage.appendChild(attribution);
    root.classList.add('has-map');
    popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 14, className: 'atlas-tip' });

    map.on('style.load', function () {
      mapReady = true;
      applyToMap();
      loadIcons();
      fitAll();
      updateHaven();
    });

    // Tiles are the only thing the map fetches from outside this site.
    map.on('error', function (e) {
      if (!e || e.sourceId !== 'o') return;
      // A missing individual tile (404/204 on a tile request, which carries e.tile)
      // is just empty ground. The same 404 on the source's TileJSON (no e.tile) is
      // the street map being gone, and so is any network failure or 5xx.
      var status = e.error && e.error.status;
      if (e.tile && (status === 404 || status === 204)) return;
      tileErrors += 1;
      showTilesWarning(true);
      state.street = 'failed';
      updateHaven();
    });
    map.on('sourcedata', function (e) {
      if (e.sourceId === 'o' && e.tile) {
        tileErrors = 0; showTilesWarning(false);
        if (state.street !== 'ok') { state.street = 'ok'; updateHaven(); }
      }
    });
    map.on('webglcontextlost', function () { noMap(); });

    function hit(point) {
      var box = [[point.x - 9, point.y - 9], [point.x + 9, point.y + 9]];
      var pin = map.queryRenderedFeatures(box, { layers: ['haven-dot', 'merit-dot', 'outfall', 'sewer-line'] })[0] ||
                map.queryRenderedFeatures(point, { layers: ['dom-fill'] })[0];
      return pin && state.byId[pin.properties.id] ? pin : null;
    }
    map.on('click', function (e) {
      // Choosing a spot for a haven pin takes the click; nothing is selected.
      if (state.placing) { chooseSpot(e.lngLat.lat, e.lngLat.lng, true); return; }
      var h = hit(e.point);
      if (h) select(h.properties.id, h.layer.id === 'dom-fill' ? 'fit' : 'none', { kind: 'map' });
    });
    map.on('mousemove', function (e) {
      var h = hit(e.point);
      map.getCanvas().style.cursor = h ? 'pointer' : '';
      var r = h && state.byId[h.properties.id];
      setHoverDomain(r && r.layer === 'domains' ? r.id : null);
      if (r && r.layer !== 'domains') popup.setLngLat(e.lngLat).setText(r.name).addTo(map);
      else popup.remove();
    });
    map.on('mouseout', function () { popup.remove(); setHoverDomain(null); });
  }

  function idFilter(ids) { return ['in', ['get', 'id'], ['literal', ids]]; }
  function equalsId(id) { return ['==', ['get', 'id'], id || '']; }

  function setHoverDomain(id) {
    if (state.hoverDomain === id) return;
    state.hoverDomain = id;
    if (mapReady) map.setFilter('dom-fill-hover', equalsId(id));
  }

  function kindOf(id) { var r = id && state.byId[id]; return r ? r.layer : ''; }

  // Push the current layers, search, filter and selection to the map.
  function applyToMap() {
    if (!map || !mapReady) return;
    Object.keys(LAYER_GROUPS).forEach(function (group) {
      LAYER_GROUPS[group].forEach(function (id) {
        if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', state.enabled[group] ? 'visible' : 'none');
      });
    });
    var pins = recordsOf('merits').filter(shown).map(function (r) { return r.id; });
    var sewers = recordsOf('sewers').filter(shown).map(function (r) { return r.id; });
    var havens = recordsOf('havens').filter(shown).map(function (r) { return r.id; });
    map.setFilter('haven-dot', idFilter(havens));
    map.setFilter('haven-sel', ['all', equalsId(kindOf(state.selectedId) === 'havens' ? state.selectedId : ''), idFilter(havens)]);
    ['merit-dot', 'merit-icon'].forEach(function (id) { if (map.getLayer(id)) map.setFilter(id, idFilter(pins)); });
    map.setFilter('sewer-line', idFilter(sewers));
    map.setFilter('outfall', idFilter(sewers));
    var sel = state.selectedId && state.byId[state.selectedId];
    var kind = sel ? sel.layer : '';
    map.setFilter('dom-fill-sel', equalsId(kind === 'domains' ? sel.id : ''));
    map.setFilter('dom-sel', equalsId(kind === 'domains' ? sel.id : ''));
    map.setFilter('dom-sel-casing', equalsId(kind === 'domains' ? sel.id : ''));
    // The selection ring only draws on a pin or line that is itself showing.
    map.setFilter('sewer-sel', ['all', equalsId(kind === 'sewers' ? sel.id : ''), idFilter(sewers)]);
    map.setFilter('merit-sel', ['all', equalsId(kind === 'merits' ? sel.id : ''), idFilter(pins)]);
  }

  function mapPadding() {
    var top = (root.classList.contains('has-map') ? els.toolbar.offsetHeight : 0) + 24;
    var bottom = els.detail.hidden ? 40 : els.detail.offsetHeight + 56;
    return { top: top, bottom: bottom, left: 30, right: 30 };
  }

  function fitAll() {
    if (!map) return;
    var b = new maplibregl.LngLatBounds();
    recordsOf('domains').forEach(function (r) { b.extend(boundsOf(r.feature)); });
    if (!b.isEmpty()) map.fitBounds(b, { padding: mapPadding(), duration: 0 });
    else map.jumpTo({ center: HOME, zoom: 10 });
  }

  function focusOn(r) {
    if (!map || !mapReady) return;
    var opts = { padding: mapPadding(), animate: !REDUCED_MOTION };
    if (r.layer === 'merits' || r.feature.geometry.type === 'Point') {
      var c = r.feature.geometry.coordinates;
      map.flyTo({ center: [c[0], c[1]], zoom: Math.max(map.getZoom(), 14), padding: opts.padding,
                  essential: !REDUCED_MOTION });
    } else {
      map.fitBounds(boundsOf(r.feature), { padding: opts.padding, maxZoom: 14, animate: opts.animate });
    }
  }

  // ---- Panel: layers, legend, chips, search, list, card -------------------------

  function renderLayerControls() {
    els.layers.textContent = '';
    state.layers.forEach(function (layer) {
      var id = 'atlas-layer-' + layer.id;
      var cb = el('input', { type: 'checkbox', id: id, class: 'form-check-input mt-1' });
      cb.checked = true;
      cb.addEventListener('change', function () {
        state.enabled[layer.id] = cb.checked;
        refresh();
      });
      var sw = swatch(layer.id === 'sewers' ? SEWER_COLOUR : layer.id === 'merits' ? NEUTRAL :
                      layer.id === 'havens' ? HAVEN_COLOUR : 'transparent', 'is-' + layer.kind);
      if (layer.id === 'domains') {
        sw.style.background = 'linear-gradient(90deg,' +
          recordsOf('domains').map(function (r) { return r.colour; }).join(',') + ')';
      }
      var label = el('label', { for: id }, [sw, el('span', { text: layer.label })]);
      label.appendChild(el('span', { class: 'd-block small text-muted', text: layer.blurb }));
      els.layers.appendChild(el('div', { class: 'atlas-layer-row' }, [cb, label]));
    });
    els.legend.textContent = '';
    els.legend.appendChild(el('span', { class: 'atlas-legend-title', text: 'Pin colour is the merit\u2019s domain: ' }));
    recordsOf('domains').forEach(function (r) {
      els.legend.appendChild(el('span', { class: 'atlas-legend-item' }, [swatch(r.colour, 'is-point'), el('span', { text: r.name })]));
    });
  }

  function renderChips() {
    var counts = {}, total = 0;
    recordsOf('merits').forEach(function (r) {
      var k = r.merit || 'Other';
      counts[k] = (counts[k] || 0) + 1; total += 1;
    });
    var kinds = Object.keys(counts).sort(function (a, b) { return counts[b] - counts[a] || (a < b ? -1 : 1); });
    els.chips.textContent = '';
    ['All'].concat(kinds).forEach(function (k) {
      var b = el('button', { type: 'button', text: k === 'All' ? 'All merits ' + total : k + ' ' + counts[k] });
      b.setAttribute('aria-pressed', k === state.kind ? 'true' : 'false');
      b.setAttribute('data-kind', k);
      b.addEventListener('click', function () { setKind(k); refresh(); });
      els.chips.appendChild(b);
    });
  }

  function setKind(k) {
    state.kind = k;
    Array.prototype.forEach.call(els.chips.children, function (c) {
      c.setAttribute('aria-pressed', c.getAttribute('data-kind') === k ? 'true' : 'false');
    });
  }

  function renderResults() {
    els.results.textContent = '';
    var q = state.query;
    if (!q) { els.results.hidden = true; return; }
    // A name match outranks a mention in somebody's description.
    var found = state.records.filter(function (r) {
      return state.enabled[r.layer] && matchesQuery(r);
    }).sort(function (a, b) {
      var an = a.name.toLowerCase().indexOf(q) === -1 ? 1 : 0, bn = b.name.toLowerCase().indexOf(q) === -1 ? 1 : 0;
      return an - bn;
    });
    found.slice(0, 8).forEach(function (r) {
      var b = el('button', { type: 'button' }, [
        el('span', { class: 'atlas-result-name', text: r.name }),
        el('span', { class: 'atlas-result-sub', text: subtitle(r) })
      ]);
      b.addEventListener('click', function () { chooseResult(r); });
      els.results.appendChild(el('li', {}, [b]));
    });
    if (!found.length) els.results.appendChild(el('li', { class: 'atlas-result-none', text: 'Nothing matches.' }));
    els.results.hidden = false;
  }

  function chooseResult(r) {
    els.search.value = '';
    state.query = '';
    els.results.hidden = true;
    refresh();
    select(r.id, 'focus', { kind: 'search' });
  }

  function renderList() {
    els.list.textContent = '';
    var total = 0;
    state.layers.forEach(function (layer) {
      if (!state.enabled[layer.id]) return;
      var items = [];
      if (layer.id === 'coteries') {
        state.coteries.forEach(function (c) {
          var text = (c.name + ' ' + c.summary).toLowerCase();
          if (state.query && text.indexOf(state.query) === -1) return;
          var li = el('li', { class: 'coterie-item' });
          var a = el('a', { text: c.name });
          if (sameOriginPath(c.wiki_url)) a.setAttribute('href', c.wiki_url);
          li.appendChild(a);
          li.appendChild(el('span', { class: 'atlas-sub', text: c.summary || 'Chronicle Wiki page' }));
          items.push(li);
        });
      } else {
        recordsOf(layer.id).forEach(function (r) {
          if (!listShown(r)) return;
          var btn = el('button', { type: 'button', 'data-id': r.id }, [el('span', { text: r.name })]);
          if (layer.id !== 'domains') btn.appendChild(el('span', { class: 'atlas-sub', text: subtitle(r) }));
          if (r.id === state.selectedId) btn.setAttribute('aria-current', 'true');
          btn.addEventListener('click', function () { select(r.id, 'focus', { kind: 'list', id: r.id }); });
          items.push(el('li', {}, [btn]));
        });
      }
      total += items.length;
      var group = el('div', { class: 'atlas-group' }, [el('h4', { text: layer.label + ' (' + items.length + ')' })]);
      if (items.length) group.appendChild(el('ul', { class: 'atlas-list' }, items));
      else group.appendChild(el('p', { class: 'small text-muted mb-0',
        text: layer.id === 'coteries' && !state.query ? 'No coteries with a wiki page yet.' :
              layer.id === 'havens' && !state.query ? 'No haven pins to show.' : 'Nothing matches.' }));
      els.list.appendChild(group);
    });
    els.count.textContent = state.query ? total + (total === 1 ? ' result' : ' results') : '';
  }

  function renderDetail(r) {
    var card = els.detail;
    card.textContent = '';
    var close = el('button', { type: 'button', class: 'atlas-card-close', 'aria-label': 'Close details', text: '\u00d7' });
    close.addEventListener('click', function () { select(null); });
    card.appendChild(close);
    card.appendChild(el('h3', { id: 'atlas-detail-title', text: r.name }));
    card.appendChild(el('div', { class: 'atlas-card-sub' }, [swatch(r.colour, 'is-square'), el('span', { text: subtitle(r) })]));
    card.appendChild(el('p', { class: 'atlas-desc', text: r.body || 'No description.' }));
    if (r.layer === 'havens') {
      card.appendChild(el('p', { class: 'atlas-card-sub mt-2 mb-0',
        text: 'Only the character\u2019s owner and staff can see this pin.' }));
      var place = havenPlace(r.pin.character_id);
      if (state.havens && state.havens.can_write && place) {
        var actions = el('div', { class: 'atlas-card-actions' });
        var edit = el('button', { type: 'button', text: 'Move or edit this pin' });
        edit.addEventListener('click', function () { editPin(r.pin.character_id); });
        actions.appendChild(edit);
        card.appendChild(actions);
      }
    }
    card.hidden = false;
    card.scrollTop = 0;
  }

  // A pick must never land on something the filters are hiding: a search result
  // outside the active merit chip (or search text, or layer toggle) widens the
  // filters just enough to show it, so the pin, the list entry and the
  // selection ring all appear together.
  function revealInFilters(r) {
    if (!state.enabled[r.layer]) {
      state.enabled[r.layer] = true;
      var cb = document.getElementById('atlas-layer-' + r.layer);
      if (cb) cb.checked = true;
    }
    if (!matchesKind(r)) setKind('All');
    if (state.query && !shown(r)) { els.search.value = ''; state.query = ''; els.results.hidden = true; }
  }

  function restoreFocus(origin) {
    var target = null;
    if (origin && origin.kind === 'list') {
      Array.prototype.forEach.call(els.list.querySelectorAll('button[data-id]'), function (b) {
        if (b.getAttribute('data-id') === origin.id) target = b;
      });
    } else if (origin && origin.kind === 'map' && map) {
      // The canvas is the focusable element (MapLibre gives it tabindex 0); its
      // container div is not, and focusing that would leave focus on <body>.
      target = map.getCanvas();
      if (target && !target.hasAttribute('tabindex')) target.setAttribute('tabindex', '0');
    }
    (target || els.search).focus({ preventScroll: true });
  }

  // how: 'focus' moves the map to it and focus to the card (keyboard and list
  // picks); 'fit' only frames a domain the viewer clicked; 'none' leaves the
  // camera alone. origin says where focus goes back to when the card closes.
  function select(id, how, origin) {
    var r = id && state.byId[id];
    var cardHeld = els.detail === document.activeElement || els.detail.contains(document.activeElement);
    if (r) revealInFilters(r);
    state.selectedId = r ? r.id : null;
    if (r) { state.origin = origin || state.origin; renderDetail(r); }
    else { els.detail.hidden = true; els.detail.textContent = ''; }
    applyToMap();
    renderList();
    if (r && (how === 'focus' || how === 'fit')) focusOn(r);
    if (r && how === 'focus') {
      // The list or search button that was activated is rebuilt, so focus would
      // fall to <body>: move it to the card, which is labelled by its heading.
      els.detail.focus({ preventScroll: true });
      if (root.classList.contains('has-map')) {
        // Chosen from the list under the map (phones): bring the map and card into view.
        var top = els.wrap.getBoundingClientRect().top;
        if (top < 0 || top > window.innerHeight * 0.5) els.wrap.scrollIntoView({ block: 'start', behavior: REDUCED_MOTION ? 'auto' : 'smooth' });
      } else {
        els.detail.scrollIntoView({ block: 'nearest' });
      }
    }
    // Closing: the focused close button (or the rebuilt list button) is gone, so
    // put focus back where the viewer came from.
    if (!r && (cardHeld || document.activeElement === document.body)) restoreFocus(state.origin);
  }

  function refresh() {
    applyToMap();
    renderList();
    renderResults();
  }

  // ---- Haven pins: the form, placing, saving, removing (#497) -----------------------
  //
  // The server decides everything that matters: who owns what, what is active, the
  // bounds, the lengths. This only gathers a position and some text and sends them;
  // its own checks are courtesy, so the person sees a problem before the round trip.

  function havenPlace(characterId) {
    var places = (state.havens && state.havens.places) || [];
    return places.filter(function (p) { return p.id === characterId; })[0] || null;
  }

  function havenPin(characterId) {
    var pins = (state.havens && state.havens.pins) || [];
    return pins.filter(function (p) { return p.character_id === characterId; })[0] || null;
  }

  // Replace the haven records (and so the map, the list and search) with these pins.
  function setPinRecords(pins) {
    state.records = state.records.filter(function (r) { return r.layer !== 'havens'; });
    Object.keys(state.byId).forEach(function (id) { if (state.byId[id].layer === 'havens') delete state.byId[id]; });
    pins.forEach(function (pin) {
      var rec = {
        id: 'haven-' + pin.character_id, layer: 'havens', pin: pin, character: pin.character,
        name: pin.label, body: pin.description || '', domain: '', merit: '', dots: '',
        colour: HAVEN_COLOUR, icon: FALLBACK_ICON,
        feature: { type: 'Feature', properties: { id: 'haven-' + pin.character_id },
          geometry: { type: 'Point', coordinates: [pin.lng, pin.lat] } }
      };
      state.records.push(rec);
      state.byId[rec.id] = rec;
    });
  }

  // kind names a note that the controls own ('street': why a spot cannot be chosen;
  // 'reload': the page is locked until it is reloaded, which nothing else may replace;
  // 'placing': the instruction while a tap is awaited), so they can take it back
  // down without ever erasing a result the person has not read yet.
  var noteKind = '';
  function say(message, bad, kind) {
    // The one place the note is written, so the lock is enforced here and not in every
    // caller: once the page is locked for a reload, only the reload note may be shown.
    if (state.needsReload && kind !== 'reload') return;
    els.havenNote.textContent = message || '';
    els.havenNote.classList.toggle('text-danger', !!bad);
    noteKind = message ? (kind || '') : '';
  }
  function unsay(kind) { if (noteKind === kind) say(''); }

  function formatSpot(lat, lng) { return lat.toFixed(5) + ', ' + lng.toFixed(5); }

  // What a coordinate field shows for a number. Display only: the point that is saved is
  // the exact one in state.draft, never this text.
  function fieldText(n) { return String(Math.round(n * 1e5) / 1e5); }

  // The spot to send: the exact draft (a tap, the map centre, a loaded pin) unless the
  // person has since typed something else into the fields, which then wins. A field that
  // does not hold a number gives { error: ... } and sends nothing.
  function spotToSave() {
    var latText = els.havenLat.value.trim(), lngText = els.havenLng.value.trim();
    var d = state.draft;
    var shown = d && (latText === fieldText(d.lat) || latText === String(d.lat)) &&
      (lngText === fieldText(d.lng) || lngText === String(d.lng));
    if (shown) return { spot: d };
    var typed = typedSpot();
    if (typed) return { spot: typed };
    if (latText || lngText) return { error: 'The latitude and longitude must each be a number.' };
    return { spot: d };
  }

  function parseCoordinate(text) {
    var t = String(text).trim();
    if (!/^-?\d+(\.\d+)?$/.test(t)) return null;
    return parseFloat(t);
  }

  function selectedCharacter() { return parseInt(els.havenChar.value, 10); }

  function inBounds(lat, lng) {
    var b = state.havens.bounds;
    return lat >= b.south && lat <= b.north && lng >= b.west && lng <= b.east;
  }

  // The spot the form currently holds, from its two fields; null if they do not
  // hold a number each.
  function typedSpot() {
    var lat = parseCoordinate(els.havenLat.value), lng = parseCoordinate(els.havenLng.value);
    return lat === null || lng === null ? null : { lat: lat, lng: lng };
  }

  function showDraft() {
    var spot = state.draft;
    els.havenPos.textContent = spot ? 'Spot: ' + formatSpot(spot.lat, spot.lng) : 'No spot chosen yet.';
    pushHavenSources();
  }

  // Set the form's spot (from a map tap, the map centre, or the typed fields).
  function chooseSpot(lat, lng, fromMap) {
    if (!canChooseSpot()) return;
    if (state.havens && !inBounds(lat, lng)) {
      say('That spot is outside the area the atlas covers.', true);
      return;
    }
    state.draft = { lat: lat, lng: lng };
    els.havenLat.value = fieldText(lat);
    els.havenLng.value = fieldText(lng);
    els.havenLat.removeAttribute('aria-invalid'); els.havenLng.removeAttribute('aria-invalid');
    say('Spot chosen. Save the pin to keep it.');
    setPlacing(false);
    showDraft();
    updateHaven();
    if (fromMap && els.haven.getBoundingClientRect().top > window.innerHeight * 0.6) {
      // On a phone the form is under the map: bring it into view to name and save the pin.
      els.haven.scrollIntoView({ block: 'start', behavior: REDUCED_MOTION ? 'auto' : 'smooth' });
    }
  }

  function setPlacing(on) {
    on = !!on && canChooseSpot();
    state.placing = on;
    root.classList.toggle('is-placing', on);
    [els.havenPick, els.havenArm].forEach(function (b) { if (b) b.setAttribute('aria-pressed', on ? 'true' : 'false'); });
    if (on) say('Tap or click the map where the haven is. Press Escape to cancel.', false, 'placing');
    else unsay('placing');
  }

  // The form and the placement are frozen while the page is locked for a reload (it no
  // longer knows what is stored) and while a write is in flight (a character switch then
  // would have its draft replaced when the response arrives). Only the note is exempt:
  // it is gated on needsReload alone, so "Saving..." and failures can still be shown.
  function frozen() { return !!(state.needsReload || state.writing); }

  function canChooseSpot() {
    return !!(state.havens && state.havens.can_write && state.street === 'ok' && map && mapReady) && !frozen();
  }

  // Keep the controls in step with the street map and the selected character.
  function updateHaven() {
    if (!els.havenForm || !state.havens) return;
    var write = state.havens.can_write, places = state.havens.places;
    var choose = canChooseSpot();
    if (!choose && state.placing) setPlacing(false);
    [els.havenPick, els.havenCentre, els.havenLat, els.havenLng].forEach(function (c) { c.disabled = !choose; });
    // The text fields and the character picker are edits too: frozen while locked.
    [els.havenLabel, els.havenDesc, els.havenChar].forEach(function (c) { c.disabled = frozen(); });
    // Saving needs a spot and a label, not the street map: a pin already placed keeps its
    // exact spot, so its text can be edited while the map is down. A new pin has no spot
    // until one is chosen, which does need the map, so it stays unsaveable.
    var spot = state.draft || typedSpot();
    els.havenSave.disabled = !(write && spot && els.havenLabel.value.trim()) || frozen();
    var pinned = write && places.length && havenPin(selectedCharacter());
    els.havenRemove.hidden = !pinned;
    els.havenRemove.disabled = frozen();
    if (els.havenArm) els.havenArm.hidden = !(write && places.length && root.classList.contains('has-map'));
    if (els.havenArm) els.havenArm.disabled = !choose;
    if (write && places.length && !choose && !frozen()) {
      if (noteKind === '' || noteKind === 'street') {
        say(state.street === 'failed'
          ? 'The street map could not be loaded, so a spot cannot be chosen: a pin on a blank background would be guesswork. Try again later. You can still edit the text or remove a pin.'
          : state.street === 'none'
            ? 'The map could not be drawn here, so a spot cannot be chosen. You can still edit the text or remove a pin.'
            : 'Waiting for the street map to load before a spot can be chosen.', false, 'street');
      }
    } else {
      unsay('street');
    }
  }

  // Load a character's existing pin (or a blank form) into the form.
  function loadCharacter(characterId) {
    var pin = havenPin(characterId);
    els.havenChar.value = String(characterId);
    els.havenLabel.value = pin ? pin.label : '';
    els.havenDesc.value = pin ? pin.description : '';
    state.draft = pin ? { lat: pin.lat, lng: pin.lng } : null;
    els.havenLat.value = pin ? String(pin.lat) : '';
    els.havenLng.value = pin ? String(pin.lng) : '';
    state.confirmRemove = null;
    els.havenRemove.textContent = 'Remove pin';
    setPlacing(false);
    showDraft();
    updateHaven();
  }

  function renderPlaces() {
    var places = state.havens.places;
    els.havenChar.textContent = '';
    places.forEach(function (p) {
      els.havenChar.appendChild(el('option', { value: String(p.id), text: p.name + (p.has_pin ? ' (has a pin)' : '') }));
    });
  }

  // From the card: open this pin in the form.
  function editPin(characterId) {
    if (frozen()) return;
    loadCharacter(characterId);
    els.haven.hidden = false;
    els.havenLabel.focus({ preventScroll: false });
  }

  function csrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') : '';
  }

  function request(method, characterId, body) {
    var headers = { Accept: 'application/json', 'X-CSRFToken': csrfToken() };
    if (body) headers['Content-Type'] = 'application/json';
    return fetch(cfg.havenUrl.replace(/0$/, String(characterId)), {
      method: method, credentials: 'same-origin', headers: headers, body: body ? JSON.stringify(body) : undefined
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { return { status: r.status, body: j }; });
    });
  }

  function failureText(res) {
    if (res.status === 401) return 'Your session has ended. Sign in again to change a pin.';
    if (res.body && typeof res.body.error === 'string' && res.status < 500) return res.body.error;
    // The one server error whose text is shown: the write may have been saved, and the
    // person must reload before writing again (see needsReload).
    if (res.status === 503 && res.body && res.body.reload === true && typeof res.body.error === 'string') return res.body.error;
    return 'The pin could not be saved (' + res.status + '). Try again.';
  }

  // After "may have been saved" the page no longer knows what is stored: no further write
  // until it is reloaded, or a retry could overwrite a change that did go through.
  function lockForReload(res) {
    if (res.status === 503 && res.body && res.body.reload === true) state.needsReload = true;
  }

  // A failed write's message. When the page is now locked for a reload, that message is the
  // one thing to read, so the street map notice (which says removal is available) must not
  // take its place the next time the controls are updated.
  function sayFailure(res) {
    lockForReload(res);
    say(failureText(res), true, state.needsReload ? 'reload' : '');
  }

  function afterWrite(characterId, pin) {
    var places = state.havens.places;
    places.forEach(function (p) { if (p.id === characterId) p.has_pin = !!pin; });
    state.havens.pins = state.havens.pins.filter(function (p) { return p.character_id !== characterId; });
    if (pin) state.havens.pins.push(pin);
    state.havens.pins.sort(function (a, b) { return a.character < b.character ? -1 : a.character > b.character ? 1 : 0; });
    var wasSelected = state.selectedId === 'haven-' + characterId;
    // The form is only reloaded for the character this write was for, and only if it is
    // still the selected one: anything else in the form is another character's draft.
    var current = els.havenChar.value;
    setPinRecords(state.havens.pins);
    renderPlaces();
    if (current && current !== String(characterId)) {
      els.havenChar.value = current;
      updateHaven();
    } else {
      state.draft = pin ? { lat: pin.lat, lng: pin.lng } : null;
      loadCharacter(characterId);
    }
    pushHavenSources();
    if (pin) {
      var rec = state.byId['haven-' + characterId];
      select(rec.id, 'none', { kind: 'list', id: rec.id });
      focusOn(rec);
    } else if (wasSelected) {
      select(null);
    } else { refresh(); }
  }

  // A write in flight freezes the form (see frozen) until its response, or its failure,
  // arrives; endWrite runs first on every path, so nothing can leave the form frozen.
  function beginWrite() { state.writing = true; updateHaven(); }
  function endWrite() { state.writing = false; }

  function savePin(event) {
    event.preventDefault();
    if (state.needsReload) { say('Reload the atlas before changing a pin: the last change may have been saved.', true, 'reload'); return; }
    if (state.writing) return;
    var characterId = selectedCharacter();
    var label = els.havenLabel.value.trim();
    var chosen = spotToSave(), spot = chosen.spot;
    if (!label) { els.havenLabel.setAttribute('aria-invalid', 'true'); say('Give the pin a label.', true); els.havenLabel.focus(); return; }
    els.havenLabel.removeAttribute('aria-invalid');
    if (chosen.error) { say(chosen.error, true); return; }
    if (!spot) { say('Choose a spot on the map first.', true); return; }
    if (!inBounds(spot.lat, spot.lng)) { say('That spot is outside the area the atlas covers.', true); return; }
    beginWrite();
    say('Saving\u2026');
    request('POST', characterId, {
      lat: spot.lat, lng: spot.lng, label: label, description: els.havenDesc.value.trim()
    }).then(function (res) {
      endWrite();
      if (res.status === 200 || res.status === 201) {
        afterWrite(characterId, res.body.pin);
        say(res.body.action === 'placed' ? 'Haven pin placed.' : 'Haven pin moved.');
      } else {
        sayFailure(res);
        updateHaven();
      }
    }, function () { endWrite(); say('The server could not be reached. Nothing was saved.', true); updateHaven(); });
  }

  function removePin() {
    if (frozen()) return;
    var characterId = selectedCharacter();
    if (state.confirmRemove !== characterId) {
      // Two steps, so a stray tap does not delete a pin.
      state.confirmRemove = characterId;
      els.havenRemove.textContent = 'Press again to remove the pin';
      say('Press the button again to remove this pin.');
      return;
    }
    state.confirmRemove = null;
    els.havenRemove.textContent = 'Remove pin';
    beginWrite();
    request('DELETE', characterId).then(function (res) {
      endWrite();
      if (res.status === 200 || res.status === 404) {          // 404: already gone
        afterWrite(characterId, null);
        say('Haven pin removed.');
      } else { sayFailure(res); updateHaven(); }
    }, function () { endWrite(); say('The server could not be reached. Nothing was removed.', true); updateHaven(); });
  }

  function initHaven() {
    var h = state.havens;
    if (!els.haven || !h) return;
    if (!h.can_write) {
      els.haven.hidden = false;
      els.havenReadonly.hidden = false;
      return;
    }
    if (!h.places.length) { els.haven.hidden = false; els.havenNone.hidden = false; return; }
    els.haven.hidden = false;
    els.havenForm.hidden = false;
    els.havenLabel.setAttribute('maxlength', String(h.limits.label));
    els.havenDesc.setAttribute('maxlength', String(h.limits.description));
    renderPlaces();
    loadCharacter(h.places[0].id);
    els.havenChar.addEventListener('change', function () { if (!frozen()) loadCharacter(selectedCharacter()); });
    els.havenForm.addEventListener('submit', savePin);
    els.havenRemove.addEventListener('click', removePin);
    els.havenLabel.addEventListener('input', function () { if (!frozen()) updateHaven(); });
    ['input', 'change'].forEach(function (type) {
      [els.havenLat, els.havenLng].forEach(function (f) {
        f.addEventListener(type, function () {
          if (frozen()) return;
          var spot = typedSpot();
          if (spot && inBounds(spot.lat, spot.lng)) {
            state.draft = spot; f.removeAttribute('aria-invalid');
            els.havenLat.removeAttribute('aria-invalid'); els.havenLng.removeAttribute('aria-invalid');
            showDraft();
          } else if (f.value.trim()) { f.setAttribute('aria-invalid', 'true'); }
          updateHaven();
        });
      });
    });
    els.havenPick.addEventListener('click', function () { if (!frozen()) { setPlacing(!state.placing); updateHaven(); } });
    els.havenArm.addEventListener('click', function () { if (!frozen()) { setPlacing(!state.placing); updateHaven(); } });
    els.havenCentre.addEventListener('click', function () {
      if (!map || frozen()) return;
      var c = map.getCenter();
      chooseSpot(c.lat, c.lng, false);
    });
    updateHaven();
  }

  function init(data) {
    state.layers = data.layers;
    state.coteries = data.coteries || [];
    data.layers.forEach(function (l) { state.enabled[l.id] = true; });
    buildRecords(data);
    state.havens = data.havens || null;
    setPinRecords(state.havens ? state.havens.pins : []);
    renderLayerControls();
    renderChips();
    renderList();
    els.status.classList.add('d-none');
    els.prov.textContent = 'Source: ' + data.provenance.source_title +
      ' (' + data.provenance.source_file + ', SHA-256 ' + data.provenance.source_sha256.slice(0, 12) + '\u2026).';

    els.search.addEventListener('input', function () {
      state.query = els.search.value.trim().toLowerCase();
      refresh();
    });
    els.search.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { els.search.value = ''; state.query = ''; refresh(); }
      else if (e.key === 'Enter') {
        var first = els.results.querySelector('button');
        if (first) { e.preventDefault(); first.click(); }
      } else if (e.key === 'ArrowDown') {
        var b = els.results.querySelector('button');
        if (b) { e.preventDefault(); b.focus(); }
      }
    });
    els.results.addEventListener('keydown', function (e) {
      var b = document.activeElement;
      if (!b || b.tagName !== 'BUTTON') return;
      var li = b.parentNode, next = e.key === 'ArrowDown' ? li.nextSibling : e.key === 'ArrowUp' ? li.previousSibling : null;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        var target = next && next.querySelector('button');
        if (target) target.focus(); else if (e.key === 'ArrowUp') els.search.focus();
      } else if (e.key === 'Escape') { els.search.focus(); }
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && state.placing) { setPlacing(false); return; }
      if (e.key === 'Escape' && state.selectedId && !els.detail.hidden && document.activeElement !== els.search) select(null);
    });

    initHaven();
    createMap(mapSources());
  }

  fetch(cfg.dataUrl, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
    .then(function (r) {
      if (r.status === 401) throw new Error('Your session has ended. Sign in again to see the atlas.');
      if (!r.ok) throw new Error('The atlas data could not be loaded (' + r.status + ').');
      return r.json();
    })
    .then(init)
    .catch(function (e) {
      els.status.className = 'alert alert-danger small py-2';
      els.status.textContent = e.message;
    });
})();
