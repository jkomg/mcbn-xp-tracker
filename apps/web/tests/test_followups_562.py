"""Follow-ups from #560 (#562): remaining bot text routes, non-object JSON bodies."""
import itertools
import json
import time

import pytest

from app.db import (
    AppLogEntry, AppSetting, Coterie, DbAuditLog, DbBoon, DbCharacter, DiscordDisplayName,
    DiscordMemberEvent, DiscordPostCount,
    RetirementAutomationJob, Rumor, SceneRequest, WikiPage, WikiSyncEvent, db,
)
from tests.test_plot_scenes_api import ROLE_A, STAFF, app_ctx  # noqa: F401

_BAD = 'bad\ud800'
_PLAYER = '111111111111111111'
_OTHER = '222222222222222222'

# The replay cache is process-wide: this file's nonces never collide with other files'.
_nonce = itertools.count(1)


def _headers():
    return {
        'Authorization': 'Bearer write-token',
        'X-Request-Timestamp': str(int(time.time())),
        'X-Request-Nonce': f'followups-562-{next(_nonce)}',
    }


def _send(client, url, body, method='post'):
    data = body if isinstance(body, str) else json.dumps(body)
    return getattr(client, method)(url, headers=_headers(), data=data, content_type='application/json')


def _refused(res):
    assert res.status_code == 400, res.get_data(as_text=True)
    assert res.get_json()['code'] == 'unencodable_text'


def _seed_scene_request():
    db.session.add(DbCharacter(character_name='Alice', player_discord=_PLAYER, active=True))
    db.session.flush()
    alice = DbCharacter.query.filter_by(character_name='Alice').one()
    req = SceneRequest(requester_character_id=alice.id, spc_name='Prince', status='pending')
    db.session.add(req)
    db.session.commit()
    return req.id


def _seed_rumor(status='pending'):
    rumor = Rumor(discovery='Kindred', rumor_text='t', roll='r', kind='permanent',
                  requester_discord_id=_PLAYER, requester_character_name='Alice', status=status)
    db.session.add(rumor)
    db.session.commit()
    return rumor.id


def _seed_retirement_job():
    db.session.add(DbCharacter(character_name='Alice', status='retired', active=False))
    db.session.commit()
    job = RetirementAutomationJob(character_name='Alice', requested_by='staff')
    db.session.add(job)
    db.session.commit()
    return job.id


# --- 1. routes that refuse a lone surrogate before any write ----------------

def test_scene_request_claim_and_reject_refuse_a_lone_surrogate(app_ctx):  # noqa: F811
    rid = _seed_scene_request()
    with app_ctx.test_client() as client:
        _refused(_send(client, f'/api/scene-requests/{rid}/reject-action',
                       {'requesterDiscordId': STAFF, 'reason': _BAD}))
        _refused(_send(client, f'/api/scene-requests/{rid}/claim-action',
                       {'requesterDiscordId': STAFF, 'requesterDiscordName': _BAD}))
        _refused(_send(client, f'/api/scene-requests/{rid}/queue-message',
                       {'channelId': _BAD, 'messageId': '1'}))
    row = db.session.get(SceneRequest, rid)
    assert row.status == 'pending' and not row.rejected_reason and row.queue_channel_id is None


def test_scene_request_reject_still_works_with_clean_text(app_ctx):  # noqa: F811
    rid = _seed_scene_request()
    with app_ctx.test_client() as client:
        res = _send(client, f'/api/scene-requests/{rid}/reject-action',
                    {'requesterDiscordId': STAFF, 'reason': 'No \u2603'})
    assert res.status_code == 200
    assert db.session.get(SceneRequest, rid).rejected_reason == 'No \u2603'


@pytest.mark.parametrize('action, body_key', [
    ('reject-action', 'reason'),
    ('approve-action', 'requesterDiscordName'),
    ('expire-action', 'requesterDiscordName'),
])
def test_rumor_actions_refuse_a_lone_surrogate(app_ctx, action, body_key):  # noqa: F811
    rid = _seed_rumor(status='approved' if action == 'expire-action' else 'pending')
    expected = 'approved' if action == 'expire-action' else 'pending'
    with app_ctx.test_client() as client:
        _refused(_send(client, f'/api/rumors/{rid}/{action}',
                       {'requesterDiscordId': STAFF, body_key: _BAD}))
    row = db.session.get(Rumor, rid)
    assert row.status == expected and not row.rejected_reason


def test_rumor_message_records_refuse_a_lone_surrogate(app_ctx):  # noqa: F811
    rid = _seed_rumor()
    with app_ctx.test_client() as client:
        _refused(_send(client, f'/api/rumors/{rid}/cubby-message', {'channelId': '1', 'messageId': _BAD}))
        _refused(_send(client, f'/api/rumors/{rid}/posted-message', {'channelId': _BAD, 'messageId': '1'}))
    row = db.session.get(Rumor, rid)
    assert row.cubby_message_id is None and row.posted_channel_id is None


