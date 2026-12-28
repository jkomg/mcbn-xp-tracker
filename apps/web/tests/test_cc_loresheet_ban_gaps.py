# ruff: noqa: F811  (the merit-restriction `app` fixture is imported, then named as an argument)
"""The two loresheet-ban gaps left by #567 (#568).

A. A Realm of Darkness import in ``sheet_review`` holds a character that was already
   approved or imported, so a banned loresheet on it is a red staff warning on the
   import review page, never a block (RULES.md: "only warn about characters and
   drafts that already hold the thing").
B. A loresheet the catalogue itself bans (``status: "banned"``, the whole sheet or one
   dot) is refused at a player's submit and at a player's save to a draft in review,
   like a staff ``CcRestriction`` ban, because the creator already refuses to pick it.
   Staff saves and approval stay exempt; the review page keeps its red warning.

Needs the built catalogue (npm run catalog); REQUIRE_LORESHEET_CATALOG=1 makes a
missing one a failure. Everything goes through the real routes.
"""
import json

import pytest

from app.cc_loresheet_bans import ban_problems
from app.db import CharacterDraft, db
from tests.test_cc_loresheet_bans import _ban, _put
from tests.test_cc_draft_lifecycle import _real_player
from tests.test_cc_merit_restrictions import (  # noqa: F401  (app is a pytest fixture)
    _draft,
    _review,
    _sheet,
    _staff,
    _status,
    _stored,
    _submit,
    app,
    real_loresheets,
)

# Annabelle is banned as a whole sheet in the catalogue; The Week of Nightmares bans
# only its dots 3 and 5; High Clan is open.
SHEET_BANNED = {'loresheet_purchases': [{'loresheet_id': 'annabelle', 'dot': 1}]}
DOT_BANNED = {'loresheet_purchases': [{'loresheet_id': 'week-of-nightmares', 'dot': 3}]}
DOT_OPEN = {'loresheet_purchases': [{'loresheet_id': 'week-of-nightmares', 'dot': 1}]}
OPEN_SHEET = {'loresheet_purchases': [{'loresheet_id': 'high-clan', 'dot': 1}]}
FREEBIES_BANNED = {'merits': [{'name': 'Annabelle: Intern', 'level': 1, 'type': 'merit', 'summary': '',
                               'excludes': [], 'loresheet_id': 'annabelle', 'loresheet_dot': 1}]}


def _code(res):
    return res.get_json().get('code')


# ── B: the catalogue's own ban, at submit ────────────────────────────────────

@pytest.mark.parametrize('held', [SHEET_BANNED, DOT_BANNED, FREEBIES_BANNED])
def test_submit_refuses_a_loresheet_the_catalogue_bans(app, real_loresheets, held):
    draft_id, res = _submit(app, _sheet(**held))
    body = res.get_json()
    assert res.status_code == 422 and body['code'] == 'loresheet_banned', body
    assert 'banned on this server' in body['error'] and body['problems']
    assert _status(app, draft_id) == 'draft'


def test_submit_does_not_refuse_an_open_dot_of_a_sheet_with_other_banned_dots(app, real_loresheets):
    _draft_id, res = _submit(app, _sheet(**DOT_OPEN))
    assert _code(res) != 'loresheet_banned', res.get_json()


def test_submit_does_not_refuse_an_open_loresheet_as_banned(app, real_loresheets):
    _draft_id, res = _submit(app, _sheet(**OPEN_SHEET))
    assert _code(res) != 'loresheet_banned', res.get_json()


def test_a_sheet_banned_by_staff_and_the_catalogue_is_listed_once_with_the_staff_reason(app, real_loresheets):
    _ban(_staff(app), 'annabelle', 'Staff say no')
    with app.app_context():
        problems = ban_problems(_sheet(**SHEET_BANNED))
    assert len(problems) == 1 and 'Staff say no' in problems[0]


# ── B: a player's save to a draft in review ──────────────────────────────────

@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
@pytest.mark.parametrize('held', [SHEET_BANNED, DOT_BANNED])
def test_a_players_save_to_a_draft_in_review_cannot_add_a_catalogue_banned_loresheet(app, real_loresheets, status, held):
    stored = _sheet()
    draft_id = _draft(app, stored, status=status)
    res = _put(_real_player(app), draft_id, _sheet(**held))
    assert res.status_code == 422 and _code(res) == 'loresheet_banned', res.get_json()
    assert _stored(app, draft_id) == stored


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_players_save_may_take_a_catalogue_banned_dot_off(app, real_loresheets, status):
    draft_id = _draft(app, _sheet(**SHEET_BANNED), status=status)
    assert _put(_real_player(app), draft_id, _sheet()).status_code == 200
    assert _stored(app, draft_id) == _sheet()


