"""The sheet changelog: what is recorded, who can read it, and that it only grows.

Through the real routes. The writes go through the staff and bot routes, and what is
asserted is what the player's changelog then says.
"""

import json
import time
from pathlib import Path

import pytest
from flask import session

import app.blueprints.cc_admin as cc_admin_module
from app import name_match
from app.changelog import CHANGELOG_ACTIONS, NOTE_MAX, PUBLIC_BLANK_NOTE, get_changelog, lock_sheet, lock_sheetless, stage_sheet_change
from app.db import CharacterDraft, DbAuditLog, DbCharacter, DbLedgerEntry, db
from app.db_service import DBService
from tests.sheet_editor_helpers import edit_sheet_post, editor_token
from tests.test_roster_blanks_view import app as roster_page_app  # noqa: F401  (pytest fixture)

OWNER, OTHER = '111', '222'
SHEET = {'skills': {'brawl': 2}, 'merits': [{'name': 'Haven', 'level': 1}], 'bloodPotency': 1}


@pytest.fixture
def app(roster_page_app):  # noqa: F811
    cc_admin_module.db_service = DBService()
    with roster_page_app.app_context():
        _seed('Éva', OWNER)
    return roster_page_app


def _seed(name, owner, sheet=SHEET, date_added='20200101 00:00:00'):
    char = DbCharacter(character_name=name, player_discord=owner, active=True, status='active',
                       clan='Brujah', date_added=date_added)
    db.session.add(char)
    db.session.flush()
    if sheet is not None:
        db.session.add(CharacterDraft(player_discord_id=owner, character_name=name, status='approved',
                                      roster_character_id=char.id, character_data=json.dumps(sheet)))
    db.session.commit()


def _staff(app):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess.update(authenticated=True, staff_user='Story Teller')
    return client


def _player(app, discord_id=OWNER):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['discord_id'] = discord_id
    return client


def _page(app, name='Éva', client=None):
    res = (client or _player(app)).get(f'/player/{name}/changelog?fragment=1')
    assert res.status_code == 200
    return res.get_data(as_text=True)


def _log(app, action, details, target='Éva', when='20260101 00:00:00', who='x'):
    with app.app_context():
        db.session.add(DbAuditLog(timestamp=when, staff_user=who, action_type=action,
                                  target_character=target, details=details))
        db.session.commit()


# ── Who can read it ──────────────────────────────────────────────────────────

def test_only_the_owner_and_staff_can_read_it(app):
    _log(app, 'approve_spend', 'Approved spend: Brawl')
    assert 'Approved spend: Brawl' in _page(app)
    assert 'Approved spend: Brawl' in _page(app, client=_staff(app))
    assert _player(app, OTHER).get('/player/Éva/changelog').status_code == 404
    assert app.test_client().get('/player/Éva/changelog').status_code == 302


def test_staff_only_audit_entries_are_not_shown(app):
    for action in ('bot_rumor_create', 'edit_character', 'bot_scene_request_create',
                   'player_link_character', 'some_future_action'):
        _log(app, action, f'secret-{action}')
    assert 'secret-' not in _page(app)
    assert 'secret-' not in _page(app, client=_staff(app))


def test_the_full_page_and_the_fragment_carry_the_same_entries(app):
    _log(app, 'deny_spend', 'Denied spend: Occult')
    full = _player(app).get('/player/Éva/changelog').get_data(as_text=True)
    assert '<html' in full and 'Denied spend: Occult' in full
    assert '<html' not in _page(app)


def test_an_old_private_blanking_note_is_left_out_and_a_new_one_shown(app):
    _log(app, 'staff_background_blank', 'Herd: blanked 1 dot(s), release night 9, note: secret')
    _log(app, 'staff_background_blank', f'Fame: blanked 1 dot(s), release night 9{PUBLIC_BLANK_NOTE}hello, note: all of it')
    page = _page(app)
    assert 'Herd: blanked 1 dot(s), release night 9' in page and 'secret' not in page
    assert 'hello, note: all of it' in page


def test_text_is_escaped(app):
    _staff(app).post('/roster/Éva/changelog/note', data={'note': '<script>alert(1)</script>'})
    assert '&lt;script&gt;alert(1)' in _page(app) and '<script>alert(1)' not in _page(app)


# ── What a staff edit records ────────────────────────────────────────────────

