"""The sect a player chooses at character creation (#483).

Submit refuses a missing or unrecognised sect (422 ``sect_missing`` /
``sect_invalid``); a non-staff save to a draft in review may not clear or corrupt
one (a real non-staff session: _player_client-style sessions count as staff); a
plain-draft save that skips that check is bound to the status it was loaded in;
approval saves the choice, and falls back to the clan map for a draft with none;
the review page flags Autarkis and a derived sect. The creator's own list is kept
equal to ``models.SECTS`` by test_the_creators_sect_list_is_the_rosters.
"""
import json
import os
import re

import pytest

from app import cc_sect
from app.db import CharacterDraft, DbAuditLog, DbCharacter, db
from app.models import SECTS
from tests.approve_helpers import approve_post
from tests.test_cc_draft_atomic_save import _flip_status_before_the_update
from tests.test_cc_draft_lifecycle import (
    _DEFAULT_DATA, _app, _player_client, _put, _real_player, _seed_draft, _staff_client,
)
from tests.test_cc_draft_review_page import _review_page
from tests.test_cc_draft_review_page import app as review_app  # noqa: F401  (pytest fixture)

NO_SECT = {k: v for k, v in _DEFAULT_DATA.items() if k != 'sect'}


def _submit(app, data, status='draft'):
    draft_id = _seed_draft(app, status=status, character_data=json.dumps(data))
    return _real_player(app).post(f'/api/cc/characters/{draft_id}/submit'), draft_id


def _status(app, draft_id):
    with app.app_context():
        return db.session.get(CharacterDraft, draft_id).status


def _stored(app, draft_id):
    with app.app_context():
        return json.loads(db.session.get(CharacterDraft, draft_id).character_data)


# ── The allowed set ──────────────────────────────────────────────────────────

def test_the_creators_sect_list_is_the_rosters():
    """apps/character-app/src/data/Sects.ts must offer exactly models.SECTS."""
    path = os.path.join(os.path.dirname(__file__), '..', '..', 'character-app', 'src', 'data', 'Sects.ts')
    with open(path, encoding='utf-8') as f:
        source = f.read()
    assert re.findall(r'value:\s*"([^"]+)"', source) == SECTS


# ── Submit ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('sect', SECTS)
def test_submit_accepts_every_sect_the_roster_knows(sect):
    app = _app()
    res, draft_id = _submit(app, {**_DEFAULT_DATA, 'sect': sect})
    assert res.status_code == 200
    assert _status(app, draft_id) == 'submitted'


@pytest.mark.parametrize('sect', [None, '', '   ', 7, ['Anarch']])
def test_submit_refuses_a_missing_sect(sect):
    app = _app()
    data = {**_DEFAULT_DATA, 'sect': sect} if sect is not None else NO_SECT
    res, draft_id = _submit(app, data)
    assert res.status_code == 422
    assert res.get_json()['code'] == 'sect_missing'
    assert _status(app, draft_id) == 'draft'


@pytest.mark.parametrize('sect', ['Sabbat', 'anarch', 'Camarilla; Anarch', 'Independent'])
def test_submit_refuses_a_sect_that_is_not_in_the_roster_list(sect):
    app = _app()
    res, draft_id = _submit(app, {**_DEFAULT_DATA, 'sect': sect})
    assert res.status_code == 422
    assert res.get_json()['code'] == 'sect_invalid'
    assert _status(app, draft_id) == 'draft'


def test_a_staff_member_submitting_their_own_character_is_held_to_it():
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(NO_SECT))
    res = _player_client(app).post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 422
    assert res.get_json()['code'] == 'sect_missing'


def test_a_mortal_is_not_asked_for_a_sect():
    app = _app()
    res, _ = _submit(app, {'age_category': 'mortal', 'cc_xp_budget': 0})
    assert res.status_code == 200


def test_autarkis_is_not_blocked_at_submit():
    app = _app()
    res, _ = _submit(app, {**_DEFAULT_DATA, 'sect': 'Autarkis'})
    assert res.status_code == 200


def test_a_revision_requested_draft_must_have_one_to_resubmit():
    app = _app()
    res, draft_id = _submit(app, NO_SECT, status='revision_requested')
    assert res.status_code == 422
    assert res.get_json()['code'] == 'sect_missing'
    assert _status(app, draft_id) == 'revision_requested'


