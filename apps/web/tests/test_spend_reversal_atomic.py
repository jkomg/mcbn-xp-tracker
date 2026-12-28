# ruff: noqa: F811  (the `mirror` fixture is imported, then named as an argument)
"""Reversing a spend is one commit: status, sheet undo and audit row together (#589).

Before, reverse_spend restored the status first and rolled the sheet patch back and wrote
the audit entry in separate commits (the sheet undo swallowed its own errors), so a
failure between them left the spend Pending (its XP restored: XP is derived from approved
spend rows) with the sheet still patched. Now a failure anywhere before the single commit
leaves the spend Approved, its XP counted, the sheet patched and no audit row or
Sheets-mirror call.

Driven through the real routes (player submit, staff approve, staff reverse). Failures are
injected with monkeypatch at the seams the issue names; the races run on the fake Turso
transport (tests/fake_turso.py, #587) with a second request interleaved between the
route's own load and the reversal's first write.
"""
import json
import sys

import pytest
from sqlalchemy import event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.sql.dml import Update

import app as app_module
from app import character_sheet
from app import turso_http
from app.blueprints import spends as spends_module
from app.db import (DbAuditLog, DbSpendRequest, WikiPage, db)
from tests.fake_turso import FakeTurso
from tests.test_duplicate_purchase_refusal import _HELD, _NEW, _held_count, _submit
from tests.test_spend_approval_atomic import (  # noqa: F401  (mirror is a pytest fixture)
    NAME, _app, _approve, _backend_app, _boom, _player, _seed, _staff, _submit_skill,
    _turso_app, mirror,
)


def _reverse(app, row_id=1, **data):
    return _staff(app).post(f'/spends/{row_id}/reverse', data=data, follow_redirects=True)


def _text(resp):
    return resp.data.decode().replace('&#39;', "'")


def _state(app):
    """What a restarted process would find: everything a reversal writes."""
    with app.app_context():
        from app.db import CharacterDraft
        draft = CharacterDraft.query.filter_by(character_name=NAME).first()
        return {
            'statuses': [r.status for r in DbSpendRequest.query.order_by(DbSpendRequest.id)],
            'xp_spent': app_module.db_service.get_xp_totals(NAME)['total_spends'],
            'sheet': draft.character_data if draft else None,
            'wiki': [w.body_markdown for w in WikiPage.query.all()],
            'reversals': DbAuditLog.query.filter_by(action_type='reverse_spend').count(),
        }


def _approved_firearms(app, **seed):
    """A New Skill request (Firearms 0→1, 3 XP) approved through the real route."""
    _seed(app, **seed)
    _submit_skill(app)
    assert b'Approved Firearms spend' in _approve(app).data


def _assert_still_approved(app, mirror, before):
    assert _state(app) == before
    assert before['statuses'] == ['Approved'] and before['xp_spent'] == 3 and before['reversals'] == 0
    assert json.loads(before['sheet'])['skills']['firearms'] == 1
    mirror.sync_reverse_spend.assert_not_called()
    mirror.sync_log_action.assert_not_called()


# ── Success: one commit ──────────────────────────────────────────────────────

def test_a_successful_reversal_saves_status_sheet_and_audit_together(mirror):
    app = _app()
    _approved_firearms(app)
    before = _state(app)
    assert before['statuses'] == ['Approved'] and before['xp_spent'] == 3
    mirror.reset_mock()

    resp = _reverse(app, notes='Wrong character')

    assert 'XP restored, character sheet rolled back' in _text(resp)
    after = _state(app)
    assert after['statuses'] == ['Pending'] and after['xp_spent'] == 0
    assert json.loads(after['sheet'])['skills'].get('firearms', 0) == 0
    assert json.loads(after['sheet'])['skills']['athletics'] == 1
    assert after['reversals'] == 1
    with app.app_context():
        entry = DbAuditLog.query.filter_by(action_type='reverse_spend').one()
        assert 'Firearms' in entry.details and 'restoring 3 XP' in entry.details
        assert 'Wrong character' in entry.details
        row = db.session.get(DbSpendRequest, 1)
        assert (row.verified_cost, row.reviewed_by, row.review_date, row.st_notes) == (
            0, '', '', 'Wrong character')
    mirror.sync_reverse_spend.assert_called_once()
    mirror.sync_log_action.assert_called_once()