def test_a_staff_sheet_edit_lists_old_and_new_values(app):
    new = {'skills': {'brawl': 4, 'occult': 1}, 'merits': [], 'bloodPotency': 1}
    res = edit_sheet_post(_staff(app), 'Éva', {'sheet_json': json.dumps(new)})
    assert res.status_code == 302
    page = _page(app)
    for text in ('Skills › Brawl: 2 → 4', 'Skills › Occult: added 1',
                 'Merits: removed Haven (level 1)', 'by Story Teller'):
        assert text in page
    assert 'Blood potency' not in page
    with app.app_context():
        assert json.loads(CharacterDraft.query.one().character_data) == new
        assert DbAuditLog.query.filter_by(action_type='staff_sheet_edit').count() == 1


def test_a_save_without_changes_says_so(app):
    edit_sheet_post(_staff(app), 'Éva', {'sheet_json': json.dumps(SHEET)})
    assert 'Saved with nothing changed.' in _page(app)


def test_deleting_a_sheet_records_what_it_held(app):
    edit_sheet_post(_staff(app), 'Éva', {'action': 'delete'})
    page = _page(app)
    assert 'Sheet deleted by staff' in page and 'Skills › Brawl: removed (was 2)' in page


def test_a_status_change_is_listed(app):
    _staff(app).post('/roster/Éva/set-status', data={'status': 'retired'})
    assert 'Set status to retired' in _page(app)


def test_an_edit_of_a_sheet_replaced_meanwhile_saves_nothing(app, monkeypatch):
    def replaced_first(draft):
        db.session.execute(db.update(CharacterDraft).values(status='superseded'))
        db.session.commit()
        return lock_sheet(draft)
    monkeypatch.setattr('app.blueprints.roster.lock_sheet', replaced_first)
    edit_sheet_post(_staff(app), 'Éva', {'sheet_json': '{}'})
    with app.app_context():
        assert json.loads(CharacterDraft.query.one().character_data) == SHEET
    assert 'Nothing has been recorded' in _page(app)


@pytest.mark.parametrize('action', ['save', 'delete'])
def test_an_editor_opened_before_a_newer_change_is_refused(app, action):
    staff = _staff(app)
    token = editor_token(staff, 'Éva')
    newer = {**SHEET, 'skills': {'brawl': 3}}
    edit_sheet_post(staff, 'Éva', {'sheet_json': json.dumps(newer)})
    for posted in ({'loaded_sheet': token}, {}):    # stale, and a form that sends none
        res = staff.post('/roster/Éva/edit-sheet', data={
            'action': action, 'sheet_json': json.dumps(SHEET), **posted}, follow_redirects=True)
        assert 'Nothing was saved' in res.get_data(as_text=True)
    with app.app_context():
        assert json.loads(CharacterDraft.query.one().character_data) == newer
        assert DbAuditLog.query.count() == 1


def test_a_refused_save_shows_what_was_typed_and_offers_no_save(app):
    staff = _staff(app)
    token = editor_token(staff, 'Éva')
    edit_sheet_post(staff, 'Éva', {'sheet_json': '{"humanity": 7}'})
    page = staff.post('/roster/Éva/edit-sheet', data={
        'loaded_sheet': token, 'sheet_json': '{"desire": "typed words"}'}).get_data(as_text=True)
    assert 'typed words' in page and 'data-testid="stale-editor"' in page
    assert 'Save Sheet' not in page and token not in page and 'No living sheet exists' not in page


def test_a_sheet_created_by_someone_else_meanwhile_is_not_doubled(app, monkeypatch):
    with app.app_context():
        _seed('Nadia', OTHER, sheet=None)

    def created_first(character_id):
        db.session.add(CharacterDraft(player_discord_id=OTHER, character_name='Nadia', status='approved',
                                      roster_character_id=character_id, character_data=json.dumps(SHEET)))
        db.session.commit()
        return lock_sheetless(character_id)
    monkeypatch.setattr('app.blueprints.roster.lock_sheetless', created_first)
    page = edit_sheet_post(_staff(app), 'Nadia', {'sheet_json': '{"humanity": 1}'}).get_data(as_text=True)
    assert 'Nothing was saved' in page
    with app.app_context():
        assert json.loads(CharacterDraft.query.filter_by(character_name='Nadia').one().character_data) == SHEET


def test_a_specialty_is_added_to_the_sheet_as_it_is_under_the_lock(app, monkeypatch):
    def changed_first(draft):
        db.session.execute(db.update(CharacterDraft).values(
            character_data=json.dumps({**SHEET, 'humanity': 5})))
        db.session.commit()
        return lock_sheet(draft)
    monkeypatch.setattr('app.blueprints.roster.lock_sheet', changed_first)
    _staff(app).post('/roster/Éva/skill-specialty', data={'action': 'add', 'skill': 'Brawl', 'specialty': 'Bite'})
    with app.app_context():
        data = json.loads(CharacterDraft.query.one().character_data)
    assert data['humanity'] == 5 and data['skill_specialties'] == {'brawl': ['Bite']}


