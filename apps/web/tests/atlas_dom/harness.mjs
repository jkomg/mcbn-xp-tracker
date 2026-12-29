// DOM tests for app/static/atlas/atlas.js, run by tests/test_atlas.py (#627).
//
// The page HTML is the real rendered template and the script is the real file;
// only MapLibre is faked (WebGL is not available here), by a Map that records
// the filters and camera calls it is given and lets a test fire its events.
// jsdom is the one the character app already depends on.
//
//   node harness.mjs <page.html> <atlas.js> <data.json>   -> JSON list of {name, ok, error}
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';

const here = path.dirname(new URL(import.meta.url).pathname);
const require = createRequire(path.resolve(here, '../../../character-app/package.json'));
const { JSDOM } = require('jsdom');
const [htmlPath, jsPath, dataPath] = process.argv.slice(2);
const html = fs.readFileSync(htmlPath, 'utf8').replace(/<script[\s\S]*?<\/script>/g, '');
const source = fs.readFileSync(jsPath, 'utf8');
const payload = JSON.parse(fs.readFileSync(dataPath, 'utf8'));
const tick = (ms = 15) => new Promise((r) => setTimeout(r, ms));

async function boot({ webgl = true } = {}) {
  const dom = new JSDOM(html, { url: 'http://localhost/atlas/', runScripts: 'outside-only', pretendToBeVisual: true });
  const { window } = dom;
  const { document } = window;
  const maps = [];
  window.matchMedia = () => ({ matches: false });
  window.Element.prototype.scrollIntoView = function () {};
  window.HTMLCanvasElement.prototype.getContext = () => (webgl ? {} : null);
  window.fetch = async () => ({ ok: true, status: 200, json: async () => payload });

  class Chain { setLngLat() { return this; } setText() { return this; } addTo() { return this; } remove() { return this; } }
  class Bounds { extend() { return this; } isEmpty() { return false; } }
  class FakeMap {
    constructor(opts) {
      this.container = opts.container;
      // Like MapLibre: the canvas is inside the container and is the focusable
      // element (tabindex 0); the container div is NOT focusable.
      this.canvas = document.createElement('canvas');
      this.canvas.setAttribute('tabindex', '0');
      this.container.appendChild(this.canvas);
      this.handlers = {}; this.filters = {}; this.calls = [];
      this.layers = new Set(opts.style.layers.map((l) => l.id));
      this.touchZoomRotate = { disableRotation() {} };
      maps.push(this);
      window.setTimeout(() => this.fire('style.load'), 0);
    }
    on(type, fn) { (this.handlers[type] = this.handlers[type] || []).push(fn); }
    fire(type, ev = {}) { (this.handlers[type] || []).forEach((f) => f(ev)); }
    addControl() {}
    getLayer(id) { return this.layers.has(id) ? { id } : null; }
    addLayer(l) { this.layers.add(l.id); }
    setLayoutProperty() {}
    setFilter(id, f) { this.filters[id] = f; }
    hasImage() { return false; }
    addImage() {}
    getCanvas() { return this.canvas; }
    getCanvasContainer() { return this.container; }
    getZoom() { return 10; }
    flyTo(o) { this.calls.push(['flyTo', o]); }
    fitBounds(b, o) { this.calls.push(['fitBounds', o]); }
    jumpTo() {}
    remove() { this.removed = true; }
    queryRenderedFeatures() { return this.hits || []; }
  }
  window.maplibregl = {
    Map: FakeMap, NavigationControl: class {}, Popup: Chain, LngLatBounds: Bounds,
  };
  window.eval(source);
  await tick(); await tick();
  const $ = (sel) => document.querySelector(sel);
  const ids = (filter) => (filter ? JSON.stringify(filter) : '');
  return { window, document, $, maps, map: maps[0], ids };
}

