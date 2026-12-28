"""Character name lookups tolerate non-ASCII capitals (#602).

SQL lower() folds ASCII only, so a roster character named 'Éva' was 'Éva' to the
database and 'éva' to Python: `lower(col) == name.lower()` found nothing for her, in
every direction (stored 'Éva' / asked 'Éva', stored 'ÉVA' / asked 'Éva', ...). Every
test runs on SQLite and on the fake Turso HTTP transport (tests/fake_turso.py), with
the names from the issue: Éva, ÉVA, Ångström, Ünal.

The XP and spend paths are the ones that matter most (XP totals, spend approval,
sheet patching); the rest of the lookups are covered one by one underneath.
"""
import json
import os

import pytest
from flask import Blueprint, Flask
from flask_wtf.csrf import CSRFProtect
from sqlalchemy.pool import NullPool

import app as app_module
from app import character_sheet
from app.blueprints import player as player_module
from app.blueprints import spends as spends_module
from app.db import (
    CharacterDraft, DbAuditLog, DbCharacter, DbCharacterBackground, DbLedgerEntry,
    DbSpendRequest, DbWishListItem, DbXPClaim, WikiPage, db,
)
from app.db_service import DBService
from app.name_match import name_key, name_matches, stored_spellings
from tests.test_character_consent_level import _create, app_ctx  # noqa: F401  (fixture)
from tests.test_roster_blanks_view import _staff
from tests.test_roster_blanks_view import app as roster_page_app  # noqa: F401  (pytest fixture)
from tests.fake_turso import FakeTurso

_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')
_STATIC_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'static')

NAMES = ['Éva', 'Ångström', 'Ünal']

_dash = Blueprint('dashboard', __name__)


@_dash.route('/login')
def login():
    return 'login', 200


@_dash.route('/')
def index():
    return 'home', 200


def _build(**config):
    app = Flask(__name__, template_folder=_TEMPLATES_DIR, static_folder=_STATIC_DIR)
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
                      SQLALCHEMY_TRACK_MODIFICATIONS=False, SECRET_KEY='test',
                      ALLOWED_DISCORD_IDS=set(), WTF_CSRF_ENABLED=False)
    app.config.update(config)
    db.init_app(app)
    CSRFProtect().init_app(app)
    service = DBService()
    app_module.db_service = service
    player_module.db_service = service
    player_module.sheets_sync = None
    spends_module.db_service = service
    spends_module.sheets_sync = None
    app.register_blueprint(player_module.bp, url_prefix='/player')
    app.register_blueprint(spends_module.bp, url_prefix='/spends')
    app.register_blueprint(_dash)
    app.url_build_error_handlers.append(lambda error, endpoint, values: '#')
    with app.app_context():
        db.create_all()
    return app


@pytest.fixture(params=['sqlite', 'turso'])
def app(request, tmp_path, monkeypatch):
    if request.param == 'sqlite':
        return _build()
    server = FakeTurso(tmp_path / 'names.sqlite')
    server.install(monkeypatch)
    return _build(SQLALCHEMY_DATABASE_URI='sqlite+pysqlite:///:memory:',
                  SQLALCHEMY_ENGINE_OPTIONS={'creator': server.connect, 'poolclass': NullPool})


@pytest.fixture()
def ctx(app):
    with app.app_context():
        yield


def _char(name, xp=10):
    row = DbCharacter(character_name=name, player_discord='111', active=True, status='active',
                      creation_xp=xp)
    db.session.add(row)
    db.session.commit()
    return row


def _ledger(name, awarded=0, spent=0):
    db.session.add(DbLedgerEntry(character_name=name, date='2027-01-01', awarded=awarded,
                                 spent=spent, reason='t', entered_by='x', timestamp='2027-01-01'))
    db.session.commit()


def _spend(name, cost=3, status='Approved', category='New Skill', trait='Firearms', new_dots=1,
           power=''):
    row = DbSpendRequest(character_name=name, spend_category=category, trait_name=trait,
                         current_dots=0, new_dots=new_dots, xp_cost=cost, verified_cost=cost,
                         status=status, power_name=power, justification='j', timestamp='2027-01-01')
    db.session.add(row)
    db.session.commit()
    return row


def _svc():
    return app_module.db_service


# ── The helper itself ────────────────────────────────────────────────────────

