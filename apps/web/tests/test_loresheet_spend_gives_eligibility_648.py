# ruff: noqa: F811  (fixtures are imported, then named as arguments)
"""The Loresheet-spend display says who may take the dot, not only what it gives (#648, round 4).

The display listed a dot's effects and left out the catalogue's eligibility fields: a Ventrue
asking for Hesha Ruhadze dot 4 (Ministry only) saw "place 3 dots among Herd, Retainer" and "add it
by hand" with no restriction anywhere on the page, and a character who already held Vasantasena
saw Vollgirre's grants with no second-bloodline warning. Nothing in the app checks either when an
XP purchase is requested or approved (the approval below succeeds), so the page is where staff
learn of it.

Here: the real cases through the real routes, an exhaustive walk of EVERY loresheet and dot in
the built catalogue that checks every entry-level and dot-level eligibility field is shown, and
stand-in catalogues for what cannot be read. The fragments are written out by hand, not taken
from the module.
"""
import json

import pytest

from app.cc_loresheet_spend_gives import dot_gives
from tests.test_duplicate_purchase_refusal import _bulk
from tests.test_loresheet_spend_gives_648 import (  # noqa: F401  (fixtures and helpers)
    BUILT, _approve, _pending, _point_at, _ready, _review, _seed, _sheet, _state, _submit, _text, _staff,
    _app, _SHEET, built, mirror,
)

NOT_CHECKED = 'The site does not check this when an XP purchase is requested or approved.'


def _everywhere(app, row=1, cost=12):
    """What staff are shown for one pending request, on every page that can show it."""
    pages = {'pending': _pending(app), 'review': _review(app, row)}
    pages['approved'] = _text(_approve(app, row_id=row, cost=cost))
    return pages


# ── Hesha Ruhadze dot 4: Ministry only ────────────────────────────────────────

def test_a_ventrue_asking_for_a_ministry_dot_is_told_so_on_every_page(built, mirror):
    app = _ready('Hesha Ruhadze', 4)  # the sheet's clan is Ventrue
    for where, page in _everywhere(app).items():
        assert 'dot 4 (Blood Cult) is Ministry only' in page, where
        assert "The character's clan is Ventrue, which does NOT match" in page, where
        assert NOT_CHECKED in page, where
        assert 'place 3 dots among Herd, Retainer' in page, where  # what it gives is still there
    # The restriction is above what the dot gives, near the top of the block.
    page = _review(app)
    assert page.index('Ministry only') < page.index('place 3 dots among')


def test_the_approval_goes_through_so_the_page_is_the_only_warning(built, mirror):
    """Pins the premise: no purchase check refuses a Ventrue's Ministry dot, so display it."""
    app = _ready('Hesha Ruhadze', 4)
    _approve(app, row_id=1, cost=12)
    assert _state(app)['statuses'] == ['Approved']


def test_a_ministry_member_is_not_warned(built, mirror):
    app = _ready('Hesha Ruhadze', 4, {'clan': 'Ministry'})
    for where, page in _everywhere(app).items():
        assert 'dot 4 (Blood Cult) is Ministry only' in page, where
        assert "The character's clan is Ministry, which matches." in page, where
        assert 'does NOT match' not in page and NOT_CHECKED not in page, where
        assert 'check before approving' not in page.lower(), where
    assert 'check eligibility' not in _pending(_ready('Hesha Ruhadze', 4, {'clan': 'Ministry'}))


def test_no_sheet_to_read_means_the_clan_could_not_be_looked_up(built):
    found = dot_gives('', 'Hesha Ruhadze', 4)  # no approved sheet: nothing to compare against
    assert found.check_eligibility and "clan could not be looked up" in ' '.join(found.eligibility)


def test_the_pending_list_marks_a_request_to_check(built, mirror):
    flagged = _pending(_ready('Hesha Ruhadze', 4))
    assert 'check eligibility' in flagged
    assert 'check eligibility' not in _pending(_ready('Theo Bell', 4)), 'Theo Bell has no restriction'


def test_the_bulk_results_page_shows_the_restriction(built, mirror):
    app = _app()
    _seed(app, _SHEET)
    _submit(app, 'Loresheet', 'Hesha Ruhadze', '', 4)
    page = _text(_bulk(app, 1))
    assert 'dot 4 (Blood Cult) is Ministry only' in page
    assert "The character's clan is Ventrue, which does NOT match" in page