def test_an_editor_opened_on_a_replaced_or_deleted_sheet_is_refused(app):
    staff = _staff(app)
    token = editor_token(staff, 'Éva')
    with app.app_context():     # a new import with the very same contents
        old = CharacterDraft.query.one()
        old.status = 'superseded'
        db.session.add(CharacterDraft(
            player_discord_id=OWNER, character_name='Éva', status='approved',
            roster_character_id=old.roster_character_id, character_data=old.character_data))
        db.session.commit()
    stale = {'loaded_sheet': token, 'sheet_json': '{}'}
    staff.post('/roster/Éva/edit-sheet', data=stale)
    edit_sheet_post(staff, 'Éva', {'action': 'delete'})
    staff.post('/roster/Éva/edit-sheet', data=stale)    # must not bring it back either
    with app.app_context():
        assert CharacterDraft.query.filter_by(status='approved').count() == 0
        assert [r.action_type for r in DbAuditLog.query] == ['staff_sheet_delete']


def test_a_refused_save_keeps_the_version_the_editor_was_opened_on(app):
    staff = _staff(app)
    token = editor_token(staff, 'Éva')
    field = f'name="loaded_sheet" value="{token}"'
    page = staff.get('/roster/Éva/edit-sheet').get_data(as_text=True)
    assert page.count(field) == 2       # the save form and the delete form
    edit_sheet_post(staff, 'Éva', {'sheet_json': '{"humanity": 7}'})
    for text in ('', '{broken', json.dumps('\ud800')):
        page = staff.post('/roster/Éva/edit-sheet', data={'sheet_json': text, 'loaded_sheet': token})
        assert field in page.get_data(as_text=True)


def test_staff_can_create_a_sheet_for_a_character_who_has_none(app):
    with app.app_context():
        _seed('Nadia', OTHER, sheet=None)
        _seed('Unlinked', '', sheet=None)
    for name in ('Nadia', 'Unlinked'):
        edit_sheet_post(_staff(app), name, {'sheet_json': json.dumps(SHEET)})
        assert 'Skills › Brawl: added 2' in _page(app, name, _staff(app))
    with app.app_context():
        assert CharacterDraft.query.filter_by(character_name='Nadia').one().player_discord_id == OTHER


def test_a_change_landing_just_before_the_lock_is_not_overwritten(app, monkeypatch):
    def changed_first(draft):
        db.session.execute(db.update(CharacterDraft).values(
            character_data=json.dumps({**SHEET, 'skills': {'brawl': 3}})))
        db.session.commit()
        return lock_sheet(draft)
    monkeypatch.setattr('app.blueprints.roster.lock_sheet', changed_first)
    edit_sheet_post(_staff(app), 'Éva', {'sheet_json': json.dumps(SHEET)})
    with app.app_context():
        assert json.loads(CharacterDraft.query.one().character_data)['skills'] == {'brawl': 3}
    assert 'Nothing has been recorded' in _page(app)


def test_a_failed_save_leaves_neither_sheet_nor_entry(app, monkeypatch):
    def fail(*_a):
        raise RuntimeError('boom')
    monkeypatch.setattr('app.blueprints.roster.describe_sheet_change', fail)
    with pytest.raises(RuntimeError):
        edit_sheet_post(_staff(app), 'Éva', {'sheet_json': '{}'})
    with app.app_context():
        db.session.rollback()
        assert json.loads(CharacterDraft.query.one().character_data) == SHEET
        assert DbAuditLog.query.count() == 0


def test_deleting_the_approved_draft_is_in_the_changelog(app):
    with app.app_context():
        draft_id = CharacterDraft.query.one().id
    # The page fixture stubs the cc_admin blueprint, so the view is called directly.
    with app.test_request_context('/', method='POST'):
        session.update(authenticated=True, staff_user='Story Teller')
        cc_admin_module.draft_delete(draft_id)
    assert 'Skills › Brawl: removed (was 2)' in _page(app)


def test_an_unreadable_old_sheet_is_reported(app):
    with app.app_context():
        CharacterDraft.query.one().character_data = '{broken'
        db.session.commit()
    edit_sheet_post(_staff(app), 'Éva', {'sheet_json': '{"humanity": 7}'})
    assert 'could not be read' in _page(app)


