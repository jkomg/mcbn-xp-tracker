# ruff: noqa: F811  (the merit-restriction `app` fixture is imported, then named as an argument)
"""Loresheet bans enforced on the server and audited (#540).

A ban is a ``loresheet`` row in cc_restrictions, set at /cc-admin/loresheets. These
cover the submit refusal, the refusal of a player's save to a draft in review (and
its binding to the status it was checked against), what staff may still do, that a
refusal writes nothing, and the audit rows. Modelled on test_cc_merit_restrictions.
The conftest stand-in catalogue lists loresheets ``a`` and ``b`` (five dots each).
"""

import json

import pytest

import app.blueprints.cc_admin as cc_admin_module
from app.cc_loresheet_bans import ban_problems
from app.db import CcRestriction, CharacterDraft, DbAuditLog, db
from tests.test_cc_draft_lifecycle import _real_player
from tests.test_cc_merit_restrictions import (  # noqa: F401  (app is a pytest fixture)
    _draft,
    _put,
    _review,
    _sheet,
    _staff,
    _status,
    _stored,
    _submit,
    app,
)

HELD_A = {'loresheet_purchases': [{'loresheet_id': 'a', 'dot': 2}]}
HELD_B = {'loresheet_purchases': [{'loresheet_id': 'b', 'dot': 1}]}


def _ban(client, ls_id='a', reason=''):
    return client.post(f'/cc-admin/loresheets/{ls_id}/ban', data={'reason': reason})


def _unban(client, ls_id='a'):
    return client.post(f'/cc-admin/loresheets/{ls_id}/unban')


def _audits(app):
    with app.app_context():
        return [(r.action_type, r.target_character, r.details, r.staff_user)
                for r in DbAuditLog.query.filter(DbAuditLog.action_type.like('cc\\_loresheet\\_restriction%', escape='\\'))
                                          .order_by(DbAuditLog.id)]


def _bans(app):
    with app.app_context():
        return [(r.component_id, r.reason) for r in CcRestriction.query.filter_by(component_type='loresheet')]


# ── Audit ────────────────────────────────────────────────────────────────────

def test_a_ban_is_audited_with_its_reason(app):
    assert _ban(_staff(app), 'a', 'House ruling').status_code == 302
    assert _bans(app) == [('a', 'House ruling')]
    assert _audits(app) == [('cc_loresheet_restriction_set', 'a', 'Loresheet banned; reason: House ruling', 'teststaff')]


def test_banning_again_is_audited_again(app):
    staff = _staff(app)
    _ban(staff, 'a', 'one')
    _ban(staff, 'a', 'two')
    assert _bans(app) == [('a', 'two')]
    assert [a[0] for a in _audits(app)] == ['cc_loresheet_restriction_set'] * 2


def test_an_unban_is_audited(app):
    staff = _staff(app)
    _ban(staff, 'a', 'why')
    _unban(staff, 'a')
    assert _bans(app) == []
    assert _audits(app)[-1] == ('cc_loresheet_restriction_removed', 'a', 'Loresheet ban lifted; reason was: why', 'teststaff')


def test_unbanning_what_is_not_banned_changes_and_logs_nothing(app):
    _unban(_staff(app), 'a')
    assert _bans(app) == [] and _audits(app) == []


# ── Submit ───────────────────────────────────────────────────────────────────

def test_submit_refuses_a_banned_loresheet_dot_with_its_code_and_reason(app):
    _ban(_staff(app), 'a', 'Not on this server')
    draft_id, res = _submit(app, _sheet(**HELD_A))
    body = res.get_json()
    assert res.status_code == 422 and body['code'] == 'loresheet_banned'
    assert 'Not on this server' in body['error'] and body['problems'] == ban_problems_for(app, HELD_A)
    assert _status(app, draft_id) == 'draft'


def ban_problems_for(app, extra):
    with app.app_context():
        return ban_problems(_sheet(**extra))