# ── PUT guard ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
@pytest.mark.parametrize('bad, code', [(None, 'sect_missing'), ('Sabbat', 'sect_invalid')])
def test_a_player_cannot_clear_or_corrupt_the_sect_of_a_draft_in_review(status, bad, code):
    app = _app()
    draft_id = _seed_draft(app, status=status, character_data=json.dumps(_DEFAULT_DATA))
    data = dict(NO_SECT)
    if bad:
        data['sect'] = bad
    res = _put(_real_player(app), draft_id, data)
    assert res.status_code == 422
    assert res.get_json()['code'] == code
    assert _stored(app, draft_id) == _DEFAULT_DATA


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_player_can_change_the_sect_of_a_draft_in_review_to_another_allowed_one(status):
    app = _app()
    draft_id = _seed_draft(app, status=status, character_data=json.dumps(_DEFAULT_DATA))
    res = _put(_real_player(app), draft_id, {**_DEFAULT_DATA, 'sect': 'Anarch'})
    assert res.status_code == 200
    assert _stored(app, draft_id)['sect'] == 'Anarch'


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_draft_in_review_with_no_sect_is_not_locked_out_of_saving(status):
    """Submitted before the creator asked: the player can still edit it, and the
    refusal waits for a resubmit; approval falls back to the clan."""
    app = _app()
    draft_id = _seed_draft(app, status=status, character_data=json.dumps(NO_SECT))
    res = _put(_real_player(app), draft_id, {**NO_SECT, 'clan': 'Nosferatu'})
    assert res.status_code == 200
    assert _stored(app, draft_id)['clan'] == 'Nosferatu'
    res = _put(_real_player(app), draft_id, {**NO_SECT, 'sect': 'Sabbat'})
    assert res.status_code == 422
    assert res.get_json()['code'] == 'sect_invalid'


def test_staff_saves_are_exempt():
    app = _app()
    draft_id = _seed_draft(app, status='submitted', character_data=json.dumps(_DEFAULT_DATA))
    res = _put(_staff_client(app), draft_id, dict(NO_SECT))
    assert res.status_code == 200
    assert 'sect' not in _stored(app, draft_id)


def test_a_plain_draft_autosave_with_no_sect_still_lands():
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(NO_SECT))
    res = _put(_real_player(app), draft_id, {**NO_SECT, 'clan': 'Ventrue'})
    assert res.status_code == 200
    assert _stored(app, draft_id)['clan'] == 'Ventrue'


def test_a_save_with_no_sect_is_bound_to_the_status_it_was_checked_against():
    """A plain-draft autosave skips the sect check. If a submit lands before the
    write, that sheet must not end up submitted without one, so it conflicts."""
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(_DEFAULT_DATA))
    before = _stored(app, draft_id)
    fired, remove = _flip_status_before_the_update(app, draft_id)
    try:
        res = _put(_real_player(app), draft_id, NO_SECT)
    finally:
        remove()
    assert fired
    assert res.status_code == 409
    assert res.get_json()['code'] == 'draft_status_conflict'
    assert _stored(app, draft_id) == before


def test_a_save_with_a_sect_is_not_bound_and_still_lands_in_the_same_race():
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(_DEFAULT_DATA))
    fired, remove = _flip_status_before_the_update(app, draft_id)
    try:
        res = _put(_real_player(app), draft_id, {**_DEFAULT_DATA, 'clan': 'Ventrue'})
    finally:
        remove()
    assert fired
    assert res.status_code == 200
    assert _stored(app, draft_id)['clan'] == 'Ventrue'


def test_a_name_only_save_is_not_bound():
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(NO_SECT))
    fired, remove = _flip_status_before_the_update(app, draft_id)
    try:
        res = _real_player(app).put(f'/api/cc/characters/{draft_id}', json={'character_name': 'Renamed'})
    finally:
        remove()
    assert fired
    assert res.status_code == 200


# ── A round trip through Mortal must not launder a missing sect ──────────────