def test_character_status_and_delete_refuse_a_lone_surrogate(app_ctx):  # noqa: F811
    db.session.add(DbCharacter(character_name='Alice', status='active', active=True))
    db.session.commit()
    with app_ctx.test_client() as client:
        _refused(_send(client, '/api/character/Alice/status',
                       {'status': 'retired', 'requesterDiscordName': _BAD}, method='put'))
        _refused(_send(client, '/api/roster/character/Alice',
                       {'requesterDiscordName': _BAD}, method='delete'))
    assert db.session.query(DbCharacter).filter_by(character_name='Alice').one().status == 'active'
    assert RetirementAutomationJob.query.count() == 0
    assert DbAuditLog.query.count() == 0


def test_retirement_discord_complete_refuses_a_lone_surrogate(app_ctx):  # noqa: F811
    jid = _seed_retirement_job()
    with app_ctx.test_client() as client:
        _refused(_send(client, f'/api/retirement-automation/{jid}/discord-complete', {'cubbyChannelId': _BAD}))
    row = db.session.get(RetirementAutomationJob, jid)
    assert row.discord_completed_at is None and row.attempt_count in (0, None)


def test_background_blank_and_coterie_activate_refuse_a_lone_surrogate(app_ctx):  # noqa: F811
    db.session.add(Coterie(name='The Accord', slug='accord', status='draft'))
    db.session.commit()
    with app_ctx.test_client() as client:
        _refused(_send(client, '/api/backgrounds/blank',
                       {'requesterDiscordId': STAFF, 'characterName': 'A', 'backgroundName': _BAD}))
        _refused(_send(client, '/api/coteries/activate', {'name': 'The Accord', 'discord_channel_id': _BAD}))
    assert Coterie.query.one().status == 'draft'


def test_boon_repay_stores_no_free_text_so_a_surrogate_name_is_harmless(app_ctx):  # noqa: F811
    """Checked, not guarded: repay-action only flips the status; names are never stored."""
    db.session.add_all([
        DbCharacter(character_name='Alice', player_discord=_PLAYER, active=True),
        DbCharacter(character_name='Marcus', player_discord=_OTHER, active=True),
    ])
    db.session.commit()
    alice = DbCharacter.query.filter_by(character_name='Alice').one()
    marcus = DbCharacter.query.filter_by(character_name='Marcus').one()
    boon = DbBoon(creditor_character_id=alice.id, debtor_character_id=marcus.id, tier='minor', status='owed')
    db.session.add(boon)
    db.session.commit()
    with app_ctx.test_client() as client:
        res = _send(client, f'/api/boons/{boon.id}/repay-action',
                    {'requesterDiscordId': _OTHER, 'requesterDiscordName': _BAD})
    assert res.status_code == 200, res.get_data(as_text=True)
    assert db.session.get(DbBoon, boon.id).status == 'repayment_offered'


# --- 2. records of failures are scrubbed, not refused ------------------------

def test_discord_failed_keeps_the_failure_record_with_the_surrogate_scrubbed(app_ctx):  # noqa: F811
    jid = _seed_retirement_job()
    with app_ctx.test_client() as client:
        res = _send(client, f'/api/retirement-automation/{jid}/discord-failed', {'error': 'move failed: ' + _BAD})
    assert res.status_code == 200
    row = db.session.get(RetirementAutomationJob, jid)
    assert row.last_error == 'move failed: bad\ufffd'
    assert row.attempt_count == 1


def test_bot_log_stores_the_entry_with_the_surrogate_scrubbed_and_dedupes_a_resend(app_ctx):  # noqa: F811
    entries = [{'level': 'error', 'event': 'cubby_failed', 'error': 'boom ' + _BAD,
                'entryId': 'uid-562-1', 'characterName': _BAD}]
    with app_ctx.test_client() as client:
        assert _send(client, '/api/bot-log', entries).status_code == 200
        assert _send(client, '/api/bot-log', entries).status_code == 200
    row = AppLogEntry.query.one()
    assert row.message == 'boom bad\ufffd'
    row.message.encode('utf-8')
    row.details.encode('utf-8')


def test_wiki_sync_ack_error_report_is_scrubbed_not_refused(app_ctx):  # noqa: F811
    with app_ctx.test_client() as client:
        res = _send(client, '/api/wiki-sync-ack',
                    {'status': 'error', 'error': 'bad page ' + _BAD, 'warnings': ['w ' + _BAD]})
    assert res.status_code == 200
    assert db.session.get(AppSetting, 'BOT_WIKI_SYNC_ERROR').value == 'bad page bad\ufffd'
    event = WikiSyncEvent.query.one()
    assert event.error == 'bad page bad\ufffd'
    event.warnings.encode('utf-8')


