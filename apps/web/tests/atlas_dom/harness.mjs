// DOM tests for app/static/atlas/atlas.js, run by tests/test_atlas.py (#627).
//
// The page HTML is the real rendered template and the script is the real file;
// only MapLibre is faked (WebGL is not available here), by a Map that records
// the filters and camera calls it is given and lets a test fire its events.
// jsdom is the one the character app already depends on.
//
//   node harness.mjs <page.html> <atlas.js> <data.json> [<variants.json>]   -> JSON list of {name, ok, error}
//
// variants.json maps a name to a data payload (the haven-pin scenarios, #497: an owner
// with pins, a staff user, staff in player preview). Each was built by the real routes.
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';

const here = path.dirname(new URL(import.meta.url).pathname);
const require = createRequire(path.resolve(here, '../../../character-app/package.json'));
const { JSDOM } = require('jsdom');
const [htmlPath, jsPath, dataPath, variantsPath] = process.argv.slice(2);
const variants = variantsPath ? JSON.parse(fs.readFileSync(variantsPath, 'utf8')) : {};
const html = fs.readFileSync(htmlPath, 'utf8').replace(/<script[\s\S]*?<\/script>/g, '');
const source = fs.readFileSync(jsPath, 'utf8');
const payload = JSON.parse(fs.readFileSync(dataPath, 'utf8'));
const tick = (ms = 15) => new Promise((r) => setTimeout(r, ms));