def test_name_key_folds_the_way_python_does():
    assert name_key('ÉVA') == name_key('Éva') == name_key('éva') == name_key('  Éva ')
    assert name_key('Ångström') == name_key('ÅNGSTRÖM')
    assert name_key('E\u0301va') == name_key('Éva'), 'a decomposed accent is the same name'
    assert name_key(None) == '' and name_key('   ') == ''


def test_the_database_lower_really_does_not_fold_them(ctx):
    """The premise of #602, so a future engine that fixes it shows up here."""
    from sqlalchemy import func
    assert db.session.query(func.lower('Éva')).scalar() == 'Éva'


@pytest.mark.parametrize('stored', NAMES)
def test_stored_spellings_and_clause_ignore_how_a_capital_is_typed(ctx, stored):
    _char(stored)
    for asked in (stored, stored.upper(), stored.lower(), f' {stored} '):
        assert stored_spellings(DbCharacter.character_name, asked) == [stored]
        assert [r.character_name for r in
                DbCharacter.query.filter(name_matches(DbCharacter.character_name, asked))] == [stored]


def test_wildcards_in_a_name_are_not_patterns(ctx):
    _char('Ünal')
    assert DbCharacter.query.filter(name_matches(DbCharacter.character_name, 'Ü%')).count() == 0
    assert DbCharacter.query.filter(name_matches(DbCharacter.character_name, '_nal')).count() == 0


# ── XP totals (money) ────────────────────────────────────────────────────────

@pytest.mark.parametrize('stored', NAMES)
def test_xp_totals_find_the_rows_whatever_the_capital_asked_or_stored(ctx, stored):
    _char(stored, xp=10)
    _ledger(stored, awarded=5)
    _ledger(stored.upper(), awarded=2, spent=1)     # another spelling of the same name
    _spend(stored, cost=3)
    _spend(stored.lower(), cost=4)
    _spend(stored, cost=9, status='Pending')        # not approved: never counted
    expected = {'creation_xp': 10, 'ledger_awarded': 7, 'ledger_spent': 1, 'total_spends': 7,
                'total_xp': 17, 'available_xp': 9}
    for asked in (stored, stored.upper(), stored.lower()):
        got = _svc().get_xp_totals(asked)
        assert {k: got[k] for k in expected} == expected, asked


@pytest.mark.parametrize('stored', NAMES)
def test_the_dashboard_agrees_with_get_xp_totals(ctx, stored):
    _char(stored, xp=10)
    _ledger(stored.upper(), awarded=5, spent=1)
    _spend(stored, cost=3)
    row = next(r for r in _svc().get_dashboard_data() if r['character_name'] == stored)
    totals = _svc().get_xp_totals(stored)
    assert row['available_xp'] == totals['available_xp'] == 10 + 5 - 3 - 1
    assert row['earned_xp'] == 5 and row['approved_spends'] == 4


@pytest.mark.parametrize('stored', NAMES)
def test_per_character_readers_find_their_rows(ctx, stored):
    _char(stored)
    _ledger(stored, awarded=1)
    _spend(stored.upper(), status='Pending')
    db.session.add(DbXPClaim(character_name=stored, play_period='Night 1', status='Pending'))
    db.session.commit()
    for asked in (stored, stored.upper(), stored.lower()):
        assert _svc().get_character(asked).character_name == stored
        assert len(_svc().get_ledger_for_character(asked)) == 1
        assert len(_svc().get_spends_for_character(asked)) == 1
        assert len(_svc().get_claims_for_character(asked)) == 1


def test_a_claim_for_the_same_period_is_a_duplicate_in_any_capital(ctx):
    _char('Éva')
    db.session.add(DbXPClaim(character_name='Éva', play_period='Night 1', status='Pending'))
    db.session.commit()
    with pytest.raises(ValueError, match='already exists'):
        _svc().submit_xp_claim('ÉVA', 'night 1', {'posted_once': 'x'})
    assert DbXPClaim.query.count() == 1


# ── Rename / update / delete ─────────────────────────────────────────────────