def test_activity_batches_keep_counts_and_scrub_names(app_ctx):  # noqa: F811
    with app_ctx.test_client() as client:
        res = _send(client, '/api/discord-activity/record', {
            'entries': [
                {'discord_id': _PLAYER, 'date': '2026-12-01', 'category': 'ic', 'count': 3},
                {'discord_id': _BAD, 'date': '2026-12-01', 'category': 'ic', 'count': 9},
            ],
            'names': {_PLAYER: 'Ana ' + _BAD, _BAD: 'ghost'},
        })
        assert res.status_code == 200 and res.get_json()['flushed'] == 1
        res = _send(client, '/api/discord-member-events/record', {
            'events': [{'discord_id': _OTHER, 'event_type': 'join', 'role': '', 'date': '2026-12-01'},
                       {'discord_id': _BAD, 'event_type': 'join', 'role': '', 'date': '2026-12-01'}],
            'names': {_OTHER: 'Ben ' + _BAD},
        })
        assert res.status_code == 200 and res.get_json()['inserted'] == 1
    names = {r.discord_id: r.display_name for r in DiscordDisplayName.query.all()}
    assert names == {_PLAYER: 'Ana bad\ufffd', _OTHER: 'Ben bad\ufffd'}


def test_staff_sync_scrubs_the_display_name_and_refuses_a_bad_id(app_ctx):  # noqa: F811
    with app_ctx.test_client() as client:
        res = _send(client, '/api/staff/sync', {'operations': [
            {'action': 'upsert', 'discord_id': _PLAYER, 'display_name': 'Sam ' + _BAD, 'role': 'storyteller'}]})
        assert res.status_code == 200
        bad = _send(client, '/api/staff/sync', {'operations': [
            {'action': 'upsert', 'discord_id': _BAD, 'display_name': 'x', 'role': 'storyteller'}]})
        assert bad.status_code == 400
    assert db.session.get(AppSetting, f'STAFF_NAME_{_PLAYER}').value == 'Sam bad\ufffd'
    assert AppSetting.query.filter(AppSetting.key.like('STAFF_MEMBER_%')).count() == 1


# --- 3. a non-object JSON body is a clean 400 --------------------------------

_NON_OBJECT = ['[1]', '7', 'true', '"text"', '[]', '0', 'false']

_ROUTES = [
    ('post', '/api/wiki/page'),
    ('post', '/api/claims'),
    ('post', '/api/spends'),
    ('put', '/api/reminder-prefs/111111111111111111'),
    ('post', '/api/wiki-sync-ack'),
    ('put', '/api/character/Alice/status'),
    ('post', '/api/retirement-automation/1/discord-failed'),
    ('post', '/api/coteries/activate'),
    ('post', '/api/rumors'),
    ('post', '/api/rumors/1/reject-action'),
    ('post', '/api/scene-requests/1/reject-action'),
    ('post', '/api/boons/1/repay-action'),
    ('post', '/api/staff/sync'),
    ('post', '/api/discord-activity/record'),
    ('post', '/api/discord-member-events/record'),
    ('post', '/api/bot-heartbeat'),
    ('post', '/api/plot-scenes/start'),
    ('post', '/api/contact-threads'),
    ('patch', '/api/roster/character/Alice'),
    ('post', '/api/roster/character'),
    ('delete', '/api/roster/character/Alice'),
    ('post', '/api/backgrounds/blank'),
    ('post', '/api/boons'),
    ('post', '/api/scene-requests'),
    ('post', '/api/scene-requests/1/queue-message'),
    ('post', '/api/plot-scenes/end'),
    ('post', f'/api/plots/{ROLE_A}/export'),
    ('post', '/api/rumors/1/cubby-message'),
    ('post', '/api/rumors/1/posted-message'),
    ('post', '/api/retirement-automation/1/discord-complete'),
    ('post', '/api/roster/character/Alice/rename'),
    ('post', '/api/contact-threads/1/messages'),
]


@pytest.mark.parametrize('method, url', _ROUTES)
@pytest.mark.parametrize('body', _NON_OBJECT)
def test_non_object_json_body_is_a_clean_400(app_ctx, method, url, body):  # noqa: F811
    db.session.add(DbCharacter(character_name='Alice', status='active', active=True))  # PATCH looks it up first
    db.session.commit()
    with app_ctx.test_client() as client:
        res = _send(client, url, body, method=method)
    assert res.status_code == 400, (url, body, res.status_code)
    assert res.get_json()['code'] == 'invalid_body'


