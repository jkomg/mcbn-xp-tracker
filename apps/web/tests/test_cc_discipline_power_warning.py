# ruff: noqa: F811  (the merit-restriction `app` fixture is imported, then named as an argument)
"""Held Discipline powers above the dots behind them: a staff warning (#571).

The server still accepts every sheet (no refusal at submit, nothing changes about
what is saved); the draft review page and the sheet-import review page warn when a
held power's level is above the dots in its Discipline. A Discipline's dots are the
powers held in it that count toward its rating (the creator's ``disciplineRating``).

Everything that needs a draft goes through the real routes: the submit endpoint
(to show it still accepts), the staff review page, the Realm of Darkness import and
the spend routes that buy an Ingrained Discipline power.
"""
import json

import pytest

from app.cc_ceremonies import ceremony_prerequisite_problems
from app.cc_discipline_powers import discipline_power_problems
from app.db import CharacterDraft, db
from tests.test_cc_merit_restrictions import (  # noqa: F401  (app is a pytest fixture)
    _draft,
    _review,
    _sheet,
    _staff,
    _status,
    _submit,
    app,
)
from tests.test_ingrained_powers import _catalogue  # noqa: F401  (autouse fixture)
from tests.test_ingrained_powers import (
    NAME,
    _app as _import_app,
    _REAL_CATALOG,
    _approve,
    _player,
    _seed,
    _submit as _spend,
)
from tests.test_ingrained_powers import _staff as _import_staff

@pytest.fixture
def real_powers(_catalogue, monkeypatch):
    """The built Discipline power catalogue (npm run catalog), in place of the Ingrained tests' stand-in."""
    import os
    from app import cc_ingrained_powers as ingrained
    if not os.path.exists(_REAL_CATALOG):
        if os.environ.get('REQUIRE_LORESHEET_CATALOG') == '1':
            pytest.fail(f'no catalogue at {_REAL_CATALOG}: run npm run catalog')
        pytest.skip('needs the catalogue (npm run catalog in apps/character-app)')
    monkeypatch.setattr(ingrained, '_CATALOG_JSON', _REAL_CATALOG)
    ingrained._cached_catalog.cache_clear()
    yield
    ingrained._cached_catalog.cache_clear()


WARNING = 'data-testid="discipline-power-warnings"'


def _power(name, level, discipline='oblivion', **extra):
    return {'name': name, 'level': level, 'discipline': discipline, 'summary': '', **extra}


def _held(*powers, **over):
    return _sheet(disciplines=list(powers), **over)


# The example in #571: one level 4 Oblivion power and nothing under it.
PLAGUE = _power('Necrotic Plague', 4)
PLAGUE_LINE = ('Oblivion: Necrotic Plague is a level 4 power, but the sheet holds only '
               '1 Oblivion power (1 dot).')


# ── The check ────────────────────────────────────────────────────────────────

def test_the_issue_example_is_a_problem():
    assert discipline_power_problems(_held(PLAGUE)) == [PLAGUE_LINE]


def test_only_the_powers_above_the_dots_are_named_and_dots_are_counted_per_discipline():
    sheet = _held(_power('Shadow Cloak', 1), _power('Necrotic Plague', 4),
                  _power('Compel', 1, 'dominate'), _power('Mesmerize', 2, 'dominate'),
                  _power('Rationalize', 3, 'dominate'))
    # Dominate holds levels 1, 2 and 3: three powers, three dots, so nothing is said about it.
    assert discipline_power_problems(sheet) == [
        'Oblivion: Necrotic Plague is a level 4 power, but the sheet holds only 2 Oblivion powers (2 dots).']


def test_a_power_a_creator_would_have_allowed_is_not_a_problem():
    # The creator allows a power up to rating + 1 as it is added: levels 1, 2, 3, 3 and 1, 1, 2, 2 are fine.
    assert discipline_power_problems(_held(*[_power(f'P{i}', lvl) for i, lvl in enumerate((1, 2, 3, 3))])) == []
    assert discipline_power_problems(_held(*[_power(f'P{i}', lvl) for i, lvl in enumerate((1, 1, 2, 2))])) == []


