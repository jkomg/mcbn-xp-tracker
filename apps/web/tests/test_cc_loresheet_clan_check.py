"""Staff review flags loresheet dots a draft's clan cannot take (#476).

Drafts are made through the real creator routes (POST then PUT, as the wizard
autosaves) and read back through the real review page and template. The
catalogue is a file written per test and pointed to by patching
``cc_admin._CATALOG_JSON``, with the loader's cache cleared around each test:
the copy under app/static/character-app/ is a gitignored build artifact, stale
or absent depending on the machine, so no test may read it.

The entries below copy real ones from apps/character-app/src/data/Loresheets.ts.
That the build writes the catalogue faithfully from that file, for every entry,
is held by apps/character-app/src/test/loresheetCatalog.test.ts.
"""

import json
import os

import pytest
from flask import Blueprint, Flask
from jinja2 import ChoiceLoader, DictLoader, FileSystemLoader

import app.blueprints.cc_admin as cc_admin_module
from app.blueprints.cc_admin import bp as cc_admin_bp
from app.blueprints.character_creator import bp as character_creator_bp
from app.cc_loresheets import loresheet_clan_check, read_catalog
from app.db import CharacterDraft, db
from app.db_service import DBService
from tests.approve_helpers import approve_post

_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')

_fake_dashboard_bp = Blueprint('dashboard', __name__)


@_fake_dashboard_bp.route('/login')
def login():
    return 'login', 200


@_fake_dashboard_bp.route('/')
def index():  # linked from the loresheet list's breadcrumb
    return 'index', 200


def _dots(*dots):
    # ``effects`` (#479): a catalogue without them can't back submission.
    return [{'dot': n, 'name': name, 'clanRestriction': clans, 'effects': []} for n, name, clans in dots]


CARNA = {
    'id': 'carna', 'name': 'Carna', 'source': 'core', 'clanRestriction': ['Tremere'],
    'dots': _dots((1, 'Embrace the Vision', None), (2, 'The Rebel Trail', None)),
}
HESHA = {
    'id': 'hesha-ruhadze', 'name': 'Hesha Ruhadze', 'source': 'anarch', 'clanRestriction': None,
    'dots': _dots((1, "One of Hesha's Works", None), (4, 'Blood Cult', ['Ministry']),
                  (5, 'Hear the Blood Sing', ['Ministry'])),
}
THEO_BELL = {
    'id': 'theo-bell', 'name': 'Theo Bell', 'source': 'core', 'clanRestriction': None,
    'dots': _dots((1, 'Rebel Cell', None), (2, 'True Anarch', None)),
}
KIRIN_TAUNK = {
    'id': 'student-of-kirin-taunk', 'name': 'Student of Kirin Taunk', 'source': 'blood-sigils',
    'clanRestriction': ['Thin-Blood'], 'dots': _dots((1, 'Alchemical Theory', None)),
}
CATALOG = [CARNA, HESHA, THEO_BELL, KIRIN_TAUNK]


def _old_format(entries):
    """What the build wrote before #476: id, name and source only."""
    return [{k: e[k] for k in ('id', 'name', 'source')} for e in entries]


def _clear_catalog_cache():
    # Whichever loader is cached; before #476 it was _load_loresheet_catalog.
    for name in ('_read_loresheet_catalog', '_load_loresheet_catalog'):
        loader = getattr(cc_admin_module, name, None)
        if hasattr(loader, 'cache_clear'):
            loader.cache_clear()


@pytest.fixture
def catalog_path(tmp_path, monkeypatch):
    path = tmp_path / 'loresheet-catalog.json'
    monkeypatch.setattr(cc_admin_module, '_CATALOG_JSON', str(path))
    _clear_catalog_cache()
    yield path
    _clear_catalog_cache()


def _write(path, entries):
    path.write_text(json.dumps(entries), encoding='utf-8')