def _through_the_routes(app, data, status='submitted'):
    """A draft made, submitted and (for revision_requested) sent back by the real routes."""
    player = _real_player(app)
    res = player.post('/api/cc/characters', json={'character_name': 'Fiona Vale', 'character_data': data})
    assert res.status_code == 201
    draft_id = res.get_json()['id']
    if status != 'draft':
        assert player.post(f'/api/cc/characters/{draft_id}/submit').status_code == 200
    if status == 'revision_requested':
        res = _staff_client(app).post(f'/cc-admin/drafts/{draft_id}/request-revision',
                                      data={'revision_notes': 'again'})
        assert res.status_code in (200, 302)
    assert _status(app, draft_id) == status
    return draft_id, player


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_round_trip_through_mortal_cannot_clear_a_submitted_sect(status):
    app = _app()
    draft_id, player = _through_the_routes(app, _DEFAULT_DATA, status)
    mortal = {**NO_SECT, 'age_category': 'mortal'}
    assert _put(player, draft_id, mortal).status_code == 200
    back = {**NO_SECT, 'age_category': 'neonate'}
    res = _put(player, draft_id, back)
    assert res.status_code == 422
    assert res.get_json()['code'] == 'sect_missing'
    assert _stored(app, draft_id)['age_category'] == 'mortal'
    # With a sect the same move is fine.
    assert _put(player, draft_id, {**back, 'sect': 'Anarch'}).status_code == 200
    assert _stored(app, draft_id)['sect'] == 'Anarch'


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
@pytest.mark.parametrize('age', ['neonate', 'fledgling', 'ghoul', 'ancilla'])
def test_a_stored_mortal_that_never_had_a_sect_must_pick_one_to_stop_being_mortal(status, age):
    app = _app()
    draft_id, player = _through_the_routes(app, {'age_category': 'mortal', 'cc_xp_budget': 0}, status)
    res = _put(player, draft_id, {**NO_SECT, 'age_category': age})
    assert res.status_code == 422
    assert res.get_json()['code'] == 'sect_missing'
    assert _stored(app, draft_id)['age_category'] == 'mortal'
    assert _put(player, draft_id, {**NO_SECT, 'age_category': age, 'sect': 'Hecata'}).status_code == 200


def test_a_stored_mortal_may_still_edit_as_a_mortal():
    app = _app()
    draft_id, player = _through_the_routes(app, {'age_category': 'mortal', 'cc_xp_budget': 0})
    assert _put(player, draft_id, {'age_category': 'mortal', 'cc_xp_budget': 0, 'sire': 'x'}).status_code == 200


def test_a_legacy_draft_that_goes_through_mortal_must_pick_a_sect_coming_back():
    app = _app()
    draft_id = _seed_draft(app, status='submitted', character_data=json.dumps(NO_SECT))
    player = _real_player(app)
    assert _put(player, draft_id, {**NO_SECT, 'age_category': 'mortal'}).status_code == 200
    res = _put(player, draft_id, NO_SECT)
    assert res.status_code == 422
    assert res.get_json()['code'] == 'sect_missing'


def test_a_staff_save_may_still_round_trip():
    app = _app()
    draft_id, _ = _through_the_routes(app, _DEFAULT_DATA)
    staff = _staff_client(app)
    assert _put(staff, draft_id, {**NO_SECT, 'age_category': 'mortal'}).status_code == 200
    assert _put(staff, draft_id, NO_SECT).status_code == 200


# ── Odd shapes in fields the sect code reads ─────────────────────────────────

_ODD = [7, 0, 1.5, True, [], ['Brujah'], {}, {'a': 1}, None]


@pytest.mark.parametrize('odd', _ODD)
def test_a_non_string_clan_does_not_break_review_or_approval(odd, review_app):  # noqa: F811
    body = _review_page(review_app, {**_DEFAULT_DATA, 'clan': odd})
    assert 'data-testid="sect-value"' in body
    app = _app()
    assert _approve(app, {**_DEFAULT_DATA, 'clan': odd}) == 'Camarilla'
    with app.app_context():
        assert DbCharacter.query.filter_by(character_name='Fiona Vale').one().clan == ''


@pytest.mark.parametrize('odd', _ODD)
def test_a_non_string_sect_does_not_break_review(odd, review_app):  # noqa: F811
    body = _review_page(review_app, {**NO_SECT, 'sect': odd})
    assert 'data-testid="sect-value"' in body


@pytest.mark.parametrize('odd', _ODD)
def test_the_sect_rules_take_any_json_value_in_the_fields_they_read(odd):
    # cc_xp reads age_category itself and is not covered here; these are this module's reads.
    for data in ({**_DEFAULT_DATA, 'age_category': odd}, {**_DEFAULT_DATA, 'sect': odd}, {'clan': odd}):
        cc_sect.sect_submit_problem(data)
        cc_sect.sect_save_problem(data, data)
        cc_sect.resolve_sect(data, odd)
        cc_sect.review_note(data, odd)


