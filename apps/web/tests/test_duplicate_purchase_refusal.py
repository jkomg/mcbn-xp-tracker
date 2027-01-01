# ruff: noqa: F811  (the `mirror` fixture is imported, then named as an argument)
"""A repeat purchase of a Discipline power, ritual/formula or loresheet dot is refused at approval (#590).

Before, two pending requests for the same item both passed submit and both could be
approved: the sheet patch either re-levelled the power or skipped the entry silently
while the XP was charged each time. The owner ruled (#528, Q23) that the second
request is refused with a reason and staff deny it.

Everything runs through the real routes (the player's own spend form, staff approve and
bulk-approve), on in-memory SQLite and on the fake Turso transport (tests/fake_turso.py),
whose approvals take the write lock the way production does. The "second approval" cases
interleave the twin's approval between the route's early checks and its locked re-run.
"""
import html
import json
from unittest import mock

import pytest

from app import character_sheet
from app.character_sheet import already_held_purchase
from tests.test_spend_approval_atomic import (  # noqa: F401  (mirror is a pytest fixture)
    NAME, _SHEET, _app, _approve, _backend_app, _interleave_before_the_write, _player, _seed,
    _set_creation_xp, _staff, _state, mirror,
)
from app.db import DbSpendRequest, db

@pytest.fixture(autouse=True)
def _no_cult_tick(monkeypatch):
    """The Bahari stands in for any loresheet here; its tick is test_restriction_check's."""
    monkeypatch.setattr('app.restriction_check.CULT_LORESHEETS', frozenset())


_HELD = dict(
    _SHEET,
    rituals=[{'name': 'Ward vs Ghouls', 'level': 1, 'discipline': 'blood sorcery'},
             {'name': 'Pocket Cure', 'level': 2, 'discipline': 'thin-blood alchemy'}],
    # 'a' bought with Starting XP by its catalogue id, 'b' dot 2 taken with Freebies, and one
    # dot a spend (or an import) stored under the loresheet's printed name.
    loresheet_purchases=[{'loresheet_id': 'a', 'dot': 1},
                         {'loresheet_id': 'The Held Sheet', 'dot': 3}],
    merits=[{'name': 'Stand-in b: Dot 2', 'level': 2, 'type': 'merit',
             'loresheet_id': 'b', 'loresheet_dot': 2}],
)

# (label, category, trait, power, new dots, cost) for something that is NOT on the sheet.
_NEW = {
    'power': ('Discipline (In-Clan)', 'Dominate', 'Mesmerize', 1, 5),
    'out-of-clan power': ('Discipline (Out-of-Clan)', 'Dominate', 'Mesmerize', 1, 7),
    'caitiff power': ('Caitiff Discipline', 'Dominate', 'Mesmerize', 1, 6),
    'ritual': ('Blood Sorcery Ritual', 'Ghost in the Machine', '', 1, 3),
    'formula': ('Thin-Blood Alchemy Formula', 'Distill Bloodlust', '', 1, 3),
    'loresheet dot': ('Loresheet', 'a', '', 2, 6),
}

# Something that IS on the sheet, asked for again.
_REPEAT = {
    'power': ('Discipline (In-Clan)', 'Dominate', 'Hold 2', 1, 5),
    'power, other case': ('Discipline (In-Clan)', 'Dominate', '  hold 2 ', 1, 5),
    'power at another level': ('Discipline (In-Clan)', 'Dominate', 'Hold 2', 3, 15),
    'power in a mistyped Discipline': ('Discipline (Out-of-Clan)', 'Domintae', 'Hold 2', 1, 7),
    'ritual': ('Blood Sorcery Ritual', 'Ward vs Ghouls', '', 1, 3),
    'ritual, other case': ('Blood Sorcery Ritual', 'ward vs GHOULS', '', 1, 3),
    'ritual at another level': ('Blood Sorcery Ritual', 'Ward vs Ghouls', '', 2, 6),
    'formula': ('Thin-Blood Alchemy Formula', 'Pocket Cure', '', 2, 6),
    'loresheet dot, by id': ('Loresheet', 'a', '', 1, 3),
    'loresheet dot, by catalogue name': ('Loresheet', 'Stand-in a', '', 1, 3),
    'loresheet dot, from Freebies': ('Loresheet', 'b', '', 2, 6),
    'loresheet dot, under its printed name': ('Loresheet', 'The Held Sheet', '', 3, 9),
}


def _submit(app, category, trait, power='', new=1, current=None):
    """A request through the player's own form. A Discipline is bought a dot at a time (new-1 to
    new); a ritual, formula or loresheet dot is priced by the dot bought alone (from 0).

    The form refuses a loresheet dot the sheet holds (test_looks.py). Approval, tested here,
    still has to for a request sent before the sheet held it, so that one check is off."""
    if current is None:
        current = new - 1 if 'Discipline' in category else 0
    with mock.patch('app.character_sheet.held_loresheet_dot', return_value=None):
        resp = _player(app).post(f'/player/{NAME}/spend', data={
            'spend_category': category, 'trait_name': trait, 'power_name': power,
            'justification': 'Downtime study', 'current_dots': str(current),
            'new_dots': str(new)}, follow_redirects=True)
    assert b'Spend request submitted' in resp.data, resp.data.decode()[:2000]