@pytest.fixture
def app():
    app = Flask(__name__)
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SECRET_KEY'] = 'test'
    app.config['CHARACTER_CREATION_MODE'] = 'everyone'
    app.config['ALLOWED_DISCORD_IDS'] = set()
    app.jinja_loader = ChoiceLoader([
        DictLoader({'base.html': '{% block content %}{% endblock %}'}),
        FileSystemLoader(_TEMPLATES_DIR),
    ])
    app.jinja_env.globals['csrf_token'] = lambda: 'token'
    db.init_app(app)
    app.register_blueprint(cc_admin_bp)
    app.register_blueprint(character_creator_bp)
    app.register_blueprint(_fake_dashboard_bp)
    with app.app_context():
        db.create_all()
        cc_admin_module.db_service = DBService()
    return app


def _player(app, discord_id='111'):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['discord_id'] = discord_id
    return client


def _staff(app):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['discord_name'] = 'teststaff'
    return client


def _merit(name, level):
    return {'name': name, 'level': level, 'summary': '', 'excludes': [], 'type': 'merit'}


def _draft(app, clan, merits=(), purchases=()):
    """Create and autosave a draft through the creator's own routes."""
    player = _player(app)
    res = player.post('/api/cc/characters', json={
        'character_name': 'Fiona Vale',
        'character_data': {'clan': 'Brujah', 'age_category': 'neonate'},
    })
    assert res.status_code == 201
    draft_id = res.get_json()['id']
    data = {
        'clan': clan,
        'sect': 'Camarilla',
        'age_category': 'neonate',
        'cc_xp_budget': 200,
        'merits': list(merits),
        'flaws': [],
        'loresheet_purchases': list(purchases),
    }
    res = player.put(f'/api/cc/characters/{draft_id}', json={'character_data': data})
    assert res.status_code == 200
    return draft_id


def _review(app, draft_id):
    res = _staff(app).get(f'/cc-admin/drafts/{draft_id}')
    assert res.status_code == 200
    return res.get_data(as_text=True)


def _block(body, testid):
    """One alert block's markup, whitespace collapsed, or None if there is none."""
    marker = f'data-testid="{testid}"'
    if marker not in body:
        return None
    start = body.index(marker)
    return ' '.join(body[start:body.index('</div>', start)].split())


# ── Incompatible picks ──────────────────────────────────────────────────────

def test_flags_freebies_and_starting_xp_dots_the_clan_cannot_take(app, catalog_path):
    _write(catalog_path, CATALOG)
    draft_id = _draft(
        app, 'Brujah',
        merits=[_merit('Carna: Embrace the Vision', 1), _merit('Theo Bell: Rebel Cell', 1),
                _merit('Hesha Ruhadze: Blood Cult', 4), _merit('Beautiful', 2)],
        purchases=[{'loresheet_id': 'carna', 'dot': 2},
                   {'loresheet_id': 'hesha-ruhadze', 'dot': 1},
                   {'loresheet_id': 'hesha-ruhadze', 'dot': 5},
                   {'loresheet_id': 'theo-bell', 'dot': 2}],
    )
    body = _review(app, draft_id)
    warning = _block(body, 'loresheet-clan-warning')

    assert warning is not None
    assert '<strong>4 loresheet picks not open to Brujah.</strong>' in warning
    assert 'it does not block approval' in warning
    # Sheet-level restriction, both sources.
    assert 'Freebies merit: <strong>Carna: Embrace the Vision</strong> — Carna is Tremere only' in warning
    assert 'Starting XP: <strong>Carna • dot 2 — The Rebel Trail</strong> — Carna is Tremere only' in warning
    # Dot-level restriction on an otherwise open sheet, both sources.
    assert ('Freebies merit: <strong>Hesha Ruhadze: Blood Cult</strong> — '
            'dot 4 (Blood Cult) is Ministry only') in warning
    assert ('Starting XP: <strong>Hesha Ruhadze • dot 5 — Hear the Blood Sing</strong> — '
            'dot 5 (Hear the Blood Sing) is Ministry only') in warning
    # Open dots and ordinary merits are not flagged.
    for kept in ('Theo Bell', "One of Hesha", 'Beautiful'):
        assert kept not in warning
    assert body.count('Not open to clan</span>') == 4
    assert _block(body, 'loresheet-clan-unchecked') is None
    # The purchase rows get the catalogue's dot name.
    assert 'Hear the Blood Sing</span>' in body