def test_the_flash_after_approval_is_a_warning_that_starts_with_the_restriction(built, mirror):
    app = _ready('Hesha Ruhadze', 4)
    client = _staff(app)
    client.post('/spends/1/approve', data={'verified_cost': '12'})
    with client.session_transaction() as session:
        flashed = session['_flashes']
    (category, message), = [m for m in flashed if m[1].startswith('Loresheet dot Hesha Ruhadze')]
    assert category == 'warning'
    assert 'Clan restriction: dot 4 (Blood Cult) is Ministry only' in message
    assert "which does NOT match" in message and message.index('Ministry only') < message.index('place 3 dots')


# ── Descendant of Baron Vollgirre: a second bloodline ────────────────────────

_VASANTASENA = {'loresheet_purchases': [{'loresheet_id': 'Descendant of Vasantasena', 'dot': 1}]}


@pytest.mark.parametrize('held', [
    {'loresheet_purchases': [{'loresheet_id': 'Descendant of Vasantasena', 'dot': 1}]},   # as a spend stores it
    {'loresheet_purchases': [{'loresheet_id': 'descendant-of-vasantasena', 'dot': 2}]},   # creation's id
    {'loresheet_purchases': [{'loresheet_id': 'vasantasena', 'name': 'Descendant of Vasantasena', 'dot': 1}]},
    {'merits': [{'name': 'Descendant of Vasantasena: Agent of Chaos', 'level': 1}]},          # Freebies, by name
    {'merits': [{'name': 'x', 'loresheet_id': 'descendant-of-vasantasena', 'loresheet_dot': 1}]},  # tagged
    {'loresheet_purchases': [{'name': 'Descendant of Vasantasena: Agent of Chaos', 'dot': 1}]},   # a named import
], ids=['typed', 'id', 'printed-name', 'freebies-name', 'freebies-tagged', 'named-import'])
def test_a_character_holding_another_bloodline_is_warned_of_a_second(built, mirror, held):
    app = _ready('Descendant of Baron Vollgirre', 2, dict(held, clan='Toreador'))
    for where, page in _everywhere(app, cost=6).items():
        assert 'a character may hold only one bloodline loresheet' in page, where
        assert 'already holds Descendant of Vasantasena, so this would be a second bloodline' in page, where
        assert NOT_CHECKED in page, where
        assert 'Descendant of Baron Vollgirre is Toreador only' in page, where
        assert "The character's clan is Toreador, which matches." in page, where
    assert _state(app)['statuses'] == ['Approved'], 'nothing refuses a second bloodline either'


def test_a_character_with_no_other_bloodline_is_not_warned(built, mirror):
    for sheet in ({'clan': 'Toreador'}, {'clan': 'Toreador', 'loresheet_purchases': [
            {'loresheet_id': 'Theo Bell', 'dot': 1}, {'loresheet_id': 'Descendant of Baron Vollgirre', 'dot': 1}]}):
        app = _ready('Descendant of Baron Vollgirre', 2, sheet)
        page = _review(app)
        assert 'a character may hold only one bloodline loresheet' in page
        assert 'The sheet shows no other bloodline loresheet.' in page
        assert 'second bloodline' not in page and 'check eligibility' not in _pending(app)


def test_two_bloodlines_are_both_named(built):
    sheet = {'clan': 'Toreador', 'loresheet_purchases': [
        {'loresheet_id': 'Descendant of Vasantasena', 'dot': 1}, {'loresheet_id': 'descendant-of-xaviar', 'dot': 1}]}
    from tests.test_loresheet_spend_gives_648 import _app as app_for, _seed as seed
    app = app_for()
    seed(app, dict(_SHEET, **sheet))
    with app.app_context():
        found = dot_gives('Iron Ivan', 'Descendant of Baron Vollgirre', 2)
    text = ' '.join(found.eligibility)
    assert ('already holds Descendant of Vasantasena and Descendant of Xaviar' in text
            or 'already holds Descendant of Xaviar and Descendant of Vasantasena' in text), text


def test_the_bloodline_is_read_but_held_dots_is_not_widened(built, mirror):
    """Display only: what the grants code sees of the sheet is unchanged by the lookup."""
    from app.cc_loresheet_effects import held_dots
    from app.cc_background_stories import _read_catalog
    app = _ready('Descendant of Baron Vollgirre', 2, dict(_VASANTASENA, clan='Toreador'))
    _review(app)
    entries = _read_catalog()[0]
    assert held_dots(dict(_SHEET, **_VASANTASENA), entries) == []


