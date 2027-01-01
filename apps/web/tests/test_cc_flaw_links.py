"""Background flaws linked to the background they modify (#264).

The creator stamps ``background`` on a flaw; the web app trusts it only while it
names a background the sheet still holds, and uses it to pre-fill the flaw notes
a donated background comes with.
"""

import json
import os
import re
import sys

import pytest

from flask import Blueprint, Flask
from flask_wtf.csrf import CSRFProtect

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.blueprints import coteries as coteries_module  # noqa: E402
from app.background_owners import owner_note  # noqa: E402
from app.cc_flaw_links import linked_flaws  # noqa: E402
from app.db import (CharacterDraft, Coterie, CoterieAdvantage,  # noqa: E402
                    CoterieMember, DbCharacter, DbCharacterBackground, db)
from app.db_service import DBService  # noqa: E402

STAFF_ID = '999'
PLAYER_ID = '111'
_TEMPLATES_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', 'app', 'templates'))
_STATIC_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', 'app', 'static'))


def _bg(name, level):
    return {'name': name, 'level': level, 'type': 'merit', 'summary': '', 'excludes': []}


def _flaw(name, level=1, **extra):
    return {'name': name, 'level': level, 'type': 'flaw', 'summary': '', 'excludes': [], **extra}


def _sheet(flaws, backgrounds=None):
    return {'backgrounds': [_bg('Haven', 2)] if backgrounds is None else backgrounds,
            'merits': [], 'flaws': flaws}


# ── Reading the link ─────────────────────────────────────────────────────────

def test_a_flaw_linked_to_a_held_background_is_grouped_under_it():
    out = linked_flaws(_sheet([_flaw('Creepy', background='Haven'), _flaw('Enemy')]))
    assert list(out) == ['haven']
    assert out['haven'] == [{'name': 'Creepy', 'level': 1, 'label': 'Creepy'}]


def test_several_flaws_on_one_background_keep_sheet_order():
    out = linked_flaws(_sheet([_flaw('Haunted', background='Haven'), _flaw('Creepy', background='Haven')]))
    assert [f['name'] for f in out['haven']] == ['Haunted', 'Creepy']


def test_a_link_to_a_background_the_sheet_lacks_is_ignored():
    assert linked_flaws(_sheet([_flaw('Creepy', background='Haven')], backgrounds=[_bg('Resources', 2)])) == {}


def test_a_link_to_a_background_with_no_dots_is_ignored():
    assert linked_flaws(_sheet([_flaw('Creepy', background='Haven')], backgrounds=[_bg('Haven', 0)])) == {}


def test_a_link_that_is_not_a_string_is_ignored():
    for junk in (['Haven'], {'name': 'Haven'}, 7, True, None, ''):
        assert linked_flaws(_sheet([_flaw('Creepy', background=junk)])) == {}, junk


def test_a_link_is_cleaned_like_other_free_text_before_it_is_matched():
    out = linked_flaws(_sheet([_flaw('Creepy', background='  Haven\n')]))
    assert 'haven' in out
    # Markup characters and control characters never reach a note.
    assert linked_flaws(_sheet([_flaw('Creepy', background='Ha\x00ven')])) == {}


def test_legacy_sheets_without_links_have_none():
    assert linked_flaws(_sheet([_flaw('Creepy'), _flaw('Haunted')])) == {}
    assert linked_flaws({}) == {}
    assert linked_flaws(None) == {}
    assert linked_flaws({'flaws': 'Creepy', 'backgrounds': []}) == {}


def test_malformed_flaw_entries_are_skipped():
    out = linked_flaws(_sheet(['Creepy', None, {'background': 'Haven'}, _flaw('Haunted', background='Haven')]))
    assert [f['name'] for f in out['haven']] == ['Haunted']


def test_an_unreadable_background_rating_trusts_no_link():
    sheet = _sheet([_flaw('Creepy', background='Haven')], backgrounds=[{'name': 'Haven', 'level': 'lots'}])
    assert linked_flaws(sheet) == {}