def test_submit_refuses_a_banned_freebies_dot_by_either_representation(app):
    _ban(_staff(app), 'a')
    named = _mf_dot('Stand-in a: Dot 2')
    tagged = {'name': 'anything', 'level': 2, 'type': 'merit', 'loresheet_id': 'a', 'loresheet_dot': 2}
    for merit in (named, tagged):
        draft_id, res = _submit(app, _sheet(merits=[merit]))
        assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned', merit
        assert _status(app, draft_id) == 'draft'


def _mf_dot(name):
    return {'name': name, 'level': 2, 'type': 'merit', 'summary': '', 'excludes': []}


def test_submit_allows_a_loresheet_that_is_not_banned(app):
    _ban(_staff(app), 'a')
    draft_id, res = _submit(app, _sheet(**HELD_B))
    assert res.status_code == 200 and _status(app, draft_id) == 'submitted'


def test_submit_allows_the_loresheet_once_it_is_unbanned(app):
    staff = _staff(app)
    _ban(staff, 'a')
    assert _submit(app, _sheet(**HELD_A))[1].status_code == 422
    _unban(staff, 'a')
    draft_id, res = _submit(app, _sheet(**HELD_A))
    assert res.status_code == 200 and _status(app, draft_id) == 'submitted'


def test_a_draft_holding_a_loresheet_banned_after_the_pick_cannot_submit(app):
    draft_id = _draft(app, _sheet(**HELD_A))  # picked while it was allowed
    _ban(_staff(app), 'a')
    res = _real_player(app).post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'
    assert _status(app, draft_id) == 'draft'


def test_the_ban_is_by_loresheet_not_by_dot_and_ignores_case_and_spacing(app):
    _ban(_staff(app), 'a')
    tampered = {'loresheet_purchases': [{'loresheet_id': ' A ', 'dot': 5}]}
    assert ban_problems_for(app, tampered)


def test_a_staff_member_submitting_their_own_character_is_held_to_the_ban(app):
    from tests.test_cc_merit_restrictions import _staff_owner
    _ban(_staff(app), 'a')
    draft_id, res = _submit(app, _sheet(**HELD_A), client=_staff_owner(app))
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'


def test_a_refused_submit_writes_nothing(app):
    _ban(_staff(app), 'a')
    sheet = _sheet(**HELD_A)
    draft_id, res = _submit(app, sheet)
    assert res.status_code == 422
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'draft' and draft.submitted_at is None
        assert json.loads(draft.character_data) == sheet
        assert DbAuditLog.query.filter(DbAuditLog.action_type.like('cc\\_draft%', escape='\\')).count() == 0


# ── A player's save to a draft in review ─────────────────────────────────────

@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_players_save_to_a_draft_in_review_cannot_add_a_banned_loresheet(app, status):
    _ban(_staff(app), 'a')
    stored = _sheet()
    draft_id = _draft(app, stored, status=status)
    res = _put(_real_player(app), draft_id, _sheet(**HELD_A))
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'
    assert res.get_json()['problems']
    assert _stored(app, draft_id) == stored  # nothing was written
    assert _status(app, draft_id) == status


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_players_save_to_a_draft_in_review_is_refused_while_a_banned_pick_is_held(app, status):
    draft_id = _draft(app, _sheet(**HELD_A), status=status)
    _ban(_staff(app), 'a')
    res = _put(_real_player(app), draft_id, _sheet(**HELD_A, merits=[_mf_dot('Plain Merit')]))
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'
    assert _stored(app, draft_id) == _sheet(**HELD_A)


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_players_save_may_take_the_banned_dot_off(app, status):
    draft_id = _draft(app, _sheet(**HELD_A), status=status)
    _ban(_staff(app), 'a')
    cleared = _sheet(**HELD_B)
    assert _put(_real_player(app), draft_id, cleared).status_code == 200
    assert _stored(app, draft_id) == cleared


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_save_to_a_draft_in_review_lands_once_the_loresheet_is_unbanned(app, status):
    staff = _staff(app)
    _ban(staff, 'a')
    draft_id = _draft(app, _sheet(), status=status)
    assert _put(_real_player(app), draft_id, _sheet(**HELD_A)).status_code == 422
    _unban(staff, 'a')
    assert _put(_real_player(app), draft_id, _sheet(**HELD_A)).status_code == 200
    assert _stored(app, draft_id) == _sheet(**HELD_A)