def _bulk(app, *ids):
    return _staff(app).post('/spends/bulk-approve', data={'spend_ids': [str(i) for i in ids]},
                            follow_redirects=True)


def _text(resp):
    return html.unescape(resp.data.decode())


def _sheet(app):
    return json.loads(_state(app)['sheet'])


def _approve_ok(app, row_id, cost):
    """Approve through the route and check the request really is Approved afterwards."""
    _approve(app, row_id=row_id, cost=cost)
    with app.app_context():
        assert db.session.get(DbSpendRequest, row_id).status == 'Approved'


def _held_count(sheet, category, trait, power, new):
    """How many entries on the sheet are this thing (to show it was added once, not twice)."""
    if category.startswith('Discipline') or category == 'Caitiff Discipline':
        return sum(1 for p in sheet['disciplines'] if p['name'].lower() == power.lower())
    if category in ('Blood Sorcery Ritual', 'Thin-Blood Alchemy Formula'):
        return sum(1 for r in sheet['rituals'] if r['name'].lower() == trait.lower())
    return sum(1 for p in sheet['loresheet_purchases'] if p['loresheet_id'] == trait and p['dot'] == new)


# ── Two pending requests for one item ────────────────────────────────────────

@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
@pytest.mark.parametrize('bulk', [False, True])
@pytest.mark.parametrize('kind', sorted(_NEW))
def test_the_second_of_two_pending_requests_for_one_item_is_refused(
        tmp_path, monkeypatch, mirror, backend, bulk, kind):
    category, trait, power, new, cost = _NEW[kind]
    app = _backend_app(backend, tmp_path, monkeypatch)
    _seed(app, _HELD)
    _submit(app, category, trait, power, new)
    _submit(app, category, trait, power, new)
    assert _state(app)['statuses'] == ['Pending', 'Pending']
    _approve_ok(app, 1, cost)
    mirror.reset_mock()

    resp = _bulk(app, 2) if bulk else _approve(app, row_id=2, cost=cost)

    text = _text(resp)
    if bulk:
        assert 'repeat purchase' in text and 'already has' in text
    else:
        assert 'Cannot approve' in text and 'already has' in text and 'deny this request' in text
    state = _state(app)
    assert state['statuses'] == ['Approved', 'Pending'], 'the second request stays pending for staff to deny'
    assert state['xp_spent'] == cost, 'the player was charged once'
    assert state['audits'] == 1
    assert _held_count(json.loads(state['sheet']), category, trait, power, new) == 1
    mirror.sync_approve_spend.assert_not_called()
    mirror.sync_log_action.assert_not_called()


def test_the_refusal_names_what_the_sheet_holds_in_plain_words(mirror):
    app = _app()
    _seed(app, _HELD)
    _submit(app, 'Discipline (In-Clan)', 'Dominate', 'Mesmerize', 2)
    _submit(app, 'Discipline (In-Clan)', 'Dominate', 'Mesmerize', 2)
    _approve_ok(app, 1, 10)

    text = _text(_approve(app, row_id=2, cost=10))

    assert (f'Cannot approve — {NAME} already has the Dominate power "Mesmerize" (level 2) on the '
            'sheet. Buying it again would charge XP for something already held, so deny this '
            'request instead.') in text


# ── The sheet already holds it when staff come to approve ────────────────────

@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
@pytest.mark.parametrize('bulk', [False, True])
@pytest.mark.parametrize('kind', sorted(_REPEAT))
def test_a_repeat_of_something_already_on_the_sheet_is_refused_and_charges_nothing(
        tmp_path, monkeypatch, mirror, backend, bulk, kind):
    category, trait, power, new, cost = _REPEAT[kind]
    app = _backend_app(backend, tmp_path, monkeypatch)
    _seed(app, _HELD)
    _submit(app, category, trait, power, new)
    before = _state(app)

    resp = _bulk(app, 1) if bulk else _approve(app, row_id=1, cost=cost)

    text = _text(resp)
    assert 'already has' in text
    after = _state(app)
    assert after == before, 'status, XP, sheet and audit are all untouched'
    assert after['statuses'] == ['Pending'] and after['xp_spent'] == 0 and after['audits'] == 0
    mirror.sync_approve_spend.assert_not_called()


def test_the_refusal_comes_before_the_xp_check(mirror):
    """A player short of XP asking again for a held ritual is told to deny it, not to wait."""
    app = _app()
    _seed(app, _HELD)
    _submit(app, 'Blood Sorcery Ritual', 'Ward vs Ghouls', '', 1)
    _set_creation_xp(app, 0)

    text = _text(_approve(app, row_id=1, cost=3))

    assert 'deny this request' in text and 'insufficient XP' not in text


def test_a_staff_rename_onto_a_held_ritual_is_refused(mirror):
    """Staff may correct the trait name when approving; the corrected name is what is checked."""
    app = _app()
    _seed(app, _HELD)
    _submit(app, 'Blood Sorcery Ritual', 'Ward vs Gouls', '', 1)

    text = _text(_approve(app, row_id=1, cost=3, trait_name='Ward vs Ghouls'))

    assert 'already has the ritual "Ward vs Ghouls" (level 1)' in text
    assert _state(app)['statuses'] == ['Pending'] and _state(app)['xp_spent'] == 0