HIGH_CLAN = {
    'id': 'high-clan', 'name': 'High Clan', 'source': 'core',
    'clanRestriction': ['Brujah', 'Hecata', 'Lasombra', 'Toreador', 'Tzimisce', 'Ventrue'],
    'legacyMeritNames': {'Peacock': 1, 'Sway the Low': 2},
    'dots': _dots((1, 'Peacock', None), (2, 'Sway the Low', None)),
}


def test_flags_an_older_drafts_bare_loresheet_dot_names(app, catalog_path):
    # The older loresheet list saved "Sway the Low", not "High Clan: Sway the Low".
    _write(catalog_path, CATALOG + [HIGH_CLAN])
    draft_id = _draft(app, 'Gangrel', merits=[_merit('Sway the Low', 2), _merit('Beautiful', 2)])
    warning = _block(_review(app, draft_id), 'loresheet-clan-warning')
    assert warning is not None
    assert ('Freebies merit: <strong>Sway the Low</strong> — High Clan is '
            'Brujah / Hecata / Lasombra / Toreador / Tzimisce / Ventrue only') in warning
    assert 'Beautiful' not in warning
    assert _block(_review(app, _draft(app, 'Ventrue', merits=[_merit('Sway the Low', 2)])),
                  'loresheet-clan-warning') is None


def test_bare_names_need_the_catalogues_map_and_one_owner(app, catalog_path):
    unmapped = {k: v for k, v in HIGH_CLAN.items() if k != 'legacyMeritNames'}
    _write(catalog_path, CATALOG + [unmapped])
    assert _block(_review(app, _draft(app, 'Gangrel', merits=[_merit('Sway the Low', 2)])),
                  'loresheet-clan-warning') is None
    # Two sheets claiming one bare name: which was meant is unknown, so neither.
    twin = {**HIGH_CLAN, 'id': 'high-clan-2', 'name': 'High Clan Again'}
    _write(catalog_path, CATALOG + [HIGH_CLAN, twin])
    assert _block(_review(app, _draft(app, 'Gangrel', merits=[_merit('Sway the Low', 2)])),
                  'loresheet-clan-warning') is None