def test_a_bloodline_dot_of_the_same_loresheet_is_not_a_second_bloodline(built, mirror):
    app = _ready('Descendant of Baron Vollgirre', 3, {'clan': 'Toreador', 'loresheet_purchases': [
        {'loresheet_id': 'Descendant of Baron Vollgirre', 'dot': 1}, {'loresheet_id': 'descendant-of-baron-vollgirre', 'dot': 2}]})
    assert 'second bloodline' not in _review(app)


@pytest.mark.parametrize('name', ['Agent of Chaos', 'agent of chaos', '  AGENT OF CHAOS '],
                         ids=['exact', 'lowercase', 'padded-upper'])
def test_a_legacy_freebies_bloodline_merit_is_a_second_bloodline(built, mirror, name):
    """Older drafts saved the dot's bare name ("Agent of Chaos"); the catalogue's legacyMeritNames maps
    it to Vasantasena dot 1, and the ruling checker already counts it as held."""
    from app.cc_loresheet_bans import held_loresheet_dots
    held = {'merits': [{'name': name, 'level': 1}]}
    if name == 'Agent of Chaos':
        assert 'descendant-of-vasantasena' in held_loresheet_dots(dict(_SHEET, **held))[0]
    app = _ready('Descendant of Baron Vollgirre', 2, dict(held, clan='Toreador'))
    assert 'check eligibility' in _pending(app)
    for where, page in _everywhere(app, cost=6).items():
        assert 'already holds Descendant of Vasantasena, so this would be a second bloodline' in page, where
        assert 'The sheet shows no other bloodline loresheet' not in page, where
        assert NOT_CHECKED in page, where


def test_a_legacy_merit_that_is_not_a_bloodline_gives_no_warning(built, mirror):
    # "Rebel Cell" is Theo Bell dot 1; Theo Bell is not a bloodline.
    app = _ready('Descendant of Baron Vollgirre', 2, {'clan': 'Toreador', 'merits': [{'name': 'Rebel Cell', 'level': 1}]})
    page = _review(app)
    assert 'The sheet shows no other bloodline loresheet.' in page
    assert 'second bloodline' not in page and 'check eligibility' not in _pending(app)


def test_a_legacy_merit_of_the_loresheet_being_requested_is_not_a_second_bloodline(built, mirror):
    # "Skin-Deep" is Descendant of Helena dot 1 (a bloodline): asking for Helena dot 2 is the same one.
    app = _ready('Descendant of Helena', 2, {'clan': 'Toreador', 'merits': [{'name': 'Skin-Deep', 'level': 1}]})
    page = _review(app)
    assert 'a character may hold only one bloodline loresheet' in page
    assert 'second bloodline' not in page
    assert 'The sheet shows no other bloodline loresheet.' in page


def test_a_legacy_merit_does_not_widen_held_dots(built):
    """Display only: the grants code still does not see a legacy bare merit name."""
    from app.cc_background_stories import _read_catalog
    from app.cc_loresheet_effects import held_dots
    assert held_dots({'merits': [{'name': 'Agent of Chaos', 'level': 1}]}, _read_catalog()[0]) == []


# ── The sheet cannot say ──────────────────────────────────────────────────────

def test_no_approved_sheet_means_the_clan_and_bloodline_could_not_be_looked_up(built):
    found = dot_gives('Nobody At All', 'Descendant of Baron Vollgirre', 2)
    text = ' '.join(found.eligibility)
    assert "The character's clan could not be looked up" in text
    assert 'Whether the character already holds another could not be looked up' in text
    assert found.check_eligibility and 'matches' not in text


@pytest.mark.parametrize('clan', [None, '', '   ', 'Mekhet', 7, ['Ventrue']])
def test_a_clan_the_sheet_does_not_name_reliably_is_not_compared(built, mirror, clan):
    sheet = {} if clan is None else {'clan': clan}
    app = _app()
    _seed(app, {k: v for k, v in dict(_SHEET, **sheet).items() if not (clan is None and k == 'clan')})
    _submit(app, 'Loresheet', 'Hesha Ruhadze', '', 4)
    page = _review(app)
    assert 'dot 4 (Blood Cult) is Ministry only' in page
    assert "The character's clan could not be looked up, so check it yourself" in page
    assert 'matches' not in page and 'does NOT match' not in page