# ── Both approvals in flight at once ─────────────────────────────────────────

@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
@pytest.mark.parametrize('bulk', [False, True])
@pytest.mark.parametrize('kind', ['power', 'ritual', 'loresheet dot'])
def test_the_twin_approved_between_the_early_check_and_the_lock_is_still_caught(
        tmp_path, monkeypatch, mirror, backend, bulk, kind):
    """Both requests pass the early check (the sheet holds neither); another member of staff
    approves the twin while this approval waits for the write lock. The locked re-run reads the
    patched sheet and refuses, so exactly one is charged."""
    category, trait, power, new, cost = _NEW[kind]
    app = _backend_app(backend, tmp_path, monkeypatch)
    _seed(app, _HELD)
    _submit(app, category, trait, power, new)
    _submit(app, category, trait, power, new)

    def other_staff_approves_the_twin():
        with app.app_context():
            _approve_ok(app, 2, cost)
        mirror.reset_mock()

    _interleave_before_the_write(monkeypatch, other_staff_approves_the_twin)
    resp = _bulk(app, 1) if bulk else _approve(app, row_id=1, cost=cost)

    assert 'already has' in _text(resp)
    state = _state(app)
    assert state['statuses'] == ['Pending', 'Approved']
    assert state['xp_spent'] == cost and state['audits'] == 1
    assert _held_count(json.loads(state['sheet']), category, trait, power, new) == 1
    mirror.sync_approve_spend.assert_not_called()


def test_a_bulk_batch_with_both_twins_approves_the_older_and_skips_the_other(mirror):
    app = _app()
    _seed(app, _HELD)
    _submit(app, 'Blood Sorcery Ritual', 'Ghost in the Machine', '', 1)
    _submit(app, 'Blood Sorcery Ritual', 'Ghost in the Machine', '', 1)

    text = _text(_bulk(app, 1, 2))

    assert 'Approved 1 spend request' in text
    assert 'Skipped 1 spend' in text and 'repeat purchase' in text and 'Ghost in the Machine' in text
    state = _state(app)
    assert state['statuses'] == ['Approved', 'Pending'] and state['xp_spent'] == 3


# ── What must still be approved ──────────────────────────────────────────────

@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
def test_different_items_at_the_same_level_are_not_duplicates(tmp_path, monkeypatch, mirror, backend):
    """A second power at the level of one already held, another ritual of the same level,
    another dot of a loresheet, and another loresheet's same dot are all new purchases."""
    app = _backend_app(backend, tmp_path, monkeypatch)
    _seed(app, _HELD)
    wanted = [
        ('Discipline (In-Clan)', 'Dominate', 'Mesmerize', 1, 5),           # Compel-level sibling
        ('Blood Sorcery Ritual', 'Ghost in the Machine', '', 1, 3),        # held ritual is level 1 too
        ('Thin-Blood Alchemy Formula', 'Distill Bloodlust', '', 2, 6),
        ('Loresheet', 'a', '', 2, 6),                                      # 'a' dot 1 is held
        ('Loresheet', 'b', '', 3, 9),                                      # 'b' dot 2 is held
        ('Loresheet', 'descendant-of', '', 2, 6),                          # another sheet's dot 2
        ('Loresheet', 'The Held Sheet', '', 2, 6),                         # printed-name sheet's dot 3 held
    ]
    for category, trait, power, new, _cost in wanted:
        _submit(app, category, trait, power, new)
    for row_id, (_c, _t, _p, _n, cost) in enumerate(wanted, start=1):
        _approve_ok(app, row_id, cost)

    state = _state(app)
    assert state['statuses'] == ['Approved'] * len(wanted)
    assert state['xp_spent'] == sum(w[4] for w in wanted)
    sheet = json.loads(state['sheet'])
    assert {p['name'] for p in sheet['disciplines']} >= {'Hold 0', 'Mesmerize'}
    assert {r['name'] for r in sheet['rituals']} >= {'Ward vs Ghouls', 'Ghost in the Machine',
                                                     'Distill Bloodlust'}
    assert sorted((p['loresheet_id'], p['dot']) for p in sheet['loresheet_purchases']) == sorted([
        ('a', 1), ('a', 2), ('b', 3), ('descendant-of', 2), ('The Held Sheet', 3),
        ('The Held Sheet', 2)])


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
def test_buying_a_skill_again_is_still_the_normal_way_to_raise_it(tmp_path, monkeypatch, mirror, backend):
    """Skills are repeatable: only a request made from a stale rating is refused, never the repeat."""
    app = _backend_app(backend, tmp_path, monkeypatch)
    _seed(app, _HELD)
    _submit(app, 'New Skill', 'Firearms', '', 1)
    _submit(app, 'Skill', 'Firearms', '', 2, current=1)
    _submit(app, 'Skill', 'Firearms', '', 3, current=2)
    for row_id, cost in ((1, 3), (2, 6), (3, 9)):
        _approve_ok(app, row_id, cost)
    assert _state(app)['statuses'] == ['Approved'] * 3
    assert _sheet(app)['skills']['firearms'] == 3