def test_a_plain_drafts_autosave_is_not_held_to_it(app):
    _ban(_staff(app), 'a')
    draft_id = _draft(app, _sheet(), status='draft')
    assert _put(_real_player(app), draft_id, _sheet(**HELD_A)).status_code == 200
    assert _stored(app, draft_id) == _sheet(**HELD_A)


def test_staff_may_save_what_players_may_not(app):
    _ban(_staff(app), 'a')
    draft_id = _draft(app, _sheet(), status='submitted')
    assert _put(_staff(app), draft_id, _sheet(**HELD_A)).status_code == 200
    assert _stored(app, draft_id) == _sheet(**HELD_A)


# ── Staff review ─────────────────────────────────────────────────────────────

def test_the_review_page_warns_about_a_banned_loresheet_and_never_blocks(app):
    draft_id = _draft(app, _sheet(**HELD_A), status='submitted')
    _ban(_staff(app), 'a', 'Closed')
    body = _staff(app).get(f'/cc-admin/drafts/{draft_id}').get_data(as_text=True)
    assert 'loresheet-ban-violations' in body and 'Closed' in body


def test_the_review_page_has_no_warning_for_an_allowed_loresheet(app):
    _ban(_staff(app), 'a')
    assert 'loresheet-ban-violations' not in _review(app, _sheet(**HELD_B))