def test_a_background_the_predator_type_grants_counts_as_held():
    sheet = _sheet([_flaw('Compromised', 2, background='Haven')], backgrounds=[])
    sheet['predator_type_grants'] = [{'name': 'Haven', 'level': 1, 'type': 'merit', 'background': True}]
    assert 'haven' in linked_flaws(sheet)


def _picks(*picks):
    return {'name': 'Trapdoor', 'pickedMeritsAndFlaws': list(picks)}


def test_a_flaw_picked_at_the_predator_type_is_collected_with_its_detail():
    sheet = _sheet([], backgrounds=[_bg('Haven', 2)])
    sheet['predatorType'] = _picks(_flaw('Creepy', background='Haven'), _bg('Retainer', 1))
    out = linked_flaws(sheet)
    assert out['haven'] == [{'name': 'Creepy', 'level': 1, 'label': 'Creepy'}]
    assert owner_note(sheet['predatorType']['pickedMeritsAndFlaws'][0], sheet) == 'on Haven'


def test_a_pick_the_sheet_also_holds_is_listed_once_with_the_sheets_entry():
    sheet = _sheet([_flaw('Creepy', 2, background='Haven')], backgrounds=[_bg('Haven', 2)])
    sheet['predatorType'] = _picks(_flaw('Creepy', 1, background='Haven'), _flaw('Haunted', background='Haven'))
    out = linked_flaws(sheet)
    assert [(f['name'], f['level']) for f in out['haven']] == [('Creepy', 2), ('Haunted', 1)]


def test_a_predator_pick_with_a_link_to_a_background_not_held_is_ignored():
    sheet = _sheet([], backgrounds=[_bg('Resources', 2)])
    sheet['predatorType'] = _picks(_flaw('Creepy', background='Haven'))
    assert linked_flaws(sheet) == {}
    sheet['predatorType'] = 'Trapdoor'
    assert linked_flaws(sheet) == {}


def test_a_background_a_loresheet_grants_counts_as_held(monkeypatch):
    # roster_backgrounds adds what loresheet dots grant; stand in for one.
    import app.cc_flaw_links as module
    monkeypatch.setattr(module, 'roster_backgrounds', lambda data: [('Haven', 2)])
    assert 'haven' in linked_flaws(_sheet([_flaw('Creepy', background='Haven')], backgrounds=[]))


def test_a_flaw_is_noted_on_the_background_the_sheet_holds():
    sheet = _sheet([_flaw('Creepy', background='haven')], backgrounds=[_bg('Haven', 2)])
    assert owner_note(sheet['flaws'][0], sheet) == 'on Haven'
    assert owner_note(_flaw('Creepy'), sheet) == 'on Haven'     # the only one it can be on
    assert owner_note(_flaw('Enemy'), sheet) == ''
    assert owner_note(_flaw('Stalkers', background='Mask'), sheet) == ''
    # The catalogue's word on a Haven flaw counts over a stamp that names something else.
    assert owner_note(_flaw('Creepy', background='Mask'), sheet) == 'on Haven'
    assert owner_note('Creepy', sheet) == ''
    assert owner_note(sheet['flaws'][0], None) == ''


# ── The donation flow ────────────────────────────────────────────────────────

def _app():
    app = Flask(__name__, template_folder=_TEMPLATES_DIR, static_folder=_STATIC_DIR)
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
                      SQLALCHEMY_TRACK_MODIFICATIONS=False, SECRET_KEY='test',
                      WTF_CSRF_ENABLED=False, ALLOWED_DISCORD_IDS={STAFF_ID})
    db.init_app(app)
    CSRFProtect().init_app(app)
    app.register_blueprint(coteries_module.bp, url_prefix='/coteries')
    player = Blueprint('player', __name__)
    player.add_url_rule('/player/<name>', 'character', lambda name: 'ok')
    roster = Blueprint('roster', __name__)
    roster.add_url_rule('/roster/<name>', 'detail', lambda name: 'ok')
    app.register_blueprint(player)
    app.register_blueprint(roster)
    # The page chrome links to blueprints these tests do not load.
    app.url_build_error_handlers.append(lambda error, endpoint, values: '#')
    with app.app_context():
        db.create_all()
    return app