def test_wiki_page_null_and_empty_bodies_keep_their_own_400(app_ctx):  # noqa: F811
    with app_ctx.test_client() as client:
        for body in ('null', ''):
            res = _send(client, '/api/wiki/page', body)
            assert res.status_code == 400
            assert res.get_json() == {'error': 'slug and title are required'}


def test_bot_log_still_answers_a_non_array_body_as_before(app_ctx):  # noqa: F811
    with app_ctx.test_client() as client:
        res = _send(client, '/api/bot-log', '7')
    assert res.status_code == 400 and res.get_json() == {'error': 'expected a JSON array'}


# --- 4. ordering: DELETE keeps its 404/409, heartbeat writes nothing when refused ---

_BAD_BODIES = ['[]', '{"requesterDiscordName": "bad\\ud800"}']


@pytest.mark.parametrize('body', _BAD_BODIES)
def test_delete_of_a_missing_character_is_still_404_with_a_bad_body(app_ctx, body):  # noqa: F811
    with app_ctx.test_client() as client:
        res = _send(client, '/api/roster/character/Missing', body, method='delete')
    assert res.status_code == 404


@pytest.mark.parametrize('body', _BAD_BODIES)
def test_delete_of_an_existing_character_with_a_bad_body_deletes_nothing(app_ctx, body):  # noqa: F811
    db.session.add(DbCharacter(character_name='Alice', status='active', active=True))
    db.session.commit()
    with app_ctx.test_client() as client:
        res = _send(client, '/api/roster/character/Alice', body, method='delete')
    assert res.status_code == 400
    assert DbCharacter.query.filter_by(character_name='Alice').count() == 1
    assert DbAuditLog.query.count() == 0


def test_refused_heartbeat_writes_nothing(app_ctx):  # noqa: F811
    with app_ctx.test_client() as client:
        res = _send(client, '/api/bot-heartbeat', '[]')
        assert res.status_code == 400
        assert AppSetting.query.count() == 0
        assert _send(client, '/api/bot-heartbeat', {'wikiSyncCapable': True}).status_code == 200
    assert db.session.get(AppSetting, 'BOT_LAST_HEARTBEAT') is not None


# --- 5. successful writes are audited (log-only), refused ones are not ----------

def _audit():
    return DbAuditLog.query.order_by(DbAuditLog.id).all()


def test_status_change_writes_exactly_one_audit_row_with_the_transition(app_ctx):  # noqa: F811
    db.session.add(DbCharacter(character_name='Alice', status='active', active=True))
    db.session.commit()
    with app_ctx.test_client() as client:
        res = _send(client, '/api/character/Alice/status',
                    {'status': 'retired', 'requesterDiscordName': 'storyteller'}, method='put')
    assert res.status_code == 200
    rows = _audit()
    assert len(rows) == 1
    assert rows[0].staff_user == 'bot:storyteller' and rows[0].target_character == 'Alice'
    assert 'active -> retired' in rows[0].details and 'retirement job queued' in rows[0].details
    assert RetirementAutomationJob.query.count() == 1


def test_status_no_op_refused_and_unknown_write_no_audit_row(app_ctx):  # noqa: F811
    db.session.add(DbCharacter(character_name='Alice', status='active', active=True))
    db.session.commit()
    with app_ctx.test_client() as client:
        assert _send(client, '/api/character/Alice/status', {'status': 'active'}, method='put').status_code == 200
        _refused(_send(client, '/api/character/Alice/status',
                       {'status': 'retired', 'requesterDiscordName': _BAD}, method='put'))
        assert _send(client, '/api/character/Alice/status', {'status': 'bogus'}, method='put').status_code == 400
        assert _send(client, '/api/character/Nobody/status', {'status': 'retired'}, method='put').status_code == 404
        assert _send(client, '/api/character/Alice/status', '[]', method='put').status_code == 400
    assert DbAuditLog.query.count() == 0


def test_staff_sync_is_audited_once_and_an_empty_sync_is_not(app_ctx):  # noqa: F811
    with app_ctx.test_client() as client:
        assert _send(client, '/api/staff/sync', {'operations': []}).status_code == 200
        assert DbAuditLog.query.count() == 0
        _send(client, '/api/staff/sync', {'operations': [
            {'action': 'upsert', 'discord_id': _PLAYER, 'display_name': 'S', 'role': 'storyteller'}]})
    rows = _audit()
    assert len(rows) == 1 and rows[0].action_type == 'bot_staff_sync' and '1 upserted' in rows[0].details