def test_a_clan_spelled_in_another_case_still_matches(built, mirror):
    app = _ready('Hesha Ruhadze', 4, {'clan': '  ministry '})
    assert "The character's clan is ministry, which matches." in _review(app)


# ── Status ────────────────────────────────────────────────────────────────────

def test_a_restricted_dot_says_it_needs_st_approval(built, mirror):
    app = _ready('The Pyramid', 3, {'clan': 'Tremere'})
    for where, page in _everywhere(app, cost=9).items():
        assert 'Status: dot 3 (Regent) is restricted: needs ST approval' in page, where
        assert 'The Pyramid is Tremere only' in page and "which matches" in page, where


def test_a_restricted_dot_with_no_clan_is_still_marked(built, mirror):
    app = _ready('Circulatory System', 3)
    assert 'is restricted: needs ST approval' in _review(app)
    assert 'check eligibility' in _pending(app)


def test_a_dot_that_gives_nothing_but_needs_a_check_does_not_say_approving_is_all_there_is_to_do(built):
    cat = _catalogue()
    needs_check = quiet = 0
    for e in cat:
        for d in e['dots']:
            if e.get('status') == 'banned' or d.get('status') == 'banned':
                continue
            found = dot_gives('', e['name'], d['dot'])
            if found.state != 'nothing':
                continue
            if found.check_eligibility:
                needs_check += 1
                # The approval sentence is REPLACED, not appended to: it must not stand beside the warning.
                assert 'all there is to do' not in found.instruction, (e['name'], d['dot'])
                assert 'Approving it is' not in found.instruction, (e['name'], d['dot'])
                assert 'Check the eligibility notes first' in found.instruction, (e['name'], d['dot'])
                assert found.instruction.startswith('Nothing to add'), (e['name'], d['dot'])
                assert 'all there is to do' not in found.summary(), (e['name'], d['dot'])
            else:
                quiet += 1
                assert 'Approving it is all there is to do' in found.instruction, (e['name'], d['dot'])
                assert 'Check the eligibility notes' not in found.instruction, (e['name'], d['dot'])
    assert needs_check, 'the catalogue has restricted dots that give nothing mechanical'
    assert quiet, 'the catalogue has unrestricted dots that give nothing mechanical'


def test_helena_for_a_ventrue_is_not_told_approving_is_all_there_is_to_do(built, mirror):
    app = _ready('Descendant of Helena', 1)  # the sheet's clan is Ventrue; Helena is not Ventrue
    for where, page in _everywhere(app, cost=3).items():
        assert 'all there is to do' not in page, where
        assert 'Check the eligibility notes first' in page, where
        assert 'does NOT match' in page, where


def test_a_banned_dot_is_still_banned_and_shows_no_eligibility(built):
    found = dot_gives('', 'The Pyramid', 4)
    assert found.state == 'banned' and found.eligibility == ()


# ── Every eligibility field of every real loresheet and dot ──────────────────

ENTRY_FIELDS = {'id', 'name', 'source', 'clanRestriction', 'status', 'bloodline', 'anyDotEffects',
                'legacyMeritNames', 'dots'}
DOT_FIELDS = {'dot', 'name', 'clanRestriction', 'status', 'effects', 'formerNames'}
# Shown: clanRestriction, status, bloodline. Not shown on purpose: legacyMeritNames and formerNames
# are other names older drafts saved a dot under (they change what a draft is matched to, not what
# staff should do), and the catalogue never uses them on a dot staff could be asked to approve in a
# way that changes who may take it.
SHOWN = {'clanRestriction', 'status', 'bloodline'}
STATUS_WORDS = {'restricted': 'needs ST approval', 'pending': 'ruling pending ST review',
                'needs-review': 'under ST review'}


def _catalogue():
    return json.load(open(BUILT, encoding='utf-8'))


def test_the_real_catalogue_has_no_entry_or_dot_field_nobody_has_decided_about(built):
    entry_keys, dot_keys = set(), set()
    for entry in _catalogue():
        entry_keys |= set(entry)
        for dot in entry['dots']:
            dot_keys |= set(dot)
    assert entry_keys <= ENTRY_FIELDS and dot_keys <= DOT_FIELDS, (entry_keys ^ ENTRY_FIELDS, dot_keys ^ DOT_FIELDS)
    # The build always writes the fields the display reads (an absent one would be read as "none").
    for entry in _catalogue():
        assert {'clanRestriction', 'status', 'bloodline'} <= set(entry), entry['id']
        for dot in entry['dots']:
            assert {'clanRestriction', 'status'} <= set(dot), (entry['id'], dot['dot'])