def _client(app, discord_id):
    c = app.test_client()
    with c.session_transaction() as sess:
        sess['discord_id'] = discord_id
        if discord_id == STAFF_ID:
            sess['authenticated'] = True
            sess['staff_user'] = 'Staff Tester'
    return c


def _setup(app, sheet, pending=('Haven', 'Resources')):
    """A coterie whose member has an approved sheet and backgrounds pending donation."""
    with app.app_context():
        coterie = Coterie(name='The Accord', slug='accord', status='active', creation_state='active')
        char = DbCharacter(character_name='Fiora', player_discord=PLAYER_ID, active=True, status='active')
        db.session.add_all([coterie, char])
        db.session.flush()
        db.session.add(CoterieMember(coterie_id=coterie.id, roster_character_id=char.id,
                                     free_dots_remaining=2, role='leader'))
        if sheet is not None:
            db.session.add(CharacterDraft(player_discord_id=PLAYER_ID, character_name='Fiora',
                                          status='approved', roster_character_id=char.id,
                                          character_data=json.dumps(sheet)))
        db.session.commit()
        ids = {}
        for name in pending:
            DBService().set_character_background('Fiora', name, 2, 'test')
        for bg in DbCharacterBackground.query.all():
            if bg.background_name in pending:
                bg.donation_pending_coterie_id = coterie.id
                ids[bg.background_name] = bg.id
        db.session.commit()
        return ids


_LINKED = _sheet([_flaw('Creepy', background='Haven'), _flaw('Haunted', background='Haven'),
                  _flaw('Enemy')],
                 backgrounds=[_bg('Haven', 2), _bg('Resources', 2)])


_TRAPDOOR = {**_sheet([_flaw('Enemy')], backgrounds=[]),
             'predatorType': _picks(_flaw('Creepy', background='Haven')),
             'predator_type_grants': [{'name': 'Haven', 'level': 1, 'type': 'merit', 'background': True}]}


def test_a_predator_picked_flaw_reaches_both_donation_pages():
    app = _app()
    _setup(app, _TRAPDOOR, pending=('Haven',))
    assert 'value="Creepy (1)"' in _client(app, STAFF_ID).get('/coteries/accord/manage').get_data(as_text=True)
    assert 'Comes with: Creepy (1)' in _client(app, PLAYER_ID).get('/coteries/accord').get_data(as_text=True)


def test_a_predator_pick_also_on_the_sheet_is_prefilled_once():
    app = _app()
    sheet = {**_TRAPDOOR, 'flaws': [_flaw('Creepy', background='Haven')]}
    _setup(app, sheet, pending=('Haven',))
    html = _client(app, STAFF_ID).get('/coteries/accord/manage').get_data(as_text=True)
    assert 'value="Creepy (1)"' in html and 'Creepy (1), Creepy' not in html


def test_the_staff_approval_form_is_prefilled_with_the_linked_flaws():
    app = _app()
    ids = _setup(app, _LINKED)
    html = _client(app, STAFF_ID).get('/coteries/accord/manage').get_data(as_text=True)
    assert 'value="Creepy (1), Haunted (1)"' in html
    # Resources has none linked, and unlinked Enemy is not guessed at.
    assert html.count('name="flaw_notes"') == 2
    assert html.count('value="Creepy (1), Haunted (1)"') == 1
    assert 'Enemy' not in html
    assert set(ids) == {'Haven', 'Resources'}


def test_approving_with_the_prefilled_notes_records_them_as_the_coterie_flaw():
    app = _app()
    ids = _setup(app, _LINKED, pending=('Haven',))
    res = _client(app, STAFF_ID).post(f"/coteries/accord/donate/{ids['Haven']}/approve",
                                      data={'flaw_notes': 'Creepy (1), Haunted (1)'})
    assert res.status_code == 302
    with app.app_context():
        flaw = CoterieAdvantage.query.filter_by(advantage_type='flaw').one()
        assert flaw.name == 'Haven flaw(s)' and flaw.notes == 'Creepy (1), Haunted (1)'


def test_staff_can_clear_the_prefill_and_nothing_is_added():
    app = _app()
    ids = _setup(app, _LINKED, pending=('Haven',))
    _client(app, STAFF_ID).post(f"/coteries/accord/donate/{ids['Haven']}/approve", data={'flaw_notes': ''})
    with app.app_context():
        assert CoterieAdvantage.query.filter_by(advantage_type='flaw').count() == 0