def test_rename_takes_every_related_row_along(ctx):
    _char('Éva')
    _ledger('Éva', awarded=5)
    _ledger('ÉVA', awarded=2)
    _spend('Éva')
    db.session.add(DbWishListItem(character_name='Éva', spend_category='Skill', trait_name='x',
                                  current_dots=0, new_dots=1, xp_cost=3))
    db.session.add(DbCharacterBackground(character_name='Éva', background_name='Herd',
                                         background_key='herd', dots_total=2))
    db.session.add(DbAuditLog(action_type='approve_spend', target_character='Éva', timestamp='t'))
    db.session.commit()

    _svc().rename_character('ÉVA', 'Évangeline')

    assert [c.character_name for c in DbCharacter.query] == ['Évangeline']
    assert {r.character_name for r in DbLedgerEntry.query} == {'Évangeline'}
    assert {r.character_name for r in DbSpendRequest.query} == {'Évangeline'}
    assert {r.character_name for r in DbWishListItem.query} == {'Évangeline'}
    assert {r.character_name for r in DbCharacterBackground.query} == {'Évangeline'}
    assert {r.target_character for r in DbAuditLog.query} == {'Évangeline'}
    assert _svc().get_xp_totals('Évangeline')['ledger_awarded'] == 7


def test_a_rename_that_only_changes_a_capital_is_not_a_clash_with_itself(ctx):
    _char('éva')
    _ledger('éva', awarded=2)
    _svc().rename_character('éva', 'Éva')
    assert [c.character_name for c in DbCharacter.query] == ['Éva']
    assert _svc().get_xp_totals('Éva')['ledger_awarded'] == 2


def test_a_rename_onto_another_character_in_other_capitals_is_refused(ctx):
    _char('Éva')
    _char('Ünal')
    with pytest.raises(ValueError, match='already exists'):
        _svc().rename_character('Ünal', 'ÉVA')
    assert sorted(c.character_name for c in DbCharacter.query) == ['Éva', 'Ünal']


def test_update_and_delete_find_the_character(ctx):
    _char('Ångström')
    _svc().update_character('ÅNGSTRÖM', {'clan': 'Ventrue'})
    assert DbCharacter.query.one().clan == 'Ventrue'
    _svc().delete_character('ångström')
    assert DbCharacter.query.count() == 0


# ── Sheet patching and approval ──────────────────────────────────────────────

_SHEET = {'clan': 'Ventrue', 'skills': {'athletics': 1}, 'disciplines': []}


def _approved_sheet(name, wiki_title=None):
    char = _char(name, xp=100)
    db.session.add(CharacterDraft(player_discord_id='111', character_name=name, status='approved',
                                  roster_character_id=char.id, character_data=json.dumps(_SHEET)))
    if wiki_title is not None:
        db.session.add(WikiPage(slug='w-' + name, title=wiki_title, category='characters',
                                body_markdown='old'))
    db.session.commit()
    return char


@pytest.mark.parametrize('stored', NAMES)
def test_the_sheet_patch_finds_the_draft_and_the_wiki_page(ctx, stored):
    _approved_sheet(stored, wiki_title=stored)
    for asked in (stored, stored.upper(), stored.lower()):
        draft = character_sheet._find_approved_draft(asked)
        assert draft is not None and draft.character_name == stored, asked
    spend = _spend(stored.upper(), status='Approved')
    assert character_sheet._do_patch(spend) is True
    patched = json.loads(CharacterDraft.query.one().character_data)
    assert patched['skills'] == {'athletics': 1, 'firearms': 1}


def test_a_staff_approval_patches_the_sheet_of_a_non_ascii_character(app, ctx):
    _approved_sheet('Éva', wiki_title='Éva')
    spend = _spend('ÉVA', cost=3, status='Pending')
    client = app.test_client()
    with client.session_transaction() as sess:
        sess.update(authenticated=True, staff_user='Tester')
    resp = client.post(f'/spends/{spend.id}/approve', data={'verified_cost': '3'},
                       follow_redirects=True)
    assert resp.status_code == 200
    assert DbSpendRequest.query.one().status == 'Approved'
    assert json.loads(CharacterDraft.query.one().character_data)['skills']['firearms'] == 1
    assert _svc().get_xp_totals('Éva')['total_spends'] == 3


def test_a_player_can_file_a_spend_for_a_non_ascii_character_and_staff_approve_it(app, ctx):
    """The whole path: the player route validates against the sheet found by name, the
    approval patches it, and the XP totals charge it."""
    _approved_sheet('Éva', wiki_title='Éva')
    player = app.test_client()
    with player.session_transaction() as sess:
        sess.update(discord_id='111')
    resp = player.post('/player/Éva/spend', data={
        'spend_category': 'New Skill', 'trait_name': 'Firearms', 'justification': 'Range days',
        'current_dots': '0', 'new_dots': '1'}, follow_redirects=True)
    assert b'Spend request submitted' in resp.data
    spend = DbSpendRequest.query.one()
    staff = app.test_client()
    with staff.session_transaction() as sess:
        sess.update(authenticated=True, staff_user='Tester')
    resp = staff.post(f'/spends/{spend.id}/approve', data={'verified_cost': '3'},
                      follow_redirects=True)
    assert b'Approved Firearms spend' in resp.data
    assert json.loads(CharacterDraft.query.one().character_data)['skills']['firearms'] == 1
    assert _svc().get_xp_totals('ÉVA')['available_xp'] == 100 - 3


