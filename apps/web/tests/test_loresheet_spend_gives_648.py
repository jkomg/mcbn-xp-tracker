# ruff: noqa: F811  (the `mirror` fixture is imported, then named as an argument)
"""What a Loresheet spend's dot gives is shown to staff, who must add it by hand (#648).

A dot bought with XP after creation is stored under the loresheet as the player typed it
("Theo Bell"), which held_dots() does not match, so approval gave the character nothing and
nobody said so. Step 1 is DISPLAY ONLY: staff reviewing the spend are told what the dot
gives, that the site adds none of it, and what is still undecided; they are told again
after approving, and nothing is written to the sheet or the Backgrounds tracker.

Everything runs through the real routes: the player's own spend form, the staff pending
list and review page, single approve and bulk approve. The named dots come from the built
catalogue (REQUIRE_LORESHEET_CATALOG=1 makes a missing one a failure, as in CI), the rest
from small stand-in catalogues.
"""
import html
import json
import os

import pytest

import app.blueprints.cc_admin as cc_admin
from app import cc_loresheet_spend_gives as gives_module
from app.cc_loresheet_spend_gives import ADD_BY_HAND, LOOKUP_FAILED, NOTHING_TO_ADD, dot_gives
from app.db import DbCharacterBackground, DbSpendRequest, db
from tests.test_duplicate_purchase_refusal import _bulk, _submit
from tests.test_spend_approval_atomic import (  # noqa: F401  (mirror is a pytest fixture)
    NAME, _SHEET, _app, _approve, _seed, _staff, _state, mirror,
)

BUILT = os.path.normpath(os.path.join(os.path.dirname(cc_admin.__file__), '..', 'static',
                                      'character-app', 'loresheet-catalog.json'))


def _point_at(monkeypatch, path):
    monkeypatch.setattr(cc_admin, '_CATALOG_JSON', str(path))
    cc_admin._read_loresheet_catalog.cache_clear()


@pytest.fixture()
def built(monkeypatch):
    """The catalogue the creator's build writes: a failure under CI's flag, a skip locally."""
    if not os.path.exists(BUILT):
        if os.environ.get('REQUIRE_LORESHEET_CATALOG') == '1':
            pytest.fail(f'no catalogue at {BUILT}: run npm run catalog in apps/character-app')
        pytest.skip('needs the catalogue (npm run catalog in apps/character-app)')
    _point_at(monkeypatch, BUILT)


def _text(resp):
    return html.unescape(resp.data.decode())


def _ready(trait, dot, sheet=None):
    """An app with an approved character and one pending Loresheet request for ``dot`` of ``trait``."""
    app = _app()
    _seed(app, dict(_SHEET, **(sheet or {})))
    _submit(app, 'Loresheet', trait, '', dot)
    return app


def _pending(app):
    return _text(_staff(app).get('/spends/'))


def _review(app, row=1):
    return _text(_staff(app).get(f'/spends/{row}'))


def _sheet(app):
    return json.loads(_state(app)['sheet'])


def _nothing_written(app, before):
    """Display only: the sheet gained the dot the purchase records and nothing else."""
    after = _sheet(app)
    for key in ('backgrounds', 'merits', 'flaws', 'skill_specialties'):
        assert after.get(key) == before.get(key), f'{key} was written'
    with app.app_context():
        assert DbCharacterBackground.query.count() == 0, 'the Backgrounds tracker was written'


# ── The reported case: Theo Bell dot 4 ────────────────────────────────────────

@pytest.mark.parametrize('typed', ['Theo Bell', 'theo-bell', 'THEO  BELL', 'theo_bell'])
def test_a_fixed_grant_is_shown_under_the_name_the_player_typed(built, mirror, typed):
    app = _ready(typed, 4)
    before = _sheet(app)

    for page in (_pending(app), _review(app)):
        assert "Theo Bell • Bell's Circle (dot 4)" in page
        assert 'Background: Mawla, 5 dots (Theo, with many drawbacks)' in page
        assert ADD_BY_HAND in page
        assert NOTHING_TO_ADD not in page and LOOKUP_FAILED not in page
    assert '✎ add by hand' in _pending(app), 'the collapsed row says so before it is opened'

    after_approve = _text(_approve(app, row_id=1, cost=12))
    assert 'Loresheet dot Theo Bell • Bell\'s Circle (dot 4).' in after_approve
    assert 'It gives: Background: Mawla, 5 dots (Theo, with many drawbacks).' in after_approve
    assert ADD_BY_HAND in after_approve
    assert _state(app)['statuses'] == ['Approved']
    assert _sheet(app)['loresheet_purchases'] == [{'loresheet_id': typed, 'dot': 4}]
    _nothing_written(app, before)