def test_roster_edit_shows_visible_fields_and_not_staff_ones(app):
    _staff(app).post('/roster/Éva/edit', data={
        'player_discord': OWNER, 'clan': 'Gangrel', 'notes': 'suspected cheater',
        'enemy': 'The Prince', 'creation_xp': '15'})
    page = _page(app)
    assert 'Clan: &#34;Brujah&#34; → &#34;Gangrel&#34;' in page and 'Creation XP: 0 → 15' in page
    for hidden in ('cheater', 'Prince', 'notes', 'enemy'):
        assert hidden not in page


def test_a_roster_edit_of_staff_fields_only_leaves_no_entry(app):
    _staff(app).post('/roster/Éva/edit', data={'player_discord': OWNER, 'clan': 'Brujah', 'notes': 'x'})
    assert 'Nothing has been recorded' in _page(app)


def test_a_bot_edit_is_recorded_with_values(app):
    res = app.test_client().patch(
        '/api/roster/character/Éva', json={'clan': 'Gangrel', 'requesterDiscordName': 'bot-st'},
        headers={'Authorization': 'Bearer write-token', 'X-Request-Timestamp': str(int(time.time())),
                 'X-Request-Nonce': 'changelog-1'})
    assert res.status_code == 200, res.get_data(as_text=True)
    page = _page(app)
    assert 'Gangrel' in page and 'by bot-st' in page


@pytest.mark.parametrize('awarded, spent, text', [
    (9, 0, '+9/-0 XP'), (-5, 0, '-5/-0 XP'), (0, 4, '+0/-4 XP'), (0, -4, '+0/+4 XP')])
def test_ledger_amounts_keep_their_sign(app, awarded, spent, text):
    staff = _staff(app)
    staff.post('/roster/Éva/ledger/add', data={'date': '2026-01-01', 'awarded': awarded, 'spent': spent, 'reason': 'r'})
    with app.app_context():
        entry_id = DbLedgerEntry.query.one().id
    staff.post(f'/roster/Éva/ledger/{entry_id}/delete')
    page = _page(app)
    assert f'Ledger: {text} on' in page and f'row {entry_id}: {text} on' in page


def test_forms_whose_notes_the_player_can_read_say_so():
    root = Path(__file__).parents[1] / 'app' / 'templates'
    for template, count in {'spends/pending.html': 2, 'spends/review.html': 2, 'spends/history.html': 1,
                            'claims/review.html': 1, 'claims/pending.html': 1, 'roster/blanks.html': 1}.items():
        assert (root / template).read_text().count('the player can read it in the changelog') == count, template


def test_a_deleted_ledger_entry_says_what_it_was(app):
    with app.app_context():
        db.session.add(DbLedgerEntry(character_name='Éva', date='20260101', awarded=9, spent=0, reason='Prize'))
        _seed('Other', OTHER)
        db.session.add(DbLedgerEntry(character_name='Other', date='20260101', awarded=1, spent=0, reason='No'))
        db.session.commit()
        mine, others = [e.id for e in DbLedgerEntry.query.order_by(DbLedgerEntry.id)]
    staff = _staff(app)
    staff.post(f'/roster/Éva/ledger/{mine}/delete')
    staff.post(f'/roster/Éva/ledger/{others}/delete')
    assert '+9/-0 XP on 20260101: Prize' in _page(app)
    with app.app_context():
        assert [e.id for e in DbLedgerEntry.query] == [others]


# ── Notes ────────────────────────────────────────────────────────────────────

def test_a_storyteller_note_is_shown_to_the_player(app):
    res = _staff(app).post('/roster/Éva/changelog/note', data={'note': ' =1+1\r\nsecond line '})
    assert res.status_code == 302 and res.location.endswith('#changelog')
    page = _page(app)
    assert '=1+1\nsecond line' in page and 'Storyteller note' in page
    with app.app_context():
        assert DbAuditLog.query.one().details.startswith('Note: ')  # never a formula in the mirror


def test_a_hidden_note_shows_its_text_to_staff_only(app):
    _staff(app).post('/roster/Éva/changelog/note', data={'note': 'the Prince knows', 'hidden': '1'})
    for path in ('/player/Éva/changelog?fragment=1', '/player/Éva/changelog'):
        player = _player(app).get(path).get_data(as_text=True)
        assert 'Prince' not in player
        assert '(This note is hidden from player&#39;s view)' in player and 'by Story Teller' in player
        assert '(hidden from player) the Prince knows' in _staff(app).get(path).get_data(as_text=True)
    # No other page the player opens carries it.
    for path in ('/player/Éva', '/player/Éva/sheet', '/player/Éva/export.csv'):
        assert 'Prince' not in _player(app).get(path).get_data(as_text=True)