def test_the_whole_reversal_is_a_single_commit(mirror, monkeypatch):
    app = _app()
    _approved_firearms(app, wiki=True)
    commits = []
    real = db.session.commit

    def counting_commit():
        commits.append(None)
        return real()

    monkeypatch.setattr(db.session, 'commit', counting_commit)
    _reverse(app)
    assert len(commits) == 1
    assert _state(app)['statuses'] == ['Pending']


# ── Failure: nothing is saved ────────────────────────────────────────────────

def test_a_failure_just_before_the_sheet_undo_leaves_the_spend_approved(mirror, monkeypatch):
    app = _app()
    _approved_firearms(app)
    before = _state(app)
    mirror.reset_mock()
    monkeypatch.setattr(character_sheet, '_do_reverse_patch', _boom)

    resp = _reverse(app)

    assert 'Not reversed' in _text(resp) and 'still approved' in _text(resp)
    _assert_still_approved(app, mirror, before)


def test_a_failure_inside_the_sheet_undo_after_it_changed_the_sheet_saves_nothing(mirror, monkeypatch):
    """The undo has already put the new JSON on the draft when the wiki update raises."""
    app = _app()
    _approved_firearms(app, wiki=True)
    before = _state(app)
    mirror.reset_mock()
    monkeypatch.setattr(character_sheet, '_update_wiki_stats_section', _boom)

    resp = _reverse(app)

    assert 'Not reversed' in _text(resp)
    _assert_still_approved(app, mirror, before)


def test_a_failure_writing_the_audit_row_undoes_the_status_and_the_sheet_undo(mirror, monkeypatch):
    app = _app()
    _approved_firearms(app)
    before = _state(app)
    mirror.reset_mock()
    monkeypatch.setattr(app_module.db_service, 'stage_audit_row', _boom)

    _reverse(app)

    _assert_still_approved(app, mirror, before)


def test_a_failure_of_the_commit_itself_saves_nothing(mirror, monkeypatch):
    app = _app()
    _approved_firearms(app)
    before = _state(app)
    mirror.reset_mock()
    real = db.session.commit
    calls = []

    def failing_commit():
        calls.append(None)
        if len(calls) == 1:
            raise RuntimeError('commit refused')
        return real()

    monkeypatch.setattr(db.session, 'commit', failing_commit)
    resp = _reverse(app)
    monkeypatch.setattr(db.session, 'commit', real)

    assert 'Not reversed' in _text(resp)
    _assert_still_approved(app, mirror, before)


def test_the_spend_can_be_reversed_again_after_an_aborted_reversal(mirror, monkeypatch):
    app = _app()
    _approved_firearms(app)
    with monkeypatch.context() as m:
        m.setattr(character_sheet, '_do_reverse_patch', _boom)
        _reverse(app)
    assert _state(app)['statuses'] == ['Approved']

    assert 'XP restored, character sheet rolled back' in _text(_reverse(app))
    assert _state(app)['statuses'] == ['Pending']


def test_a_sheet_that_cannot_be_undone_still_reverses_and_warns(mirror):
    """Nothing to safely undo (the sheet no longer holds what approval wrote) is not a failure."""
    app = _app()
    _approved_firearms(app)
    with app.app_context():
        from app.db import CharacterDraft
        draft = CharacterDraft.query.filter_by(character_name=NAME).one()
        data = json.loads(draft.character_data)
        data['skills']['firearms'] = 3                       # staff raised it by hand since
        draft.character_data = json.dumps(data)
        db.session.commit()

    resp = _reverse(app)

    assert 'could not be safely rolled back' in _text(resp)
    state = _state(app)
    assert state['statuses'] == ['Pending'] and state['xp_spent'] == 0 and state['reversals'] == 1
    assert json.loads(state['sheet'])['skills']['firearms'] == 3, 'the newer value was not clobbered'