def test_the_ingrained_ceiling_counts_requests_filed_under_another_capital(ctx):
    """3 approved levels under 'éva' leave no room for 1 more under 'Éva': one character.

    (They differ only in the non-ASCII capital: SQL lower() makes 'ÉVA' and 'Éva' equal
    already, since it folds the ASCII letters, so only É/é shows the gap.)"""
    from app.db_service import ApprovalRefused
    _char('Éva', xp=0)
    _ledger('éva', awarded=100)       # the XP is read under a spelling the old query did match
    _spend('éva', cost=5, category='Ingrained Discipline power', trait='Dominate',
           new_dots=3, power='Compel')
    pending = _spend('Éva', cost=5, status='Pending', category='Ingrained Discipline power',
                     trait='Dominate', new_dots=1, power='Rationalize')
    with pytest.raises(ApprovalRefused):
        _svc().approve_spend(pending.id, 5, 'Tester')
    db.session.rollback()
    assert db.session.get(DbSpendRequest, pending.id).status == 'Pending'


def test_the_ingrained_ceiling_still_allows_an_approval_within_the_limit(ctx):
    _char('Éva', xp=0)
    _ledger('éva', awarded=100)       # the XP is read under a spelling the old query did match
    _spend('éva', cost=5, category='Ingrained Discipline power', trait='Dominate',
           new_dots=1, power='Compel')
    pending = _spend('Éva', cost=5, status='Pending', category='Ingrained Discipline power',
                     trait='Dominate', new_dots=1, power='Rationalize')
    _svc().approve_spend(pending.id, 5, 'Tester')
    assert db.session.get(DbSpendRequest, pending.id).status == 'Approved'


# ── Backgrounds ──────────────────────────────────────────────────────────────

def test_blankable_backgrounds_join_the_roster_across_capitals(ctx):
    _char('Éva')
    db.session.add(DbCharacterBackground(character_name='ÉVA', background_name='Herd',
                                         background_key='herd', dots_total=2))
    db.session.commit()
    assert [b['character_name'] for b in _svc().get_blankable_backgrounds()] == ['ÉVA']


def test_character_backgrounds_are_found(ctx):
    db.session.add(DbCharacterBackground(character_name='Éva', background_name='Herd',
                                         background_key='herd', dots_total=2))
    db.session.commit()
    assert len(_svc().get_character_backgrounds('ÉVA')) == 1


# ── Ambiguous duplicates ─────────────────────────────────────────────────────

def _two_evas():
    _char('Éva', xp=10)
    _char('éva', xp=20)
    _ledger('Éva', awarded=1)
    _ledger('éva', awarded=2)
    _spend('Éva', cost=3)
    _spend('éva', cost=4)


def test_two_characters_with_one_key_are_never_merged_or_guessed(ctx):
    _two_evas()
    assert _svc().get_character('ÉVA') is None, 'neither: the name does not say which'
    assert _svc().get_xp_totals('ÉVA')['total_xp'] == 0
    assert _svc().get_ledger_for_character('ÉVA') == []
    assert stored_spellings(DbCharacter.character_name, 'ÉVA') == []


def test_the_exact_spelling_of_one_of_them_finds_only_that_one(ctx):
    _two_evas()
    assert _svc().get_character('Éva').creation_xp == 10
    assert _svc().get_character('éva').creation_xp == 20
    big, small = _svc().get_xp_totals('Éva'), _svc().get_xp_totals('éva')
    assert (big['creation_xp'], big['ledger_awarded'], big['total_spends']) == (10, 1, 3)
    assert (small['creation_xp'], small['ledger_awarded'], small['total_spends']) == (20, 2, 4)


def test_the_dashboard_keeps_two_same_key_characters_apart(ctx):
    _two_evas()
    rows = {r['character_name']: r for r in _svc().get_dashboard_data()}
    assert rows['Éva']['available_xp'] == 10 + 1 - 3
    assert rows['éva']['available_xp'] == 20 + 2 - 4