def test_boon_create_and_repay_are_audited(app_ctx):  # noqa: F811
    db.session.add_all([
        DbCharacter(character_name='Alice', player_discord=_PLAYER, active=True),
        DbCharacter(character_name='Marcus', player_discord=_OTHER, active=True),
    ])
    db.session.commit()
    with app_ctx.test_client() as client:
        res = _send(client, '/api/boons', {
            'creditorCharacterName': 'Alice', 'debtorCharacterName': 'Marcus', 'tier': 'minor',
            'reason': 'x', 'requesterDiscordId': _PLAYER})
        assert res.status_code == 201
        bid = res.get_json()['boon']['id']
        assert _send(client, f'/api/boons/{bid}/repay-action', {'requesterDiscordId': _OTHER}).status_code == 200
        assert _send(client, f'/api/boons/{bid}/repay-action', {'requesterDiscordId': _PLAYER}).status_code == 200
        assert _send(client, f'/api/boons/{bid}/repay-action', {'requesterDiscordId': _PLAYER}).status_code == 409
    assert [r.action_type for r in _audit()] == ['bot_boon_create', 'bot_boon_repay', 'bot_boon_repay']


def test_scene_request_create_and_resolution_are_audited(app_ctx):  # noqa: F811
    rid = _seed_scene_request()
    with app_ctx.test_client() as client:
        assert _send(client, '/api/scene-requests', {
            'characterName': 'Alice', 'spcName': 'Prince', 'justification': 'j',
            'requesterDiscordId': _PLAYER}).status_code == 201
        assert _send(client, f'/api/scene-requests/{rid}/claim-action',
                     {'requesterDiscordId': STAFF}).status_code == 200
        # already resolved: 409, no second entry
        assert _send(client, f'/api/scene-requests/{rid}/reject-action',
                     {'requesterDiscordId': STAFF}).status_code == 409
        _send(client, f'/api/scene-requests/{rid}/queue-message', {'channelId': '1', 'messageId': '2'})
    assert [r.action_type for r in _audit()] == ['bot_scene_request_create', 'bot_scene_request_claimed']


def test_rumor_create_and_decisions_are_audited_but_expiry_is_not(app_ctx):  # noqa: F811
    with app_ctx.test_client() as client:
        res = _send(client, '/api/rumors', {
            'discovery': 'Kindred', 'rumorText': 't', 'roll': 'r', 'kind': 'permanent',
            'requesterCharacterName': 'Alice', 'requesterDiscordId': _PLAYER})
        assert res.status_code == 201
        rid = res.get_json()['rumor']['id']
        assert _send(client, f'/api/rumors/{rid}/approve-action', {'requesterDiscordId': STAFF}).status_code == 200
        assert _send(client, f'/api/rumors/{rid}/expire-action', {'requesterDiscordId': STAFF}).status_code == 200
        assert _send(client, f'/api/rumors/{rid}/reject-action', {'requesterDiscordId': STAFF}).status_code == 409
    assert [r.action_type for r in _audit()] == ['bot_rumor_create', 'bot_rumor_approved']


def test_contact_thread_and_reply_audit_metadata_only(app_ctx):  # noqa: F811
    db.session.add_all([
        DbCharacter(character_name='Alice', player_discord=_PLAYER, active=True),
        DbCharacter(character_name='Marcus', player_discord=_OTHER, active=True),
    ])
    db.session.commit()
    with app_ctx.test_client() as client:
        res = _send(client, '/api/contact-threads', {
            'senderCharacterName': 'Alice', 'recipientCharacterNames': ['Marcus'],
            'body': 'secret meeting', 'requesterDiscordId': _PLAYER})
        assert res.status_code == 201
        tid = res.get_json()['thread_id']
        assert _send(client, f'/api/contact-threads/{tid}/messages', {
            'senderCharacterName': 'Marcus', 'body': 'secret reply', 'requesterDiscordId': _OTHER}).status_code == 201
    rows = _audit()
    assert [r.action_type for r in rows] == ['bot_contact_thread_create', 'bot_contact_reply']
    assert not any('secret' in (r.details or '') for r in rows)


# --- 6. round 3: rename, targets, staff-sync no-ops, wiki page audit -----------

def test_rename_follows_the_new_bot_audit_entries(app_ctx):  # noqa: F811
    db.session.add(DbCharacter(character_name='Alice', status='active', active=True))
    db.session.commit()
    with app_ctx.test_client() as client:
        assert _send(client, '/api/character/Alice/status', {'status': 'retired'}, method='put').status_code == 200
        assert _send(client, '/api/roster/character/Alice/rename', {'new_name': 'Alicia'}).status_code == 200
    status = DbAuditLog.query.filter_by(action_type='bot_character_status').one()
    assert status.target_character == 'Alicia'