def test_a_legacy_sheet_leaves_the_notes_field_empty():
    app = _app()
    _setup(app, _sheet([_flaw('Creepy'), _flaw('Haunted')], backgrounds=[_bg('Haven', 2), _bg('Resources', 2)]))
    html = _client(app, STAFF_ID).get('/coteries/accord/manage').get_data(as_text=True)
    assert 'name="flaw_notes"' in html
    assert 'Creepy' not in html


def test_a_character_without_an_approved_sheet_still_gets_the_form():
    app = _app()
    _setup(app, None)
    res = _client(app, STAFF_ID).get('/coteries/accord/manage')
    assert res.status_code == 200 and 'name="flaw_notes"' in res.get_data(as_text=True)


def test_a_player_sees_what_their_pending_donation_comes_with():
    app = _app()
    _setup(app, _LINKED)
    html = _client(app, PLAYER_ID).get('/coteries/accord').get_data(as_text=True)
    assert 'Comes with: Creepy (1), Haunted (1)' in html
    assert html.count('Comes with:') == 1


def test_a_player_cannot_make_up_the_link_through_the_donate_request():
    app = _app()
    _setup(app, _LINKED, pending=())
    with app.app_context():
        DBService().set_character_background('Fiora', 'Haven', 2, 'test')
        bg_id = DbCharacterBackground.query.one().id
    res = _client(app, PLAYER_ID).post(f'/coteries/accord/donate/{bg_id}',
                                       data={'flaw_notes': 'Enemy', 'background': 'Mask'})
    assert res.status_code == 302
    with app.app_context():
        assert CoterieAdvantage.query.count() == 0


# ── The approved sheet pages ─────────────────────────────────────────────────

def _rows_from(body, name):
    """(name, whether it sits under another) of each advantage a page lists, from `name` on."""
    rows = [(text.strip(), 'sheet-trait-child' in css) for css, text in re.findall(
        r'<div class="(sheet-trait-row[^"]*)"[^>]*>\s*<span class="sheet-trait-name">([^<]*)', body)]
    return rows[[text for text, _child in rows].index(name):]


def test_approved_sheet_pages_show_a_linked_flaw_under_its_background():
    from tests.test_cc_merit_detail import _approved_sheet_pages

    data = {**_sheet([_flaw('Creepy', background='Haven'), _flaw('Haunted'),
                      _flaw('Stalkers', background='Mask')],
                     backgrounds=[_bg('Haven', 2)]),
            'clan': 'Toreador', 'predatorType': {'name': 'Alleycat'}}
    for body in _approved_sheet_pages(data):
        haven, *under = _rows_from(body, 'Haven')
        assert under[:2] == [('Creepy', True), ('Haunted', True)]
        assert ('Stalkers', False) in under


def test_approved_sheet_pages_show_a_linked_predator_pick_under_its_background():
    from tests.test_cc_merit_detail import _approved_sheet_pages

    data = {**_sheet([], backgrounds=[_bg('Haven', 1)]), 'clan': 'Toreador',
            'predatorType': _picks(_flaw('Creepy', background='Haven'), _flaw('Haunted'),
                                   _flaw('Known Corpse', background='Mask'),
                                   {**_bg('Retainer', 1), 'background': 'Haven'})}
    for body in _approved_sheet_pages(data):
        assert body.count('data-testid="predator-pick"') == 4
        haven, *under = _rows_from(body, 'Haven')
        assert under[:2] == [('Creepy', True), ('Haunted', True)]
        assert {('Known Corpse', False), ('Retainer', False)} <= set(under)


# ── A hostile draft cannot break the donation pages ──────────────────────────

_ODD_FLAWS = [
    [{'name': [], 'background': 'Haven'}],
    [{'name': {'x': 1}, 'background': 'Haven'}],
    [{'name': None, 'background': 'Haven'}],
    [{'name': '   ', 'background': 'Haven'}],
    ['Creepy', 7, None, ['Creepy']],
    'Creepy',
    {'name': 'Creepy'},
    None,
]