def test_is_read_only_and_blocks_neither_submission_nor_approval(app, catalog_path):
    _write(catalog_path, CATALOG)
    draft_id = _draft(app, 'Brujah', merits=[_merit('Carna: Embrace the Vision', 1)],
                      purchases=[{'loresheet_id': 'carna', 'dot': 1}])
    with app.app_context():
        saved = db.session.get(CharacterDraft, draft_id).character_data

    assert _player(app).post(f'/api/cc/characters/{draft_id}/submit').status_code == 200
    assert _block(_review(app, draft_id), 'loresheet-clan-warning') is not None
    res = approve_post(_staff(app), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code in (200, 302)

    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'approved'
        assert draft.character_data == saved


def test_says_nothing_when_every_pick_is_open_to_the_clan(app, catalog_path):
    _write(catalog_path, CATALOG)
    draft_id = _draft(
        app, 'Tremere',
        merits=[_merit('Carna: Embrace the Vision', 1), _merit('Theo Bell: Rebel Cell', 1)],
        purchases=[{'loresheet_id': 'carna', 'dot': 2}, {'loresheet_id': 'hesha-ruhadze', 'dot': 1}],
    )
    body = _review(app, draft_id)
    assert _block(body, 'loresheet-clan-warning') is None
    assert _block(body, 'loresheet-clan-unchecked') is None
    assert 'Not open to clan' not in body
    assert 'Clan not checked' not in body


def test_matches_the_clan_spelling_exactly_as_the_creator_does(app, catalog_path):
    # This fixture spells the restriction "Thin-Blood", as the source did before
    # the creator was fixed; the clan is "Thin-blood". The creator's exact match
    # would refuse it, so review shows the same, never folding case.
    _write(catalog_path, CATALOG)
    draft_id = _draft(app, 'Thin-blood',
                      purchases=[{'loresheet_id': 'student-of-kirin-taunk', 'dot': 1}])
    warning = _block(_review(app, draft_id), 'loresheet-clan-warning')
    assert warning is not None
    assert 'Student of Kirin Taunk is Thin-Blood only' in warning


def test_a_thin_blood_sheet_spelled_like_the_clan_passes(app, catalog_path):
    fixed = {**KIRIN_TAUNK, 'clanRestriction': ['Thin-blood']}
    _write(catalog_path, [CARNA, HESHA, THEO_BELL, fixed])
    draft_id = _draft(app, 'Thin-blood',
                      purchases=[{'loresheet_id': 'student-of-kirin-taunk', 'dot': 1}])
    assert _block(_review(app, draft_id), 'loresheet-clan-warning') is None


# ── Picks that cannot be checked ────────────────────────────────────────────

def test_unknown_loresheets_and_dots_are_unchecked_not_valid(app, catalog_path):
    _write(catalog_path, CATALOG)
    draft_id = _draft(
        app, 'Brujah',
        merits=[_merit('Carna: Not A Real Dot', 1), _merit('Allies: Effectiveness', 1)],
        purchases=[{'loresheet_id': 'not-a-loresheet', 'dot': 1},
                   {'loresheet_id': 'theo-bell', 'dot': 5},
                   {'loresheet_id': 'theo-bell', 'dot': 'two'}],
    )
    body = _review(app, draft_id)
    unchecked = _block(body, 'loresheet-clan-unchecked')

    assert _block(body, 'loresheet-clan-warning') is None
    assert unchecked is not None
    assert '<strong>4 loresheet picks could not be checked against the clan.</strong>' in unchecked
    assert '&#34;not-a-loresheet&#34; is not in the loresheet catalogue' in unchecked
    assert 'dot 5 is not in the catalogue for this loresheet' in unchecked
    assert 'no valid dot number' in unchecked
    assert 'Carna: Not A Real Dot</strong> — not a dot of that loresheet' in unchecked
    # An ordinary merit that happens to contain a colon is left alone.
    assert 'Allies' not in unchecked
    assert body.count('Clan not checked</span>') == 4


def test_old_format_catalogue_reports_picks_unchecked(app, catalog_path):
    _write(catalog_path, _old_format(CATALOG))
    draft_id = _draft(app, 'Brujah', merits=[_merit('Carna: Embrace the Vision', 1)],
                      purchases=[{'loresheet_id': 'hesha-ruhadze', 'dot': 5}])
    body = _review(app, draft_id)
    unchecked = _block(body, 'loresheet-clan-unchecked')

    assert _block(body, 'loresheet-clan-warning') is None
    assert unchecked is not None
    assert unchecked.count('the catalogue has no clan-restriction data for this loresheet') == 2
    # Names and sources still come from the old catalogue.
    assert '<strong>Hesha Ruhadze</strong>' in body
    assert 'Anarch' in body


@pytest.mark.parametrize('contents, message', [
    (None, 'is missing from this deploy'),
    ('{not json', 'could not be read'),
    ('{"id": "carna"}', 'could not be read'),
], ids=['missing', 'invalid-json', 'not-a-list'])
def test_missing_or_unreadable_catalogue_says_picks_were_not_checked(
        app, catalog_path, contents, message):
    if contents is not None:
        catalog_path.write_text(contents, encoding='utf-8')
    draft_id = _draft(
        app, 'Brujah',
        merits=[_merit('Carna: Embrace the Vision', 1), _merit('Beautiful', 2)],
        purchases=[{'loresheet_id': 'carna', 'dot': 1}],
    )
    body = _review(app, draft_id)
    unchecked = _block(body, 'loresheet-clan-unchecked')

    assert _block(body, 'loresheet-clan-warning') is None
    assert unchecked is not None
    assert message in unchecked
    assert 'Carna: Embrace the Vision' in unchecked
    assert 'carna • dot 1' in unchecked
    assert 'Beautiful' not in unchecked


def test_missing_catalogue_is_not_mentioned_without_loresheet_picks(app, catalog_path):
    draft_id = _draft(app, 'Brujah', merits=[_merit('Beautiful', 2)])
    body = _review(app, draft_id)
    assert _block(body, 'loresheet-clan-unchecked') is None
    assert _block(body, 'loresheet-clan-warning') is None


@pytest.mark.parametrize('entries', [
    [{**CARNA, 'source': None}],
    [THEO_BELL, {**CARNA, 'source': None}],
    [],
    [1, 'not an entry'],
], ids=['bad-freebies-record', 'partly-usable', 'empty', 'all-discarded'])
def test_discarded_or_empty_catalogue_warns_for_freebies_only_draft(app, catalog_path, entries):
    _write(catalog_path, entries)
    draft_id = _draft(app, 'Brujah', merits=[_merit('Carna: Embrace the Vision', 1)])
    with app.app_context():
        saved = db.session.get(CharacterDraft, draft_id).character_data

    body = _review(app, draft_id)
    unchecked = _block(body, 'loresheet-clan-unchecked')
    assert unchecked is not None
    assert 'Carna: Embrace the Vision' in unchecked
    assert 'could not be read' in unchecked
    assert _block(body, 'loresheet-clan-warning') is None
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).character_data == saved

    # A partial catalogue remains useful to the list page, but it must not
    # silently certify the draft after rejecting a malformed record.
    listing = _staff(app).get('/cc-admin/loresheets')
    assert listing.status_code == 200
    if THEO_BELL in entries:
        assert 'Theo Bell' in listing.get_data(as_text=True)