def _expected(entry, dot):
    """Fragments the eligibility text MUST contain for this dot, written out here."""
    out = []
    if entry.get('clanRestriction'):
        out.append(f'{entry["name"]} is {" / ".join(entry["clanRestriction"])} only')
    if dot.get('clanRestriction'):
        out.append(f'dot {dot["dot"]} ({dot["name"]}) is {" / ".join(dot["clanRestriction"])} only')
    if entry.get('bloodline'):
        out.append('a character may hold only one bloodline loresheet')
    for who, status in ((f'dot {dot["dot"]} ({dot["name"]})', dot.get('status')), (entry['name'], entry.get('status'))):
        if status:
            out += [f'Status: {who} is {status}: ', STATUS_WORDS[status]]
    return out


def test_every_eligibility_field_of_every_real_dot_is_shown(built):
    entries = _catalogue()
    assert len(entries) >= 100
    seen = {'clan': 0, 'dot clan': 0, 'bloodline': 0, 'restricted': 0, 'plain': 0}
    for entry in entries:
        for dot in entry['dots']:
            found = dot_gives('', entry['name'], dot['dot'])
            where = (entry['name'], dot['dot'])
            if entry.get('status') == 'banned' or dot.get('status') == 'banned':
                assert found.state == 'banned', where
                continue
            if found.state == 'unknown':
                assert 'more than once' in found.reason, where  # copies that differ: the Book of Nod
                continue
            text = ' '.join(found.eligibility)
            expected = _expected(entry, dot)
            for fragment in expected:
                assert fragment in text, (where, fragment, text)
            # Something to say if and only if the catalogue says something about who may take it.
            assert bool(found.eligibility) == bool(expected), (where, text)
            # With no sheet to compare, anything that could matter is marked for a check.
            assert found.check_eligibility == bool(expected), where
            seen['clan'] += bool(entry.get('clanRestriction'))
            seen['dot clan'] += bool(dot.get('clanRestriction'))
            seen['bloodline'] += bool(entry.get('bloodline'))
            seen['restricted'] += dot.get('status') == 'restricted'
            seen['plain'] += not expected
    # The walk is not vacuous: the real catalogue has every kind of restriction.
    assert seen['clan'] > 100 and seen['dot clan'] >= 3 and seen['bloodline'] > 100 and seen['restricted'] >= 3, seen
    assert seen['plain'] > 100, seen


def test_every_clan_restricted_real_dot_is_compared_with_a_matching_and_a_different_clan(built, mirror):
    """For each dot with a clan restriction: a character of an allowed clan is told it matches
    (and nothing to check), one of a clan outside the list is told it does NOT."""
    entries = _catalogue()
    everyone = {c for e in entries for c in (e.get('clanRestriction') or [])}
    checked = 0
    app = _app()
    for entry in entries:
        for dot in entry['dots']:
            if entry.get('status') == 'banned' or dot.get('status') == 'banned':
                continue
            allowed = [set(r) for r in (entry.get('clanRestriction'), dot.get('clanRestriction')) if r]
            if not allowed or (len(entry['dots']) and dot_gives('', entry['name'], dot['dot']).state == 'unknown'):
                continue
            inside = sorted(set.intersection(*allowed))
            outside = sorted(everyone - set.union(*allowed))
            for clan, ok in [(inside[0] if inside else None, True), (outside[0] if outside else None, False)]:
                if clan is None:
                    continue
                _seed_clan(app, clan)
                with app.app_context():
                    text = ' '.join(dot_gives('Iron Ivan', entry['name'], dot['dot']).eligibility)
                assert ("which matches" in text) == ok and ('does NOT match' in text) != ok, (entry['name'], dot['dot'], clan)
                checked += 1
    assert checked > 100, checked


def _seed_clan(app, clan):
    from app.db import CharacterDraft, DbCharacter, db
    with app.app_context():
        if DbCharacter.query.count() == 0:
            _seed(app, dict(_SHEET, clan=clan))
            return
        draft = CharacterDraft.query.first()
        draft.character_data = json.dumps(dict(_SHEET, clan=clan))
        db.session.commit()