def test_the_same_dot_is_shown_for_the_creation_id_and_the_typed_name(built):
    ids = dot_gives('', 'theo-bell', 4)
    typed = dot_gives('', 'Theo Bell', 4)
    assert ids.gives == typed.gives == ('Background: Mawla, 5 dots (Theo, with many drawbacks)',)
    assert ids.state == typed.state == 'gives'


# ── A choice the player has not made ──────────────────────────────────────────

def test_a_split_is_shown_as_a_choice_nobody_has_made(built, mirror):
    app = _ready('Theo Bell', 1)
    page = _review(app)
    assert 'Choices nobody has made yet' in page
    assert 'place 3 dots among Allies: Effectiveness, Allies: Reliability' in page
    assert ADD_BY_HAND in page
    assert NOTHING_TO_ADD not in page
    flashed = _text(_approve(app, row_id=1, cost=3))
    assert 'Choices nobody has made yet: ' in flashed and 'place 3 dots among' in flashed
    assert ADD_BY_HAND in flashed


def test_a_pick_is_shown_as_a_choice_with_what_each_option_gives(built, mirror):
    app = _ready('Victoria Ash', 4)
    page = _review(app)
    assert 'Choices nobody has made yet' in page
    assert 'Roadies' in page and 'Herd (••)' in page
    assert 'Herd (••) → Background: Herd' in page, 'an option that gives something says what'
    assert ADD_BY_HAND in page


def test_an_unnamed_specialty_is_shown_as_a_choice(built, mirror):
    app = _ready('Descendant of Dracula', 3)
    page = _review(app)
    assert 'name your Persuasion specialty' in page
    assert ADD_BY_HAND in page and NOTHING_TO_ADD not in page


def test_a_dot_that_both_gives_and_asks_shows_both(built):
    # Tegyrius dot 2: two backgrounds and a flaw.
    found = dot_gives('', 'Tegyrius the Vizier', 2)
    assert found.state == 'gives'
    assert [ln.split(':')[0] for ln in found.gives] == ['Background', 'Background', 'Flaw']


def test_a_discipline_price_is_listed_but_not_called_a_background(built):
    found = dot_gives('', 'Tegyrius the Vizier', 4)
    assert found.gives == ('Discipline: Auspex is bought at the in-clan price (as if one of your clan Disciplines)',)


# ── Nothing to add, and not knowing ───────────────────────────────────────────

def test_a_dot_with_only_play_notes_says_it_gives_nothing_mechanical(built, mirror):
    app = _ready('The Bahari', 1)
    page = _review(app)
    assert NOTHING_TO_ADD in page
    assert 'Play notes (nothing to add to the sheet)' in page
    assert 'Once per story, +2 dice to Intimidation' in page
    assert ADD_BY_HAND not in page and LOOKUP_FAILED not in page
    assert '✎ add by hand' not in _pending(app), 'no alarm for a dot with nothing to add'
    flashed = _text(_approve(app, row_id=1, cost=3))
    assert NOTHING_TO_ADD in flashed and ADD_BY_HAND not in flashed


def test_a_dot_the_catalogue_lists_without_any_effect_gives_nothing():
    # The stand-in catalogue every test gets lists loresheet "a" with dots that have no effects
    # (the built one has none: its effect-less dots are all banned).
    found = dot_gives('', 'Stand-in a', 2)
    assert found.state == 'nothing' and found.gives == () and found.choices == () and found.notes == ()


def test_two_identical_catalogue_copies_are_one_answer(built):
    # "The Book of Nod" is listed twice (the-book-of-nod, book-of-nod) with the same dot 1.
    found = dot_gives('', 'The Book of Nod', 1)
    assert found.state == 'nothing' and len(found.notes) == 1


def test_a_name_the_catalogue_does_not_know_could_not_be_looked_up_not_given_nothing(built, mirror):
    app = _ready('The Imaginary Sheet', 2)
    for page in (_pending(app), _review(app)):
        assert 'could not be looked up' in page
        assert 'is not a loresheet name the catalogue knows' in page
        assert LOOKUP_FAILED in page
        assert NOTHING_TO_ADD not in page
    assert '✎ add by hand' in _pending(app)
    flashed = _text(_approve(app, row_id=1, cost=6))
    assert 'could not be looked up' in flashed and LOOKUP_FAILED in flashed
    assert NOTHING_TO_ADD not in flashed