def test_names_and_disciplines_are_compared_trimmed_and_case_insensitively():
    sheet = _held(_power('Shadow Cloak', 1, ' Oblivion '), _power(' Necrotic Plague ', 4, 'OBLIVION'))
    assert discipline_power_problems(sheet) == [
        'Oblivion: Necrotic Plague is a level 4 power, but the sheet holds only 2 Oblivion powers (2 dots).']


# ── Routes that legitimately put a power above the dots: no false warning ────

def test_a_drafts_own_ingrained_marker_is_ignored():
    """A creation draft cannot legitimately carry the marker, so a player cannot hide a power with it."""
    sheet = _held(_power('Cloud Memory', 1, 'dominate'), _power('The Forgetful Mind', 4, 'dominate', source='ingrained'))
    assert discipline_power_problems(sheet) == [
        'Dominate: The Forgetful Mind is a level 4 power, but the sheet holds only 2 Dominate powers (2 dots).']
    assert discipline_power_problems(_held(PLAGUE.copy() | {'source': 'ingrained'})) == [PLAGUE_LINE]


def test_an_import_honours_the_marker_the_server_wrote():
    sheet = _held(_power('Cloud Memory', 1, 'dominate'), _power('The Forgetful Mind', 3, 'dominate', source='ingrained'))
    assert discipline_power_problems(sheet, honour_ingrained_marker=True) == []
    # It adds no dot, so it cannot lift an ordinary power over the line.
    sheet = _held(_power('Cloud Memory', 1, 'dominate'), _power('Compel', 1, 'dominate'),
                  _power('The Forgetful Mind', 3, 'dominate', source='ingrained'),
                  _power('Rationalize', 4, 'dominate'))
    assert discipline_power_problems(sheet, honour_ingrained_marker=True) == [
        'Dominate: Rationalize is a level 4 power, but the sheet holds only 3 Dominate powers (3 dots).']


def test_duplicate_entries_are_one_power_and_add_no_dots():
    sheet = _held(PLAGUE, PLAGUE, _power(' necrotic plague ', 4, 'OBLIVION'), _power('Necrotic Plague', 2))
    assert discipline_power_problems(sheet) == [PLAGUE_LINE]


def test_a_mystic_of_the_void_pick_is_not_a_held_power():
    merit = {'name': 'Mystic of the Void', 'level': 1, 'summary': '', 'excludes': [], 'type': 'merit',
             'powers': ['Necrotic Plague']}
    assert discipline_power_problems(_held(_power('Shadow Cloak', 1), merits=[merit])) == []


@pytest.mark.parametrize('data', [
    None, [], 'text', {}, {'disciplines': None}, {'disciplines': 'x'}, {'disciplines': ['x', 1, None]},
    {'disciplines': [{'discipline': None, 'level': 4}]}, {'disciplines': [{'discipline': 'oblivion'}]},
    {'disciplines': [{'discipline': 'oblivion', 'level': '4'}]},
    {'disciplines': [{'discipline': 'oblivion', 'level': True}]},
    {'disciplines': [{'discipline': 'oblivion', 'level': 4, 'name': None}]},
])
def test_a_malformed_sheet_never_raises(data):
    discipline_power_problems(data)


def test_a_nameless_power_is_still_named_in_words():
    (line,) = discipline_power_problems({'disciplines': [{'discipline': 'oblivion', 'level': 4}]})
    assert line.startswith('Oblivion: A power is a level 4 power')


# ── A falsified or missing level cannot hide a power ─────────────────────────

_FALSIFIED = [1, '4', ' 4 ', 4.0, None, 'four', True, 0]


@pytest.mark.parametrize('claimed', _FALSIFIED, ids=repr)
def test_a_falsified_level_is_judged_at_the_catalogue_level(real_powers, claimed):
    power = {'discipline': 'oblivion', 'name': 'Necrotic Plague', 'level': claimed}
    assert discipline_power_problems(_held(power)) == [PLAGUE_LINE]
    (line,) = discipline_power_problems(_held({'discipline': 'oblivion', 'name': ' necrotic plague '}))
    assert line == PLAGUE_LINE.replace('Necrotic Plague', 'necrotic plague')