def test_every_character_targeting_bot_entry_is_in_the_rename_list():
    import inspect
    from app.db_service import DBService
    source = inspect.getsource(DBService.rename_character)
    for action in ('bot_character_status', 'bot_boon_create', 'bot_boon_repay',
                   'bot_scene_request_create', 'bot_scene_request_claimed',
                   'bot_scene_request_rejected', 'bot_rumor_create', 'bot_rumor_approved',
                   'bot_rumor_rejected', 'bot_contact_thread_create', 'bot_contact_reply'):
        assert f"'{action}'" in source
    assert "'bot_staff_sync'" not in source


def test_scene_request_decisions_target_the_requesters_character_with_the_spc_in_details(app_ctx):  # noqa: F811
    rid = _seed_scene_request()
    with app_ctx.test_client() as client:
        assert _send(client, f'/api/scene-requests/{rid}/reject-action',
                     {'requesterDiscordId': STAFF, 'reason': 'no'}).status_code == 200
    row = _audit()[0]
    assert row.action_type == 'bot_scene_request_rejected'
    assert row.target_character == 'Alice' and 'SPC Prince' in row.details


def test_rumor_decisions_target_the_requester_character(app_ctx):  # noqa: F811
    rid = _seed_rumor()
    with app_ctx.test_client() as client:
        assert _send(client, f'/api/rumors/{rid}/approve-action', {'requesterDiscordId': STAFF}).status_code == 200
    assert _audit()[0].target_character == 'Alice'


def test_staff_sync_no_ops_write_no_audit_entry(app_ctx):  # noqa: F811
    op = {'action': 'upsert', 'discord_id': _PLAYER, 'display_name': 'Sam', 'role': 'storyteller'}
    with app_ctx.test_client() as client:
        assert _send(client, '/api/staff/sync', {'operations': [op]}).status_code == 200
        assert DbAuditLog.query.count() == 1
        assert _send(client, '/api/staff/sync', {'operations': [op]}).status_code == 200  # identical
        assert _send(client, '/api/staff/sync',
                     {'operations': [{'action': 'remove', 'discord_id': _OTHER}]}).status_code == 200  # absent
        assert DbAuditLog.query.count() == 1
        changed = {**op, 'role': 'moderator'}
        assert _send(client, '/api/staff/sync', {'operations': [changed]}).status_code == 200
        assert _send(client, '/api/staff/sync',
                     {'operations': [{'action': 'remove', 'discord_id': _PLAYER}]}).status_code == 200
    assert DbAuditLog.query.count() == 3


_PAGE = {'slug': 'lore', 'title': 'Lore', 'body_markdown': 'SECRET-BODY-TEXT', 'category': 'c', 'source': 'discord'}


def test_wiki_page_create_update_and_no_op_audit(app_ctx):  # noqa: F811
    with app_ctx.test_client() as client:
        assert _send(client, '/api/wiki/page', _PAGE).status_code == 201
        assert [r.action_type for r in _audit()] == ['bot_wiki_page_create']
        # identical upsert: nothing written, nothing audited, updated_by untouched
        page = WikiPage.query.filter_by(slug='lore').one()
        page.updated_by = 'a human'
        db.session.commit()
        assert _send(client, '/api/wiki/page', _PAGE).status_code == 200
        assert DbAuditLog.query.count() == 1
        assert WikiPage.query.filter_by(slug='lore').one().updated_by == 'a human'
        # a real change: audited once, naming the change and the previous owner
        res = _send(client, '/api/wiki/page', {**_PAGE, 'body_markdown': 'NEW-BODY-TEXT'})
        assert res.status_code == 200
    rows = _audit()
    assert [r.action_type for r in rows] == ['bot_wiki_page_create', 'bot_wiki_page_update']
    update = rows[1]
    assert update.target_character == 'lore'
    assert 'changed: body' in update.details and 'previously updated_by a human' in update.details
    assert WikiPage.query.filter_by(slug='lore').one().body_markdown == 'NEW-BODY-TEXT'
    assert not any('BODY-TEXT' in (r.details or '') for r in rows)


def test_refused_wiki_page_writes_no_audit_entry(app_ctx):  # noqa: F811
    with app_ctx.test_client() as client:
        _refused(_send(client, '/api/wiki/page', {**_PAGE, 'body_markdown': _BAD}))
        assert _send(client, '/api/wiki/page', {'slug': 'x'}).status_code == 400
    assert DbAuditLog.query.count() == 0