# ── Refusals ─────────────────────────────────────────────────────────────────

def test_reversing_twice_refuses_the_second_and_changes_nothing(mirror):
    app = _app()
    _approved_firearms(app)
    _reverse(app)
    once = _state(app)
    mirror.reset_mock()

    resp = _reverse(app)

    assert 'Only an approved spend request can be reversed' in _text(resp)
    assert _state(app) == once and once['reversals'] == 1
    mirror.sync_reverse_spend.assert_not_called()


def test_a_pending_spend_cannot_be_reversed(mirror):
    app = _app()
    _seed(app)
    _submit_skill(app)
    resp = _reverse(app)
    assert 'Only an approved spend request can be reversed' in _text(resp)
    assert _state(app)['reversals'] == 0 and _state(app)['statuses'] == ['Pending']


def _interleave_at_the_lock(monkeypatch, action):
    """Run `action()` once, in the middle of the reversal: after reverse_spend has loaded and
    checked its row, immediately before the status-checked UPDATE that takes the write lock.
    Returns the function that removes the hook."""
    state = {'armed': False, 'done': False}
    original = spends_module._reverse_in_one_commit

    def arm(*args, **kwargs):
        state['armed'] = True
        return original(*args, **kwargs)

    def before_update(orm_execute_state):
        stmt = orm_execute_state.statement
        if (state['armed'] and not state['done'] and isinstance(stmt, Update)
                and stmt.table.name == 'spend_requests'):
            state['done'] = True
            action()

    monkeypatch.setattr(spends_module, '_reverse_in_one_commit', arm)
    event.listen(Session, 'do_orm_execute', before_update)
    return lambda: event.remove(Session, 'do_orm_execute', before_update)


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
def test_a_spend_someone_else_just_reversed_is_not_unpatched_or_logged_again(
        tmp_path, monkeypatch, mirror, backend):
    """Two staff reverse the same spend at once: the loser matches nothing and writes nothing."""
    app = _backend_app(backend, tmp_path, monkeypatch)
    _approved_firearms(app)

    def reversed_elsewhere():
        with app.app_context():
            assert 'XP restored' in _text(_reverse(app))
        mirror.reset_mock()           # only the stale request's own calls are counted

    undo = _interleave_at_the_lock(monkeypatch, reversed_elsewhere)
    try:
        resp = _reverse(app)
    finally:
        undo()

    assert 'no longer approved' in _text(resp)
    state = _state(app)
    assert state['statuses'] == ['Pending'] and state['xp_spent'] == 0
    assert state['reversals'] == 1, 'no second audit row'
    mirror.sync_reverse_spend.assert_not_called()
    mirror.sync_log_action.assert_not_called()


def _submit_dependent(app):
    """A second request that declares it depends on request 1 (the form's own field)."""
    resp = _player(app).post(f'/player/{NAME}/spend', data={
        'spend_category': 'New Skill', 'trait_name': 'Medicine', 'justification': 'Study',
        'current_dots': '0', 'new_dots': '1', 'depends_on': '1'}, follow_redirects=True)
    assert b'Spend request submitted' in resp.data


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
def test_a_dependent_approved_between_the_load_and_the_lock_blocks_the_reversal(
        tmp_path, monkeypatch, mirror, backend):
    """The dependent check runs again under the write lock, so a spend approved on top of
    this one a moment ago still refuses the reversal and nothing is changed."""
    app = _backend_app(backend, tmp_path, monkeypatch)
    _approved_firearms(app)
    _submit_dependent(app)
    mirror.reset_mock()

    def approved_elsewhere():
        with app.app_context():
            assert b'Approved Medicine spend' in _approve(app, row_id=2, cost=3).data
        mirror.reset_mock()

    undo = _interleave_at_the_lock(monkeypatch, approved_elsewhere)
    try:
        resp = _reverse(app, row_id=1)
    finally:
        undo()

    assert 'depends on this spend and is already approved' in _text(resp)
    state = _state(app)
    assert state['statuses'] == ['Approved', 'Approved'] and state['xp_spent'] == 6
    assert json.loads(state['sheet'])['skills']['firearms'] == 1
    assert state['reversals'] == 0
    mirror.sync_reverse_spend.assert_not_called()