def test_a_character_without_an_approved_sheet_is_not_refused(mirror):
    """Nothing to check against: the approval stands and staff are warned the sheet was not patched."""
    app = _app()
    _seed(app, draft=False)
    _submit(app, 'Blood Sorcery Ritual', 'Ward vs Ghouls', '', 1)

    text = _text(_approve(app, row_id=1, cost=3))

    assert 'Approved Ward vs Ghouls spend' in text
    assert _state(app)['statuses'] == ['Approved']


# ── The guard and the patch agree ────────────────────────────────────────────

class _Spend:
    def __init__(self, category, trait, new, power=''):
        self.character_name, self.spend_category, self.trait_name = NAME, category, trait
        self.current_dots, self.new_dots, self.power_name = 0, new, power


@pytest.mark.parametrize('kind', sorted(_NEW))
def test_whatever_an_approval_adds_to_the_sheet_the_guard_then_refuses(kind):
    """The patch and the guard resolve the same entry: after the patch buys something, asking
    for it again is a repeat. (A guard narrower than the patch would let a charge through.)"""
    category, trait, power, new, _cost = _NEW[kind]
    spend = _Spend(category, trait, new, power)
    app = _app()
    _seed(app, _HELD)
    with app.app_context():
        assert already_held_purchase(spend) is None
        data = json.loads(json.dumps(_HELD))
        assert character_sheet._apply_patch(data, category, trait, power, new) is True
        from app.db import CharacterDraft, db
        CharacterDraft.query.one().character_data = json.dumps(data)
        db.session.commit()
        assert already_held_purchase(spend)


@pytest.mark.parametrize('spend,held', [
    (_Spend('Discipline (In-Clan)', 'Dominate', 1, 'Hold 2'), 'the Dominate power "Hold 2" (level 2)'),
    (_Spend('Ghoul Discipline', 'Dominate', 1, 'hold 3'), 'the Dominate power "Hold 3" (level 2)'),
    (_Spend('Blood Sorcery Ritual', 'ward vs ghouls', 1), 'the ritual "Ward vs Ghouls" (level 1)'),
    (_Spend('Thin-Blood Alchemy Formula', ' Pocket Cure ', 2), 'the formula "Pocket Cure" (level 2)'),
    (_Spend('Loresheet', 'a', 1), 'dot 1 of the loresheet "Stand-in a"'),
    (_Spend('Loresheet', 'b', 2), 'dot 2 of the loresheet "Stand-in b"'),
    (_Spend('Loresheet', 'The Held Sheet', 3), 'dot 3 of the loresheet "The Held Sheet"'),
    # not held
    (_Spend('Discipline (In-Clan)', 'Dominate', 1, 'Mesmerize'), None),
    (_Spend('Discipline (In-Clan)', 'Dominate', 1, ''), None),                  # no power named
    (_Spend('Blood Sorcery Ritual', 'Ghost in the Machine', 1), None),
    (_Spend('Loresheet', 'a', 2), None),                                         # another dot
    (_Spend('Loresheet', 'descendant-of', 1), None),                             # another sheet
    (_Spend('Loresheet', '', 1), None),
    # not a category this guard covers
    (_Spend('Skill', 'Athletics', 2), None),
    (_Spend('Advantage (Merit/Background)', 'Allies', 1), None),
    (_Spend('Skill Specialty', 'Athletics', 1, 'Running'), None),
    (_Spend('Ingrained Discipline power', 'Dominate', 1, 'Hold 2'), None),       # has its own check
])
def test_which_spends_the_repeat_purchase_guard_refuses(spend, held):
    app = _app()
    _seed(app, _HELD)
    with app.app_context():
        assert already_held_purchase(spend) == held


def test_a_sheet_with_malformed_lists_is_read_without_error():
    """A sheet is client-authored: junk entries are skipped, never raised on."""
    junk = dict(_HELD, disciplines=['x', None, {'name': None}, {'name': 'Hold 2', 'level': True}],
                rituals=[1, {'name': 5}, {}], loresheet_purchases=['a', {'dot': 1}, {'loresheet_id': None, 'dot': 1}],
                merits=['b', {'loresheet_id': 'b', 'loresheet_dot': 'two'}])
    app = _app()
    _seed(app, junk)
    with app.app_context():
        assert already_held_purchase(_Spend('Discipline (In-Clan)', 'Dominate', 1, 'Hold 2')) == \
            'the Dominate power "Hold 2"'
        assert already_held_purchase(_Spend('Blood Sorcery Ritual', 'Ward', 1)) is None
        assert already_held_purchase(_Spend('Loresheet', 'a', 1)) is None
        assert already_held_purchase(_Spend('Loresheet', 'b', 2)) is None


def test_with_no_loresheet_catalogue_the_sheets_own_purchases_still_count(monkeypatch):
    """The catalogue only widens the match (ids, names, Freebies dots); without one the
    purchases on the sheet, which is where a spend's dot is written, are still found."""
    from app.blueprints import cc_admin
    monkeypatch.setattr(cc_admin, '_CATALOG_JSON', '/nonexistent/loresheet-catalog.json')
    cc_admin._read_loresheet_catalog.cache_clear()
    app = _app()
    _seed(app, _HELD)
    with app.app_context():
        assert already_held_purchase(_Spend('Loresheet', 'a', 1)) == 'dot 1 of the loresheet "a"'
        assert already_held_purchase(_Spend('Loresheet', 'The Held Sheet', 3))
        assert already_held_purchase(_Spend('Loresheet', 'b', 2)) is None, 'a Freebies dot needs the catalogue'
        assert already_held_purchase(_Spend('Loresheet', 'a', 2)) is None