# ── A field the display cannot read is said, and the effects are still shown ──

def _stand_in(tmp_path, monkeypatch, **fields):
    path = tmp_path / 'catalogue.json'
    entry = {'id': 'odd', 'name': 'Odd Sheet', 'source': 'core', 'status': None, 'anyDotEffects': [],
             'clanRestriction': None, 'bloodline': False}
    dot = {'dot': 1, 'name': 'Odd', 'status': None, 'clanRestriction': None,
           'effects': [{'kind': 'background', 'name': 'Herd', 'level': 1}]}
    for key, value in fields.items():
        (dot if key.startswith('dot_') else entry)[key.removeprefix('dot_')] = value
    path.write_text(json.dumps([dict(entry, dots=[dot])]), encoding='utf-8')
    _point_at(monkeypatch, path)
    return dot_gives('', 'Odd Sheet', 1)


def test_a_stand_in_with_nothing_to_say_says_nothing(tmp_path, monkeypatch):
    found = _stand_in(tmp_path, monkeypatch)
    assert found.eligibility == () and not found.check_eligibility and found.state == 'gives'


@pytest.mark.parametrize('fields', [
    {'clanRestriction': 'Ventrue'},
    {'clanRestriction': ['Ventrue', 3]},
    {'dot_clanRestriction': {'Ventrue': True}},
    {'bloodline': 'yes'},
    {'status': 'mystery'},
    {'dot_status': 'mystery'},
    {'dot_status': 7},
])
def test_an_eligibility_field_nobody_can_read_is_reported_not_left_out(tmp_path, monkeypatch, fields):
    found = _stand_in(tmp_path, monkeypatch, **fields)
    assert found.check_eligibility and 'could not be looked up' in ' '.join(found.eligibility), fields
    assert found.state == 'gives' and 'Background: Herd, 1 dot' in ' '.join(found.gives), 'the effects stay'


def test_a_stand_in_clan_restriction_is_compared(tmp_path, monkeypatch, mirror):
    _stand_in(tmp_path, monkeypatch, clanRestriction=['Ventrue', 'Brujah'], dot_clanRestriction=['Brujah'])
    app = _app()
    _seed(app, _SHEET)  # a Ventrue
    with app.app_context():
        text = ' '.join(dot_gives('Iron Ivan', 'Odd Sheet', 1).eligibility)
    assert 'Odd Sheet is Ventrue / Brujah only. The character\'s clan is Ventrue, which matches.' in text
    assert 'dot 1 (Odd) is Brujah only. The character\'s clan is Ventrue, which does NOT match' in text


# ── Size: the reminder still fits ─────────────────────────────────────────────

def test_the_longest_reminder_with_every_warning_still_fits_one_approval_cookie(built, mirror):
    """A Ventrue who already holds another bloodline asking for each real dot: the longest of all."""
    app = _app()
    _seed(app, dict(_SHEET, **_VASANTASENA))
    cat = _catalogue()
    with app.app_context():
        worst = max((len(dot_gives('Iron Ivan', e['name'], d['dot']).summary()), e['name'], d['dot'])
                    for e in cat for d in e['dots'])
    assert worst[0] < 2500, worst
    _submit(app, 'Loresheet', worst[1], '', worst[2])
    resp = _staff(app).post('/spends/1/approve', data={'verified_cost': str(3 * worst[2])})
    assert all(len(c) <= 4093 for c in resp.headers.getlist('Set-Cookie')), worst


@pytest.mark.parametrize('sheet', [
    {'loresheet_purchases': 'nonsense', 'merits': 7, 'clan': 'Ventrue'},
    {'loresheet_purchases': [1, None, {'loresheet_id': 5, 'name': ['x']}, {'dot': 'a'}], 'clan': 'Ventrue'},
    ['not', 'a', 'sheet'],
])
def test_a_sheet_nobody_can_read_does_not_break_the_lookup(built, monkeypatch, sheet):
    import app.character_sheet as character_sheet
    monkeypatch.setattr(character_sheet, '_load_approved_sheet_data', lambda _name: sheet)
    found = dot_gives('Iron Ivan', 'Descendant of Baron Vollgirre', 2)
    text = ' '.join(found.eligibility)
    assert 'Toreador only' in text and 'a character may hold only one bloodline' in text
    assert found.state == 'gives' and found.check_eligibility