def test_malformed_restriction_data_makes_that_loresheet_unchecked():
    bad_dot = {**CARNA, 'dots': [{'dot': 1, 'name': 'Embrace the Vision', 'clanRestriction': 'Tremere'}]}
    bad_sheet = {**HESHA, 'clanRestriction': 'Ministry'}
    result = loresheet_clan_check(
        {'clan': 'Brujah',
         'merits': [_merit('Carna: Embrace the Vision', 1)],
         'loresheet_purchases': [{'loresheet_id': 'hesha-ruhadze', 'dot': 5},
                                 {'loresheet_id': 'theo-bell', 'dot': 1}]},
        [bad_dot, bad_sheet, THEO_BELL], None,
    )
    assert result['incompatible'] == []
    assert [i['pick'] for i in result['unchecked']] == [
        'Hesha Ruhadze • dot 5', 'Carna: Embrace the Vision',
    ]
    assert result['purchase_flags'] == {0: 'unchecked'}
    assert result['merit_flags'] == {0: 'unchecked'}


# ── Other catalogue consumers ───────────────────────────────────────────────

@pytest.mark.parametrize('contents', [
    json.dumps(CATALOG), json.dumps(_old_format(CATALOG)),
], ids=['new-format', 'old-format'])
def test_loresheet_list_reads_old_and_new_catalogues(app, catalog_path, contents):
    catalog_path.write_text(contents, encoding='utf-8')
    res = _staff(app).get('/cc-admin/loresheets')
    assert res.status_code == 200
    body = res.get_data(as_text=True)
    for name in ('Carna', 'Hesha Ruhadze', 'Theo Bell', 'Student of Kirin Taunk'):
        assert name in body


@pytest.mark.parametrize('contents', [None, '{not json', '[1, "x", {"id": ["carna"]}]'],
                         ids=['missing', 'invalid-json', 'malformed-entries'])
def test_loresheet_list_survives_a_missing_or_unreadable_catalogue(app, catalog_path, contents):
    if contents is not None:
        catalog_path.write_text(contents, encoding='utf-8')
    assert _staff(app).get('/cc-admin/loresheets').status_code == 200


def test_read_catalog_keeps_only_entries_with_string_id_name_and_source(tmp_path):
    path = tmp_path / 'c.json'
    path.write_text(json.dumps([CARNA, {'id': 'x'}, 'y', {'id': ['z'], 'name': 'n', 'source': 's'}]),
                    encoding='utf-8')
    entries, problem = read_catalog(str(path))
    assert problem == 'malformed'
    assert [e['id'] for e in entries] == ['carna']