def test_a_plain_drafts_autosave_is_not_held_to_it(app, real_loresheets):
    draft_id = _draft(app, _sheet())
    assert _put(_real_player(app), draft_id, _sheet(**SHEET_BANNED)).status_code == 200


# ── B: a banned dot reached by every route #567 matches a staff ban through ──
# Week of Nightmares dot 3 ("I Was There") is banned in the catalogue; dot 1 ("Oral History") is not.

def _mf(name, **extra):
    return {'name': name, 'level': 3, 'type': 'merit', 'summary': '', 'excludes': [], **extra}


def _grant(name, **extra):
    return {'name': name, 'type': 'merit', 'level': 3, **extra}


ROUTES = {
    'legacy-bare-merit': lambda n: {'merits': [_mf(n['legacy'])]},
    'qualified-merit': lambda n: {'merits': [_mf(n['qualified'])]},
    'tagged-merit': lambda n: {'merits': [_mf('whatever', loresheet_id='week-of-nightmares', loresheet_dot=3)]},
    'grant-qualified': lambda n: {'predator_type_grants': [_grant(n['qualified'])]},
    'grant-legacy': lambda n: {'predator_type_grants': [_grant(n['legacy'])]},
    'grant-by-id': lambda n: {'predator_type_grants': [_grant(n['qualified'], loresheet_id='week-of-nightmares')]},
    'grant-tagged-dot': lambda n: {'predator_type_grants': [_grant('x', loresheet_id='Week-Of-Nightmares', loresheet_dot=3)]},
    'grant-conflicting-id': lambda n: {'predator_type_grants': [_grant(n['legacy'], loresheet_id='high-clan')]},
    'grant-blank-id': lambda n: {'predator_type_grants': [_grant(n['qualified'], loresheet_id='')]},
}
NAMES = {'legacy': 'I Was There', 'qualified': 'The Week of Nightmares: I Was There'}
OPEN_NAMES = {'legacy': 'Oral History', 'qualified': 'The Week of Nightmares: Oral History'}


@pytest.mark.parametrize('route', ROUTES)
def test_submit_refuses_a_catalogue_banned_dot_by_every_route(app, real_loresheets, route):
    draft_id, res = _submit(app, _sheet(**ROUTES[route](NAMES)))
    assert res.status_code == 422 and _code(res) == 'loresheet_banned', res.get_json()
    assert _status(app, draft_id) == 'draft'


@pytest.mark.parametrize('route', ['legacy-bare-merit', 'qualified-merit', 'grant-qualified', 'grant-legacy'])
def test_submit_does_not_refuse_the_open_dot_by_the_same_routes(app, real_loresheets, route):
    _draft_id, res = _submit(app, _sheet(**ROUTES[route](OPEN_NAMES)))
    assert _code(res) != 'loresheet_banned', res.get_json()


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
@pytest.mark.parametrize('route', ROUTES)
def test_a_players_save_cannot_add_a_catalogue_banned_dot_by_any_route(app, real_loresheets, status, route):
    stored = _sheet()
    draft_id = _draft(app, stored, status=status)
    res = _put(_real_player(app), draft_id, _sheet(**ROUTES[route](NAMES)))
    assert res.status_code == 422 and _code(res) == 'loresheet_banned', res.get_json()
    assert _stored(app, draft_id) == stored


@pytest.mark.parametrize('route', ROUTES)
def test_the_review_page_warns_about_a_catalogue_banned_dot_by_any_route(app, real_loresheets, route):
    body = _review(app, _sheet(**ROUTES[route](NAMES)))
    assert 'loresheet-ban-violations' in body and 'banned on this server' in body


@pytest.mark.parametrize('route', ['legacy-bare-merit', 'grant-qualified', 'grant-legacy'])
def test_the_review_page_has_no_warning_for_the_open_dot(app, real_loresheets, route):
    assert 'loresheet-ban-violations' not in _review(app, _sheet(**ROUTES[route](OPEN_NAMES)))


# ── B: staff stay exempt, and see the warning ────────────────────────────────

