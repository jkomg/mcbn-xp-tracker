"""A character's Chronicle Wiki page is linked from the roster, My Characters and the
character pages, and the roster's portrait flag reads the same page (Refs #497).

The page is the one in the ``characters`` wiki category whose title is the character's name,
matched with ``name_key`` (never SQL ``lower()``, #602). No page, or more than one, means no
link. A player is only linked to a page they can open (active, upcoming); staff also to a draft.
"""
import re
from pathlib import Path

import pytest
from flask import Blueprint, Flask
from flask_wtf import CSRFProtect
from sqlalchemy import event

import app as app_module
import app.blueprints.api as api_module
import app.blueprints.player as player_module
import app.blueprints.roster as roster_module
from app.blueprints import wiki as wiki_module
from app.db import DbCharacter, WikiPage, db
from app.db_service import DBService
from app.wiki_links import PLAYER_VISIBLE_STATUSES, CharacterWikiPages

_TEMPLATE_DIR = str(Path(__file__).resolve().parents[1] / 'app' / 'templates')
_STATIC_DIR = str(Path(__file__).resolve().parents[1] / 'app' / 'static')


def _stub_bp(name, prefix, routes):
    bp = Blueprint(name, __name__, url_prefix=prefix)
    for rule, fn_name in routes.items():
        bp.add_url_rule(rule, fn_name, lambda **_: ('', 200))
    return bp


@pytest.fixture()
def app(monkeypatch):
    flask_app = Flask(__name__, template_folder=_TEMPLATE_DIR, static_folder=_STATIC_DIR)
    flask_app.config.update(
        TESTING=True, SECRET_KEY='test', SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
        SQLALCHEMY_TRACK_MODIFICATIONS=False, WTF_CSRF_ENABLED=False, ALLOWED_DISCORD_IDS=set(),
    )
    CSRFProtect(flask_app)
    db.init_app(flask_app)
    flask_app.register_blueprint(_stub_bp('dashboard', '/', {
        '/': 'index', '/login': 'login', '/logout': 'logout', '/view-as/clear': 'clear_view_as',
    }))
    flask_app.register_blueprint(_stub_bp('claims', '/claims', {'/pending': 'pending'}))
    flask_app.register_blueprint(_stub_bp('spends', '/spends', {'/pending': 'pending'}))
    flask_app.register_blueprint(_stub_bp('periods', '/periods', {'/list': 'list_periods'}))
    flask_app.register_blueprint(_stub_bp('audit', '/audit', {'/': 'log', '/errors': 'errors'}))
    flask_app.register_blueprint(_stub_bp('cc_admin', '/cc-admin', {'/drafts': 'draft_list'}))
    flask_app.register_blueprint(_stub_bp('coteries', '/coteries', {'/': 'index'}))
    flask_app.register_blueprint(_stub_bp('atlas', '/atlas', {'/': 'index'}))
    flask_app.register_blueprint(_stub_bp('settings', '/settings', {'/': 'index'}))
    flask_app.register_blueprint(_stub_bp('reports', '/reports', {'/': 'index'}))
    flask_app.register_blueprint(_stub_bp('local_status', '/local/status', {'/': 'status_page'}))
    flask_app.register_blueprint(roster_module.bp, url_prefix='/roster')
    flask_app.register_blueprint(player_module.bp, url_prefix='/player')
    flask_app.register_blueprint(api_module.bp, url_prefix='/api')
    flask_app.register_blueprint(wiki_module.bp, url_prefix='/wiki')
    with flask_app.app_context():
        db.create_all()
        svc = DBService()
        monkeypatch.setattr(app_module, 'db_service', svc)
        monkeypatch.setattr(roster_module, 'db_service', svc)
        monkeypatch.setattr(player_module, 'db_service', svc)
        monkeypatch.setattr(api_module, 'db_service', svc)
        monkeypatch.setattr(roster_module, 'sheets_sync', None)
        yield flask_app


def _staff(client, discord_id='111'):
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['discord_id'] = discord_id
        sess['staff_user'] = 'Tester'


def _player(client, discord_id='111'):
    with client.session_transaction() as sess:
        sess['discord_id'] = discord_id
        sess['discord_name'] = 'player'


def _char(name, discord='111', active=True, **kw):
    db.session.add(DbCharacter(character_name=name, player_discord=discord, active=active,
                               status='active' if active else 'retired', clan='Brujah', **kw))


def _page(title, slug, category='characters', status='active', cover=''):
    db.session.add(WikiPage(slug=slug, title=title, category=category, status=status,
                            cover_image_url=cover))


def _wiki_hrefs(body):
    """Every href that goes to a wiki page, in document order."""
    return re.findall(r'href="(/wiki/[^"?]+)"', body)