@pytest.mark.parametrize('odd', _ODD)
def test_a_draft_with_an_odd_clan_can_be_sent_back(odd):
    app = _app()
    draft_id = _seed_draft(app, status='submitted', character_data=json.dumps({**_DEFAULT_DATA, 'clan': odd}))
    res = _staff_client(app).post(f'/cc-admin/drafts/{draft_id}/request-revision', data={'revision_notes': 'x'})
    assert res.status_code in (200, 302)
    assert _status(app, draft_id) == 'revision_requested'


def test_the_sheet_normalisers_take_any_json_value():
    from app.blueprints.cc_admin import normalize_cc_age_category, normalize_cc_clan
    for odd in _ODD:
        assert normalize_cc_clan(odd) == ''
        assert normalize_cc_age_category(odd) == 'Neonate'


# ── Approval ─────────────────────────────────────────────────────────────────

def _approve(app, data, name='Fiona Vale'):
    draft_id = _seed_draft(app, status='submitted', character_data=json.dumps(data), name=name)
    res = approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code in (200, 302)
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'
        return DbCharacter.query.filter_by(character_name=name).one().sect


@pytest.mark.parametrize('clan, sect', [
    # Each is a clan whose old clan->sect default said something else (or, for the
    # last three, a pairing nothing derived at all): the choice wins.
    ('Brujah', 'Camarilla'), ('Gangrel', 'Camarilla'), ('Nosferatu', 'Camarilla'),
    ('Lasombra', 'Anarch'), ('Ravnos', 'Anarch'), ('Salubri', 'Anarch'),
    ('Tzimisce', 'Anarch'), ('Hecata', 'Anarch'), ('Toreador', 'Autarkis'),
    ('Ventrue', 'NA'), ('Thin-blood', 'Hecata'),
])
def test_approval_saves_the_chosen_sect_not_the_one_the_clan_implies(clan, sect):
    app = _app()
    assert _approve(app, {**_DEFAULT_DATA, 'clan': clan, 'sect': sect}) == sect


def test_approval_falls_back_to_the_clan_for_a_draft_with_no_sect():
    app = _app()
    assert _approve(app, NO_SECT) == 'Camarilla'
    assert _approve(app, {**NO_SECT, 'clan': 'Brujah'}, name='Second One') == 'Anarch'


def test_approval_falls_back_to_the_clan_for_an_unrecognised_sect():
    app = _app()
    assert _approve(app, {**_DEFAULT_DATA, 'clan': 'Brujah', 'sect': 'Sabbat'}) == 'Anarch'


def test_a_mortal_is_filed_with_no_sect_even_if_the_draft_carries_one():
    app = _app()
    assert _approve(app, {'age_category': 'mortal', 'sect': 'Camarilla'}) == ''


def test_approval_audit_entry_says_which_sect_and_where_it_came_from():
    app = _app()
    _approve(app, {**_DEFAULT_DATA, 'sect': 'Autarkis'})
    _approve(app, NO_SECT, name='Legacy One')
    with app.app_context():
        details = [r.details for r in DbAuditLog.query.filter_by(action_type='cc_draft_approve')
                   .order_by(DbAuditLog.id)]
    assert 'sect Autarkis (chosen)' in details[0]
    assert 'sect Camarilla (derived)' in details[1]


def test_approval_does_not_overwrite_the_sect_of_a_linked_roster_character():
    app = _app()
    with app.app_context():
        row = DbCharacter(character_name='Fiona Vale', age_category='Neonate', clan='Toreador',
                          sect='Anarch', player_discord='111')
        db.session.add(row)
        db.session.commit()
    draft_id = _seed_draft(app, status='submitted',
                           character_data=json.dumps({**_DEFAULT_DATA, 'sect': 'Autarkis'}))
    approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    with app.app_context():
        assert DbCharacter.query.filter_by(character_name='Fiona Vale').one().sect == 'Anarch'


def test_a_sheet_import_approval_neither_needs_nor_changes_the_sect():
    app = _app()
    with app.app_context():
        row = DbCharacter(character_name='Fiona Vale', age_category='Neonate', clan='Toreador',
                          sect='Camarilla', player_discord='111')
        db.session.add(row)
        db.session.commit()
        row_id = row.id
    draft_id = _seed_draft(app, status='sheet_review', roster_character_id=row_id,
                           character_data=json.dumps(NO_SECT))
    res = approve_post(_staff_client(app), f'/cc-admin/sheet-imports/{draft_id}/approve')
    assert res.status_code in (200, 302)
    assert _status(app, draft_id) == 'approved'
    with app.app_context():
        assert db.session.get(DbCharacter, row_id).sect == 'Camarilla'