def test_a_claimed_level_above_the_catalogue_is_judged_as_claimed(real_powers):
    assert discipline_power_problems(_held(_power('Shadow Cloak', 5))) == [
        'Oblivion: Shadow Cloak is a level 5 power, but the sheet holds only 1 Oblivion power (1 dot).']


def test_a_custom_power_not_in_the_catalogue_is_judged_as_claimed(real_powers):
    assert discipline_power_problems(_held(_power('My Own Power', 3))) == [
        'Oblivion: My Own Power is a level 3 power, but the sheet holds only 1 Oblivion power (1 dot).']
    assert discipline_power_problems(_held({'discipline': 'oblivion', 'name': 'My Own Power', 'level': '?'})) == []


def test_with_no_catalogue_the_claimed_level_is_used(monkeypatch):
    from app import cc_ingrained_powers as ingrained
    monkeypatch.setattr(ingrained, '_CATALOG_JSON', '/nonexistent/catalogue.json')
    ingrained._cached_catalog.cache_clear()
    try:
        assert discipline_power_problems(_held(_power('Necrotic Plague', 1))) == []
        assert discipline_power_problems(_held(PLAGUE)) == [PLAGUE_LINE]
    finally:
        ingrained._cached_catalog.cache_clear()


def test_a_later_duplicate_with_a_higher_level_replaces_the_earlier_one():
    # Two entries for one custom power (not in the catalogue): one dot, judged at the higher level.
    sheet = _held(_power('My Own Power', 1), _power('My Own Power', 3))
    assert discipline_power_problems(sheet) == [
        'Oblivion: My Own Power is a level 3 power, but the sheet holds only 1 Oblivion power (1 dot).']
    # And a later duplicate with a lower level does not replace it.
    assert discipline_power_problems(_held(_power('My Own Power', 3), _power('My Own Power', 1))) == [
        'Oblivion: My Own Power is a level 3 power, but the sheet holds only 1 Oblivion power (1 dot).']


def test_padding_in_front_cannot_hide_a_power_and_dots_stay_exact():
    # 2500 harmless one-power entries of another Discipline, then the issue's example.
    padding = [_power(f'P{i}', 1, 'dominate') for i in range(2500)]
    assert discipline_power_problems(_held(*padding, PLAGUE)) == [PLAGUE_LINE]
    # The padding is dots in its own Discipline only: a level 3 power among 2500 is fine.
    assert discipline_power_problems(_held(*padding, _power('Rationalize', 3, 'dominate'))) == []


def test_many_warnings_are_capped_biggest_gap_first_with_an_and_more_line(monkeypatch):
    from app import cc_discipline_powers as module
    monkeypatch.setattr(module, 'MAX_LINES', 2)
    # Each Discipline holds one power: gaps 1 (level 2), 3 (level 4) and 2 (level 3), and 4 (level 5).
    sheet = _held(_power('A', 2, 'dominate'), _power('B', 4, 'auspex'), _power('C', 3, 'celerity'),
                  _power('D', 5, 'potence'))
    lines = discipline_power_problems(sheet)
    assert [line.split(' is a ')[0] for line in lines[:2]] == ['Potence: D', 'Auspex: B']
    assert lines[2:] == ['and 2 more.']
    # At the cap exactly, nothing is added.
    assert len(discipline_power_problems(_held(_power('A', 2, 'dominate'), _power('B', 4, 'auspex')))) == 2


def test_unnamed_powers_are_each_one_dot():
    sheet = _held(*[{'discipline': 'dominate', 'name': n, 'level': 1} for n in ('', None, '  ')],
                  {'discipline': 'dominate', 'name': '', 'level': 3})
    assert discipline_power_problems(sheet) == []
    sheet = _held(*[{'discipline': 'dominate', 'level': 1}] * 2, {'discipline': 'dominate', 'level': 4})
    assert discipline_power_problems(sheet) == [
        'Dominate: A power is a level 4 power, but the sheet holds only 3 Dominate powers (3 dots).']


# ── The real routes ──────────────────────────────────────────────────────────