def test_staff_may_save_and_approve_a_catalogue_banned_loresheet(app, real_loresheets):
    from tests.approve_helpers import approve_post
    draft_id = _draft(app, _sheet(), status='submitted')
    assert _put(_staff(app), draft_id, _sheet(**SHEET_BANNED)).status_code == 200
    res = approve_post(_staff(app), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code == 302 and _status(app, draft_id) == 'approved'


def test_the_review_page_warns_about_a_catalogue_banned_loresheet(app, real_loresheets):
    body = _review(app, _sheet(**SHEET_BANNED))
    assert 'loresheet-ban-violations' in body and 'Annabelle' in body and 'banned on this server' in body


# ── A: a sheet import in sheet_review ────────────────────────────────────────

_ROD = {'attributes': {'strength': 2},
        'merits': [{'name': 'Annabelle: Intern', 'rating': 1}, {'name': 'Linguistics', 'rating': 1}]}


from tests.test_ingrained_powers import _staff as _import_staff  # noqa: E402


def _import(rod):
    from tests.test_ingrained_powers import NAME, _app, _player, _seed
    imp_app = _app()
    _seed(imp_app)
    resp = _player(imp_app).post(f'/player/{NAME}/import-sheet', data={'sheet_json': json.dumps(rod)})
    assert resp.status_code in (200, 302)
    with imp_app.app_context():
        draft = CharacterDraft.query.filter_by(character_name=NAME, status='sheet_review').first()
        return imp_app, draft.id


def _import_page(app, draft_id):
    res = _import_staff(app).get(f'/cc-admin/sheet-imports/{draft_id}')
    assert res.status_code == 200
    return res.get_data(as_text=True)


def test_a_sheet_import_holding_a_loresheet_the_catalogue_bans_shows_the_red_warning(real_loresheets):
    imp_app, draft_id = _import(_ROD)
    page = _import_page(imp_app, draft_id)
    assert 'data-testid="loresheet-ban-violations"' in page and 'Annabelle' in page


def test_a_sheet_import_holding_a_staff_banned_loresheet_shows_the_red_warning(real_loresheets):
    imp_app, draft_id = _import({'attributes': {'strength': 2}, 'merits': [{'name': 'High Clan: Peacock', 'rating': 1}]})
    assert 'loresheet-ban-violations' not in _import_page(imp_app, draft_id)
    assert _ban(_import_staff(imp_app), 'high-clan', 'Closed').status_code in (200, 302)
    page = _import_page(imp_app, draft_id)
    assert 'data-testid="loresheet-ban-violations"' in page and 'Closed' in page


def test_an_imported_loresheet_is_found_by_the_ban_check_under_its_printed_name(real_loresheets):
    """#596: the export names a loresheet as printed. A rating of 4 is dots 1-4, so dot 3 (banned in
    the catalogue) is held, and the warning must fire as it does for the catalogue id."""
    imp_app, draft_id = _import({'attributes': {'strength': 2},
                                 'loresheets': [{'name': 'The Week of Nightmares', 'rating': 4}]})
    page = _import_page(imp_app, draft_id)
    assert 'data-testid="loresheet-ban-violations"' in page
    assert 'Week of Nightmares' in page
    with imp_app.app_context():
        stored = json.loads(db.session.get(CharacterDraft, draft_id).character_data)
    assert [(p['loresheet_id'], p['dot']) for p in stored['loresheet_purchases']] == \
        [('week-of-nightmares', n) for n in (1, 2, 3, 4)]
    # warning only: approval is never blocked by it
    from tests.approve_helpers import approve_post
    assert approve_post(_import_staff(imp_app), f'/cc-admin/sheet-imports/{draft_id}/approve').status_code == 302


def test_an_imported_rating_below_the_banned_dot_has_no_warning(real_loresheets):
    imp_app, draft_id = _import({'attributes': {'strength': 2},
                                 'loresheets': [{'name': 'The Week of Nightmares', 'rating': 2}]})
    assert 'loresheet-ban-violations' not in _import_page(imp_app, draft_id)


def test_a_sheet_import_with_no_banned_loresheet_has_no_warning(real_loresheets):
    imp_app, draft_id = _import({'attributes': {'strength': 2}, 'merits': [{'name': 'Linguistics', 'rating': 1}]})
    assert 'loresheet-ban-violations' not in _import_page(imp_app, draft_id)


def test_a_banned_loresheet_never_blocks_approving_an_import(real_loresheets):
    from tests.approve_helpers import approve_post
    imp_app, draft_id = _import(_ROD)
    assert 'loresheet-ban-violations' in _import_page(imp_app, draft_id)
    res = approve_post(_import_staff(imp_app), f'/cc-admin/sheet-imports/{draft_id}/approve')
    assert res.status_code == 302
    with imp_app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'
