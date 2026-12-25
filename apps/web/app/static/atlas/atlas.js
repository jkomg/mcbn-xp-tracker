/* MCbN atlas (read-only). Everything from the server is data: names and
 * descriptions only ever reach the page through textContent, and tooltips are
 * given DOM nodes, never strings (Leaflet treats a string as HTML). */
(function () {
  'use strict';

  var root = document.getElementById('atlas');
  if (!root || typeof L === 'undefined') {
    var s = document.getElementById('atlas-status');
    if (s) s.textContent = 'The map library did not load. Reload the page to try again.';
    return;
  }

  var PALETTE = {
    domains: { color: '#e5484d', fill: '#e5484d', fillOpacity: 0.18, weight: 2 },
    sewers:  { color: '#d9a441', weight: 4, opacity: 0.9 },
    merits:  { color: '#ffffff', fill: '#f5c542', fillOpacity: 0.95, weight: 1.5, radius: 6 }
  };
  var ATTRIBUTION =
    '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors ' +
    '&copy; <a href="https://carto.com/attributions" target="_blank" rel="noopener">CARTO</a>';

  var els = {
    status: document.getElementById('atlas-status'),
    tiles: document.getElementById('atlas-tiles-warning'),
    layers: document.getElementById('atlas-layers'),
    list: document.getElementById('atlas-list'),
    detail: document.getElementById('atlas-detail'),
    search: document.getElementById('atlas-search'),
    count: document.getElementById('atlas-count'),
    prov: document.getElementById('atlas-provenance')
  };

  var map = L.map('atlas-map', { zoomControl: true, minZoom: 8 });
  map.attributionControl.setPrefix(false);
  var tileErrors = 0;
  // The keyed tile URL arrives in the page, not the data JSON. With no key
  // there is no tile layer (and no request to CARTO) at all.
  var tileUrl = root.getAttribute('data-tile-url');
  if (tileUrl) {
    var tileLayer = L.tileLayer(tileUrl, { maxZoom: 19, attribution: ATTRIBUTION }).addTo(map);
    tileLayer.on('tileerror', function () {
      tileErrors += 1;
      if (tileErrors >= 3) els.tiles.classList.remove('d-none');
    });
    tileLayer.on('tileload', function () {
      tileErrors = 0;
      els.tiles.classList.add('d-none');
    });
  }

  var state = { data: null, enabled: {}, query: '', selectedId: null };
  var groups = {};      // layer id -> L.layerGroup
  var leafletById = {}; // feature id -> Leaflet layer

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

  function matches(text) {
    return !state.query || String(text || '').toLowerCase().indexOf(state.query) !== -1;
  }
  function featureMatches(f) {
    return matches(f.properties.name) || matches(f.properties.description);
  }
  function layerLabel(id) {
    var l = state.data.layers.filter(function (x) { return x.id === id; })[0];
    return l ? l.label : id;
  }

  function styleFor(f) {
    var p = PALETTE[f.properties.layer] || PALETTE.domains;
    var s = f.properties.style || {};
    if (f.properties.layer === 'domains') {
      return { color: p.color, weight: s.strokeWidth || p.weight, fillColor: p.fill, fillOpacity: p.fillOpacity };
    }
    return { color: p.color, weight: p.weight, opacity: p.opacity };
  }

  function tooltipNode(name) {
    var n = document.createElement('span');
    n.textContent = name;
    return n;
  }

  function renderMap() {
    Object.keys(groups).forEach(function (id) { groups[id].clearLayers(); });
    leafletById = {};
    state.data.geojson.features.forEach(function (f) {
      var layerId = f.properties.layer;
      if (!state.enabled[layerId] || !featureMatches(f)) return;
      var g = groups[layerId];
      var layer;
      if (f.geometry.type === 'Point') {
        var ll = [f.geometry.coordinates[1], f.geometry.coordinates[0]];
        var pal = layerId === 'sewers' ? PALETTE.sewers : PALETTE.merits;
        layer = L.circleMarker(ll, {
          radius: layerId === 'sewers' ? 5 : pal.radius,
          color: pal.color, weight: 1.5,
          fillColor: layerId === 'sewers' ? PALETTE.sewers.color : PALETTE.merits.fill,
          fillOpacity: 0.95
        });
      } else {
        layer = L.geoJSON(f, { style: function () { return styleFor(f); } });
      }
      layer.bindTooltip(tooltipNode(f.properties.name), { sticky: true });
      layer.on('click', function () { select(f.properties.id, false); });
      layer.addTo(g);
      leafletById[f.properties.id] = layer;
    });
  }

  function renderList() {
    els.list.textContent = '';
    var shown = 0;
    state.data.layers.forEach(function (layer) {
      if (!state.enabled[layer.id]) return;
      var items = [];
      if (layer.id === 'coteries') {
        state.data.coteries.forEach(function (c) {
          if (!matches(c.name) && !matches(c.summary)) return;
          var li = el('li', { class: 'coterie-item' });
          var a = el('a', { text: c.name });
          if (sameOriginPath(c.wiki_url)) a.setAttribute('href', c.wiki_url);
          li.appendChild(a);
          li.appendChild(el('span', { class: 'atlas-sub', text: c.summary || 'Chronicle Wiki page' }));
          items.push(li);
        });
      } else {
        state.data.geojson.features.forEach(function (f) {
          if (f.properties.layer !== layer.id || !featureMatches(f)) return;
          var btn = el('button', { type: 'button', text: f.properties.name });
          if (f.properties.id === state.selectedId) btn.setAttribute('aria-current', 'true');
          btn.addEventListener('click', function () { select(f.properties.id, true); });
          items.push(el('li', {}, [btn]));
        });
      }
      shown += items.length;
      var group = el('div', { class: 'atlas-group' }, [
        el('h4', { text: layer.label + ' (' + items.length + ')' })
      ]);
      if (items.length) group.appendChild(el('ul', { class: 'atlas-list' }, items));
      else group.appendChild(el('p', { class: 'small text-muted mb-0',
        text: layer.id === 'coteries' && !state.query ? 'No coteries with a wiki page yet.' : 'Nothing matches.' }));
      els.list.appendChild(group);
    });
    els.count.textContent = state.query ? shown + (shown === 1 ? ' result' : ' results') : '';
  }

  function renderDetail(f) {
    els.detail.textContent = '';
    els.detail.appendChild(el('h3', { text: f.properties.name }));
    els.detail.appendChild(el('div', { class: 'small text-muted', text: layerLabel(f.properties.layer) }));
    els.detail.appendChild(el('p', { class: 'atlas-desc', text: f.properties.description || 'No description.' }));
  }

  function select(id, pan) {
    var f = state.data.geojson.features.filter(function (x) { return x.properties.id === id; })[0];
    if (!f) return;
    state.selectedId = id;
    renderDetail(f);
    renderList();
    var layer = leafletById[id];
    if (pan && layer) {
      if (layer.getBounds) map.fitBounds(layer.getBounds(), { maxZoom: 14, padding: [20, 20] });
      else map.setView(layer.getLatLng(), Math.max(map.getZoom(), 14));
    }
    if (pan) els.detail.focus({ preventScroll: false });
  }

  function renderLayerControls() {
    els.layers.textContent = '';
    state.data.layers.forEach(function (layer) {
      var id = 'atlas-layer-' + layer.id;
      var cb = el('input', { type: 'checkbox', id: id, class: 'form-check-input mt-1' });
      cb.checked = true;
      cb.addEventListener('change', function () {
        state.enabled[layer.id] = cb.checked;
        refresh();
      });
      var swatch = el('span', { class: 'atlas-swatch is-' + layer.kind, 'aria-hidden': 'true' });
      var pal = PALETTE[layer.id];
      if (pal) swatch.style.background = pal.fill || pal.color;
      var label = el('label', { for: id }, [swatch, el('span', { text: layer.label })]);
      label.appendChild(el('span', { class: 'd-block small text-muted', text: layer.blurb }));
      els.layers.appendChild(el('div', { class: 'atlas-layer-row' }, [cb, label]));
    });
  }

  function refresh() {
    state.data.layers.forEach(function (l) {
      if (!groups[l.id]) return;
      if (state.enabled[l.id]) groups[l.id].addTo(map); else map.removeLayer(groups[l.id]);
    });
    renderMap();
    renderList();
  }

  function init(data) {
    state.data = data;
    data.layers.forEach(function (l) {
      state.enabled[l.id] = true;
      if (l.id !== 'coteries') groups[l.id] = L.layerGroup().addTo(map);
    });
    renderLayerControls();
    refresh();
    var all = L.geoJSON(data.geojson);
    if (all.getBounds().isValid()) map.fitBounds(all.getBounds(), { padding: [20, 20] });
    else map.setView([36.16, -86.78], 11);
    els.status.classList.add('d-none');
    els.prov.textContent = 'Source: ' + data.provenance.source_title +
      ' (' + data.provenance.source_file + ', SHA-256 ' + data.provenance.source_sha256.slice(0, 12) + '…).';
    els.search.addEventListener('input', function () {
      state.query = els.search.value.trim().toLowerCase();
      refresh();
    });
  }

  map.setView([36.16, -86.78], 11); // shown while the data loads
  fetch(root.getAttribute('data-data-url'), { credentials: 'same-origin', headers: { Accept: 'application/json' } })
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