@pytest.mark.parametrize('flaws', _ODD_FLAWS, ids=range(len(_ODD_FLAWS)))
@pytest.mark.parametrize('where', ['flaws', 'picks'])
def test_odd_flaw_shapes_never_break_the_donation_pages(flaws, where):
    sheet = _sheet([_flaw('Creepy', background='Haven')], backgrounds=[_bg('Haven', 2)])
    if where == 'flaws':
        sheet['flaws'] = flaws + sheet['flaws'] if isinstance(flaws, list) else flaws
    else:
        sheet['predatorType'] = {'pickedMeritsAndFlaws': flaws}
    app = _app()
    _setup(app, sheet, pending=('Haven',))
    assert _client(app, STAFF_ID).get('/coteries/accord/manage').status_code == 200
    assert _client(app, PLAYER_ID).get('/coteries/accord').status_code == 200
    assert linked_flaws(sheet) is not None


def test_a_valid_flaw_survives_its_malformed_neighbours():
    sheet = _sheet([{'name': []}, None, _flaw('Creepy', background='Haven')], backgrounds=[_bg('Haven', 2)])
    assert [f['name'] for f in linked_flaws(sheet)['haven']] == ['Creepy']


@pytest.mark.parametrize('sheet_name', ['creepy', ' Creepy ', 'CREEPY', '\tcreepy\u00a0'])
def test_a_pick_differing_only_in_case_or_spacing_is_listed_once(sheet_name):
    sheet = _sheet([_flaw(sheet_name, 2, background='Haven')], backgrounds=[_bg('Haven', 2)])
    sheet['predatorType'] = _picks(_flaw('Creepy', 1, background='Haven'))
    out = linked_flaws(sheet)['haven']
    assert len(out) == 1 and out[0]['name'] == sheet_name and out[0]['level'] == 2


def test_inner_whitespace_and_case_are_ignored_when_matching_a_pick():
    sheet = _sheet([_flaw('Known  Corpse', 1, background='Mask')], backgrounds=[_bg('Mask', 1)])
    sheet['predatorType'] = _picks(_flaw('known corpse', 1, background='Mask'))
    assert [f['name'] for f in linked_flaws(sheet)['mask']] == ['Known  Corpse']


# ── Mask, which the creator keeps under merits ───────────────────────────────

def _mask_sheet(level=2, flaws=None):
    """What the picker saves: Mask in merits, not backgrounds."""
    return {**_sheet(flaws if flaws is not None else [_flaw('Known Corpse', background='Mask')], backgrounds=[]),
            'merits': [{**_bg('Mask', level)}]}


def test_a_mask_in_merits_is_a_held_background():
    assert [f['name'] for f in linked_flaws(_mask_sheet())['mask']] == ['Known Corpse']
    assert owner_note(_flaw('Known Corpse', background='Mask'), _mask_sheet()) == 'on Mask'


def test_a_mask_in_merits_needs_dots_and_other_merits_never_count():
    assert linked_flaws(_mask_sheet(level=0)) == {}
    sheet = {**_mask_sheet(), 'merits': [_bg('Herd', 2)]}
    assert linked_flaws(sheet) == {}
    herd = {**_mask_sheet(flaws=[_flaw('Stalkers', background='Herd')]), 'merits': [_bg('Herd', 2)]}
    assert linked_flaws(herd) == {}, 'only the link table\'s parents count when stored in merits'
    odd = {**_mask_sheet(), 'merits': [None, 'Mask', {'name': ['Mask'], 'level': 2}, {**_bg('Mask', True)}]}
    assert linked_flaws(odd) == {}


def test_link_parents_match_the_creators():
    from app.cc_flaw_links import LINK_PARENTS
    assert LINK_PARENTS == ('Fame', 'Haven', 'Mask')


def test_a_mask_in_merits_prefills_the_donation_notes():
    app = _app()
    ids = _setup(app, _mask_sheet(flaws=[_flaw('Known Corpse', background='Mask'),
                                         _flaw('Known Blankbody', background='Mask')]),
                 pending=('Mask',))
    assert set(ids) == {'Mask'}
    html = _client(app, STAFF_ID).get('/coteries/accord/manage').get_data(as_text=True)
    assert 'value="Known Corpse (1), Known Blankbody (1)"' in html
    assert 'Comes with: Known Corpse (1), Known Blankbody (1)' in \
        _client(app, PLAYER_ID).get('/coteries/accord').get_data(as_text=True)