@pytest.mark.parametrize('field', ['title', 'body_markdown', 'category', 'cover_image_url', 'source', 'updated_by'])
@pytest.mark.parametrize('value', [7, True, 1e20, -0.0, 1e-7, ['a'], {'a': 1}])
def test_non_text_page_fields_are_refused_and_write_nothing(app_ctx, field, value):  # noqa: F811
    with app_ctx.test_client() as client:
        create = _send(client, '/api/wiki/page', {**_PAGE, field: value})
        assert create.status_code == 400
        assert create.get_json()['code'] == 'invalid_field' and field in create.get_json()['error']
        assert _send(client, '/api/wiki/page', _PAGE).status_code == 201
        update = _send(client, '/api/wiki/page', {**_PAGE, field: value})
        assert update.status_code == 400 and update.get_json()['code'] == 'invalid_field'
    assert [r.action_type for r in _audit()] == ['bot_wiki_page_create']
    assert WikiPage.query.one().body_markdown == 'SECRET-BODY-TEXT'


def test_null_page_fields_store_the_column_default_and_a_repeat_is_a_no_op(app_ctx):  # noqa: F811
    body = {'slug': 'n', 'title': 'N', 'category': None, 'cover_image_url': None,
            'body_markdown': None, 'source': None}
    with app_ctx.test_client() as client:
        assert _send(client, '/api/wiki/page', body).status_code == 201
        page = WikiPage.query.filter_by(slug='n').one()
        assert (page.body_markdown, page.category, page.cover_image_url, page.source) == ('', '', '', '')
        page.updated_by = 'a human'
        db.session.commit()
        before = (page.updated_at, page.updated_by)
        for _ in range(3):
            res = _send(client, '/api/wiki/page', body)
            assert res.status_code == 200
    db.session.expire_all()
    page = WikiPage.query.filter_by(slug='n').one()
    assert (page.body_markdown, page.category, page.cover_image_url, page.source) == ('', '', '', '')
    assert (page.updated_at, page.updated_by) == before
    assert [r.action_type for r in _audit()] == ['bot_wiki_page_create']


def test_null_body_on_update_clears_the_body_and_a_repeat_is_a_no_op(app_ctx):  # noqa: F811
    with app_ctx.test_client() as client:
        assert _send(client, '/api/wiki/page', _PAGE).status_code == 201
        cleared = {'slug': 'lore', 'title': 'Lore', 'body_markdown': None}
        assert _send(client, '/api/wiki/page', cleared).status_code == 200
        db.session.expire_all()
        page = WikiPage.query.filter_by(slug='lore').one()
        assert page.body_markdown == ''
        assert page.category == 'c' and page.source == 'discord'  # absent keys keep their values
        stamp = page.updated_at
        assert _send(client, '/api/wiki/page', cleared).status_code == 200
    db.session.expire_all()
    page = WikiPage.query.filter_by(slug='lore').one()
    assert page.body_markdown == '' and page.updated_at == stamp
    assert [r.action_type for r in _audit()] == ['bot_wiki_page_create', 'bot_wiki_page_update']


def test_null_updated_by_is_treated_as_absent(app_ctx):  # noqa: F811
    with app_ctx.test_client() as client:
        assert _send(client, '/api/wiki/page', {'slug': 'u', 'title': 'U', 'updated_by': None}).status_code == 201
    assert WikiPage.query.filter_by(slug='u').one().updated_by == 'api-sync'
    assert _audit()[0].staff_user == 'bot:api-sync'


@pytest.mark.parametrize('slug', [7, True, ['a'], {'a': 1}, 1.5])
def test_non_string_slug_is_a_clean_400(app_ctx, slug):  # noqa: F811
    with app_ctx.test_client() as client:
        res = _send(client, '/api/wiki/page', {'slug': slug, 'title': 'T'})
    assert res.status_code == 400
    assert res.get_json()['code'] == 'invalid_field' and 'slug' in res.get_json()['error']
    assert WikiPage.query.count() == 0 and not _audit()


@pytest.mark.parametrize('status', [7, True, None, ['active'], {'a': 1}])
def test_non_string_status_is_a_clean_400_before_any_write(app_ctx, status):  # noqa: F811
    db.session.add(DbCharacter(character_name='Alice', status='active', active=True))
    db.session.commit()
    with app_ctx.test_client() as client:
        res = _send(client, '/api/character/Alice/status', {'status': status}, method='put')
    assert res.status_code == 400, res.get_data(as_text=True)
    assert DbCharacter.query.one().status == 'active' and not _audit()


@pytest.mark.parametrize('name', [None, '', '  '])
def test_null_or_blank_requester_name_on_status_means_bot(app_ctx, name):  # noqa: F811
    db.session.add(DbCharacter(character_name='Alice', status='active', active=True))
    db.session.commit()
    with app_ctx.test_client() as client:
        res = _send(client, '/api/character/Alice/status',
                    {'status': 'retired', 'requesterDiscordName': name}, method='put')
    assert res.status_code == 200
    assert _audit()[0].staff_user == 'bot:bot'