# ── Unit ─────────────────────────────────────────────────────────────────────

def test_resolve_sect_reports_where_the_value_came_from():
    assert cc_sect.resolve_sect({'sect': 'Hecata'}, 'Brujah') == ('Hecata', 'chosen')
    assert cc_sect.resolve_sect({}, 'Brujah') == ('Anarch', 'derived')
    assert cc_sect.resolve_sect({'sect': 'Nope'}, 'Brujah') == ('Anarch', 'derived')
    assert cc_sect.resolve_sect({}, 'Not A Clan') == ('', 'none')
    assert cc_sect.resolve_sect({'age_category': 'Mortal', 'sect': 'Anarch'}, 'Mortal') == ('', 'none')
    assert cc_sect.resolve_sect(None, 'Brujah') == ('Anarch', 'derived')


def test_every_fallback_sect_is_one_the_roster_knows():
    assert set(cc_sect.CLAN_SECT.values()) <= set(SECTS)


# ── Staff review page ────────────────────────────────────────────────────────

def test_review_page_shows_the_chosen_sect(review_app):  # noqa: F811
    body = _review_page(review_app, {**_DEFAULT_DATA, 'clan': 'Brujah', 'sect': 'Camarilla'})
    assert re.search(r'data-testid="sect-value">\s*Camarilla\s*<', body)
    assert 'data-testid="sect-derived"' not in body
    assert 'data-testid="sect-needs-approval"' not in body


def test_review_page_flags_autarkis_as_needing_staff_approval(review_app):  # noqa: F811
    body = _review_page(review_app, {**_DEFAULT_DATA, 'sect': 'Autarkis'})
    assert 'data-testid="sect-needs-approval"' in body
    assert 'Needs staff approval' in body
    assert 'needs staff approval</span>' in body


def test_review_page_flags_none_as_unaligned(review_app):  # noqa: F811
    body = _review_page(review_app, {**_DEFAULT_DATA, 'sect': 'NA'})
    assert 'data-testid="sect-unaligned"' in body
    assert 'Unaligned &mdash; check with staff' in body or 'Unaligned — check with staff' in body
    assert 'unaligned &mdash; check with staff</span>' in body or 'unaligned — check with staff</span>' in body
    # Autarkis keeps its own wording, and None does not borrow it.
    assert 'data-testid="sect-needs-approval"' not in body


def test_review_page_does_not_flag_none_once_decided_or_a_derived_none(review_app):  # noqa: F811
    assert 'data-testid="sect-unaligned"' not in _review_page(
        review_app, {**_DEFAULT_DATA, 'sect': 'NA'}, status='approved')
    assert 'data-testid="sect-unaligned"' not in _review_page(review_app, {**NO_SECT, 'clan': 'Not A Clan'})


def test_autarkis_is_not_called_unaligned(review_app):  # noqa: F811
    body = _review_page(review_app, {**_DEFAULT_DATA, 'sect': 'Autarkis'})
    assert 'data-testid="sect-unaligned"' not in body


def test_review_page_does_not_flag_autarkis_once_decided(review_app):  # noqa: F811
    body = _review_page(review_app, {**_DEFAULT_DATA, 'sect': 'Autarkis'}, status='approved')
    assert 'data-testid="sect-needs-approval"' not in body


def test_review_page_says_when_the_sect_is_derived_from_the_clan(review_app):  # noqa: F811
    body = _review_page(review_app, {**NO_SECT, 'clan': 'Brujah'})
    assert 'data-testid="sect-derived"' in body
    assert 'derived from the clan' in body
    assert 'derived from clan</span>' in body
    assert re.search(r'data-testid="sect-value">\s*Anarch\s*<', body)


def test_a_derived_autarkis_is_not_presented_as_a_choice(review_app):  # noqa: F811
    body = _review_page(review_app, {**NO_SECT, 'clan': 'Ravnos'})
    assert 'data-testid="sect-derived"' in body
    assert 'data-testid="sect-needs-approval"' not in body


def test_review_page_escapes_an_unrecognised_sect(review_app):  # noqa: F811
    body = _review_page(review_app, {**NO_SECT, 'sect': '<script>alert(1)</script>'})
    assert '<script>alert(1)</script>' not in body
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in body
    assert 'data-testid="sect-derived"' in body


def test_review_page_does_not_ask_about_a_mortals_sect(review_app):  # noqa: F811
    body = _review_page(review_app, {'age_category': 'mortal'})
    assert 'data-testid="sect-derived"' not in body