# ── A background a loresheet grants ──────────────────────────────────────────
# These use the built loresheet catalogue (npm run catalog; CI requires it);
# conftest otherwise points every test at a stand-in.

import app.blueprints.cc_admin as cc_admin_module  # noqa: E402

_BUILT_CATALOG = cc_admin_module._CATALOG_JSON

_needs_catalog = pytest.mark.skipif(
    not os.path.exists(_BUILT_CATALOG) and os.environ.get('REQUIRE_LORESHEET_CATALOG') != '1',
    reason='needs the catalogue (npm run catalog in apps/character-app)')


@pytest.fixture
def built_catalog(monkeypatch):
    assert os.path.exists(_BUILT_CATALOG), 'run npm run catalog in apps/character-app'
    monkeypatch.setattr(cc_admin_module, '_CATALOG_JSON', _BUILT_CATALOG)
    cc_admin_module._read_loresheet_catalog.cache_clear()
    yield
    cc_admin_module._read_loresheet_catalog.cache_clear()

def _bankers(**extra):
    return {**_sheet([_flaw('Known Corpse', background='Mask')], backgrounds=[]),
            'loresheet_purchases': [{'loresheet_id': 'bankers-of-dunsirn', 'dot': 1}],
            'loresheet_choices': {}, **extra}


@_needs_catalog
def test_the_catalogue_grants_bankers_of_dunsirn_a_mask_staff_place_by_hand(built_catalog):
    from app.cc_background_stories import loresheet_grants, roster_backgrounds
    sheet = _bankers()
    grants = [g for g in loresheet_grants(sheet) if g['name'] == 'Mask']
    assert grants and grants[0]['by_hand'] is True and grants[0]['level'] == 2
    assert roster_backgrounds(sheet) == [], 'the roster never takes it, which is why this matters'


@_needs_catalog
def test_a_mask_a_loresheet_grants_is_a_held_background(built_catalog):
    sheet = _bankers()
    assert [f['name'] for f in linked_flaws(sheet)['mask']] == ['Known Corpse']
    assert owner_note(sheet['flaws'][0], sheet) == 'on Mask (Bankers of Dunsirn)'


@_needs_catalog
def test_a_loresheet_grant_that_is_not_a_link_parent_does_not_count(built_catalog):
    # Descendant of Xaviar grants Status by hand; no flaw links to Status.
    sheet = {**_sheet([_flaw('Stalkers', background='Status')], backgrounds=[]),
             'loresheet_purchases': [{'loresheet_id': 'descendant-of-xaviar', 'dot': 1}],
             'loresheet_choices': {}}
    from app.cc_background_stories import loresheet_grants
    assert any(g['name'] == 'Status' and g.get('by_hand') for g in loresheet_grants(sheet))
    assert linked_flaws(sheet) == {}


@_needs_catalog
def test_no_loresheet_dot_means_no_loresheet_mask(built_catalog):
    sheet = {**_bankers(), 'loresheet_purchases': []}
    assert linked_flaws(sheet) == {}


@_needs_catalog
def test_a_loresheet_mask_reaches_the_sheet_pages_and_the_donation_notes(built_catalog):
    from tests.test_cc_merit_detail import _approved_sheet_pages

    data = {**_bankers(), 'clan': 'Hecata', 'predatorType': {'name': 'Alleycat'}}
    for body in _approved_sheet_pages(data):
        rows = _rows_from(body, 'Mask (Bankers of Dunsirn)')
        assert ('Known Corpse', True) in rows[1:]
    # Staff place the Mask on the roster by hand; donating it then brings the flaw.
    app = _app()
    _setup(app, data, pending=('Mask',))
    assert 'value="Known Corpse (1)"' in _client(app, STAFF_ID).get('/coteries/accord/manage').get_data(as_text=True)
    assert 'Comes with: Known Corpse (1)' in _client(app, PLAYER_ID).get('/coteries/accord').get_data(as_text=True)