def test_mutating_calls_refuse_an_ambiguous_name(ctx):
    _two_evas()
    with pytest.raises(ValueError, match='not found'):
        _svc().update_character('ÉVA', {'clan': 'Ventrue'})
    with pytest.raises(ValueError, match='not found'):
        _svc().delete_character('ÉVA')
    with pytest.raises(ValueError, match='not found'):
        _svc().rename_character('ÉVA', 'Somebody')
    assert DbCharacter.query.count() == 2


def test_a_rename_moves_only_the_exact_spellings_rows(ctx):
    _two_evas()
    _svc().rename_character('Éva', 'Evelyn')
    assert sorted(c.character_name for c in DbCharacter.query) == ['Evelyn', 'éva']
    assert {r.character_name for r in DbLedgerEntry.query} == {'Evelyn', 'éva'}
    assert _svc().get_xp_totals('éva')['ledger_awarded'] == 2


def test_the_sheet_patch_refuses_an_ambiguous_name(ctx):
    for name in ('Éva', 'éva'):
        char = _char(name)
        db.session.add(CharacterDraft(player_discord_id='1', character_name=name, status='approved',
                                      roster_character_id=char.id, character_data='{}'))
    db.session.commit()
    assert character_sheet._find_approved_draft('ÉVA') is None
    assert character_sheet._find_approved_draft('Éva').character_name == 'Éva'


def test_the_wiki_page_of_a_name_is_only_picked_when_one_page_says_so(ctx):
    _approved_sheet('Éva')
    db.session.add_all([
        WikiPage(slug='a', title='Éva', category='characters', body_markdown='a'),
        WikiPage(slug='b', title='ÉVA', category='characters', body_markdown='b'),
    ])
    db.session.commit()
    from app.name_match import pick_by_name
    pages = WikiPage.query.filter(name_matches(WikiPage.title, 'Éva')).all()
    assert pick_by_name(pages, 'Éva', lambda p: p.title).slug == 'a'
    assert pick_by_name(pages, 'éva', lambda p: p.title) is None


# ── Other callers of the same helper ─────────────────────────────────────────

def test_draft_approval_finds_the_roster_row_in_any_capital(ctx):
    from types import SimpleNamespace
    from app.blueprints.cc_admin import _find_roster_row
    _char('Éva')
    draft = SimpleNamespace(roster_character_id=None)
    for asked in ('Éva', 'ÉVA', 'éva'):
        assert _find_roster_row(draft, asked).character_name == 'Éva'


def test_draft_approval_does_not_guess_between_two_same_key_characters(ctx):
    from types import SimpleNamespace
    from app.blueprints.cc_admin import _find_roster_row
    from app.name_match import ambiguous_character_names
    _two_evas()
    draft = SimpleNamespace(roster_character_id=None)
    assert _find_roster_row(draft, 'ÉVA') is None
    assert ambiguous_character_names('ÉVA') == ['Éva', 'éva'], 'so approval can refuse, not add a third'
    assert _find_roster_row(draft, 'éva').character_name == 'éva'
    assert ambiguous_character_names('éva') == []


def test_the_wiki_xp_snapshot_finds_the_character(ctx):
    from app.blueprints.wiki import _xp_snapshot
    _char('Ünal', xp=10)
    _spend('ÜNAL', cost=4)
    snapshot, spends = _xp_snapshot('Ünal')
    assert snapshot is not None and len(spends) == 1
    assert snapshot['balance'] == 6


def test_a_coterie_name_clash_is_found_in_any_capital(ctx):
    from app.db import Coterie
    db.session.add(Coterie(name='Ébène', slug='ebene'))
    db.session.commit()
    assert Coterie.query.filter(name_matches(Coterie.name, 'ÉBÈNE', characters=False)).count() == 1


def test_a_roster_name_with_an_accent_decomposed_is_the_same_name(ctx):
    _char('Éva')
    assert _svc().get_character('E\u0301va').character_name == 'Éva'


def test_a_blank_or_missing_name_matches_nothing_and_does_not_crash(ctx):
    _char('Éva')
    for asked in ('', '   ', None):
        assert _svc().get_character(asked) is None
        assert _svc().get_xp_totals(asked)['total_xp'] == 0


# ── The SQL pre-filter (name_candidates) never hides a row ───────────────────