async function boot({ webgl = true, data = null, respond = null } = {}) {
  const dom = new JSDOM(html, { url: 'http://localhost/atlas/', runScripts: 'outside-only', pretendToBeVisual: true });
  const { window } = dom;
  const { document } = window;
  const maps = [];
  window.matchMedia = () => ({ matches: false });
  window.Element.prototype.scrollIntoView = function () {};
  window.HTMLCanvasElement.prototype.getContext = () => (webgl ? {} : null);
  // A fresh copy per page, as every page load fetches its own (the script edits what it is given).
  const body = JSON.parse(JSON.stringify(data ? variants[data] : payload));
  const requests = [];
  window.fetch = async (url, init = {}) => {
    if (String(url).includes('data.json')) return { ok: true, status: 200, json: async () => body };
    const req = {
      url: String(url), method: init.method, headers: init.headers || {},
      body: init.body ? JSON.parse(init.body) : null,
    };
    requests.push(req);
    const r = respond ? await respond(req) : { status: 500, json: {} };    // a thrown error is a network failure
    return { ok: r.status < 400, status: r.status, json: async () => r.json };
  };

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
    getCenter() { return this.center || { lat: 36.16, lng: -86.78 }; }
    getSource(id) {
      return { setData: (d) => { (this.sources = this.sources || {})[id] = d; } };
    }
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
  return { window, document, $, maps, map: maps[0], ids, requests, data: body };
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

// ---- haven pins (#497) ----
const HOSTILE = '<img src=x onerror="window.__pwned=1">';
const streetOk = (d) => d.map.fire('sourcedata', { sourceId: 'o', tile: {} });
const $h = (d, id) => d.$('#atlas-haven-' + id);
const fire = (d, node, type) => node.dispatchEvent(new d.window.Event(type, { bubbles: true, cancelable: true }));
const type = (d, node, value) => { node.value = value; fire(d, node, 'input'); };
const submit = (d) => fire(d, $h(d, 'form'), 'submit');
const pinFor = (d, name) => d.data.havens.pins.find((p) => p.character === name);
const place = (d, name) => d.data.havens.places.find((p) => p.name === name);
const csrf = (d) => d.$('meta[name="csrf-token"]').getAttribute('content');
const savedPin = (id, name, extra = {}) => ({
  id: 99, character_id: id, character: name, label: 'Cellar', description: '', lat: 36.2, lng: -86.7,
  mine: true, ...extra,
});
const spotClick = (d, lat, lng) => d.map.fire('click', { point: { x: 1, y: 1 }, lngLat: { lat, lng } });
// JSON round trip: the page's arrays come from another realm, which strict deepEqual refuses.
const sourceCoords = (d, id) => JSON.parse(JSON.stringify(
  (d.map.sources?.[id]?.features || []).map((f) => f.geometry.coordinates)));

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
  async haven_section_says_so_when_there_is_no_active_character() {
    const d = await boot();                              // a player with no characters
    assert.equal($h(d, 'none') && $h(d, 'none').hidden, false);
    assert.equal($h(d, 'form').hidden, true);
    assert.equal($h(d, 'arm').hidden, true);
    assert.ok([...d.document.querySelectorAll('#atlas-layers label span')].some((s) => s.textContent === 'Havens'),
      'the Havens layer is listed even when there is nothing to show');
  },
  async player_preview_is_read_only_and_shows_only_that_players_pins() {
    const d = await boot({ data: 'preview' });
    assert.equal($h(d, 'readonly').hidden, false);
    assert.equal($h(d, 'form').hidden, true);
    assert.equal($h(d, 'arm').hidden, true);
    assert.equal(d.document.querySelectorAll('#atlas-list button[data-id^="haven-"]').length, d.data.havens.pins.length);
  },
  async pins_are_listed_searched_and_shown_as_text_never_markup() {
    const d = await boot({ data: 'owner' });
    const pin = pinFor(d, 'Aludra');
    assert.equal(pin.label, HOSTILE, 'the fixture carries hostile text');
    const btn = listButton(d, 'haven-' + pin.character_id);
    assert.equal(btn.firstChild.textContent, HOSTILE);
    assert.match(btn.textContent, /Haven, Aludra/);
    btn.click();
    assert.equal(d.$('#atlas-detail h3').textContent, HOSTILE);
    assert.equal(d.$('#atlas-detail .atlas-desc').textContent, '<b>bold</b> & zzmarker');
    assert.match(d.$('#atlas-detail').textContent, /Only the character.s owner and staff can see this pin/);
    assert.equal(d.document.querySelectorAll('#atlas img, #atlas b, #atlas script').length, 0);
    assert.equal(d.window.__pwned, undefined);
    // Search finds it by its description and by the character's name.
    typeAndEnter(d, 'zzmarker');
    assert.equal(d.$('#atlas-detail h3').textContent, HOSTILE);
    d.$('.atlas-card-close').click();
    const input = d.$('#atlas-search');
    input.value = 'aludra'; fire(d, input, 'input');
    assert.ok([...d.document.querySelectorAll('#atlas-results .atlas-result-name')].some((n) => n.textContent === HOSTILE));
  },
  async a_pin_is_selectable_by_clicking_it_on_the_map() {
    const d = await boot({ data: 'owner' });
    const pin = pinFor(d, 'Aludra');
    d.map.hits = [{ properties: { id: 'haven-' + pin.character_id }, layer: { id: 'haven-dot' } }];
    d.map.fire('click', { point: { x: 1, y: 1 }, lngLat: { lat: 0, lng: 0 } });
    assert.equal(d.$('#atlas-detail h3').textContent, HOSTILE);
    assert.ok(JSON.stringify(d.map.filters['haven-sel']).includes('haven-' + pin.character_id));
  },
  async choosing_a_spot_needs_the_street_map() {
    const d = await boot({ data: 'owner' });
    for (const id of ['pick', 'centre', 'lat', 'lng']) assert.equal($h(d, id).disabled, true, id);
    assert.equal($h(d, 'arm').disabled, true);
    assert.match($h(d, 'note').textContent, /Waiting for the street map/);
    $h(d, 'pick').click();
    assert.equal(d.$('#atlas').classList.contains('is-placing'), false, 'disabled controls do nothing');
    streetOk(d);
    for (const id of ['pick', 'centre', 'lat', 'lng']) assert.equal($h(d, id).disabled, false, id);
    assert.equal($h(d, 'arm').hidden, false);
    assert.equal($h(d, 'note').textContent, '');
    d.map.fire('error', { sourceId: 'o', tile: {}, error: { status: 500 } });
    for (const id of ['pick', 'centre', 'lat', 'lng']) assert.equal($h(d, id).disabled, true, id);
    assert.match($h(d, 'note').textContent, /street map could not be loaded.*blank background/);
    assert.equal($h(d, 'remove').hidden, false, 'removing a pin never needs the map');
    streetOk(d);                                         // a later tile clears it again
    assert.equal($h(d, 'pick').disabled, false);
  },
  async without_a_map_a_spot_cannot_be_chosen_but_a_pin_can_be_removed() {
    const d = await boot({ webgl: false, data: 'owner' });
    for (const id of ['pick', 'centre', 'lat', 'lng']) assert.equal($h(d, id).disabled, true, id);
    assert.match($h(d, 'note').textContent, /map could not be drawn.*edit the text or remove a pin/);
    assert.equal($h(d, 'save').disabled, false, 'the placed pin keeps its spot, so its text can be saved');
    assert.equal($h(d, 'arm').hidden, true);
    assert.equal($h(d, 'remove').hidden, false);
  },
  async tap_to_place_then_save_posts_the_pin_and_shows_it() {
    let id;
    const d = await boot({ data: 'owner', respond: (req) => {
      assert.equal(req.method, 'POST');
      return { status: 201, json: { ok: true, action: 'placed', pin: savedPin(id, 'Bastet') } };
    } });
    id = place(d, 'Bastet').id;
    const sel = $h(d, 'char'); sel.value = String(id); fire(d, sel, 'change');
    assert.equal($h(d, 'remove').hidden, true, 'no pin yet for this character');
    assert.equal($h(d, 'label').value, '');
    streetOk(d);
    d.$('#atlas-haven-arm').click();
    assert.equal(d.$('#atlas').classList.contains('is-placing'), true);
    assert.equal($h(d, 'arm').getAttribute('aria-pressed'), 'true');
    assert.equal($h(d, 'pick').getAttribute('aria-pressed'), 'true');
    spotClick(d, 36.2, -86.7);
    assert.equal(d.$('#atlas').classList.contains('is-placing'), false);
    assert.equal($h(d, 'lat').value, '36.2');
    assert.equal($h(d, 'lng').value, '-86.7');
    assert.equal($h(d, 'pos').textContent, 'Spot: 36.20000, -86.70000');
    assert.deepEqual(sourceCoords(d, 'haven-draft'), [[-86.7, 36.2]]);
    assert.equal($h(d, 'save').disabled, true, 'a label is needed first');
    type(d, $h(d, 'label'), '  Cellar ');
    assert.equal($h(d, 'save').disabled, false);
    submit(d);
    await tick();
    assert.equal(d.requests.length, 1);
    const [req] = d.requests;
    assert.equal(new URL(req.url, 'http://localhost').pathname, '/atlas/havens/' + id);
    assert.deepEqual(req.body, { lat: 36.2, lng: -86.7, label: 'Cellar', description: '' });
    assert.equal(req.headers['X-CSRFToken'], csrf(d));
    assert.equal(req.headers['Content-Type'], 'application/json');
    assert.ok(listButton(d, 'haven-' + id), 'the new pin is in the list');
    assert.deepEqual(sourceCoords(d, 'havens').some((c) => c[0] === -86.7 && c[1] === 36.2), true);
    assert.equal($h(d, 'note').textContent, 'Haven pin placed.');
    assert.equal($h(d, 'remove').hidden, false);
    assert.match($h(d, 'char').selectedOptions[0].textContent, /Bastet \(has a pin\)/);
    assert.equal(d.$('#atlas-detail h3').textContent, 'Cellar', 'the card shows the saved pin');
  },
  async a_pin_can_be_moved_without_dragging_by_the_map_centre_or_typed_coordinates() {
    let sent;
    const d = await boot({ data: 'owner', respond: (req) => {
      sent = req.body;
      return { status: 200, json: { ok: true, action: 'moved', pin: savedPin(pinFor(d, 'Aludra').character_id, 'Aludra',
        { label: sent.label, lat: sent.lat, lng: sent.lng, description: sent.description }) } };
    } });
    streetOk(d);
    assert.equal($h(d, 'label').value, HOSTILE, 'the existing pin is loaded into the form (as a value)');
    $h(d, 'centre').click();
    assert.equal($h(d, 'lat').value, '36.16');
    assert.equal($h(d, 'lng').value, '-86.78');
    // Typed coordinates: nonsense and out-of-area values are flagged and not taken.
    type(d, $h(d, 'lat'), '90'); type(d, $h(d, 'lng'), '-86.7');
    assert.equal($h(d, 'lat').getAttribute('aria-invalid'), 'true');
    assert.equal($h(d, 'pos').textContent, 'Spot: 36.16000, -86.78000', 'the last good spot stays');
    type(d, $h(d, 'lat'), 'abc');
    assert.equal($h(d, 'lat').getAttribute('aria-invalid'), 'true');
    type(d, $h(d, 'lat'), '36.3'); type(d, $h(d, 'lng'), '-86.6');
    assert.equal($h(d, 'lat').getAttribute('aria-invalid'), null);
    assert.equal($h(d, 'pos').textContent, 'Spot: 36.30000, -86.60000');
    type(d, $h(d, 'label'), 'Moved');
    submit(d);
    await tick();
    assert.deepEqual(sent, { lat: 36.3, lng: -86.6, label: 'Moved', description: '<b>bold</b> & zzmarker' });
    assert.equal($h(d, 'note').textContent, 'Haven pin moved.');
    assert.equal(d.requests.length, 1, 'one request, no drag handling');
  },
  async the_saved_spot_is_the_exact_point_chosen_not_the_rounded_field_text() {
    let id;
    const d = await boot({ data: 'owner', respond: (req) => ({ status: 201, json: { ok: true, action: 'placed',
      pin: savedPin(id, 'Bastet', { lat: req.body.lat, lng: req.body.lng, label: req.body.label }) } }) });
    id = place(d, 'Bastet').id;
    const sel = $h(d, 'char'); sel.value = String(id); fire(d, sel, 'change');
    streetOk(d);
    // A tap: the fields show five decimals, and what is sent is the point itself.
    $h(d, 'pick').click();
    spotClick(d, 36.162789123456, -86.781634567891);
    assert.equal($h(d, 'lat').value, '36.16279');
    assert.equal($h(d, 'lng').value, '-86.78163');
    type(d, $h(d, 'label'), 'Cellar');
    submit(d);
    await tick();
    assert.equal(d.requests.length, 1);
    assert.strictEqual(d.requests[0].body.lat, 36.162789123456);
    assert.strictEqual(d.requests[0].body.lng, -86.781634567891);
    // The map centre is saved exactly too.
    d.map.center = { lat: 36.1700123456789, lng: -86.7500987654321 };
    $h(d, 'centre').click();
    assert.equal($h(d, 'lat').value, '36.17001');
    submit(d);
    await tick();
    assert.strictEqual(d.requests[1].body.lat, 36.1700123456789);
    assert.strictEqual(d.requests[1].body.lng, -86.7500987654321);
  },
  async a_coordinate_typed_over_the_chosen_spot_wins_and_junk_sends_nothing() {
    const d = await boot({ data: 'owner', respond: () => ({ status: 200, json: { ok: true, action: 'moved',
      pin: savedPin(pinFor(d, 'Aludra').character_id, 'Aludra') } }) });
    streetOk(d);
    $h(d, 'centre').click();                                // the centre, 36.16 / -86.78
    type(d, $h(d, 'lat'), 'abc');
    submit(d);
    await tick();
    assert.equal(d.requests.length, 0, 'text that is not a number is not replaced by the old spot');
    assert.match($h(d, 'note').textContent, /must each be a number/);
    type(d, $h(d, 'lat'), '36.2'); type(d, $h(d, 'lng'), '-86.7');
    submit(d);
    await tick();
    assert.equal(d.requests[0].body.lat, 36.2);
    assert.equal(d.requests[0].body.lng, -86.7);
  },
  async with_the_street_map_down_the_text_of_a_placed_pin_can_still_be_saved() {
    let sent;
    const d = await boot({ data: 'owner', respond: (req) => {
      sent = req.body;
      return { status: 200, json: { ok: true, action: 'moved', pin: savedPin(pinFor(d, 'Aludra').character_id, 'Aludra',
        { label: sent.label, lat: sent.lat, lng: sent.lng, description: sent.description }) } };
    } });
    const before = pinFor(d, 'Aludra');
    d.map.fire('error', { sourceId: 'o', tile: {}, error: { status: 500 } });
    assert.equal($h(d, 'pick').disabled, true);
    assert.match($h(d, 'note').textContent, /You can still edit the text or remove a pin/);
    type(d, $h(d, 'label'), 'Renamed');
    assert.equal($h(d, 'save').disabled, false, 'the notice promises text editing, so it must work');
    submit(d);
    await tick();
    assert.equal(d.requests.length, 1);
    assert.strictEqual(sent.lat, before.lat);
    assert.strictEqual(sent.lng, before.lng);
    assert.equal(sent.label, 'Renamed');
    // A character with no pin has no spot to keep, and the map is needed to choose one.
    const sel = $h(d, 'char'); sel.value = String(place(d, 'Bastet').id); fire(d, sel, 'change');
    type(d, $h(d, 'label'), 'Cellar');
    assert.equal($h(d, 'save').disabled, true);
  },
  async escape_cancels_choosing_a_spot() {
    const d = await boot({ data: 'owner' });
    streetOk(d);
    $h(d, 'pick').click();
    assert.equal(d.$('#atlas').classList.contains('is-placing'), true);
    assert.match($h(d, 'note').textContent, /Tap or click the map/);
    d.document.dispatchEvent(new d.window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    assert.equal(d.$('#atlas').classList.contains('is-placing'), false);
    assert.equal($h(d, 'pick').getAttribute('aria-pressed'), 'false');
    assert.equal($h(d, 'note').textContent, '');
    spotClick(d, 36.2, -86.7);
    assert.equal($h(d, 'lat').value, '36.1627', 'a click outside placing mode chooses nothing');
  },
  async removing_a_pin_takes_two_presses_and_then_deletes_it() {
    const d = await boot({ data: 'owner', respond: (req) => {
      assert.equal(req.method, 'DELETE');
      return { status: 200, json: { ok: true, action: 'removed', character_id: pinFor(d, 'Aludra').character_id } };
    } });
    const id = pinFor(d, 'Aludra').character_id;
    $h(d, 'remove').click();
    assert.equal(d.requests.length, 0, 'the first press only asks');
    assert.match($h(d, 'remove').textContent, /Press again/);
    $h(d, 'remove').click();
    await tick();
    assert.equal(d.requests.length, 1);
    assert.equal(new URL(d.requests[0].url, 'http://localhost').pathname, '/atlas/havens/' + id);
    assert.equal(d.requests[0].headers['X-CSRFToken'], csrf(d));
    assert.equal(listButton(d, 'haven-' + id), null);
    assert.equal($h(d, 'remove').hidden, true);
    assert.equal($h(d, 'note').textContent, 'Haven pin removed.');
    assert.equal(sourceCoords(d, 'havens').length, 0);
  },
  async switching_character_cancels_a_pending_removal() {
    const d = await boot({ data: 'owner' });
    $h(d, 'remove').click();
    const sel = $h(d, 'char'); sel.value = String(place(d, 'Bastet').id); fire(d, sel, 'change');
    sel.value = String(place(d, 'Aludra').id); fire(d, sel, 'change');
    assert.equal($h(d, 'remove').textContent, 'Remove pin');
    $h(d, 'remove').click();
    assert.equal(d.requests.length, 0);
  },
  async a_refusal_is_shown_as_text_and_changes_nothing() {
    const message = 'That character is not active, so its haven pin cannot be changed.';
    let reply = { status: 409, json: { error: message } };
    const d = await boot({ data: 'owner', respond: () => reply });
    streetOk(d);
    const before = d.document.querySelectorAll('#atlas-list button[data-id^="haven-"]').length;
    $h(d, 'centre').click();
    submit(d);
    await tick();
    assert.equal($h(d, 'note').textContent, message);
    assert.ok($h(d, 'note').classList.contains('text-danger'));
    assert.equal(d.document.querySelectorAll('#atlas-list button[data-id^="haven-"]').length, before);
    reply = { status: 401, json: { error: 'login required' } };
    submit(d); await tick();
    assert.match($h(d, 'note').textContent, /session has ended/);
    reply = { status: 500, json: { error: HOSTILE } };
    submit(d); await tick();
    assert.match($h(d, 'note').textContent, /could not be saved \(500\)/, 'a server error never echoes a body');
    assert.equal(d.document.querySelectorAll('#atlas-haven-note img').length, 0);
  },
  async a_maybe_saved_failure_shows_the_servers_message_and_blocks_writes_until_reload() {
    const message = 'The haven pin may have been saved. Reload the atlas to check.';
    let reply = { status: 503, json: { error: message, reload: true } };
    const d = await boot({ data: 'owner', respond: () => reply });
    streetOk(d);
    $h(d, 'centre').click();
    submit(d);
    await tick();
    assert.equal($h(d, 'note').textContent, message, 'the server text, not "could not be saved (503)"');
    assert.ok($h(d, 'note').classList.contains('text-danger'));
    assert.equal($h(d, 'save').disabled, true, 'a retry could overwrite the change that did go through');
    assert.equal($h(d, 'remove').disabled, true);
    assert.equal(d.requests.length, 1);
    type(d, $h(d, 'label'), 'Edited after the failure');
    assert.equal($h(d, 'save').disabled, true, 'editing the form does not unlock it');
    submit(d); await tick();
    assert.equal(d.requests.length, 1, 'no second request is sent');
  },
  async with_the_street_map_down_the_reload_message_stays_while_the_page_is_locked() {
    const message = 'The haven pin may have been saved. Reload the atlas to check.';
    const d = await boot({ data: 'owner', respond: () => ({ status: 503, json: { error: message, reload: true } }) });
    d.map.fire('error', { sourceId: 'o', tile: {}, error: { status: 500 } });   // tiles unavailable
    assert.match($h(d, 'note').textContent, /You can still edit the text or remove a pin/);
    assert.equal($h(d, 'remove').hidden, false, 'an existing pin is being edited');
    type(d, $h(d, 'label'), 'Renamed');
    submit(d);
    await tick();
    assert.equal($h(d, 'note').textContent, message, 'not the street map notice');
    assert.equal($h(d, 'save').disabled, true);
    assert.equal($h(d, 'remove').disabled, true);
    d.map.fire('error', { sourceId: 'o', tile: {}, error: { status: 500 } });   // another tile fails
    type(d, $h(d, 'label'), 'Renamed again');
    assert.equal($h(d, 'note').textContent, message, 'later updates keep the reload message');
    assert.equal(d.requests.length, 1);
  },
  async once_locked_for_a_reload_no_placement_or_edit_control_replaces_the_reload_message() {
    const message = 'The haven pin may have been saved. Reload the atlas to check.';
    const d = await boot({ data: 'owner', respond: () => ({ status: 503, json: { error: message, reload: true } }) });
    streetOk(d);
    $h(d, 'centre').click();
    submit(d);
    await tick();
    assert.equal($h(d, 'note').textContent, message);
    assert.equal(d.requests.length, 1);
    // The spot the page holds (not the field text: this test sets that itself).
    const snapshot = () => JSON.stringify([$h(d, 'pos').textContent, sourceCoords(d, 'haven-draft')]);
    const before = snapshot();
    const still = (what) => {
      assert.equal($h(d, 'note').textContent, message, what + ': the reload message is still the shown text');
      assert.ok($h(d, 'note').classList.contains('text-danger'), what);
      assert.equal(d.requests.length, 1, what + ': no request was sent');
      assert.equal(snapshot(), before, what + ': the chosen spot is unchanged');
      assert.equal($h(d, 'save').disabled, true, what);
      assert.equal($h(d, 'remove').disabled, true, what);
    };
    // Every placement and edit control is disabled, and ignores a script-fired event too.
    for (const id of ['pick', 'centre', 'lat', 'lng', 'label', 'desc', 'char', 'arm']) {
      assert.equal($h(d, id).disabled, true, id + ' is disabled while locked');
    }
    $h(d, 'centre').click(); still('map centre button');
    $h(d, 'pick').click(); $h(d, 'arm').click(); still('place buttons');
    d.map.center = { lat: 36.17, lng: -86.79 };
    $h(d, 'centre').dispatchEvent(new d.window.MouseEvent('click', { bubbles: true })); still('map centre click event');
    spotClick(d, 36.2, -86.7); still('a map tap');
    d.window.document.dispatchEvent(new d.window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); still('escape');
    type(d, $h(d, 'label'), 'Edited'); still('label input');
    type(d, $h(d, 'desc'), 'Edited'); still('description input');
    type(d, $h(d, 'lat'), '36.19'); type(d, $h(d, 'lng'), '-86.70'); still('coordinate inputs');
    fire(d, $h(d, 'lat'), 'change'); still('coordinate change');
    $h(d, 'char').value = $h(d, 'char').options[1].value; fire(d, $h(d, 'char'), 'change'); still('character picker');
    d.map.fire('error', { sourceId: 'o', tile: {}, error: { status: 500 } }); still('a tile error');
    streetOk(d); still('the street map coming back');
    d.map.fire('error', { sourceId: 'o', tile: {}, error: { status: 500 } }); still('another tile error');
    submit(d); await tick();
    assert.equal(d.requests.length, 1);
    assert.match($h(d, 'note').textContent, /Reload the atlas/, 'a submit says to reload');
  },
  async while_a_write_is_in_flight_nothing_can_switch_the_character_or_lose_a_draft() {
    let release;
    const gate = new Promise((resolve) => { release = resolve; });
    let id;
    const d = await boot({ data: 'owner', respond: async (req) => {
      await gate;
      if (req.method === 'DELETE') return { status: 200, json: { ok: true } };
      return { status: 200, json: { ok: true, action: 'moved', pin: savedPin(id, d.data.havens.places.find((p) => p.id === id).name, { label: req.body.label }) } };
    } });
    id = Number($h(d, 'char').value);                 // whichever character the form opens on
    const other = d.data.havens.places.find((p) => p.id !== id);
    const bastet = String(other.id);
    streetOk(d);
    const controls = ['pick', 'centre', 'lat', 'lng', 'label', 'desc', 'char', 'arm', 'save', 'remove'];
    type(d, $h(d, 'label'), 'Saved for the first');
    submit(d);
    assert.equal(d.requests.length, 1);
    for (const c of controls) assert.equal($h(d, c).disabled, true, c + ' is disabled during the save');
    assert.equal($h(d, 'note').textContent, 'Saving\u2026', 'a tile error does not replace the note');
    // A script-fired switch is ignored too, so no draft can be typed over another character.
    const sel = $h(d, 'char'); sel.value = bastet; fire(d, sel, 'change');
    assert.equal($h(d, 'label').value, 'Saved for the first', 'the change event did not load the other character');
    sel.value = String(id);                            // a disabled select cannot change in a browser
    assert.equal(d.requests.length, 1);
    submit(d);
    assert.equal(d.requests.length, 1, 'no second write while one is in flight');
    release();
    await tick(); await tick();
    for (const c of ['pick', 'centre', 'lat', 'lng', 'label', 'desc', 'char', 'arm']) {
      assert.equal($h(d, c).disabled, false, c + ' is enabled again after the response');
    }
    assert.equal($h(d, 'char').value, String(id), 'still the character that was saved');
    assert.equal($h(d, 'label').value, 'Saved for the first');
    assert.equal($h(d, 'note').textContent, 'Haven pin moved.');
    // Now the user can switch and type a draft; a later response for Aludra cannot undo it.
    sel.value = bastet; fire(d, sel, 'change');
    type(d, $h(d, 'label'), 'Bastet draft');
    assert.equal($h(d, 'char').value, bastet);
    assert.equal($h(d, 'label').value, 'Bastet draft');
  },
  async afterwrite_never_replaces_another_characters_draft() {
    // Defence in depth: even if the character changed some other way before the response,
    // the form for the other character is left alone.
    let release;
    const gate = new Promise((resolve) => { release = resolve; });
    let id;
    const d = await boot({ data: 'owner', respond: async (req) => {
      await gate;
      return { status: 200, json: { ok: true, action: 'moved', pin: savedPin(id, d.data.havens.places.find((p) => p.id === id).name, { label: req.body.label }) } };
    } });
    id = Number($h(d, 'char').value);                 // whichever character the form opens on
    const other = d.data.havens.places.find((p) => p.id !== id);
    const bastet = String(other.id);
    streetOk(d);
    type(d, $h(d, 'label'), 'Aludra text');
    submit(d);
    // Bypass the disabled picker the way only a bug could.
    const sel = $h(d, 'char'); sel.disabled = false; sel.value = bastet;
    release();
    await tick(); await tick();
    assert.equal($h(d, 'char').value, bastet, 'the response did not switch the form back');
  },
  async a_failed_or_unreachable_write_enables_the_controls_again() {
    let reply = { status: 409, json: { error: 'Not active.' } };
    const d = await boot({ data: 'owner', respond: async () => { await Promise.resolve(); if (reply === null) throw new Error('offline'); return reply; } });
    streetOk(d);
    const open = ['pick', 'centre', 'lat', 'lng', 'label', 'desc', 'char', 'arm'];
    for (const what of ['a refusal', 'a network failure']) {
      if (what === 'a network failure') reply = null;
      submit(d);
      for (const c of open) assert.equal($h(d, c).disabled, true, what + ': ' + c + ' disabled while pending');
      await tick(); await tick();
      for (const c of open) assert.equal($h(d, c).disabled, false, what + ': ' + c + ' enabled again');
      assert.equal($h(d, 'save').disabled, false, what + ': a retry is possible');
    }
    // A removal that fails also frees the form.
    $h(d, 'remove').click(); $h(d, 'remove').click();
    assert.equal($h(d, 'char').disabled, true);
    await tick(); await tick();
    assert.equal($h(d, 'char').disabled, false, 'removal failure: enabled again');
    assert.equal($h(d, 'remove').disabled, false);
  },
  async an_ordinary_503_still_allows_a_retry_and_shows_the_generic_text() {
    const d = await boot({ data: 'owner', respond: () => ({ status: 503, json: { error: HOSTILE } }) });
    streetOk(d);
    $h(d, 'centre').click();
    submit(d);
    await tick();
    assert.match($h(d, 'note').textContent, /could not be saved \(503\)/);
    assert.equal($h(d, 'save').disabled, false);
  },
  async a_network_failure_is_reported_and_keeps_the_form() {
    const d = await boot({ data: 'owner', respond: () => { throw new Error('offline'); } });
    streetOk(d);
    $h(d, 'centre').click();
    submit(d);
    await tick();
    assert.match($h(d, 'note').textContent, /could not be reached/);
    assert.equal($h(d, 'label').value, HOSTILE);
  },
  async staff_can_pick_any_active_character() {
    const d = await boot({ data: 'staff' });
    const names = [...$h(d, 'char').options].map((o) => o.textContent.replace(' (has a pin)', ''));
    assert.deepEqual(names, d.data.havens.places.map((p) => p.name));
    assert.ok(names.length >= 3);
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