def test_a_dot_number_the_catalogue_lacks_could_not_be_looked_up(built):
    found = dot_gives('', 'Theo Bell', 6)
    assert found.state == 'unknown' and 'no dot 6' in found.reason


def test_a_missing_catalogue_could_not_be_looked_up_not_given_nothing(monkeypatch, mirror):
    _point_at(monkeypatch, '/nonexistent/loresheet-catalog.json')
    app = _ready('Theo Bell', 4)
    for page in (_pending(app), _review(app)):
        assert 'could not be looked up' in page and 'catalogue is missing or unreadable' in page
        assert LOOKUP_FAILED in page and NOTHING_TO_ADD not in page
    flashed = _text(_approve(app, row_id=1, cost=12))
    assert 'could not be looked up' in flashed and NOTHING_TO_ADD not in flashed
    assert _state(app)['statuses'] == ['Approved'], 'the lookup never blocks an approval'


def test_a_lookup_that_fails_is_reported_as_unknown_and_never_breaks_the_page(built, monkeypatch, mirror):
    def boom(*_a, **_k):
        raise RuntimeError('injected')
    monkeypatch.setattr(gives_module, '_read_one', boom)
    app = _ready('Theo Bell', 4)
    assert 'the lookup failed' in _pending(app)
    assert 'the lookup failed' in _review(app)
    assert 'could not be looked up' in _text(_approve(app, row_id=1, cost=12))
    assert _state(app)['statuses'] == ['Approved']


def test_an_effect_the_page_cannot_show_is_not_reported_as_nothing(tmp_path, monkeypatch):
    path = tmp_path / 'catalogue.json'
    path.write_text(json.dumps([{
        'id': 'odd', 'name': 'Odd Sheet', 'source': 'core', 'status': None,
        'dots': [{'dot': 1, 'name': 'Strange', 'status': None,
                  'effects': [{'kind': 'somethingNew', 'text': 'x'}]}]}]), encoding='utf-8')
    _point_at(monkeypatch, path)
    found = dot_gives('', 'Odd Sheet', 1)
    assert found.state == 'unknown' and 'cannot show' in found.reason


def test_a_catalogue_dot_with_no_effects_list_could_not_be_looked_up(tmp_path, monkeypatch):
    path = tmp_path / 'catalogue.json'
    path.write_text(json.dumps([{'id': 'old', 'name': 'Old Sheet', 'source': 'core', 'status': None,
                                 'dots': [{'dot': 1, 'name': 'Built early', 'status': None}]}]),
                    encoding='utf-8')
    _point_at(monkeypatch, path)
    assert dot_gives('', 'Old Sheet', 1).state == 'unknown'


def test_a_banned_dot_says_so_instead_of_showing_grants(built):
    found = dot_gives('', 'Annabelle', 1)
    assert found.state == 'banned' and found.gives == ()
    assert 'banned' in found.instruction


def test_two_catalogue_copies_that_disagree_could_not_be_looked_up(tmp_path, monkeypatch):
    def entry(ident, level):
        return {'id': ident, 'name': 'Twin', 'source': 'core', 'status': None,
                'dots': [{'dot': 1, 'name': 'Same', 'status': None,
                          'effects': [{'kind': 'background', 'name': 'Allies', 'level': level}]}]}
    path = tmp_path / 'catalogue.json'
    path.write_text(json.dumps([entry('twin', 1), entry('the-twin', 2)]), encoding='utf-8')
    _point_at(monkeypatch, path)
    found = dot_gives('', 'Twin', 1)
    assert found.state == 'unknown' and 'more than once' in found.reason


# ── Once-per-sheet effects are not repeated ───────────────────────────────────

def _catalogue_with_any_dot_effect(tmp_path, monkeypatch):
    dots = [{'dot': n, 'name': f'Dot {n}', 'status': None, 'effects': []} for n in (1, 2, 3)]
    path = tmp_path / 'catalogue.json'
    path.write_text(json.dumps([{
        'id': 'ducheski', 'name': 'Ducheski Family', 'source': 'core', 'status': None,
        'anyDotEffects': [{'kind': 'background', 'name': 'Retainer', 'level': 1}],
        'dots': dots}]), encoding='utf-8')
    _point_at(monkeypatch, path)