def test_a_declared_dependent_that_is_approved_blocks_the_reversal(mirror):
    app = _app()
    _approved_firearms(app)
    _submit_dependent(app)
    assert b'Approved' in _approve(app, row_id=2, cost=3).data
    before = _state(app)

    resp = _reverse(app, row_id=1)

    assert 'depends on this spend and is already approved' in _text(resp)
    assert _state(app) == before


# ── Repair round 1: the code review's two findings ──────────────────────────

def _submit_raise(app, trait='Firearms', current=1, new=2):
    """A `Skill` raise (another category from the `New Skill` that bought the first dot)."""
    resp = _player(app).post(f'/player/{NAME}/spend', data={
        'spend_category': 'Skill', 'trait_name': trait, 'justification': 'More',
        'current_dots': str(current), 'new_dots': str(new)}, follow_redirects=True)
    assert b'Spend request submitted' in resp.data


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
def test_a_skill_raised_in_another_category_blocks_reversing_the_purchase_under_it(
        tmp_path, monkeypatch, mirror, backend):
    """New Skill 0→1 then Skill 1→2 are one skill. Reversing the first would refund its XP
    while the second, approved on top of it, stands (and the sheet holds 2)."""
    app = _backend_app(backend, tmp_path, monkeypatch)
    _approved_firearms(app)
    _submit_raise(app)
    assert b'Approved Firearms spend' in _approve(app, row_id=2, cost=6).data
    before = _state(app)
    mirror.reset_mock()

    resp = _reverse(app, row_id=1)

    assert 'was approved assuming this spend already applied' in _text(resp)
    assert _state(app) == before
    assert before['statuses'] == ['Approved', 'Approved'] and before['xp_spent'] == 9
    assert json.loads(before['sheet'])['skills']['firearms'] == 2
    mirror.sync_reverse_spend.assert_not_called()

    # In order, it works: the raise first, then the purchase under it.
    assert 'XP restored' in _text(_reverse(app, row_id=2))
    assert 'XP restored' in _text(_reverse(app, row_id=1))
    after = _state(app)
    assert after['statuses'] == ['Pending', 'Pending'] and after['xp_spent'] == 0
    assert json.loads(after['sheet'])['skills'].get('firearms', 0) == 0


def test_a_raise_of_another_skill_does_not_block_a_reversal(mirror):
    app = _app()
    _approved_firearms(app)
    _submit_raise(app, trait='Athletics')          # the sheet holds Athletics 1
    assert b'Approved Athletics spend' in _approve(app, row_id=2, cost=6).data

    assert 'XP restored' in _text(_reverse(app, row_id=1))
    assert _state(app)['statuses'] == ['Pending', 'Approved']


def test_a_discipline_raised_in_another_category_blocks_reversing_the_dot_under_it(mirror):
    """In-clan 0→1 then out-of-clan 1→2 of one Discipline are one rating track too."""
    app = _app()
    _seed(app, _HELD)
    _submit(app, 'Discipline (In-Clan)', 'Dominate', 'Mesmerize', 1)
    _approve(app, row_id=1, cost=5)
    _submit(app, 'Discipline (Out-of-Clan)', 'Dominate', 'Rationalize', 2)
    _approve(app, row_id=2, cost=7)
    before = _state(app)
    assert before['statuses'] == ['Approved', 'Approved']

    resp = _reverse(app, row_id=1)

    assert 'was approved assuming this spend already applied' in _text(resp)
    assert _state(app) == before