@pytest.mark.parametrize('stored, asked', [
    ('\u212aelvin', 'Kelvin'),          # Kelvin sign casefolds to k
    ('Kelvin', '\u212aELVIN'),
    ('Stra\u00dfe', 'STRASSE'),         # ß casefolds to ss
    ('\uff25\uff36\uff21', 'eva'),      # fullwidth letters, NFKC to ASCII
    ('E\u0301va', 'Éva'),               # decomposed accent
    ('Éva', 'E\u0301VA'),
    (' Eva', 'eva'),                    # padding
    ('Eva\t', 'EVA'),
    ('EVA', 'eva'),
    ('eva', 'EVA'),
])
def test_the_prefilter_finds_every_spelling_python_says_is_the_name(ctx, stored, asked):
    _char('Somebody Else')
    _ledger(stored, awarded=7)
    _ledger('Another Person', awarded=100)
    assert _svc().get_xp_totals(asked)['ledger_awarded'] == 7
    assert len(_svc().get_ledger_for_character(asked)) == 1
    assert stored_spellings(DbLedgerEntry.character_name, asked) == [stored]


def test_get_xp_totals_is_one_round_trip_on_turso(tmp_path, monkeypatch):
    server = FakeTurso(tmp_path / 'trips.sqlite')
    server.install(monkeypatch)
    app = _build(SQLALCHEMY_DATABASE_URI='sqlite+pysqlite:///:memory:',
                 SQLALCHEMY_ENGINE_OPTIONS={'creator': server.connect, 'poolclass': NullPool})
    with app.app_context():
        _char('Éva', xp=10)
        _ledger('éva', awarded=5)
        server.calls.clear()
        assert _svc().get_xp_totals('ÉVA')['available_xp'] == 15
        assert len(server.sql_sent()) == 1, server.sql_sent()
        server.calls.clear()
        assert _svc().get_character('éva').character_name == 'Éva'
        assert len(server.sql_sent()) == 1, server.sql_sent()


# ── Repair round 1 ───────────────────────────────────────────────────────────
# (1) the rename resolves its rows under the write lock, (2) exact spelling is byte for
# byte, (3) an ambiguous name is taken, (4) the wiki list and its template share one key.

import sqlite3  # noqa: E402

from sqlalchemy import event  # noqa: E402

_LATE_ENTRY = ("INSERT INTO ledger_entries (character_name, date, awarded, spent, reason, "
               "entered_by, timestamp) VALUES ('EVA', '2027-01-01', 7, 0, 'late', 'x', 't')")


@pytest.fixture(params=['sqlite-file', 'turso'])
def racing(request, tmp_path, monkeypatch):
    """An app plus `write_elsewhere(sql)`: a second connection that commits on its own."""
    if request.param == 'sqlite-file':
        path = tmp_path / 'race.sqlite'
        app = _build(SQLALCHEMY_DATABASE_URI=f'sqlite:///{path}')

        def write_elsewhere(sql):
            conn = sqlite3.connect(path, isolation_level=None)
            conn.execute(sql)
            conn.close()
    else:
        server = FakeTurso(tmp_path / 'race-turso.sqlite')
        server.install(monkeypatch)
        app = _build(SQLALCHEMY_DATABASE_URI='sqlite+pysqlite:///:memory:',
                     SQLALCHEMY_ENGINE_OPTIONS={'creator': server.connect, 'poolclass': NullPool})

        def write_elsewhere(sql):
            conn = server.sqlite()
            conn.execute(sql)
            conn.close()
    with app.app_context():
        yield app, write_elsewhere