@pytest.mark.parametrize('field', ['disciplines', 'rituals', 'loresheet_purchases', 'merits'])
@pytest.mark.parametrize('value', [5, 'text', {'a': 1}, True])
def test_a_sheet_list_that_is_not_a_list_is_read_without_error(field, value):
    app = _app()
    _seed(app, dict(_HELD, **{field: value}))
    with app.app_context():
        for spend in (_Spend('Discipline (In-Clan)', 'Dominate', 1, 'Hold 2'),
                      _Spend('Blood Sorcery Ritual', 'Ward vs Ghouls', 1),
                      _Spend('Loresheet', 'a', 1), _Spend('Loresheet', 'b', 2)):
            already_held_purchase(spend)   # must not raise


def test_no_discipline_power_name_belongs_to_two_disciplines():
    """A power is matched by name alone, as the patch finds it (#590). That is only the same
    thing as "same Discipline and name" while no two Disciplines share a power name. If the
    catalogue ever does, match on the Discipline too and make the patch do the same."""
    import collections
    import os
    path = os.path.join(os.path.dirname(__file__), '..', 'app', 'static', 'character-app',
                        'discipline-power-catalog.json')
    if not os.path.exists(path):
        if os.environ.get('REQUIRE_LORESHEET_CATALOG') == '1':
            pytest.fail('the discipline power catalogue was not built (npm run catalog)')
        pytest.skip('the discipline power catalogue is not built here')
    with open(path, encoding='utf-8') as f:
        powers = json.load(f)
    disciplines = collections.defaultdict(set)
    for p in powers:
        disciplines[p['name'].strip().lower()].add(p['discipline'].strip().lower())
    assert powers and {n: d for n, d in disciplines.items() if len(d) > 1} == {}


# ── Repair rounds 1 and 3: one loresheet, many spellings ─────────────────────
#
# A spend stores the loresheet as typed, so one loresheet is on sheets as "The Circulatory
# System", "Circulatory System", ``circulatory-system`` and so on. The guard and the patch
# share one matcher built on one key (loresheet_key: case, punctuation and spaces, leading
# "the"), and a loresheet is identified by its printed name, so the catalogue's two
# "The Book of Nod" entries are one loresheet. These catalogue entries are stand-ins shaped
# like the real ones; "Bahari Elders" and "Bahari Loresheet" are invented, to prove that a
# different loresheet whose name merely starts with another's is not mistaken for it.

@pytest.fixture()
def spellings_catalogue(tmp_path, monkeypatch):
    from app.blueprints import cc_admin
    from tests.conftest import _STAND_IN_CATALOG, _stand_in
    entries = [*_STAND_IN_CATALOG,
               dict(_stand_in('bahari', 1, 2, 3), name='The Bahari'),
               dict(_stand_in('bahari-elders', 1, 2, 3), name='Bahari Elders'),
               dict(_stand_in('circulatory-system', 1, 2, 3), name='The Circulatory System'),
               dict(_stand_in('first-inquisition', 1, 2, 3), name='First Inquisition'),
               dict(_stand_in('voerman-twins', 1, 2, 3), name='Voerman Twins'),
               dict(_stand_in('theo-bell', 1, 2, 3), name='Theo Bell'),
               dict(_stand_in('the-book-of-nod', 1, 2, 3), name='The Book of Nod'),
               dict(_stand_in('book-of-nod', 1, 2, 3), name='The Book of Nod'),
               dict(_stand_in('fires-and-floods', 1, 2, 3), name="Fires and Floods and Devil's Night"),
               dict(_stand_in('blacksite-24', 1, 2, 3), name='Blacksite 24'),
               dict(_stand_in('st-paul', 1, 2, 3), name='St. Paul'),
               dict(_stand_in('cafe-noir', 1, 2, 3), name='Caf\u00e9 Noir')]
    path = tmp_path / 'spellings-loresheet-catalog.json'
    path.write_text(json.dumps(entries), encoding='utf-8')
    monkeypatch.setattr(cc_admin, '_CATALOG_JSON', str(path))
    cc_admin._read_loresheet_catalog.cache_clear()
    yield
    cc_admin._read_loresheet_catalog.cache_clear()


