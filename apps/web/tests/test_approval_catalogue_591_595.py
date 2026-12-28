# ruff: noqa: F811  (the `mirror` fixture is imported, then named as an argument)
"""Two approval defects found reviewing #577 and #590 (#591, #595).

#591: a multi-word skill is stored as "animal ken" by the creator and as "animal_ken" by
other sheets (the sheet template, specialties and ``character_skill_rating`` use the
underscore). Spend approval looked the skill up as typed, so on an underscore sheet the
stale-rating guard missed the real value and the patch wrote a stray "animal ken" key
beside the real one. One resolver (``_skill_key``) now finds the key the sheet already
uses; the guard, the patch, the reverse patch and the rating read all go through it.

#595: a loresheet catalogue entry whose ``dots`` is not a list (a bad catalogue edit)
raised ``TypeError`` out of ``held_dots()`` and so out of every approval that reads
it. Such an entry now simply has no dots, as an unreadable catalogue already means none.
"""
import json

import pytest

from app import character_sheet
from app.cc_loresheet_bans import ban_problems, held_loresheet_dots
from app.cc_loresheet_effects import (
    effects_unavailable, held_dots, loresheet_effects, unresolved_picks,
)
from app.cc_loresheets import loresheet_clan_check, loresheet_ruling_check
from app.character_sheet import already_held_purchase, spend_staleness_problem
from app.db import DbSpendRequest, db
from tests.test_spend_approval_atomic import (  # noqa: F401  (mirror is a pytest fixture)
    NAME, _SHEET, _app, _approve, _player, _seed, _state, mirror,
)


class _Spend:
    def __init__(self, category, trait, current, new, power=''):
        self.character_name, self.spend_category, self.trait_name = NAME, category, trait
        self.current_dots, self.new_dots, self.power_name = current, new, power


def _submit(app, category, trait, current, new):
    resp = _player(app).post(f'/player/{NAME}/spend', data={
        'spend_category': category, 'trait_name': trait, 'power_name': '',
        'justification': 'Downtime study', 'current_dots': str(current),
        'new_dots': str(new)}, follow_redirects=True)
    assert b'Spend request submitted' in resp.data, resp.data.decode()[:2000]


def _sheet(app):
    return json.loads(_state(app)['sheet'])


# ── #591: one skill key, whichever way the sheet spells it ───────────────────

_SPELLINGS = [('animal_ken', 'Animal Ken'), ('animal ken', 'Animal Ken'),
              ('animal_ken', 'animal ken'), ('animal ken', 'animal_ken'),
              ('animal_ken', '  Animal   Ken '), ('animal ken', 'ANIMAL_KEN')]


@pytest.mark.parametrize('stored,typed', _SPELLINGS)
def test_the_staleness_guard_finds_a_multi_word_skill_however_it_is_stored(stored, typed):
    app = _app()
    _seed(app, dict(_SHEET, skills={stored: 3}))
    with app.app_context():
        problem = spend_staleness_problem(_Spend('Skill', typed, 1, 2))
        assert problem and 'already at 3 dots' in problem
        assert spend_staleness_problem(_Spend('Skill', typed, 3, 4)) is None


@pytest.mark.parametrize('stored,typed', _SPELLINGS)
def test_the_patch_updates_the_key_the_sheet_already_uses(stored, typed):
    data = dict(_SHEET, skills={stored: 1, 'athletics': 1})
    assert character_sheet._apply_patch(data, 'Skill', typed, '', 2) is True
    assert data['skills'] == {stored: 2, 'athletics': 1}, 'no stray second key'


@pytest.mark.parametrize('stored,typed', _SPELLINGS)
def test_the_reverse_patch_undoes_the_key_the_sheet_already_uses(stored, typed):
    data = dict(_SHEET, skills={stored: 2})
    assert character_sheet._apply_reverse_patch(data, 'Skill', typed, '', 1, 2) is True
    assert data['skills'] == {stored: 1}