def test_staff_previewing_as_the_player_see_what_the_player_sees(app):
    staff = _staff(app)
    staff.post('/roster/Éva/changelog/note', data={'note': 'the Prince knows', 'hidden': '1'})
    with staff.session_transaction() as sess:
        sess['view_as'] = {'discord_id': OWNER, 'display_name': 'owner'}
    assert 'Prince' not in _page(app, client=staff)


@pytest.mark.parametrize('note', ['', '   ', 'x' * (NOTE_MAX + 1)])
def test_an_empty_or_too_long_note_is_refused(app, note):
    _staff(app).post('/roster/Éva/changelog/note', data={'note': note})
    with app.app_context():
        assert DbAuditLog.query.count() == 0


def test_a_player_cannot_add_a_note(app):
    _player(app).post('/roster/Éva/changelog/note', data={'note': 'mine'})
    with app.app_context():
        assert DbAuditLog.query.count() == 0


def test_no_route_edits_or_deletes_a_changelog_entry(app):
    rules = [r for r in app.url_map.iter_rules() if 'changelog' in r.rule]
    assert {(r.rule, tuple(sorted(r.methods - {'HEAD', 'OPTIONS'}))) for r in rules} == {
        ('/player/<name>/changelog', ('GET',)), ('/roster/<name>/changelog/note', ('POST',))}


# ── Names ────────────────────────────────────────────────────────────────────

def test_the_changelog_follows_a_rename(app):
    for action in CHANGELOG_ACTIONS:
        _log(app, action, f'entry-{action}.')
    with app.app_context():
        DBService().rename_character('Éva', 'Nadia')
    page = _page(app, 'Nadia', _staff(app))  # staff, who also get a hidden note's text
    for action in CHANGELOG_ACTIONS:
        assert f'entry-{action}.' in page


def test_a_new_character_does_not_inherit_a_namesakes_changelog(app):
    _log(app, 'approve_spend', 'old spend', target='Zed')
    with app.app_context():
        _seed('Zed', OWNER, date_added='20260601 10:00:00')
    page = _page(app, 'Zed')
    assert 'old spend' not in page and 'belong to an earlier character' in page

    # The same day: only the deletion tells the two apart.
    _log(app, 'approve_spend', 'same day', target='Zed', when='20260601 08:00:00')
    _log(app, 'delete_character', 'gone', target='Zed', when='20260601 09:00:00')
    _log(app, 'approve_spend', 'new spend', target='Zed', when='20260601 11:00:00')
    page = _page(app, 'Zed')
    assert 'same day' not in page and 'new spend' in page


def test_a_name_reused_the_same_day_without_a_deletion_entry(app):
    # The go-live roster clear and a draft deleted with its character log no 'delete_character'.
    _log(app, 'approve_spend', 'old owner', target='Zed', when='20260601 08:00:00')
    _log(app, 'approve_spend', 'new owner', target='Zed', when='20260601 11:00:00')
    with app.app_context():
        _seed('Zed', OTHER, date_added='20260601 10:00:00')
    page = _page(app, 'Zed', _player(app, OTHER))
    assert 'old owner' not in page and 'new owner' in page


def test_a_character_without_a_date_added_shows_everything(app):
    with app.app_context():
        _seed('Old', OWNER, date_added='')
    _log(app, 'approve_spend', 'ancient', target='Old', when='')
    assert 'ancient' in _page(app, 'Old')


# ── Long entries ─────────────────────────────────────────────────────────────

def test_a_long_change_list_is_split_and_never_cut(app):
    changes = [f'Skill {i}: ' + 'x' * 200 for i in range(200)]
    with app.app_context():
        stage_sheet_change('st', 'staff_sheet_edit', 'Éva', 'Edited', changes)
        db.session.commit()
        rows = DbAuditLog.query.all()
        assert len(rows) > 1 and all(len(r.details) < 9000 for r in rows)
        entries, _hidden = get_changelog(name_match.find_character('Éva'))
        assert [c for e in entries for c in e['changes']] == changes


# ── The pages that carry the panel ───────────────────────────────────────────

def test_both_sides_get_the_panel_and_only_staff_the_note_form(app):
    staff_page = _staff(app).get('/roster/Éva').get_data(as_text=True)
    assert 'id="changelog"' in staff_page and 'name="note"' in staff_page
    assert "Visible to this character's player and to all storytellers" in staff_page
    for path in ('/player/Éva', '/player/Éva/sheet'):
        page = _player(app).get(path).get_data(as_text=True)
        assert 'id="changelog"' in page and 'changelog/note' not in page