def test_which_categories_build_on_one_another():
    from app.db_service import _categories_on_one_track
    assert _categories_on_one_track('New Skill') == ['New Skill', 'Skill']
    assert _categories_on_one_track('Skill') == ['New Skill', 'Skill']
    assert _categories_on_one_track('Caitiff Discipline') == [
        'Caitiff Discipline', 'Discipline (In-Clan)', 'Discipline (Out-of-Clan)']
    for alone in ('Attribute', 'Humanity', 'Blood Potency', 'Loresheet', 'Skill Specialty',
                  'Blood Sorcery Ritual', 'Thin-Blood Alchemy Formula', 'Ghoul Discipline',
                  'Ingrained Discipline power', 'Advantage (Merit/Background)'):
        assert _categories_on_one_track(alone) == [alone]


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
def test_a_stale_reversal_cannot_reverse_a_same_second_reapproval(
        tmp_path, monkeypatch, mirror, backend):
    """With the clock frozen, a spend reversed and approved again at the same price while a
    second reversal waited for the lock has the same status, cost and review date as the one
    that request loaded. The audit trail still tells them apart."""
    monkeypatch.setattr(sys.modules['app.db_service'], '_now_str', lambda: '20261227 12:00:00')
    app = _backend_app(backend, tmp_path, monkeypatch)
    _approved_firearms(app)

    def reversed_and_approved_again():
        with app.app_context():
            assert 'XP restored' in _text(_reverse(app))
            assert b'Approved Firearms spend' in _approve(app).data
        mirror.reset_mock()

    undo = _interleave_at_the_lock(monkeypatch, reversed_and_approved_again)
    try:
        resp = _reverse(app)
    finally:
        undo()

    assert 'Cannot reverse' in _text(resp)
    state = _state(app)
    assert state['statuses'] == ['Approved'] and state['xp_spent'] == 3, 'the new approval stands'
    assert json.loads(state['sheet'])['skills']['firearms'] == 1
    assert state['reversals'] == 1, 'only the first reversal wrote an audit row'
    mirror.sync_reverse_spend.assert_not_called()
    mirror.sync_log_action.assert_not_called()


# ── The Turso adapter ────────────────────────────────────────────────────────

def _committed(server):
    """What is saved on the fake server, read on a connection of its own."""
    conn = server.sqlite()
    return {
        'statuses': [r[0] for r in conn.execute('SELECT status FROM spend_requests ORDER BY id')],
        'reversals': conn.execute(
            "SELECT count(*) FROM audit_log WHERE action_type = 'reverse_spend'").fetchone()[0],
        'sheet': conn.execute('SELECT character_data FROM character_drafts').fetchone()[0],
    }