def test_a_multi_word_skill_the_sheet_lacks_is_added_under_the_sheets_own_spelling():
    data = dict(_SHEET, skills={'athletics': 1})
    assert character_sheet._apply_patch(data, 'New Skill', 'Animal Ken', '', 1) is True
    assert data['skills'] == {'athletics': 1, 'animal_ken': 1}


def test_a_multi_word_skill_the_sheet_lacks_is_reversed_from_where_it_was_added():
    data = dict(_SHEET, skills={'athletics': 1})
    character_sheet._apply_patch(data, 'New Skill', 'Animal Ken', '', 1)
    assert character_sheet._apply_reverse_patch(data, 'New Skill', 'Animal Ken', '', 0, 1) is True
    assert data['skills']['animal_ken'] == 0


@pytest.mark.parametrize('stored', ['animal_ken', 'animal ken'])
def test_the_skill_rating_read_finds_a_multi_word_skill_however_it_is_stored(stored):
    app = _app()
    _seed(app, dict(_SHEET, skills={stored: 2}))
    with app.app_context():
        assert character_sheet.character_skill_rating(NAME, 'Animal Ken') == 2


@pytest.mark.parametrize('stored', ['animal_ken', 'animal ken'])
def test_approving_a_multi_word_skill_through_the_route_raises_the_real_key(mirror, stored):
    app = _app()
    _seed(app, dict(_SHEET, skills={stored: 1}))
    _submit(app, 'Skill', 'Animal Ken', 1, 2)
    _approve(app, row_id=1, cost=6)
    assert _state(app)['statuses'] == ['Approved']
    assert _sheet(app)['skills'] == {stored: 2}


@pytest.mark.parametrize('stored', ['animal_ken', 'animal ken'])
def test_a_request_from_a_stale_multi_word_rating_is_refused_through_the_route(mirror, stored):
    app = _app()
    _seed(app, dict(_SHEET, skills={stored: 1}))
    _submit(app, 'Skill', 'Animal Ken', 1, 2)
    with app.app_context():     # the sheet moves on after the request was made
        from app.db import CharacterDraft
        draft = CharacterDraft.query.one()
        draft.character_data = json.dumps(dict(_SHEET, skills={stored: 3}))
        db.session.commit()
    _approve(app, row_id=1, cost=6)
    state = _state(app)
    assert state['statuses'] == ['Pending'], 'refused as out of date, nobody charged'
    assert state['xp_spent'] == 0
    assert json.loads(state['sheet'])['skills'] == {stored: 3}
    with app.app_context():
        assert db.session.get(DbSpendRequest, 1).status == 'Pending'


# ── #595: a malformed catalogue entry is skipped, not raised on ──────────────

_BAD_DOTS = [7, True, 'three', {'dot': 1}, 1.5]


def _entries(bad):
    good = {'id': 'good', 'name': 'Good Sheet', 'source': 'core', 'clanRestriction': None,
            'status': None, 'bloodline': False,
            'dots': [{'dot': n, 'name': f'Dot {n}', 'clanRestriction': None, 'status': None, 'effects': []}
                     for n in (1, 2, 3)]}
    broken = {'id': 'broken', 'name': 'Broken Sheet', 'source': 'core', 'clanRestriction': None,
              'status': None, 'bloodline': False, 'dots': bad}
    return [broken, good]


_CHAR = {
    'loresheet_purchases': [{'loresheet_id': 'good', 'dot': 1}, {'loresheet_id': 'broken', 'dot': 1}],
    'merits': [{'name': 'Broken Sheet: Dot 1', 'level': 1, 'type': 'merit'},
               {'name': 'Good Sheet: Dot 2', 'level': 2, 'type': 'merit'},
               {'name': 'Tagged', 'level': 1, 'type': 'merit', 'loresheet_id': 'broken', 'loresheet_dot': 1},
               {'name': 'Tagged', 'level': 1, 'type': 'merit', 'loresheet_id': 'good', 'loresheet_dot': 3}],
}