def test_a_once_per_sheet_effect_is_shown_with_the_first_dot_only(tmp_path, monkeypatch, mirror):
    _catalogue_with_any_dot_effect(tmp_path, monkeypatch)
    app = _app()
    _seed(app, dict(_SHEET, loresheet_purchases=[]))
    assert dot_gives(NAME, 'Ducheski Family', 1).gives == ('Background: Retainer, 1 dot',)
    # Holding another dot of the loresheet, under any spelling, the effect came with that one.
    app2 = _app()
    _seed(app2, dict(_SHEET, loresheet_purchases=[{'loresheet_id': 'ducheski family', 'dot': 1}]))
    with app2.app_context():
        later = dot_gives(NAME, 'Ducheski Family', 3)
    assert later.gives == () and later.state == 'nothing'
    with app.app_context():
        assert dot_gives(NAME, 'Ducheski Family', 1).gives == ('Background: Retainer, 1 dot',)


# ── Bulk approval ─────────────────────────────────────────────────────────────

def test_bulk_approval_flashes_each_loresheet_dot_with_its_character(built, mirror):
    app = _app()
    _seed(app, _SHEET)
    _submit(app, 'Loresheet', 'Theo Bell', '', 4)
    _submit(app, 'Loresheet', 'The Bahari', '', 1)
    _submit(app, 'Loresheet', 'The Imaginary Sheet', '', 2)
    _submit(app, 'New Skill', 'Firearms', '', 1)

    page = _pending(app)
    assert page.count('✎ add by hand') == 2, 'the dot that gives and the one that could not be looked up'

    text = _text(_bulk(app, 1, 2, 3, 4))
    assert 'Approved 4 spend requests' in text
    assert f"{NAME}: Loresheet dot Theo Bell • Bell's Circle (dot 4). It gives: Background: Mawla, 5 dots" in text
    assert f'{NAME}: Loresheet dot The Bahari • Dangerous Reputation (dot 1). {NOTHING_TO_ADD}' in text
    assert f'{NAME}: Loresheet dot The Imaginary Sheet (dot 2). What it gives could not be looked up' in text
    assert text.count(ADD_BY_HAND) == 1 and text.count(LOOKUP_FAILED) == 1
    assert _state(app)['statuses'] == ['Approved'] * 4


def test_a_bulk_approval_flashes_nothing_for_a_refused_loresheet_spend(built, mirror):
    app = _ready('Theo Bell', 4)
    # The dot reaches the sheet some other way before staff get to it: approving would be a
    # repeat purchase, refused, so there is no "now add it by hand" for something not approved.
    from app.db import CharacterDraft
    with app.app_context():
        draft = CharacterDraft.query.filter_by(character_name=NAME).first()
        data = json.loads(draft.character_data)
        data['loresheet_purchases'] = [{'loresheet_id': 'Theo Bell', 'dot': 4}]
        draft.character_data = json.dumps(data)
        db.session.commit()
    text = _text(_bulk(app, 1))
    assert 'repeat purchase' in text
    assert 'Loresheet dot Theo Bell' not in text, 'the flash that follows an approval'
    assert _state(app)['statuses'] == ['Pending']


# ── Everything printed is escaped ─────────────────────────────────────────────

_HOSTILE = '<img src=x onerror=alert(1)>'


def test_what_is_printed_is_escaped(tmp_path, monkeypatch, mirror):
    path = tmp_path / 'catalogue.json'
    path.write_text(json.dumps([{
        'id': 'hostile', 'name': 'Sheet <b>bold</b>', 'source': 'core', 'status': None,
        'dots': [{'dot': 1, 'name': '<script>alert(1)</script>', 'status': None, 'effects': [
            {'kind': 'background', 'name': 'Allies <i>', 'level': 2, 'note': _HOSTILE},
            {'kind': 'bonus', 'text': '<u>note</u>'}]}]}]), encoding='utf-8')
    _point_at(monkeypatch, path)
    app = _app()
    _seed(app, _SHEET)
    _submit(app, 'Loresheet', 'hostile', '', 1)
    _submit(app, 'Loresheet', _HOSTILE, '', 1)
    pages = [_staff(app).get('/spends/').data.decode(), _staff(app).get('/spends/1').data.decode(),
             _staff(app).get('/spends/2').data.decode(),
             _approve(app, row_id=1, cost=3).data.decode(), _approve(app, row_id=2, cost=3).data.decode()]
    for body in pages:
        for raw in ('<script>alert(1)</script>', '<b>bold</b>', _HOSTILE, '<i>', '<u>note</u>'):
            assert raw not in body, f'unescaped {raw!r}'
    joined = ''.join(pages)
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in joined
    assert '&lt;img src=x onerror=alert(1)&gt;' in joined