# (held, asked, the name the refusal gives)
_SPELLINGS = [
    ('The Bahari', 'bahari', 'The Bahari'), ('Bahari', 'The Bahari', 'The Bahari'),
    ('bahari', 'The Bahari', 'The Bahari'), ('The  Bahari ', 'BAHARI', 'The Bahari'),
    ('The Circulatory System', 'Circulatory System', 'The Circulatory System'),
    ('Circulatory System', 'The Circulatory System', 'The Circulatory System'),
    ('Circulatory System', 'circulatory-system', 'The Circulatory System'),
    ('First Inquisition', 'first-inquisition', 'First Inquisition'),
    ('first-inquisition', 'First Inquisition', 'First Inquisition'),
    ('Voerman Twins', 'voerman-twins', 'Voerman Twins'),
    ('Theo-Bell', 'Theo Bell', 'Theo Bell'), ('Theo Bell', 'theo_bell', 'Theo Bell'),
    ('book-of-nod', 'The Book of Nod', 'The Book of Nod'),
    ('the-book-of-nod', 'Book of Nod', 'The Book of Nod'),
    ('The Book of Nod', 'book-of-nod', 'The Book of Nod'),
    # punctuation and spacing: an apostrophe dropped or curled, a space dropped or added
    ("Fires and Floods and Devil's Night", 'Fires and Floods and Devils Night',
     "Fires and Floods and Devil's Night"),
    ('Fires and Floods and Devils Night', "Fires and Floods and Devil's Night",
     "Fires and Floods and Devil's Night"),
    ('Fires and Floods and Devil\u2019s Night', 'fires-and-floods and devils night',
     "Fires and Floods and Devil's Night"),
    ('Blacksite24', 'Blacksite 24', 'Blacksite 24'), ('Blacksite 24', 'blacksite24', 'Blacksite 24'),
    ('blacksite-24', 'Blacksite24', 'Blacksite 24'),
    ('St.Paul', 'St. Paul', 'St. Paul'), ('St. Paul', 'St.Paul', 'St. Paul'),
    ('St Paul', 'st-paul', 'St. Paul'),
    # "The" glued to the name, either way round (the catalogue decides, see _identify_loresheet)
    ('TheBahari', 'The Bahari', 'The Bahari'), ('The Bahari', 'TheBahari', 'The Bahari'),
    ('thebahari', 'Bahari', 'The Bahari'), ('Bahari', 'THEBAHARI', 'The Bahari'),
    ('TheCirculatory System', 'The Circulatory System', 'The Circulatory System'),
    ('The Circulatory System', 'TheCirculatory System', 'The Circulatory System'),
    ('TheCirculatory System', 'circulatory-system', 'The Circulatory System'),
    # Unicode: a modifier-letter apostrophe, full-width letters, a decomposed accent
    ("Fires and Floods and Devil\u02bcs Night", "Fires and Floods and Devil's Night",
     "Fires and Floods and Devil's Night"),
    ("Fires and Floods and Devil's Night", "Fires and Floods and Devil\u02bcs Night",
     "Fires and Floods and Devil's Night"),
    ('\uff22ahari', 'The Bahari', 'The Bahari'),
    ('The Bahari', '\uff34\uff48\uff45 \uff22ahari', 'The Bahari'),
    ('Cafe\u0301 Noir', 'Caf\u00e9 Noir', 'Caf\u00e9 Noir'),
    ('Caf\u00e9 Noir', 'Cafe\u0301 Noir', 'Caf\u00e9 Noir'),
    ('Cafe Noir', 'Cafe\u0301 Noir', 'Caf\u00e9 Noir'),
    ('The\u0301o Bell', 'Theo Bell', 'Theo Bell'),     # a decomposed accent must not eat the "The"
]


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
@pytest.mark.parametrize('bulk', [False, True])
@pytest.mark.parametrize('held,asked,printed', _SPELLINGS)
def test_a_dot_bought_under_one_spelling_is_refused_under_another(
        tmp_path, monkeypatch, mirror, spellings_catalogue, backend, bulk, held, asked, printed):
    """Two pending requests for one dot of one loresheet, typed differently: the first approval
    writes the dot as typed, the second is refused instead of adding a second purchase."""
    app = _backend_app(backend, tmp_path, monkeypatch)
    _seed(app, dict(_HELD, loresheet_purchases=[]))
    _submit(app, 'Loresheet', held, '', 1)
    _submit(app, 'Loresheet', asked, '', 1)
    _approve_ok(app, 1, 3)
    mirror.reset_mock()

    resp = _bulk(app, 2) if bulk else _approve(app, row_id=2, cost=3)

    text = _text(resp)
    assert 'already has' in text and f'dot 1 of the loresheet "{printed}"' in text
    state = _state(app)
    assert state['statuses'] == ['Approved', 'Pending']
    assert state['xp_spent'] == 3 and state['audits'] == 1
    assert len(json.loads(state['sheet'])['loresheet_purchases']) == 1
    mirror.sync_approve_spend.assert_not_called()


@pytest.mark.parametrize('held,asked,printed', _SPELLINGS)
def test_a_dot_already_on_the_sheet_under_one_spelling_is_refused_under_another(
        mirror, spellings_catalogue, held, asked, printed):
    app = _app()
    _seed(app, dict(_HELD, loresheet_purchases=[{'loresheet_id': held, 'dot': 1}]))
    _submit(app, 'Loresheet', asked, '', 1)

    assert f'dot 1 of the loresheet "{printed}"' in _text(_approve(app, row_id=1, cost=3))
    assert _state(app)['statuses'] == ['Pending'] and _state(app)['xp_spent'] == 0


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
@pytest.mark.parametrize('bulk', [False, True])
@pytest.mark.parametrize('how', ['Freebies merit', 'Starting XP purchase'])
@pytest.mark.parametrize('held_as,asked', [
    ('book-of-nod', 'The Book of Nod'), ('the-book-of-nod', 'Book of Nod'),
    ('book-of-nod', 'the-book-of-nod'), ('first-inquisition', 'The First Inquisition')])