@pytest.mark.parametrize('bad', _BAD_DOTS)
def test_held_dots_skips_an_entry_whose_dots_are_not_a_list(bad):
    held = held_dots(_CHAR, _entries(bad))
    assert sorted((e['id'], d['dot']) for e, d in held) == [('good', 1), ('good', 2), ('good', 3)]


@pytest.mark.parametrize('bad', _BAD_DOTS)
def test_every_catalogue_reader_skips_an_entry_whose_dots_are_not_a_list(bad):
    entries = _entries(bad)
    unresolved_picks(_CHAR, entries)
    effects_unavailable(_CHAR, entries, None)
    loresheet_effects(_CHAR, entries)
    loresheet_clan_check(_CHAR, entries, None)
    loresheet_ruling_check(_CHAR, entries, None)


@pytest.mark.parametrize('bad', _BAD_DOTS)
def test_the_staff_bans_skip_an_entry_whose_dots_are_not_a_list(tmp_path, monkeypatch, bad):
    from app.blueprints import cc_admin
    path = tmp_path / 'bad-catalog.json'
    path.write_text(json.dumps(_entries(bad)), encoding='utf-8')
    monkeypatch.setattr(cc_admin, '_CATALOG_JSON', str(path))
    cc_admin._read_loresheet_catalog.cache_clear()
    try:
        with _app().app_context():
            held_loresheet_dots(_CHAR)
            ban_problems(_CHAR)
    finally:
        cc_admin._read_loresheet_catalog.cache_clear()


@pytest.mark.parametrize('bad', _BAD_DOTS)
def test_the_repeat_purchase_check_skips_an_entry_whose_dots_are_not_a_list(tmp_path, monkeypatch, bad):
    from app.blueprints import cc_admin
    path = tmp_path / 'bad-catalog.json'
    path.write_text(json.dumps(_entries(bad)), encoding='utf-8')
    monkeypatch.setattr(cc_admin, '_CATALOG_JSON', str(path))
    cc_admin._read_loresheet_catalog.cache_clear()
    app = _app()
    _seed(app, dict(_SHEET, merits=[{'name': 'Good Sheet: Dot 2', 'level': 2, 'type': 'merit',
                                      'loresheet_id': 'good', 'loresheet_dot': 2}]))
    try:
        with app.app_context():
            assert already_held_purchase(_Spend('Loresheet', 'Good Sheet', 0, 2)) == \
                'dot 2 of the loresheet "Good Sheet"'
            assert already_held_purchase(_Spend('Loresheet', 'Good Sheet', 0, 3)) is None
    finally:
        cc_admin._read_loresheet_catalog.cache_clear()


@pytest.mark.parametrize('bad', [7, True])
def test_staff_can_still_approve_a_loresheet_spend_when_another_entry_is_malformed(
        tmp_path, monkeypatch, mirror, bad):
    from app.blueprints import cc_admin
    path = tmp_path / 'bad-catalog.json'
    path.write_text(json.dumps(_entries(bad)), encoding='utf-8')
    monkeypatch.setattr(cc_admin, '_CATALOG_JSON', str(path))
    cc_admin._read_loresheet_catalog.cache_clear()
    app = _app()
    _seed(app, dict(_SHEET, loresheet_purchases=[{'loresheet_id': 'good', 'dot': 1}]))
    try:
        _submit(app, 'Loresheet', 'good', 0, 2)
        resp = _approve(app, row_id=1, cost=6)
        assert resp.status_code == 200
        assert _state(app)['statuses'] == ['Approved']
        assert sorted((p['loresheet_id'], p['dot']) for p in _sheet(app)['loresheet_purchases']) == \
            [('good', 1), ('good', 2)]
    finally:
        cc_admin._read_loresheet_catalog.cache_clear()