def test_submit_still_accepts_the_issue_example_and_the_review_page_warns(app):
    draft_id, res = _submit(app, _held(PLAGUE))
    assert res.status_code == 200, res.get_json()
    assert _status(app, draft_id) == 'submitted'
    page = _staff(app).get(f'/cc-admin/drafts/{draft_id}').get_data(as_text=True)
    assert WARNING in page and PLAGUE_LINE in page


def test_the_review_page_has_no_warning_for_a_sheet_the_creator_could_have_built(app):
    body = _review(app, _held(_power('Shadow Cloak', 1), _power('Ashes to Ashes', 1), _power('Shadow Cast', 2)))
    assert WARNING not in body


def test_the_review_page_has_no_warning_for_a_mystic_pick(app):
    mystic = {'name': 'Mystic of the Void', 'level': 1, 'summary': '', 'excludes': [], 'type': 'merit',
              'powers': ['Ashes to Ashes']}
    draft_id, res = _submit(app, _held(_power('Shadow Cloak', 1), merits=[mystic]))
    assert res.status_code == 200, res.get_json()
    assert WARNING not in _staff(app).get(f'/cc-admin/drafts/{draft_id}').get_data(as_text=True)


def test_a_player_cannot_hide_the_warning_with_the_ingrained_marker_or_a_duplicate_entry(app):
    for sheet in (_held(PLAGUE | {'source': 'ingrained'}), _held(PLAGUE, PLAGUE, PLAGUE, PLAGUE)):
        draft_id, res = _submit(app, sheet)
        assert res.status_code == 200, res.get_json()
        assert PLAGUE_LINE in _staff(app).get(f'/cc-admin/drafts/{draft_id}').get_data(as_text=True)


def test_the_ceremony_prerequisite_still_accepts_a_level_4_power_with_no_dots(app):
    """Acceptance is unchanged (#545 item 2): the power opens Bind the Spirit and the draft submits."""
    sheet = _held(PLAGUE, ceremonies=[{'name': 'Bind the Spirit', 'level': 1, 'discipline': 'oblivion', 'summary': ''}])
    assert ceremony_prerequisite_problems(sheet) == []
    draft_id, res = _submit(app, sheet)
    assert res.status_code == 200, res.get_json()
    assert _status(app, draft_id) == 'submitted'
    assert PLAGUE_LINE in _staff(app).get(f'/cc-admin/drafts/{draft_id}').get_data(as_text=True)


# Characters whose powers are ordinary entries that count as dots: each is submitted through the
# real route and its review page opened.
_ORDINARY = [_power('Shadow Cloak', 1), _power('Ashes to Ashes', 1), _power('Shadow Cast', 2)]


@pytest.mark.parametrize('over', [
    {'age_category': 'ghoul', 'clan': 'Ghoul'},
    {'clan': 'Caitiff'},
    {'clan': 'Thin-Blood'},
    {'predatorType': {'name': 'Alleycat', 'pickedDiscipline': 'oblivion'}},
])
def test_other_kinds_of_character_with_ordinary_powers_get_no_warning(app, over):
    draft_id, res = _submit(app, _held(*_ORDINARY, **over))
    assert res.status_code == 200, (over, res.get_json())
    assert WARNING not in _staff(app).get(f'/cc-admin/drafts/{draft_id}').get_data(as_text=True)


def test_the_warning_names_the_discipline_power_level_and_dots_and_escapes_the_name(app):
    body = _review(app, _held(_power('<script>alert(1)</script>', 4)))
    assert WARNING in body
    assert '<script>alert(1)</script>' not in body
    assert '&lt;script&gt;alert(1)&lt;/script&gt; is a level 4 power' in body


def test_the_warning_is_news_only_while_the_draft_awaits_a_decision(app):
    sheet = _held(PLAGUE)
    for status in ('submitted', 'revision_requested'):
        assert WARNING in _review(app, sheet, status=status)
    for status in ('approved', 'rejected'):
        assert WARNING not in _review(app, sheet, status=status)