def test_on_turso_a_failure_after_the_first_write_leaves_nothing_saved(tmp_path, monkeypatch, mirror):
    server = FakeTurso(tmp_path / 'turso.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _approved_firearms(app, wiki=True)
    before = _committed(server)
    assert before['statuses'] == ['Approved'] and before['reversals'] == 0
    mirror.reset_mock()
    monkeypatch.setattr(character_sheet, '_update_wiki_stats_section', _boom)
    server.calls.clear()

    resp = _reverse(app)

    assert 'Not reversed' in _text(resp)
    assert any(sql.startswith('UPDATE spend_requests') for sql in server.sql_sent()), (
        'the status write did happen')
    assert _committed(server) == before
    assert server.open_streams == 0
    mirror.sync_reverse_spend.assert_not_called()


def test_on_turso_the_reversal_is_saved_together_on_success(tmp_path, monkeypatch, mirror):
    server = FakeTurso(tmp_path / 'turso.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _approved_firearms(app)

    _reverse(app)

    saved = _committed(server)
    assert saved['statuses'] == ['Pending'] and saved['reversals'] == 1
    assert json.loads(saved['sheet'])['skills'].get('firearms', 0) == 0
    assert server.open_streams == 0


def test_a_commit_whose_reply_is_lost_is_not_reported_as_nothing_changed(tmp_path, monkeypatch, mirror):
    """COMMIT reached Turso, the answer did not come back: the reversal IS saved."""
    server = FakeTurso(tmp_path / 'lost.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    app.config['PROPAGATE_EXCEPTIONS'] = False
    _approved_firearms(app)
    mirror.reset_mock()
    delivered = server._urlopen
    dropped = []

    def lose_the_commit_reply(req, timeout=None):
        body = json.loads(req.data)
        response = delivered(req, timeout)
        if not dropped and any(r.get('stmt', {}).get('sql') == 'COMMIT' for r in body['requests']):
            dropped.append(True)
            raise ConnectionResetError('COMMIT applied but the response was lost')
        return response

    monkeypatch.setattr(turso_http.urllib.request, 'urlopen', lose_the_commit_reply)
    client = _staff(app)
    resp = client.post('/spends/1/reverse', data={})

    assert dropped
    assert resp.status_code == 500, "it must reach the app's error handler (alerting), not be hidden"
    saved = _committed(server)
    assert saved['statuses'] == ['Pending'] and saved['reversals'] == 1, 'the reversal really was saved'
    with client.session_transaction() as sess:
        flashed = [msg for _cat, msg in sess.get('_flashes', [])]
    assert any('may have been saved' in m for m in flashed)
    assert not any('Not reversed' in m or 'nothing was changed' in m for m in flashed)
    mirror.sync_reverse_spend.assert_not_called()
    mirror.sync_log_action.assert_not_called()


def test_a_commit_error_that_surely_did_not_apply_is_reported_as_not_reversed(
        tmp_path, monkeypatch, mirror):
    """A COMMIT the server refused (no may_have_applied marker) is a clean abort."""
    server = FakeTurso(tmp_path / 'refused.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _approved_firearms(app)
    before = _committed(server)
    mirror.reset_mock()
    real = db.session.commit

    def refused():
        db.session.rollback()
        raise OperationalError('COMMIT', {}, RuntimeError('refused'))

    monkeypatch.setattr(db.session, 'commit', refused)
    resp = _reverse(app)
    monkeypatch.setattr(db.session, 'commit', real)

    assert 'Not reversed' in _text(resp)
    assert _committed(server) == before
    mirror.sync_reverse_spend.assert_not_called()


# ── Reversal, then buying it again ───────────────────────────────────────────

def test_a_reversed_spend_can_be_approved_again(mirror):
    app = _app()
    _approved_firearms(app)
    _reverse(app)

    assert b'Approved Firearms spend' in _approve(app).data

    state = _state(app)
    assert state['statuses'] == ['Approved'] and state['xp_spent'] == 3
    assert json.loads(state['sheet'])['skills']['firearms'] == 1


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
@pytest.mark.parametrize('kind', ['power', 'ritual', 'loresheet dot'])
def test_after_a_reversal_the_item_can_be_bought_again_despite_the_repeat_purchase_refusal(
        tmp_path, monkeypatch, mirror, backend, kind):
    """#590 refuses a second purchase of what the sheet holds. A reversal takes it off the
    sheet in the same commit, so buying it again afterwards is not a repeat."""
    category, trait, power, new, cost = _NEW[kind]
    app = _backend_app(backend, tmp_path, monkeypatch)
    _seed(app, _HELD)
    _submit(app, category, trait, power, new)
    _approve(app, row_id=1, cost=cost)
    assert _held_count(json.loads(_state(app)['sheet']), category, trait, power, new) == 1

    _reverse(app, row_id=1)

    state = _state(app)
    assert state['statuses'] == ['Pending'] and state['xp_spent'] == 0
    assert _held_count(json.loads(state['sheet']), category, trait, power, new) == 0

    # The reversed request itself goes back through approval...
    assert b'Cannot approve' not in _approve(app, row_id=1, cost=cost).data
    assert _state(app)['statuses'] == ['Approved']
    # ...and, reversed once more, a brand-new request for the same item is not a repeat either.
    _reverse(app, row_id=1)
    _submit(app, category, trait, power, new)
    resp = _approve(app, row_id=2, cost=cost)
    assert b'Cannot approve' not in resp.data
    state = _state(app)
    assert state['statuses'] == ['Pending', 'Approved'] and state['xp_spent'] == cost
    assert _held_count(json.loads(state['sheet']), category, trait, power, new) == 1