def _my_characters(app, client):
    res = client.get('/player/')
    assert res.status_code == 200
    return res.get_data(as_text=True)


def _roster(client, query=''):
    res = client.get('/roster/' + query)
    assert res.status_code == 200
    return res.get_data(as_text=True)


def _roster_row(body, name):
    """The HTML of one character's roster row."""
    rows = re.split(r'(?=<div class="dp-row roster-row)', body)
    mine = [r for r in rows if f'class="roster-row-link stretched-link">{name}</a>' in r]
    assert len(mine) == 1, f'{name!r} is on the roster page {len(mine)} times'
    return mine[0].split('</main>')[0]


# ── Roster ──────────────────────────────────────────────────────────────────────────

def test_roster_links_a_character_to_its_wiki_page_and_only_that(app):
    with app.app_context():
        _char('Aludra')
        _char('Bastet')
        _page('Aludra', 'aludra')
        db.session.commit()
    client = app.test_client()
    _staff(client)
    body = _roster(client)
    assert 'href="/wiki/aludra"' in _roster_row(body, 'Aludra')
    assert '/wiki/' not in _roster_row(body, 'Bastet')
    # The row still goes to the character, from the name.
    assert 'href="/roster/Aludra"' in _roster_row(body, 'Aludra')


def test_roster_links_a_draft_page_for_staff(app):
    with app.app_context():
        _char('Aludra')
        _page('Aludra', 'aludra', status='draft')
        db.session.commit()
    client = app.test_client()
    _staff(client)
    assert 'href="/wiki/aludra"' in _roster_row(_roster(client), 'Aludra')


def test_roster_gives_no_link_for_a_page_in_another_category(app):
    with app.app_context():
        _char('Aludra')
        _page('Aludra', 'aludra-coterie', category='coteries')
        _page('Aludra', 'aludra-place', category='locations')
        db.session.commit()
    client = app.test_client()
    _staff(client)
    assert '/wiki/' not in _roster_row(_roster(client), 'Aludra')


def test_roster_gives_no_link_when_two_pages_have_the_name(app):
    with app.app_context():
        _char('Aludra')
        _page('Aludra', 'aludra')
        _page('ALUDRA', 'aludra-2')
        db.session.commit()
    client = app.test_client()
    _staff(client)
    assert '/wiki/' not in _roster_row(_roster(client), 'Aludra')


def test_roster_matches_a_non_ascii_capital_name_whatever_its_case(app):
    # SQL lower() leaves 'É' alone, so a name with one is the case the SQL match misses.
    with app.app_context():
        _char('Éva')
        _char('Ünal')
        _page('éva', 'eva')
        _page('ÜNAL', 'unal')
        db.session.commit()
    client = app.test_client()
    _staff(client)
    body = _roster(client)
    assert 'href="/wiki/eva"' in _roster_row(body, 'Éva')
    assert 'href="/wiki/unal"' in _roster_row(body, 'Ünal')


def test_roster_never_gives_one_of_two_same_key_characters_the_other_ones_page(app):
    # 'Éva' and 'éva' are different roster rows: only the exact spelling is a character's page.
    with app.app_context():
        _char('Éva', discord='111')
        _char('éva', discord='222')
        _char('Zed', discord='333')
        _page('Éva', 'eva-upper')
        db.session.commit()
    client = app.test_client()
    _staff(client)
    body = _roster(client)
    assert 'href="/wiki/eva-upper"' in _roster_row(body, 'Éva')
    assert '/wiki/' not in _roster_row(body, 'éva')


def test_roster_escapes_a_name_in_the_link_label(app):
    with app.app_context():
        _char('<b>Mal</b>')
        _page('<b>Mal</b>', 'mal')
        db.session.commit()
    client = app.test_client()
    _staff(client)
    body = _roster(client)
    assert '<b>Mal</b>' not in body
    assert "Open &lt;b&gt;Mal&lt;/b&gt;'s wiki page" in body


def test_roster_row_is_not_an_anchor_so_the_wiki_link_does_not_nest(app):
    with app.app_context():
        _char('Aludra')
        _page('Aludra', 'aludra')
        db.session.commit()
    client = app.test_client()
    _staff(client)
    row = _roster_row(_roster(client), 'Aludra')
    assert row.count('<a ') == 2
    assert not re.search(r'<a [^>]*>(?:(?!</a>).)*<a ', row, re.S)