def test_staff_approval_is_not_blocked_and_the_sheet_is_unchanged(app):
    from tests.approve_helpers import approve_post
    draft_id = _draft(app, _held(PLAGUE), status='submitted')
    res = approve_post(_staff(app), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code == 302 and _status(app, draft_id) == 'approved'
    with app.app_context():
        stored = json.loads(db.session.get(CharacterDraft, draft_id).character_data)
    assert stored['disciplines'] == [PLAGUE]


# ── The sheet import review page ─────────────────────────────────────────────

def _rod(discipline='oblivion', powers=None):
    powers = powers if powers is not None else {4: 'Necrotic Plague'}
    return {'attributes': {'strength': 2},
            'disciplines': {discipline: {'name': discipline.title(),
                                         'powers': {str(level): {'name': n, 'description': 'd'}
                                                    for level, n in powers.items()}}}}


def _import(app, rod):
    resp = _player(app).post(f'/player/{NAME}/import-sheet', data={'sheet_json': json.dumps(rod)})
    assert resp.status_code in (200, 302)
    with app.app_context():
        return CharacterDraft.query.filter_by(character_name=NAME, status='sheet_review') \
            .order_by(CharacterDraft.submitted_at.desc()).first().id


def _import_page(app, draft_id):
    res = _import_staff(app).get(f'/cc-admin/sheet-imports/{draft_id}')
    assert res.status_code == 200
    return res.get_data(as_text=True)


def test_an_import_holding_a_power_above_its_dots_shows_the_warning_and_approves_anyway():
    from tests.approve_helpers import approve_post
    imp_app = _import_app()
    _seed(imp_app)
    draft_id = _import(imp_app, _rod())
    page = _import_page(imp_app, draft_id)
    assert WARNING in page and PLAGUE_LINE in page
    assert approve_post(_import_staff(imp_app), f'/cc-admin/sheet-imports/{draft_id}/approve').status_code == 302
    with imp_app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'


def test_an_import_of_a_sheet_with_matching_dots_has_no_warning():
    imp_app = _import_app()
    _seed(imp_app)
    draft_id = _import(imp_app, _rod('dominate', {1: 'Compel', 2: 'Mesmerize', 3: 'Rationalize'}))
    assert WARNING not in _import_page(imp_app, draft_id)


def test_an_import_keeping_a_power_bought_through_ingrained_discipline_has_no_warning():
    """The bought level 3 power is marked on import (#530), so it neither counts nor is judged.

    Imported alone with one ordinary power it would otherwise read as level 3 over two
    powers.
    """
    imp_app = _import_app()
    _seed(imp_app)
    _spend(_player(imp_app), power='The Forgetful Mind', level='3')
    _approve(imp_app, 1, 15)
    draft_id = _import(imp_app, _rod('dominate', {1: 'Hold One', 3: 'The Forgetful Mind'}))
    with imp_app.app_context():
        stored = json.loads(db.session.get(CharacterDraft, draft_id).character_data)
    assert ('The Forgetful Mind', 'ingrained') in [(p['name'], p.get('source')) for p in stored['disciplines']]
    assert WARNING not in _import_page(imp_app, draft_id)


# ── Falsified levels and unnamed powers, through the real routes ─────────────

BIND = {'name': 'Bind the Spirit', 'level': 1, 'discipline': 'oblivion', 'summary': ''}


@pytest.mark.parametrize('claimed', _FALSIFIED, ids=repr)
def test_a_falsified_level_still_submits_opens_the_ceremony_and_warns(app, real_powers, claimed):
    power = {'discipline': 'oblivion', 'name': 'Necrotic Plague', 'summary': '', 'level': claimed}
    sheet = _held(power, ceremonies=[BIND])
    assert ceremony_prerequisite_problems(sheet) == []
    draft_id, res = _submit(app, sheet)
    assert res.status_code == 200, res.get_json()
    assert _status(app, draft_id) == 'submitted'
    assert PLAGUE_LINE in _staff(app).get(f'/cc-admin/drafts/{draft_id}').get_data(as_text=True)


def test_a_level_left_out_altogether_warns_too(app, real_powers):
    sheet = _held({'discipline': 'oblivion', 'name': 'Necrotic Plague', 'summary': ''})
    draft_id, res = _submit(app, sheet)
    assert res.status_code == 200, res.get_json()
    assert PLAGUE_LINE in _staff(app).get(f'/cc-admin/drafts/{draft_id}').get_data(as_text=True)


def test_unnamed_powers_on_a_real_draft_are_not_merged_into_one_dot(app):
    sheet = _held(*[{'discipline': 'dominate', 'name': '', 'level': lvl, 'summary': ''} for lvl in (1, 1, 2)])
    draft_id, res = _submit(app, sheet)
    assert res.status_code == 200, res.get_json()
    assert WARNING not in _staff(app).get(f'/cc-admin/drafts/{draft_id}').get_data(as_text=True)


# ── The import page judges the marks approval would store ────────────────────

def test_a_spend_approved_after_the_import_is_marked_so_the_page_does_not_warn():
    imp_app = _import_app()
    _seed(imp_app)
    draft_id = _import(imp_app, _rod('dominate', {1: 'Hold One', 3: 'The Forgetful Mind'}))
    assert WARNING in _import_page(imp_app, draft_id)           # nothing bought yet: an ordinary level 3 over two powers
    _spend(_player(imp_app), power='The Forgetful Mind', level='3')
    _approve(imp_app, 1, 15)                                     # bought after the import was made
    assert WARNING not in _import_page(imp_app, draft_id)


def test_a_spend_reversed_after_the_import_leaves_no_stale_mark_to_hide_the_warning():
    imp_app = _import_app()
    _seed(imp_app)
    _spend(_player(imp_app), power='The Forgetful Mind', level='3')
    _approve(imp_app, 1, 15)
    draft_id = _import(imp_app, _rod('dominate', {1: 'Hold One', 3: 'The Forgetful Mind'}))
    assert WARNING not in _import_page(imp_app, draft_id)
    assert _import_staff(imp_app).post('/spends/1/reverse', data={}).status_code in (200, 302)
    assert WARNING in _import_page(imp_app, draft_id)


def test_padding_over_2000_entries_cannot_hide_a_power_on_the_draft_review_page(app, real_powers):
    padding = [_power(f'P{i}', 1, 'dominate', summary='') for i in range(2100)]
    draft_id, res = _submit(app, _held(*padding, PLAGUE))
    assert res.status_code == 200, res.get_json()
    page = _staff(app).get(f'/cc-admin/drafts/{draft_id}').get_data(as_text=True)
    assert WARNING in page and PLAGUE_LINE in page and 'were checked' not in page


def test_a_draft_with_many_warnings_shows_capped_lines_and_and_more(app, monkeypatch):
    from app import cc_discipline_powers as module
    monkeypatch.setattr(module, 'MAX_LINES', 2)
    sheet = _held(_power('A', 2, 'dominate'), _power('B', 4, 'auspex'), _power('C', 3, 'celerity'),
                  _power('D', 5, 'potence'))
    draft_id, res = _submit(app, sheet)
    assert res.status_code == 200, res.get_json()
    page = _staff(app).get(f'/cc-admin/drafts/{draft_id}').get_data(as_text=True)
    assert 'Potence: D is a level 5' in page and 'Auspex: B is a level 4' in page
    assert 'Celerity: C is a level 3' not in page and 'and 2 more.' in page


def test_the_import_review_is_not_hidden_by_padding_and_caps_its_lines(monkeypatch):
    from app import cc_discipline_powers as module
    imp_app = _import_app()
    _seed(imp_app)
    # One Discipline per entry cannot be built by the importer's per-level shape, so pad Dominate
    # (levels 1..5, one per level) and hold a level 5 Oblivion power alone.
    rod = _rod('oblivion', {5: 'Withering Spirit'})
    rod['disciplines']['dominate'] = {'name': 'Dominate', 'powers': {str(n): {'name': f'D{n}', 'description': 'd'}
                                                                    for n in range(1, 6)}}
    draft_id = _import(imp_app, rod)
    page = _import_page(imp_app, draft_id)
    assert WARNING in page and 'Oblivion: Withering Spirit is a level 5 power' in page and 'Dominate' not in page.split(WARNING)[1].split('</div>')[0]
    monkeypatch.setattr(module, 'MAX_LINES', 0)
    page = _import_page(imp_app, draft_id)
    assert 'and 1 more.' in page