def test_a_rename_takes_a_row_written_after_it_read_but_before_it_locked(racing):
    """Rename Eva -> Evelyn while another request files an 'EVA' ledger entry just before the
    rename's first write: the entry is resolved under the lock, so it moves too (17 XP, not 10)."""
    app, write_elsewhere = racing
    _char('Eva', xp=10)
    _ledger('Eva', awarded=0)
    fired = []

    def before(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith('UPDATE characters') and not fired:
            fired.append(True)
            write_elsewhere(_LATE_ENTRY)

    event.listen(db.engine, 'before_cursor_execute', before)
    try:
        _svc().rename_character('Eva', 'Evelyn')
    finally:
        event.remove(db.engine, 'before_cursor_execute', before)
    assert fired
    assert {r.character_name for r in DbLedgerEntry.query} == {'Evelyn'}
    assert _svc().get_xp_totals('Evelyn')['total_xp'] == 10 + 7


# ── exact identity is byte for byte, then tolerance ──────────────────────────

def _eva_and_eva_tab():
    _char('Eva', xp=10)
    _char('Eva\t', xp=20)
    _ledger('Eva', awarded=1)
    _ledger('Eva\t', awarded=2)


def test_the_exact_spelling_with_trailing_whitespace_finds_that_character(ctx):
    _eva_and_eva_tab()
    assert _svc().get_character('Eva').creation_xp == 10
    assert _svc().get_character('Eva\t').creation_xp == 20
    plain, tabbed = _svc().get_xp_totals('Eva'), _svc().get_xp_totals('Eva\t')
    assert (plain['creation_xp'], plain['ledger_awarded']) == (10, 1)
    assert (tabbed['creation_xp'], tabbed['ledger_awarded']) == (20, 2)
    assert [e.reason for e in _svc().get_ledger_for_character('Eva\t')] == ['t']
    assert len(_svc().get_ledger_for_character('Eva\t')) == 1


@pytest.mark.parametrize('asked', [' Eva', 'EVA', ' Eva\t'])
def test_a_spelling_that_is_exactly_neither_matches_neither(ctx, asked):
    _eva_and_eva_tab()
    assert _svc().get_character(asked) is None
    assert _svc().get_xp_totals(asked)['total_xp'] == 0


def test_a_lone_padded_character_is_still_found_by_the_plain_name(ctx):
    _char('Eva\t', xp=20)
    assert _svc().get_character('Eva').creation_xp == 20
    assert _svc().get_character(' EVA ').creation_xp == 20


# ── an ambiguous name is taken, on every path that creates or renames ────────

def test_name_is_taken_counts_ambiguous_names(ctx):
    from app.name_match import find_character, name_is_taken
    _two_evas()
    assert find_character('ÉVA') is None and name_is_taken('ÉVA') is True
    assert name_is_taken('Éva') and name_is_taken('éva')
    assert name_is_taken('Ünal') is False and name_is_taken('') is False


def test_add_character_refuses_any_capital_of_a_taken_name(ctx):
    from app.models import Character
    _char('Éva')
    with pytest.raises(ValueError, match='already exists'):
        _svc().add_character(Character(character_name='ÉVA'))
    assert [c.character_name for c in DbCharacter.query] == ['Éva']


def test_add_character_refuses_an_ambiguous_name(ctx):
    from app.models import Character
    _two_evas()
    with pytest.raises(ValueError, match='already exists'):
        _svc().add_character(Character(character_name='ÉVA'))
    assert DbCharacter.query.count() == 2


def test_rename_onto_an_ambiguous_name_is_refused(ctx):
    _two_evas()
    _char('Ünal')
    with pytest.raises(ValueError, match='already exists'):
        _svc().rename_character('Ünal', 'ÉVA')
    assert DbCharacter.query.filter_by(character_name='Ünal').count() == 1


def test_roster_add_refuses_an_ambiguous_name(roster_page_app):  # noqa: F811
    client = roster_page_app.test_client()
    _staff(client)
    with roster_page_app.app_context():
        _two_evas()
    resp = client.post('/roster/add', data={'character_name': 'ÉVA'}, follow_redirects=True)
    assert b'already exists' in resp.data
    with roster_page_app.app_context():
        assert sorted(c.character_name for c in DbCharacter.query) == ['Éva', 'éva']


def test_the_api_create_refuses_an_ambiguous_name(app_ctx):  # noqa: F811
    _two_evas()
    resp = _create(app_ctx.test_client(), character_name='ÉVA')
    assert resp.status_code == 409
    assert DbCharacter.query.count() == 2


def test_the_csv_import_skips_a_name_taken_in_another_capital(roster_page_app):  # noqa: F811
    import io
    client = roster_page_app.test_client()
    _staff(client)
    with roster_page_app.app_context():
        _char('Straße')
    csv = 'character_name,clan\nSTRASSE,Brujah\nÜnal,Brujah\nÜNAL,Brujah\n'.encode()
    client.post('/roster/import-csv', data={'csv_file': (io.BytesIO(csv), 'r.csv')},
                content_type='multipart/form-data', follow_redirects=True)
    with roster_page_app.app_context():
        assert sorted(c.character_name for c in DbCharacter.query) == ['Straße', 'Ünal']


# ── the wiki list and its template read one key ──────────────────────────────

def test_the_wiki_status_of_a_page_survives_a_name_that_casefolds_differently(ctx):
    from app.blueprints.wiki import _character_page_statuses
    for name, status in (('Straße', 'retired'), ('Ünal', 'deceased'), ('Plain', 'active')):
        db.session.add(DbCharacter(character_name=name, status=status, active=status == 'active'))
        db.session.add(WikiPage(slug=name.lower(), title=name, category='characters',
                                body_markdown='x'))
    db.session.commit()
    got = _character_page_statuses(WikiPage.query.all())
    assert got == {'straße': 'retired', 'ünal': 'deceased', 'plain': 'active'}


def test_the_wiki_category_page_shows_a_retired_strasse_as_retired(app, ctx):
    from app.blueprints import wiki as wiki_module
    app.register_blueprint(wiki_module.bp, url_prefix='/wiki')

    @app.context_processor
    def _auth():
        return {'is_staff': False, 'is_logged_in': False, 'current_discord_name': '',
                'view_as': None}

    db.session.add(DbCharacter(character_name='Straße', status='retired', active=False))
    db.session.add(WikiPage(slug='strasse', title='Straße', category='characters',
                            body_markdown='x', status='active'))
    db.session.commit()
    html = app.test_client().get('/wiki/category/characters').get_data(as_text=True)
    assert 'wiki-card-status-badge--retired' in html and 'Straße' in html


# ── Repair round 2: the Ingrained check reads the character's name under the lock ────

_RENAME_THEN_REUSE = [
    "UPDATE characters SET character_name = 'Evelyn' WHERE character_name = 'Eva'",
    "UPDATE spend_requests SET character_name = 'Evelyn' WHERE character_name = 'Eva'",
    "INSERT INTO characters (character_name, active, status, creation_xp, player_discord) "
    "VALUES ('Eva', 1, 'active', 0, '222')",
    "INSERT INTO spend_requests (character_name, spend_category, trait_name, power_name, "
    "current_dots, new_dots, xp_cost, verified_cost, status, justification, timestamp) "
    "VALUES ('Eva', 'Ingrained Discipline power', 'Dominate', 'Rationalize', 0, 3, 5, 5, "
    "'Approved', 'j', 't')",
]


def test_an_ingrained_approval_is_not_refused_for_a_name_reused_after_a_rename(racing):
    """Eva is renamed Evelyn and a NEW character takes the name Eva, with 3 approved Ingrained
    levels, after the approval loaded Evelyn's request and before it takes the write lock.
    Evelyn's own purchase is within the limit and must go through."""
    app, write_elsewhere = racing
    _char('Eva', xp=100)
    pending = _spend('Eva', cost=5, status='Pending', category='Ingrained Discipline power',
                     trait='Dominate', new_dots=1, power='Compel')
    row_id = pending.id
    db.session.get(DbSpendRequest, row_id)          # loaded now, as the route's own reads do
    fired = []

    def before(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith('UPDATE spend_requests') and not fired:
            fired.append(True)
            for sql in _RENAME_THEN_REUSE:
                write_elsewhere(sql)

    event.listen(db.engine, 'before_cursor_execute', before)
    try:
        _svc().approve_spend(row_id, 5, 'Tester')
    finally:
        event.remove(db.engine, 'before_cursor_execute', before)
    assert fired
    db.session.expire_all()
    row = db.session.get(DbSpendRequest, row_id)
    assert (row.character_name, row.status) == ('Evelyn', 'Approved')


def test_an_ingrained_approval_still_counts_the_characters_own_levels_after_a_rename(racing):
    """The same interleaving, but Evelyn really holds 3 approved levels: it must still refuse."""
    from app.db_service import ApprovalRefused
    app, write_elsewhere = racing
    _char('Eva', xp=100)
    _spend('Eva', cost=5, category='Ingrained Discipline power', trait='Dominate',
           new_dots=3, power='Rationalize')
    pending = _spend('Eva', cost=5, status='Pending', category='Ingrained Discipline power',
                     trait='Dominate', new_dots=1, power='Compel')
    row_id = pending.id
    db.session.get(DbSpendRequest, row_id)
    fired = []

    def before(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith('UPDATE spend_requests') and not fired:
            fired.append(True)
            write_elsewhere("UPDATE characters SET character_name = 'Evelyn' "
                            "WHERE character_name = 'Eva'")
            write_elsewhere("UPDATE spend_requests SET character_name = 'Evelyn' "
                            "WHERE character_name = 'Eva'")

    event.listen(db.engine, 'before_cursor_execute', before)
    try:
        with pytest.raises(ApprovalRefused):
            _svc().approve_spend(row_id, 5, 'Tester')
    finally:
        event.remove(db.engine, 'before_cursor_execute', before)
    db.session.rollback()
    assert db.session.get(DbSpendRequest, row_id).status == 'Pending'