def test_roster_detail_links_the_wiki_page_for_staff(app):
    with app.app_context():
        _char('Aludra')
        _char('Bastet')
        _page('Aludra', 'aludra', status='draft')
        db.session.commit()
    client = app.test_client()
    _staff(client)
    assert 'href="/wiki/aludra"' in client.get('/roster/Aludra').get_data(as_text=True)
    assert 'data-testid="wiki-page-link"' not in client.get('/roster/Bastet').get_data(as_text=True)


# ── Portrait flag ───────────────────────────────────────────────────────────────────

def _portraits(app):
    with app.test_request_context('/roster/'):
        return {r['char'].character_name: r['portrait']
                for r in roster_module._filtered_roster('all', '', '', '')}


def test_portrait_flag_yes_no_none(app):
    with app.app_context():
        _char('With')
        _char('Without')
        _char('Nobody')
        _page('With', 'with', cover='https://example.com/a.png')
        _page('Without', 'without', cover='')
        db.session.commit()
        assert _portraits(app) == {'With': 'yes', 'Without': 'no', 'Nobody': 'none'}


def test_portrait_flag_ignores_a_coterie_or_location_named_like_a_character(app):
    with app.app_context():
        _char('Aludra')
        _char('Bastet')
        _page('Aludra', 'aludra-coterie', category='coteries', cover='https://example.com/c.png')
        _page('Bastet', 'bastet-place', category='locations', cover='https://example.com/l.png')
        db.session.commit()
        assert _portraits(app) == {'Aludra': 'none', 'Bastet': 'none'}


def test_portrait_flag_reads_the_character_page_not_the_coterie_that_shares_its_name(app):
    with app.app_context():
        _char('Aludra')
        _page('Aludra', 'aludra', cover='')
        _page('Aludra', 'aludra-coterie', category='coteries', cover='https://example.com/c.png')
        db.session.commit()
        assert _portraits(app) == {'Aludra': 'no'}


def test_portrait_flag_matches_a_non_ascii_capital_name(app):
    with app.app_context():
        _char('Éva')
        _page('éva', 'eva', cover='https://example.com/e.png')
        db.session.commit()
        assert _portraits(app) == {'Éva': 'yes'}


def test_portrait_flag_matches_across_unicode_forms(app):
    # A page title typed with a decomposed accent is still the character's page (NFKC key);
    # comparing lower()ed strings, as the flag used to, misses it.
    with app.app_context():
        _char('\u00c9va')
        _page('E\u0301VA', 'eva', cover='https://example.com/e.png')
        db.session.commit()
        assert _portraits(app) == {'\u00c9va': 'yes'}


def test_portrait_filter_missing_uses_the_category_aware_flag(app):
    with app.app_context():
        _char('Aludra')
        _char('Bastet')
        _page('Aludra', 'aludra-coterie', category='coteries', cover='https://example.com/c.png')
        _page('Bastet', 'bastet', cover='https://example.com/b.png')
        db.session.commit()
    client = app.test_client()
    _staff(client)
    body = _roster(client, '?portrait=missing')
    assert 'roster-row-link stretched-link">Aludra</a>' in body
    assert 'roster-row-link stretched-link">Bastet</a>' not in body