# ── Other spends are untouched ────────────────────────────────────────────────

def test_a_spend_that_is_not_a_loresheet_shows_nothing_about_loresheets(built, mirror):
    app = _app()
    _seed(app, _SHEET)
    _submit(app, 'New Skill', 'Firearms', '', 1)
    for page in (_pending(app), _review(app), _text(_approve(app, row_id=1, cost=3))):
        assert 'Loresheet' not in page and 'add by hand' not in page
    assert gives_module.spend_dot_gives(type('S', (), {'spend_category': 'New Skill'})()) is None


# ── The callers of held_dots() / loresheet_grants() do not change ─────────────

def test_recognising_a_typed_name_for_display_does_not_change_what_any_other_caller_sees(built, mirror):
    """The wider matching is local to this page. A character holding a typed-name dot is
    read by every other caller exactly as before: nothing granted, nothing added to the
    Backgrounds tracker, no price, ban, restriction or required power appears."""
    from app import cc_xp
    from app.cc_background_stories import (
        _read_catalog, background_overflow, loresheet_grants, loresheet_open_choices, roster_backgrounds)
    from app.cc_flaw_links import linked_flaws
    from app.cc_loresheet_bans import ban_problems
    from app.cc_loresheet_effects import held_dots
    from app.cc_loresheet_powers import required_power_problems, staff_power_notes
    from app.cc_merit_restrictions import restriction_problems

    typed = {'loresheet_purchases': [
        {'loresheet_id': 'Theo Bell', 'dot': 4},               # Mawla 5
        {'loresheet_id': 'Tegyrius the Vizier', 'dot': 2},     # two backgrounds and a flaw
        {'loresheet_id': 'Tegyrius the Vizier', 'dot': 4},     # Auspex at the in-clan price
        {'loresheet_id': 'Descendant of Baron Vollgirre', 'dot': 2},   # a required power
        {'loresheet_id': 'Annabelle', 'dot': 1},               # a banned loresheet
    ]}
    entries, _problem = _read_catalog()
    with _app().app_context():
        assert held_dots(typed, entries) == []
        assert loresheet_grants(typed) == []
        assert loresheet_open_choices(typed) == []
        assert roster_backgrounds(typed) == []
        assert background_overflow(typed) == []
        assert cc_xp._loresheet_disciplines(typed) == {}
        assert not cc_xp._has_mawla(typed)
        assert required_power_problems(typed) == [] and staff_power_notes(typed) == []
        assert linked_flaws(typed) == {}
        assert restriction_problems(typed) == ([], [])
        # The bans read a purchase by its own route (a lower-cased id), unchanged: a typed
        # name that happens to equal the id ("Annabelle") was always caught, one that does not
        # ("The Blue Velvet", id the-blue-velvet) never was, and neither changes now.
        assert ban_problems(typed) == ['Annabelle is banned on this server and not allowed at character creation.']
        assert ban_problems({'loresheet_purchases': [{'loresheet_id': 'The Blue Velvet', 'dot': 1}]}) == []
        # ...while the same dots held by creation id are still granted, as they always were.
        by_id = {'loresheet_purchases': [{'loresheet_id': 'theo-bell', 'dot': 4},
                                         {'loresheet_id': 'tegyrius-the-vizier', 'dot': 4}]}
        assert roster_backgrounds(by_id) == [('Mawla', 5)]
        assert 'auspex' in cc_xp._loresheet_disciplines(by_id)
        assert ban_problems({'loresheet_purchases': [{'loresheet_id': 'annabelle', 'dot': 1}]}) != []


def test_the_spend_page_reads_but_never_writes(built, mirror):
    app = _ready('Theo Bell', 4)
    before = _state(app)
    with app.app_context():
        rows_before = db.session.query(DbSpendRequest).count()
    _pending(app), _review(app)
    assert _state(app) == before
    with app.app_context():
        assert db.session.query(DbSpendRequest).count() == rows_before