def test_a_creator_dot_held_under_either_catalogue_entry_counts(
        tmp_path, monkeypatch, mirror, spellings_catalogue, backend, bulk, how, held_as, asked):
    """The catalogue lists "The Book of Nod" twice. A Freebies dot (a merit tagged with the
    entry's id) or a Starting XP purchase held under one entry is held under the other."""
    held = ({'merits': [{'name': 'Held: Dot 1', 'level': 1, 'type': 'merit',
                         'loresheet_id': held_as, 'loresheet_dot': 1}], 'loresheet_purchases': []}
            if how == 'Freebies merit' else {'loresheet_purchases': [{'loresheet_id': held_as, 'dot': 1}]})
    app = _backend_app(backend, tmp_path, monkeypatch)
    _seed(app, dict(_HELD, **held))
    _submit(app, 'Loresheet', asked, '', 1)

    text = _text(_bulk(app, 1) if bulk else _approve(app, row_id=1, cost=3))

    assert 'already has' in text and 'dot 1 of the loresheet' in text
    assert _state(app)['statuses'] == ['Pending'] and _state(app)['xp_spent'] == 0


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
@pytest.mark.parametrize('bulk', [False, True])
@pytest.mark.parametrize('held,asked', [
    ('Bahari Elders', 'Bahari'), ('bahari-elders', 'The Bahari'),
    ('The Bahari', 'Bahari Elders'), ('bahari', 'bahari-elders'),
    # R2-N1, kept as tested behaviour: a name the catalogue lacks that merely extends a
    # catalogue name is a different loresheet, in either direction.
    ('Bahari Loresheet', 'Bahari'), ('The Bahari', 'Bahari Loresheet'),
    ('Circulatory System', 'First Inquisition'), ('Theo Bell', 'Theo Bell Junior'),
    # starting with "the" is not being "The": none of these loses its first letters
    ('Theo Bell', 'Bahari'), ('The Bahari', 'Theo Bell'), ('Theo Bell', 'Theodore'),
    ('Theatre', 'Thematic'), ('The Ology', 'Theology'), ('TheBahari', 'Theo Bell')])
def test_a_different_loresheet_with_a_similar_name_is_still_approved(
        tmp_path, monkeypatch, mirror, spellings_catalogue, backend, bulk, held, asked):
    app = _backend_app(backend, tmp_path, monkeypatch)
    _seed(app, dict(_HELD, loresheet_purchases=[{'loresheet_id': held, 'dot': 1}]))
    _submit(app, 'Loresheet', asked, '', 1)

    resp = _bulk(app, 1) if bulk else _approve(app, row_id=1, cost=3)

    assert 'already has' not in _text(resp)
    assert _state(app)['statuses'] == ['Approved'] and _state(app)['xp_spent'] == 3
    assert len(_sheet(app)['loresheet_purchases']) == 2, 'the held dot and the new one'


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
@pytest.mark.parametrize('held,asked', [('The Circulatory System', 'circulatory-system'),
                                        ('book-of-nod', 'The Book of Nod')])
def test_another_dot_of_the_same_loresheet_is_still_approved(
        tmp_path, monkeypatch, mirror, spellings_catalogue, backend, held, asked):
    app = _backend_app(backend, tmp_path, monkeypatch)
    _seed(app, dict(_HELD, loresheet_purchases=[{'loresheet_id': held, 'dot': 1}]))
    _submit(app, 'Loresheet', asked, '', 2)

    _approve_ok(app, 1, 6)

    assert sorted(p['dot'] for p in _sheet(app)['loresheet_purchases']) == [1, 2]


def test_an_unidentified_loresheet_is_refused_naming_what_the_sheet_holds(mirror):
    """The catalogue cannot identify "Theo": the patch's prefix test still catches the repeat,
    and the message names the stored purchase, not the text typed."""
    app = _app()
    _seed(app, dict(_HELD, loresheet_purchases=[{'loresheet_id': 'Theo Bell', 'dot': 1}]))
    _submit(app, 'Loresheet', 'Theo', '', 1)

    text = _text(_approve(app, row_id=1, cost=3))

    # The refusal sends staff back to the review page, which now also says what it could not
    # look up for the typed "Theo" (#648): only the refusal's own wording is checked here.
    assert 'dot 1 of the loresheet "Theo Bell"' in text and 'loresheet "Theo"' not in text


def test_the_patch_adds_a_dot_once_whatever_the_spelling(spellings_catalogue):
    """The patch uses the guard's matcher and key: a repeat under another spelling adds nothing,
    and a loresheet whose name merely starts with the typed name is a different loresheet."""
    from app.character_sheet import _apply_patch
    for held, asked in (('The Bahari', 'bahari'), ('circulatory-system', 'The Circulatory System'),
                        ('theo_bell', 'Theo Bell'), ('book-of-nod', 'the-book-of-nod')):
        data = {'loresheet_purchases': [{'loresheet_id': held, 'dot': 1}]}
        assert _apply_patch(data, 'Loresheet', asked, '', 1) is True
        assert data['loresheet_purchases'] == [{'loresheet_id': held, 'dot': 1}], (held, asked)
    data = {'loresheet_purchases': [{'loresheet_id': 'bahari-elders', 'dot': 1}]}
    assert _apply_patch(data, 'Loresheet', 'bahari', '', 1) is True
    assert data['loresheet_purchases'] == [{'loresheet_id': 'bahari-elders', 'dot': 1},
                                           {'loresheet_id': 'bahari', 'dot': 1}]