def test_roster_reads_the_wiki_once_whatever_the_roster_size(app):
    with app.app_context():
        for i in range(25):
            _char(f'Char{i:02d}')
            _page(f'Char{i:02d}', f'char-{i:02d}')
        db.session.commit()
    client = app.test_client()
    _staff(client)
    statements = []

    def _count(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    with app.app_context():
        event.listen(db.engine, 'before_cursor_execute', _count)
        try:
            _roster(client)
        finally:
            event.remove(db.engine, 'before_cursor_execute', _count)
    assert len([s for s in statements if 'wiki_pages' in s]) == 1


# ── My Characters ───────────────────────────────────────────────────────────────────

def test_my_characters_links_active_and_upcoming_pages(app):
    with app.app_context():
        _char('Aludra')
        _char('Bastet')
        _char('Corvin')
        _page('Aludra', 'aludra', status='active')
        _page('Bastet', 'bastet', status='upcoming')
        db.session.commit()
    client = app.test_client()
    _player(client)
    body = _my_characters(app, client)
    assert _wiki_hrefs(body) == ['/wiki/aludra', '/wiki/bastet']
    assert body.count('data-testid="wiki-page-link"') == 2


def test_my_characters_gives_a_player_no_link_to_a_page_they_cannot_open(app):
    with app.app_context():
        _char('Aludra')
        _char('Bastet')
        _page('Aludra', 'aludra', status='draft')
        _page('Bastet', 'bastet', status='archived')
        db.session.commit()
    client = app.test_client()
    _player(client)
    assert _wiki_hrefs(_my_characters(app, client)) == []
    # ...and the wiki itself refuses it, so the link would have been a 404.
    assert client.get('/wiki/aludra').status_code == 404


def test_my_characters_links_a_draft_page_for_staff(app):
    with app.app_context():
        _char('Aludra')
        _page('Aludra', 'aludra', status='draft')
        db.session.commit()
    client = app.test_client()
    _staff(client)
    assert _wiki_hrefs(_my_characters(app, client)) == ['/wiki/aludra']


def test_my_characters_gives_no_link_without_a_page_or_for_another_category(app):
    with app.app_context():
        _char('Aludra')
        _char('Bastet')
        _page('Bastet', 'bastet-coterie', category='coteries')
        db.session.commit()
    client = app.test_client()
    _player(client)
    assert _wiki_hrefs(_my_characters(app, client)) == []


def test_my_characters_gives_no_link_when_the_name_matches_two_pages(app):
    with app.app_context():
        _char('Aludra')
        _page('Aludra', 'aludra')
        _page('aludra', 'aludra-two')
        db.session.commit()
    client = app.test_client()
    _player(client)
    assert _wiki_hrefs(_my_characters(app, client)) == []


def test_my_characters_ambiguity_counts_only_the_pages_the_viewer_can_see(app):
    # A hidden draft duplicate does not hide the player's one visible page...
    with app.app_context():
        _char('Aludra')
        _page('Aludra', 'aludra', status='active')
        _page('aludra', 'aludra-draft', status='draft')
        db.session.commit()
    player = app.test_client()
    _player(player)
    assert _wiki_hrefs(_my_characters(app, player)) == ['/wiki/aludra']
    # ...while staff see both pages, so for them the name is ambiguous.
    staff = app.test_client()
    _staff(staff)
    assert _wiki_hrefs(_my_characters(app, staff)) == []


def test_my_characters_matches_a_non_ascii_capital_name(app):
    with app.app_context():
        _char('Éva')
        _page('éva', 'eva')
        db.session.commit()
    client = app.test_client()
    _player(client)
    assert _wiki_hrefs(_my_characters(app, client)) == ['/wiki/eva']


def test_my_characters_link_sits_beside_the_character_link_not_inside_it(app):
    with app.app_context():
        _char('Aludra')
        _page('Aludra', 'aludra')
        db.session.commit()
    client = app.test_client()
    _player(client)
    body = _my_characters(app, client)
    assert not re.search(r'<a [^>]*>(?:(?!</a>).)*<a ', body, re.S)


def test_my_characters_reads_the_wiki_once_whatever_the_number_of_characters(app):
    with app.app_context():
        for i in range(12):
            _char(f'Char{i:02d}')
            _page(f'Char{i:02d}', f'char-{i:02d}')
        db.session.commit()
    client = app.test_client()
    _player(client)
    statements = []

    def _count(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    with app.app_context():
        event.listen(db.engine, 'before_cursor_execute', _count)
        try:
            body = _my_characters(app, client)
        finally:
            event.remove(db.engine, 'before_cursor_execute', _count)
    assert len(_wiki_hrefs(body)) == 12
    assert len([s for s in statements if 'wiki_pages' in s]) == 1


# ── Player character page ───────────────────────────────────────────────────────────

def test_player_character_page_links_the_wiki_page_for_the_owner(app):
    with app.app_context():
        _char('Aludra')
        _char('Bastet')
        _page('Aludra', 'aludra', status='active')
        _page('Bastet', 'bastet', status='draft')
        db.session.commit()
    client = app.test_client()
    _player(client)
    assert 'href="/wiki/aludra"' in client.get('/player/Aludra').get_data(as_text=True)
    assert '/wiki/bastet' not in client.get('/player/Bastet').get_data(as_text=True)


# ── The helper ──────────────────────────────────────────────────────────────────────

def test_player_visible_statuses_are_the_wikis_public_statuses():
    assert tuple(PLAYER_VISIBLE_STATUSES) == tuple(wiki_module.WIKI_PUBLIC_STATUSES)


def test_helper_reads_the_category_in_one_statement_and_the_roster_at_most_once(app):
    with app.app_context():
        for i in range(10):
            _char(f'Char{i}')
            _page(f'Char{i}', f'char-{i}')
        db.session.commit()
        statements = []

        def _count(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        event.listen(db.engine, 'before_cursor_execute', _count)
        try:
            pages = CharacterWikiPages(is_staff=True)
            found = [pages.page_for(f'Char{i}') for i in range(10)] + [pages.page_for('Nobody')]
        finally:
            event.remove(db.engine, 'before_cursor_execute', _count)
        assert [p.slug for p in found[:10]] == [f'char-{i}' for i in range(10)]
        assert found[10] is None
        assert len(statements) == 2  # the category, then the roster names for the shared-key check