const listButton = (d, id) => d.$(`#atlas-list button[data-id="${id}"]`);
const chip = (d, kind) => d.$(`#atlas-chips button[data-kind="${kind}"]`);
const BROADWAY = 'merits-lower-broadway';
function typeAndEnter(d, text) {
  const input = d.$('#atlas-search');
  input.value = text;
  input.dispatchEvent(new d.window.Event('input', { bubbles: true }));
  input.focus();
  input.dispatchEvent(new d.window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
}

const scenarios = {
  async focus_moves_to_the_card_after_a_list_pick() {
    const d = await boot();
    assert.ok(d.$('#atlas').classList.contains('has-map'));
    const b = listButton(d, BROADWAY);
    b.focus(); b.click();
    assert.equal(d.document.activeElement, d.$('#atlas-detail'));
    assert.equal(d.$('#atlas-detail').hidden, false);
    const label = d.document.getElementById(d.$('#atlas-detail').getAttribute('aria-labelledby'));
    assert.equal(label.textContent, 'Lower Broadway');
    assert.notEqual(d.document.activeElement, d.document.body);
  },
  async closing_returns_focus_to_the_list_item() {
    const d = await boot();
    listButton(d, BROADWAY).click();
    d.$('.atlas-card-close').click();
    assert.equal(d.$('#atlas-detail').hidden, true);
    assert.equal(d.document.activeElement, listButton(d, BROADWAY));
  },
  async escape_returns_focus_to_the_list_item() {
    const d = await boot();
    listButton(d, BROADWAY).click();
    d.document.dispatchEvent(new d.window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    assert.equal(d.$('#atlas-detail').hidden, true);
    assert.equal(d.document.activeElement, listButton(d, BROADWAY));
  },
  async a_search_pick_focuses_the_card_and_closing_returns_to_search() {
    const d = await boot();
    typeAndEnter(d, 'Lower Broadway');
    assert.equal(d.document.activeElement, d.$('#atlas-detail'));
    assert.equal(d.$('#atlas-detail h3').textContent, 'Lower Broadway');
    d.$('.atlas-card-close').click();
    assert.equal(d.document.activeElement, d.$('#atlas-search'));
  },
  async a_map_click_pick_returns_focus_to_the_canvas_when_closed_by_button() {
    const d = await boot();
    assert.equal(d.map.container.tabIndex, -1, 'the container div must not be focusable');
    d.map.hits = [{ properties: { id: BROADWAY }, layer: { id: 'merit-dot' } }];
    d.map.fire('click', { point: { x: 1, y: 1 } });
    assert.equal(d.$('#atlas-detail').hidden, false);
    const close = d.$('.atlas-card-close');
    close.focus(); close.click();
    assert.equal(d.$('#atlas-detail').hidden, true);
    assert.equal(d.document.activeElement, d.map.canvas);
    assert.notEqual(d.document.activeElement, d.document.body);
  },
  async a_map_click_pick_returns_focus_to_the_canvas_when_closed_by_escape() {
    const d = await boot();
    d.map.hits = [{ properties: { id: BROADWAY }, layer: { id: 'merit-dot' } }];
    d.map.fire('click', { point: { x: 1, y: 1 } });
    d.$('.atlas-card-close').focus();                  // a keyboard user tabbed to the card
    d.document.dispatchEvent(new d.window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    assert.equal(d.$('#atlas-detail').hidden, true);
    assert.equal(d.document.activeElement, d.map.canvas);
  },
  async a_search_pick_outside_the_active_chip_widens_the_filter() {
    const d = await boot();
    chip(d, 'Hospital').click();
    assert.equal(chip(d, 'Hospital').getAttribute('aria-pressed'), 'true');
    assert.ok(!d.ids(d.map.filters['merit-dot']).includes(BROADWAY), 'Broadway is hidden under the Hospital chip');
    assert.equal(listButton(d, BROADWAY), null);
    typeAndEnter(d, 'Lower Broadway');
    assert.equal(chip(d, 'All').getAttribute('aria-pressed'), 'true');
    assert.equal(chip(d, 'Hospital').getAttribute('aria-pressed'), 'false');
    assert.ok(d.ids(d.map.filters['merit-dot']).includes(BROADWAY));
    assert.ok(d.ids(d.map.filters['merit-sel']).includes(BROADWAY));
    assert.ok(listButton(d, BROADWAY), 'the list shows the picked merit too');
  },
  async the_selection_ring_never_draws_on_a_hidden_pin() {
    const d = await boot();
    listButton(d, BROADWAY).click();
    const sel = d.map.filters['merit-sel'];
    assert.equal(sel[0], 'all');
    assert.ok(JSON.stringify(sel[2]).includes(BROADWAY), 'visible while its chip is on');
    chip(d, 'Hospital').click();                      // hides it, the card stays open
    assert.ok(!JSON.stringify(d.map.filters['merit-sel'][2]).includes(BROADWAY), 'ring filter follows visibility');
  },
  async a_missing_tilejson_shows_the_outage_notice() {
    const d = await boot();
    const warn = d.$('#atlas-tiles-warning');
    assert.ok(warn.classList.contains('d-none'));
    d.map.fire('error', { sourceId: 'o', error: { status: 404 } });     // no e.tile: the source document
    assert.ok(!warn.classList.contains('d-none'));
  },
  async an_empty_tile_404_does_not_show_the_notice() {
    const d = await boot();
    d.map.fire('error', { sourceId: 'o', tile: {}, error: { status: 404 } });
    d.map.fire('error', { sourceId: 'o', tile: {}, error: { status: 204 } });
    assert.ok(d.$('#atlas-tiles-warning').classList.contains('d-none'));
  },
  async a_failing_tile_request_shows_the_notice_and_a_later_tile_clears_it() {
    const d = await boot();
    const warn = d.$('#atlas-tiles-warning');
    d.map.fire('error', { sourceId: 'o', tile: {}, error: { status: 500 } });
    assert.ok(!warn.classList.contains('d-none'));
    d.map.fire('sourcedata', { sourceId: 'o', tile: {} });
    assert.ok(warn.classList.contains('d-none'));
    d.map.fire('error', { sourceId: 'o', error: new Error('Failed to fetch') });
    assert.ok(!warn.classList.contains('d-none'));
  },
  async errors_from_other_sources_do_not_show_the_tile_notice() {
    const d = await boot();
    d.map.fire('error', { error: { status: 404 } });
    d.map.fire('error', { sourceId: 'merits', error: { status: 500 } });
    assert.ok(d.$('#atlas-tiles-warning').classList.contains('d-none'));
  },
  async attribution_is_visible_and_its_links_are_safe() {
    const d = await boot();
    const links = [...d.document.querySelectorAll('.atlas-attrib a')];
    assert.deepEqual(links.map((a) => a.textContent), ['OpenFreeMap', '\u00a9 OpenMapTiles', 'OpenStreetMap']);
    for (const a of links) {
      assert.equal(a.getAttribute('target'), '_blank');
      assert.match(a.getAttribute('rel'), /\bnoopener\b/);
      assert.match(a.getAttribute('rel'), /\bnoreferrer\b/);
      assert.match(a.getAttribute('href'), /^https:\/\//);
    }
    assert.match(d.$('.atlas-attrib').textContent, /Data from/);
  },
  async without_webgl_there_is_a_notice_no_map_and_a_working_list() {
    const d = await boot({ webgl: false });
    assert.equal(d.maps.length, 0);
    assert.ok(d.$('#atlas').classList.contains('no-map'));
    assert.ok(!d.$('#atlas-nomap-warning').classList.contains('d-none'));
    assert.equal(d.$('#atlas-map').hidden, true);
    assert.equal(d.$('.atlas-attrib'), null);
    const b = listButton(d, BROADWAY);
    b.click();
    assert.equal(d.document.activeElement, d.$('#atlas-detail'));
    assert.equal(d.$('#atlas-detail h3').textContent, 'Lower Broadway');
  },
};

const results = [];
for (const [name, fn] of Object.entries(scenarios)) {
  try { await fn(); results.push({ name, ok: true }); }
  catch (e) { results.push({ name, ok: false, error: String(e && e.stack || e).split('\n').slice(0, 4).join(' | ') }); }
}
process.stdout.write(JSON.stringify(results));
process.exit(0);