def test_the_loresheet_key():
    from app.character_sheet import loresheet_key
    assert {loresheet_key(v) for v in (
        'The Circulatory System', 'Circulatory System', 'circulatory-system', '  the   CIRCULATORY_system ',
        'circulatory.system', 'CirculatorySystem')} == {'circulatorysystem'}
    assert {loresheet_key(v) for v in ("Devil's", 'Devils', 'Devil\u2019s', 'devil-s', 'Devil s')} == {'devils'}
    assert {loresheet_key(v) for v in ('Blacksite 24', 'Blacksite24', 'blacksite-24')} == {'blacksite24'}
    assert {loresheet_key(v) for v in ('St. Paul', 'St.Paul', 'St Paul', 'st-paul')} == {'stpaul'}
    assert loresheet_key('Theo Bell') == loresheet_key('theo_bell') == 'theobell', 'the "the" goes before the spaces do'
    assert loresheet_key('The Theo Bell') == 'theobell' and loresheet_key('Theodore') == 'theodore'
    assert loresheet_key('The') == 'the' and loresheet_key(None) == '' and loresheet_key('!!') == ''
    assert {loresheet_key(v) for v in ('Th\u00e9o Bell', 'The\u0301o Bell', 'Theo Bell')} == {'theobell'}, \
        'an accent is split off and dropped, whichever way it was typed, and never eats the "the"'
    assert {loresheet_key(v) for v in ("Devil\u02bcs", "Devil\u2019s", "Devil\u00b4s", "Devil`s", 'Devils',
                                       "Devil\uff07s")} == {'devils'}
    assert loresheet_key('\uff22\uff41\uff48\uff41\uff52\uff49') == 'bahari', 'full-width letters'
    assert loresheet_key('THE\u00a0Bahari') == loresheet_key('The-Bahari') == 'bahari'
    assert loresheet_key('TheBahari') == 'thebahari', 'the key alone cannot tell this from "Theodore"'
    assert loresheet_key('The Bahari') != loresheet_key('The The Bahari'), 'a word added is another key'


def test_the_real_catalogue_has_no_two_loresheets_that_one_key_cannot_tell_apart():
    """The matcher's premise, checked on the built catalogue so a future entry that breaks it fails
    loudly: (1) a key is one loresheet's (entries sharing a printed name are one loresheet, as
    "The Book of Nod" is), and (2) no loresheet's key is a string prefix of another loresheet's.
    The key has no spaces, so (2) is a plain string prefix, the widest reading of "prefix"."""
    import os
    from app.character_sheet import loresheet_key
    path = os.path.join(os.path.dirname(__file__), '..', 'app', 'static', 'character-app',
                        'loresheet-catalog.json')
    if not os.path.exists(path):
        if os.environ.get('REQUIRE_LORESHEET_CATALOG') == '1':
            pytest.fail('the loresheet catalogue was not built (npm run catalog)')
        pytest.skip('the loresheet catalogue is not built here')
    with open(path, encoding='utf-8') as f:
        entries = json.load(f)
    assert len(entries) > 100
    owners = {}
    for e in entries:
        for k in (loresheet_key(e['id']), loresheet_key(e['name'])):
            # each key, and the same with "the" glued on (what _identify_loresheet also accepts)
            for spelling in (k, 'the' + k):
                owners.setdefault(spelling, set()).add(loresheet_key(e['name']))
    assert {k: v for k, v in owners.items() if len(v) > 1} == {}, 'one key names two loresheets'
    assert [(a, b) for a in owners for b in owners
            if a != b and b.startswith(a) and owners[a] != owners[b]] == []


def test_the_catalogue_decides_whether_a_leading_the_is_the_word(spellings_catalogue):
    """"TheBahari" is "The Bahari" because the catalogue knows "Bahari"; "Theo Bell" and
    "Theatre" start with the letters t-h-e and are not touched."""
    from app.character_sheet import _identify_loresheet
    assert [e['id'] for e in _identify_loresheet('TheBahari').entries] == ['bahari']
    assert [e['id'] for e in _identify_loresheet('thecirculatorysystem').entries] == ['circulatory-system']
    assert [e['id'] for e in _identify_loresheet('Theo Bell').entries] == ['theo-bell']
    assert [e['id'] for e in _identify_loresheet('TheTheo Bell').entries] == ['theo-bell']
    for name in ('Theatre', 'Thematic', 'The', 'Theology', 'Theodore'):
        assert _identify_loresheet(name).entries == (), name
    assert 'thebahari' in _identify_loresheet('Bahari').spellings


def test_the_patch_adds_a_dot_once_under_a_glued_the_or_a_unicode_spelling(spellings_catalogue):
    from app.character_sheet import _apply_patch
    for held, asked in (('TheBahari', 'bahari'), ('The Bahari', 'TheBahari'),
                        ("Fires and Floods and Devil\u02bcs Night", "Fires and Floods and Devil's Night"),
                        ('Cafe\u0301 Noir', 'Caf\u00e9 Noir')):
        data = {'loresheet_purchases': [{'loresheet_id': held, 'dot': 1}]}
        assert _apply_patch(data, 'Loresheet', asked, '', 1) is True
        assert data['loresheet_purchases'] == [{'loresheet_id': held, 'dot': 1}], (held, asked)