@pytest.mark.parametrize('name', [7, ['x'], False, 0, [], {}, True])
def test_non_string_requester_name_on_status_is_a_clean_400(app_ctx, name):  # noqa: F811
    db.session.add(DbCharacter(character_name='Alice', status='active', active=True))
    db.session.commit()
    with app_ctx.test_client() as client:
        res = _send(client, '/api/character/Alice/status',
                    {'status': 'retired', 'requesterDiscordName': name}, method='put')
    assert res.status_code == 400
    assert DbCharacter.query.one().status == 'active' and not _audit()


def test_discord_activity_skips_non_object_entries_and_keeps_the_valid_ones(app_ctx):  # noqa: F811
    good = {'discord_id': '1', 'date': '2027-01-04', 'category': 'ic', 'count': 3}
    with app_ctx.test_client() as client:
        res = _send(client, '/api/discord-activity/record',
                    {'entries': [1, 'x', None, [good], True, good]})
    assert res.status_code == 200
    assert res.get_json()['flushed'] == 1
    assert DiscordPostCount.query.one().count == 3


def test_member_events_skip_non_object_events_and_keep_the_valid_ones(app_ctx):  # noqa: F811
    good = {'discord_id': '1', 'event_type': 'join', 'role': '', 'date': '2027-01-04'}
    with app_ctx.test_client() as client:
        res = _send(client, '/api/discord-member-events/record',
                    {'events': [1, 'x', None, [good], False, good]})
    assert res.status_code == 200
    assert res.get_json()['inserted'] == 1
    assert DiscordMemberEvent.query.count() == 1


_GOOD_OPS = [
    {'action': 'upsert', 'discord_id': '111', 'display_name': 'A', 'role': 'storyteller'},
    {'action': 'upsert', 'discord_id': '222', 'display_name': 'B', 'role': 'moderator'},
]
_BAD_OPS = [1, 'x', None, [1], True, {'action': 'upsert', 'discord_id': '3', 'role': 'king'},
            {'action': 'upsert', 'discord_id': '3', 'role': ['storyteller']},
            {'action': ['upsert'], 'discord_id': '3'}, {'action': 'remove'},
            {'action': 'upsert', 'discord_id': 'bad\ud800', 'role': 'storyteller'}]


@pytest.mark.parametrize('bad', _BAD_OPS)
def test_staff_sync_refuses_an_invalid_operation_before_any_write(app_ctx, bad):  # noqa: F811
    db.session.add(AppSetting(key='STAFF_MEMBER_999', value='administrator'))
    db.session.commit()
    with app_ctx.test_client() as client:
        res = _send(client, '/api/staff/sync', {'operations': [*_GOOD_OPS, bad], 'full_sync': True})
    assert res.status_code == 400
    # No rollback here: nothing may even be staged in the session.
    assert not db.session.new and not db.session.dirty and not db.session.deleted
    assert {r.key for r in AppSetting.query.filter(AppSetting.key.like('STAFF_%'))} == {'STAFF_MEMBER_999'}
    assert not _audit()


def test_clean_string_repeats_write_nothing_and_keep_the_timestamp_exactly(app_ctx):  # noqa: F811
    body = {'slug': 'numeric', 'title': 'Numeric', 'category': '7', 'source': '8'}
    with app_ctx.test_client() as client:
        assert _send(client, '/api/wiki/page', body).status_code == 201
        page = WikiPage.query.filter_by(slug='numeric').one()
        page.updated_by = 'a human'
        db.session.commit()
        before = (page.updated_at, page.updated_by)
        for _ in range(3):
            assert _send(client, '/api/wiki/page', body).status_code == 200
    db.session.expire_all()
    page = WikiPage.query.filter_by(slug='numeric').one()
    assert (page.updated_at, page.updated_by) == before
    assert [r.action_type for r in _audit()] == ['bot_wiki_page_create']


def test_noop_and_refused_page_upserts_leave_the_row_and_timestamp_untouched(app_ctx):  # noqa: F811
    with app_ctx.test_client() as client:
        assert _send(client, '/api/wiki/page', _PAGE).status_code == 201
        page = WikiPage.query.filter_by(slug='lore').one()
        page.updated_by = 'a human'
        db.session.commit()
        before = (page.updated_at, page.updated_by, page.body_markdown)
        assert _send(client, '/api/wiki/page', _PAGE).status_code == 200
        _refused(_send(client, '/api/wiki/page', {**_PAGE, 'body_markdown': _BAD}))
    db.session.rollback()
    db.session.expire_all()
    page = WikiPage.query.filter_by(slug='lore').one()
    assert (page.updated_at, page.updated_by, page.body_markdown) == before
    assert DbAuditLog.query.count() == 1