def test_staff_approval_is_not_blocked_by_a_ban(app):
    from tests.approve_helpers import approve_post
    draft_id = _draft(app, _sheet(**HELD_A), status='submitted')
    _ban(_staff(app), 'a')
    res = approve_post(_staff(app), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code == 302 and _status(app, draft_id) == 'approved'


# ── The real catalogue (#540 repair): legacy names and oddly spelled ids ──────
# Needs the built catalogue (npm run catalog); REQUIRE_LORESHEET_CATALOG=1 makes a
# missing one a failure rather than a skip.

from tests.test_cc_merit_restrictions import real_loresheets  # noqa: E402,F401  (pytest fixture)

PEACOCK = {'name': 'Peacock', 'level': 1, 'type': 'merit', 'summary': '', 'excludes': []}
ODD_ID = {'loresheet_purchases': [{'loresheet_id': ' HIGH-CLAN ', 'dot': 1}]}


def test_a_legacy_bare_dot_name_is_held_by_its_loresheet(app, real_loresheets):
    """Older drafts saved "Peacock", not "High Clan: Peacock"; the catalogue's
    legacyMeritNames maps it to high-clan dot 1."""
    _ban(_staff(app), 'high-clan', 'Closed')
    with app.app_context():
        assert ban_problems(_sheet(merits=[PEACOCK]))
        assert not ban_problems(_sheet(merits=[{**PEACOCK, 'name': 'Beautiful'}]))


# The Eternal Arena's dot 1 is "Champion's Aura", once "Bloody Ancestry" (formerNames).
FORMER_NAME = {'name': 'The Eternal Arena: Bloody Ancestry', 'level': 1, 'type': 'merit', 'summary': '', 'excludes': []}


def test_a_dots_former_name_is_held_by_its_loresheet(app, real_loresheets):
    """A draft saved before a dot was renamed still names it by the old name."""
    _ban(_staff(app), 'the-eternal-arena', 'Closed')
    with app.app_context():
        assert ban_problems(_sheet(merits=[FORMER_NAME]))
        assert ban_problems(_sheet(merits=[{**FORMER_NAME, 'name': "The Eternal Arena: Champion's Aura"}]))
        assert not ban_problems(_sheet(merits=[{**FORMER_NAME, 'name': 'The Eternal Arena: Not A Dot'}]))
    draft_id, res = _submit(app, _sheet(merits=[FORMER_NAME]))
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'
    assert 'The Eternal Arena' in res.get_json()['error'] and 'Closed' in res.get_json()['error']
    assert _status(app, draft_id) == 'draft'


def test_a_former_name_of_a_loresheet_that_is_not_banned_is_not_a_ban(app, real_loresheets):
    _ban(_staff(app), 'high-clan')
    with app.app_context():
        assert ban_problems(_sheet(merits=[FORMER_NAME])) == []


def test_submit_refuses_a_banned_legacy_dot_name_and_writes_nothing(app, real_loresheets):
    _ban(_staff(app), 'high-clan', 'Closed')
    draft_id, res = _submit(app, _sheet(merits=[PEACOCK]))
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'
    assert 'High Clan' in res.get_json()['error'] and 'Closed' in res.get_json()['error']
    assert _status(app, draft_id) == 'draft'


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_players_save_cannot_add_a_banned_legacy_dot_name(app, real_loresheets, status):
    _ban(_staff(app), 'high-clan')
    stored = _sheet()
    draft_id = _draft(app, stored, status=status)
    res = _put(_real_player(app), draft_id, _sheet(merits=[PEACOCK]))
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'
    assert _stored(app, draft_id) == stored


def test_the_review_page_warns_about_a_banned_legacy_dot_name(app, real_loresheets):
    draft_id = _draft(app, _sheet(merits=[PEACOCK]), status='submitted')
    _ban(_staff(app), 'high-clan')
    body = _staff(app).get(f'/cc-admin/drafts/{draft_id}').get_data(as_text=True)
    assert 'loresheet-ban-violations' in body


def test_a_legacy_name_of_a_loresheet_that_is_not_banned_still_submits_the_ban_check(app, real_loresheets):
    _ban(_staff(app), 'a')
    with app.app_context():
        assert ban_problems(_sheet(merits=[PEACOCK])) == []


def test_an_oddly_spelled_banned_id_is_a_ban_not_a_catalogue_error(app, real_loresheets):
    _ban(_staff(app), 'high-clan')
    draft_id, res = _submit(app, _sheet(**ODD_ID))
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'
    assert _status(app, draft_id) == 'draft'


def test_an_oddly_spelled_id_of_an_unbanned_loresheet_still_meets_the_catalogue_check(app, real_loresheets):
    _ban(_staff(app), 'the-nictuku')
    draft_id, res = _submit(app, _sheet(**ODD_ID))
    assert res.status_code == 503 and res.get_json()['code'] == 'loresheet_catalog_unavailable'


def test_a_banned_id_is_refused_even_with_no_catalogue_to_read(app, monkeypatch):
    monkeypatch.setattr(cc_admin_module, '_CATALOG_JSON', '/nonexistent/loresheet-catalog.json')
    cc_admin_module._read_loresheet_catalog.cache_clear()
    _ban(_staff(app), 'a')
    draft_id, res = _submit(app, _sheet(**HELD_A))
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'


# ── Predator-type grants: the browser writes them and the server stores them as sent ──

PEACOCK_GRANT = {'loresheet_id': 'high-clan', 'name': 'High Clan: Peacock', 'type': 'merit', 'level': 1}
NAMED_GRANT = {'name': 'High Clan: Peacock', 'type': 'merit', 'level': 1}
LEGACY_GRANT = {'name': 'Peacock', 'type': 'merit', 'level': 1}


@pytest.mark.parametrize('grant', [PEACOCK_GRANT, NAMED_GRANT, LEGACY_GRANT, {**PEACOCK_GRANT, 'loresheet_id': ' HIGH-CLAN '}],
                         ids=['by-id', 'by-name', 'legacy-name', 'odd-id'])
def test_submit_refuses_a_banned_loresheet_dot_in_predator_type_grants(app, real_loresheets, grant):
    _ban(_staff(app), 'high-clan', 'Closed')
    draft_id, res = _submit(app, _sheet(predator_type_grants=[grant]))
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'
    assert _status(app, draft_id) == 'draft'


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_players_save_cannot_add_a_banned_dot_through_predator_type_grants(app, real_loresheets, status):
    _ban(_staff(app), 'high-clan')
    stored = _sheet()
    draft_id = _draft(app, stored, status=status)
    res = _put(_real_player(app), draft_id, _sheet(predator_type_grants=[PEACOCK_GRANT]))
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'
    assert _stored(app, draft_id) == stored


def test_the_review_page_warns_about_a_banned_dot_in_predator_type_grants(app, real_loresheets):
    draft_id = _draft(app, _sheet(predator_type_grants=[PEACOCK_GRANT]), status='submitted')
    _ban(_staff(app), 'high-clan')
    body = _staff(app).get(f'/cc-admin/drafts/{draft_id}').get_data(as_text=True)
    assert 'loresheet-ban-violations' in body


def test_predator_type_grants_of_an_unbanned_loresheet_or_a_plain_merit_are_not_flagged(app, real_loresheets):
    _ban(_staff(app), 'the-nictuku')
    grants = [PEACOCK_GRANT, {'name': 'Resources', 'type': 'background', 'level': 2}]
    with app.app_context():
        assert ban_problems(_sheet(predator_type_grants=grants)) == []


@pytest.mark.parametrize('grants', [
    'high-clan', {'loresheet_id': 'high-clan'}, [None, 5, 'x', ['high-clan'], {'loresheet_id': 7},
                                                  {'name': None}, {'loresheet_id': ['high-clan']}],
])
def test_malformed_predator_type_grants_do_not_crash_the_check(app, real_loresheets, grants):
    _ban(_staff(app), 'high-clan')
    with app.app_context():
        assert ban_problems(_sheet(predator_type_grants=grants)) == []


def test_a_forged_loresheet_grants_array_is_not_a_held_dot(app, real_loresheets):
    """loresheet_grants is stored but the server works the grants out from the dots held,
    so it is not scanned for bans."""
    _ban(_staff(app), 'high-clan')
    forged = [{'loresheet_id': 'high-clan', 'kind': 'merit', 'name': 'Peacock', 'level': 1}]
    with app.app_context():
        assert ban_problems(_sheet(loresheet_grants=forged)) == []


# ── A supplied id must not veto the name (grants and Freebies merits) ─────────

_CONFLICTS = {
    'empty-id': {'loresheet_id': '', 'name': 'High Clan: Peacock'},
    'other-valid-id': {'loresheet_id': 'the-nictuku', 'name': 'High Clan: Peacock'},
    'conflicting-id-legacy-name': {'loresheet_id': 'the-nictuku', 'name': 'Peacock'},
    'empty-id-legacy-name': {'loresheet_id': '', 'name': 'Peacock'},
}


def _conflict(case, **extra):
    return {'type': 'merit', 'level': 1, 'summary': '', 'excludes': [], **_CONFLICTS[case], **extra}


@pytest.mark.parametrize('where', ['predator_type_grants', 'merits'])
@pytest.mark.parametrize('case', list(_CONFLICTS))
def test_submit_refuses_a_banned_name_whatever_id_comes_with_it(app, real_loresheets, where, case):
    _ban(_staff(app), 'high-clan')
    draft_id, res = _submit(app, _sheet(**{where: [_conflict(case)]}))
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'
    assert _status(app, draft_id) == 'draft'


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
@pytest.mark.parametrize('where', ['predator_type_grants', 'merits'])
@pytest.mark.parametrize('case', list(_CONFLICTS))
def test_a_players_save_is_refused_for_a_banned_name_whatever_id_comes_with_it(app, real_loresheets, status, where, case):
    _ban(_staff(app), 'high-clan')
    stored = _sheet()
    draft_id = _draft(app, stored, status=status)
    res = _put(_real_player(app), draft_id, _sheet(**{where: [_conflict(case)]}))
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'
    assert _stored(app, draft_id) == stored


def test_a_conflicting_id_is_held_under_both_loresheets(app, real_loresheets):
    """The id's loresheet and the name's both count, so banning either refuses it."""
    _ban(_staff(app), 'the-nictuku')
    with app.app_context():
        assert ban_problems(_sheet(predator_type_grants=[_conflict('other-valid-id')]))


# ── A dot name two loresheets share: a valid id decides ───────────────────────
# The real catalogue has four (The Book of Nod: Collector, Noddist Master, Precis,
# Scholar) shared by book-of-nod and the-book-of-nod.

def _nod(ls_id, **extra):
    return {'loresheet_id': ls_id, 'loresheet_dot': 1, 'name': 'The Book of Nod: Precis',
            'level': 1, 'type': 'merit', 'summary': '', 'excludes': [], **extra}


@pytest.mark.parametrize('where', ['merits', 'predator_type_grants'])
def test_a_shared_name_with_a_valid_id_is_held_only_under_that_id(app, real_loresheets, where):
    _ban(_staff(app), 'book-of-nod')
    with app.app_context():
        assert ban_problems(_sheet(**{where: [_nod('the-book-of-nod')]})) == []
        assert ban_problems(_sheet(**{where: [_nod('book-of-nod')]}))


def test_submit_allows_the_unbanned_one_of_a_pair_sharing_a_dot_name(app, real_loresheets):
    _ban(_staff(app), 'book-of-nod')
    draft_id, res = _submit(app, _sheet(merits=[_nod('the-book-of-nod')]))
    assert res.status_code == 200, res.get_data(as_text=True)
    assert _status(app, draft_id) == 'submitted'


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_save_in_review_allows_the_unbanned_one_of_a_pair(app, real_loresheets, status):
    _ban(_staff(app), 'book-of-nod')
    draft_id = _draft(app, _sheet(), status=status)
    changed = _sheet(merits=[_nod('the-book-of-nod')])
    assert _put(_real_player(app), draft_id, changed).status_code == 200
    assert _stored(app, draft_id) == changed


def test_submit_refuses_the_banned_one_of_a_pair_sharing_a_dot_name(app, real_loresheets):
    _ban(_staff(app), 'the-book-of-nod')
    draft_id, res = _submit(app, _sheet(merits=[_nod('the-book-of-nod')]))
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_save_in_review_refuses_the_banned_one_of_a_pair(app, real_loresheets, status):
    _ban(_staff(app), 'the-book-of-nod')
    draft_id = _draft(app, _sheet(), status=status)
    res = _put(_real_player(app), draft_id, _sheet(merits=[_nod('the-book-of-nod')]))
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'


@pytest.mark.parametrize('banned', ['book-of-nod', 'the-book-of-nod'])
@pytest.mark.parametrize('blank', ['', None, 5, ' '], ids=['empty', 'none', 'int', 'space'])
def test_a_shared_name_with_no_usable_id_is_held_under_both(app, real_loresheets, banned, blank):
    _ban(_staff(app), banned)
    draft_id, res = _submit(app, _sheet(merits=[_nod(blank)]))
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'


@pytest.mark.parametrize('blank', [None, 5])
@pytest.mark.parametrize('where', ['merits', 'predator_type_grants'])
def test_a_non_string_id_does_not_hide_a_banned_name(app, real_loresheets, blank, where):
    _ban(_staff(app), 'high-clan')
    item = {'loresheet_id': blank, 'name': 'High Clan: Peacock', 'type': 'merit', 'level': 1}
    draft_id, res = _submit(app, _sheet(**{where: [item]}))
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'


def test_the_real_catalogue_shares_dot_names_only_between_the_two_book_of_nod_sheets(real_loresheets):
    from app.cc_loresheet_bans import _name_owners
    from app.cc_background_stories import _read_catalog
    shared = {n: sorted(o) for n, o in _name_owners(_read_catalog()[0]).items() if len(o) > 1}
    assert shared and all(v == ['book-of-nod', 'the-book-of-nod'] for v in shared.values()), shared
