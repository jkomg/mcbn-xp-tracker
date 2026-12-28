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


def _submit_any(app, category, trait, current, new, power='', name=NAME):
    resp = _player(app).post(f'/player/{name}/spend', data={
        'spend_category': category, 'trait_name': trait, 'current_dots': str(current),
        'new_dots': str(new), 'power_name': power, 'justification': 'Downtime'},
        follow_redirects=True)
    assert b'Spend request submitted' in resp.data, resp.data.decode()[-1500:]


def _buy(app, spec, row_id, name=NAME):
    """Submit and approve one purchase through the real routes."""
    category, trait, current, new, power, cost = spec
    _submit_any(app, category, trait, current, new, power, name)
    _approve(app, row_id=row_id, cost=cost)
    with app.app_context():
        assert db.session.get(DbSpendRequest, row_id).status == 'Approved'


# (sheet, earlier purchase, later purchase that stands on it or shares its trait). Every
# one was reproduced by the code review as a reversal that refunded XP while the later
# spend stood; none needs any knowledge of why they are related.
_LATER_STANDS = {
    'skill raised in another category': (
        None, ('New Skill', 'Firearms', 0, 1, '', 3), ('Skill', 'Firearms', 1, 2, '', 6)),
    'advantage under another label': (
        {}, ('Advantage (Merit/Background)', 'Status', 0, 1, 'Tremere', 3),
        ('Advantage (Merit/Background)', 'Status (Tremere)', 1, 2, '', 3)),
    'humanity under another label': (
        {'humanity': 5}, ('Humanity', 'Humanity', 5, 6, '', 12),
        ('Humanity', 'humanity rating', 6, 7, '', 14)),
    'blood potency under another label': (
        {'bloodPotency': 0}, ('Blood Potency', 'Blood Potency', 0, 1, '', 10),
        ('Blood Potency', 'BP', 1, 2, '', 20)),
    'ghoul power under a vampire one': (
        {'clan': 'Ventrue'}, ('Ghoul Discipline', 'Dominate', 0, 1, 'Compel', 10),
        ('Discipline (In-Clan)', 'Dominate', 1, 2, 'Mesmerize', 10)),
    'specialty of a skill': (
        {'skills': {}}, ('New Skill', 'Firearms', 0, 1, '', 3),
        ('Skill Specialty', 'Firearms', 0, 1, 'Pistols', 3)),
    'discipline power of the same discipline': (
        {}, ('Discipline (In-Clan)', 'Dominate', 0, 1, 'Compel', 5),
        ('Discipline (In-Clan)', 'Dominate', 0, 1, 'Mesmerize', 5)),
    'unrelated Status faction': (
        {}, ('Advantage (Merit/Background)', 'Status', 0, 1, 'Tremere', 3),
        ('Advantage (Merit/Background)', 'Status', 1, 2, 'Anarch', 3)),
}


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
@pytest.mark.parametrize('case', sorted(_LATER_STANDS))
def test_an_earlier_spend_cannot_be_reversed_while_a_later_one_stands(
        tmp_path, monkeypatch, mirror, backend, case):
    """Last in, first out: whatever the later spend rests on, the earlier one is refused
    until it is reversed; then the earlier one reverses too."""
    sheet, first, second = _LATER_STANDS[case]
    app = _backend_app(backend, tmp_path, monkeypatch)
    _seed(app, sheet)
    _buy(app, first, 1)
    _buy(app, second, 2)
    before = _state(app)
    mirror.reset_mock()

    resp = _reverse(app, row_id=1)

    text = _text(resp)
    assert 'approved after it that must be reversed first' in text
    assert 'request #2' in text
    assert _state(app) == before
    assert before['statuses'] == ['Approved', 'Approved'] and before['xp_spent'] > 0
    mirror.sync_reverse_spend.assert_not_called()

    assert 'XP restored' in _text(_reverse(app, row_id=2))
    assert 'XP restored' in _text(_reverse(app, row_id=1))
    after = _state(app)
    assert after['statuses'] == ['Pending', 'Pending'] and after['xp_spent'] == 0
    assert after['reversals'] == 2


def _real_catalogue_or_skip():
    import os
    from app import cc_ingrained_powers as ingrained
    if os.path.exists(ingrained._CATALOG_JSON):
        return
    if os.environ.get('REQUIRE_LORESHEET_CATALOG'):
        pytest.fail('the Discipline power catalogue is missing (npm run catalog)')
    pytest.skip('the Discipline power catalogue is not generated')


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
def test_an_ingrained_power_blocks_reversing_the_discipline_it_needs(
        tmp_path, monkeypatch, mirror, backend):
    _real_catalogue_or_skip()
    ingrained_flaw = {'flaws': [{'name': 'Ingrained Discipline', 'level': 2, 'detail': 'Animalism'}]}
    app = _backend_app(backend, tmp_path, monkeypatch)
    _seed(app, ingrained_flaw)
    _buy(app, ('Discipline (In-Clan)', 'Fortitude', 0, 1, 'Resilience', 5), 1)
    _buy(app, ('Ingrained Discipline power', 'Animalism', 0, 2, 'Leash the Beast', 10), 2)
    before = _state(app)

    assert 'approved after it that must be reversed first' in _text(_reverse(app, row_id=1))
    assert _state(app) == before
    assert 'XP restored' in _text(_reverse(app, row_id=2))
    assert 'XP restored' in _text(_reverse(app, row_id=1))


def test_an_older_spend_nothing_depends_on_is_refused_while_a_newer_one_is_approved(mirror):
    """The price of the rule, by design: no knowledge of the game's rules, so an older spend
    of the character is refused while any newer one stands, related or not."""
    app = _app()
    _approved_firearms(app)
    _submit_any(app, 'Skill', 'Athletics', 1, 2)               # the sheet holds Athletics 1
    _approve(app, row_id=2, cost=6)

    resp = _reverse(app, row_id=1)

    assert 'Athletics (1→2, request #2)' in _text(resp)
    assert _state(app)['statuses'] == ['Approved', 'Approved']
    assert 'XP restored' in _text(_reverse(app, row_id=2))
    assert 'XP restored' in _text(_reverse(app, row_id=1))


def _seed_other_character(app, name='Second One'):
    with app.app_context():
        from app.db import CharacterDraft, DbCharacter
        char = DbCharacter(character_name=name, player_discord='111', active=True,
                           status='active', creation_xp=100)
        db.session.add(char)
        db.session.flush()
        db.session.add(CharacterDraft(
            player_discord_id='111', character_name=name, status='approved',
            roster_character_id=char.id, character_data=json.dumps({'clan': 'Ventrue', 'skills': {}})))
        db.session.commit()


def test_another_characters_spends_never_block_a_reversal(mirror):
    app = _app()
    _approved_firearms(app)
    _seed_other_character(app)
    _buy(app, ('New Skill', 'Firearms', 0, 1, '', 3), 2, name='Second One')

    assert 'XP restored' in _text(_reverse(app, row_id=1))
    assert _state(app)['statuses'] == ['Pending', 'Approved']


def test_spends_approved_in_the_same_second_are_ordered_by_the_audit_log(monkeypatch, mirror):
    """Approved 2 then 1 within one second: the review dates tie and request 1 has the lower
    id, yet request 2 was approved first, so request 2 is the one that is refused."""
    monkeypatch.setattr(sys.modules['app.db_service'], '_now_str', lambda: '20261227 12:00:00')
    app = _app()
    _seed(app)
    _submit_skill(app)                                           # request 1: Firearms
    _submit_any(app, 'New Skill', 'Medicine', 0, 1)              # request 2: Medicine
    _approve(app, row_id=2, cost=3)
    _approve(app, row_id=1, cost=3)
    before = _state(app)

    assert 'Firearms (0→1, request #1)' in _text(_reverse(app, row_id=2))   # approved first
    assert _state(app) == before
    assert 'XP restored' in _text(_reverse(app, row_id=1))                  # approved last
    assert 'XP restored' in _text(_reverse(app, row_id=2))
    assert _state(app)['statuses'] == ['Pending', 'Pending']


def _strip_approval_tags(app, spend_id):
    """Make a spend's approval look as it did before the audit entries were tagged."""
    with app.app_context():
        for entry in DbAuditLog.query.filter_by(action_type='approve_spend'):
            entry.details = entry.details.replace(f' [spend #{spend_id}]', '')
        db.session.commit()


def test_an_approval_from_before_the_tags_counts_as_earlier_than_a_tagged_one(monkeypatch, mirror):
    app = _app()
    _approved_firearms(app)
    _submit_any(app, 'New Skill', 'Medicine', 0, 1)
    _approve(app, row_id=2, cost=3)
    _strip_approval_tags(app, 1)                                 # request 1 predates the tags

    assert 'request #2' in _text(_reverse(app, row_id=1))
    assert 'XP restored' in _text(_reverse(app, row_id=2))
    assert 'XP restored' in _text(_reverse(app, row_id=1))


def test_two_approvals_from_before_the_tags_are_ordered_by_date_and_a_tie_is_refused(mirror):
    app = _app()
    _seed(app)
    _submit_skill(app)
    _submit_any(app, 'New Skill', 'Medicine', 0, 1)
    _submit_any(app, 'New Skill', 'Stealth', 0, 1)
    for rid in (1, 2, 3):
        _approve(app, row_id=rid, cost=3)
    with app.app_context():                    # as an old database would hold them
        for rid, when in {1: '20261227 12:00:00', 2: '20261227 12:00:00',
                          3: '20261227 12:00:05'}.items():
            db.session.get(DbSpendRequest, rid).review_date = when
        db.session.commit()
    for rid in (1, 2, 3):
        _strip_approval_tags(app, rid)
    before = _state(app)

    resp = _text(_reverse(app, row_id=2))
    assert 'request #3' in resp and 'request #1' in resp         # later date, and the tie
    assert 'cannot be told' in resp and 'Ask a developer' in resp
    assert 'request #3' in _text(_reverse(app, row_id=1))
    assert _state(app) == before
    assert 'XP restored' in _text(_reverse(app, row_id=3))      # provably the latest
    # 1 and 2 were approved in the same second, before approvals were tagged: neither can
    # be shown to be first, so neither is reversed here.
    again = _text(_reverse(app, row_id=2))
    assert 'cannot be told' in again and 'request #1' in again
    assert 'cannot be told' in _text(_reverse(app, row_id=1))
    assert _state(app)['statuses'] == ['Approved', 'Approved', 'Pending']


# The code review's reproductions: approved in the opposite order to their request numbers,
# within one second, before approvals were tagged. Ordering them by request number refunded
# the prerequisite while the upgrade stood.
_LEGACY_TIES = {
    'strength': (
        {'attributes': {'strength': 1}},
        ('Attribute', 'Strength', 1, 2, '', 10), ('Attribute', 'Strength', 2, 3, '', 15)),
    'skill': (
        None, ('New Skill', 'Firearms', 0, 1, '', 3), ('Skill', 'Firearms', 1, 2, '', 6)),
}


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
@pytest.mark.parametrize('case', sorted(_LEGACY_TIES))
def test_same_second_approvals_from_before_the_tags_are_never_ordered_by_request_number(
        tmp_path, monkeypatch, mirror, backend, case):
    sheet, prerequisite, upgrade = _LEGACY_TIES[case]
    _frozen_clock(monkeypatch)
    app = _backend_app(backend, tmp_path, monkeypatch)
    _seed(app, sheet)
    # request 1 is the upgrade and request 2 its prerequisite, but the prerequisite is
    # approved first
    _submit_any(app, *_submit_args(upgrade))
    _submit_any(app, *_submit_args(prerequisite))
    _approve(app, row_id=2, cost=prerequisite[5])
    _approve(app, row_id=1, cost=upgrade[5])
    _strip_approval_tags(app, 1)
    _strip_approval_tags(app, 2)
    before = _state(app)
    assert before['statuses'] == ['Approved', 'Approved']
    mirror.reset_mock()

    resp = _text(_reverse(app, row_id=2))

    assert 'cannot be told' in resp and 'request #1' in resp
    assert _state(app) == before
    mirror.sync_reverse_spend.assert_not_called()


def _submit_args(spec):
    category, trait, current, new, power, _cost = spec
    return category, trait, current, new, power


def test_tagged_same_second_approvals_are_still_ordered_exactly_when_an_older_one_is_untagged(
        monkeypatch, mirror):
    """An untagged approval is provably older than a tagged one, whatever the dates say."""
    _frozen_clock(monkeypatch)
    app = _app()
    _seed(app)
    _submit_skill(app)
    _submit_any(app, 'New Skill', 'Medicine', 0, 1)
    _approve(app, row_id=2, cost=3)
    _approve(app, row_id=1, cost=3)
    _strip_approval_tags(app, 2)                  # request 2 predates the tags, 1 does not

    assert 'XP restored' in _text(_reverse(app, row_id=1))      # 2 is earlier: no block
    assert 'XP restored' in _text(_reverse(app, row_id=2))


# ── Names are compared in Python, not with SQL lower() (code review round 4) ───────────

def _raise_firearms(app, name=NAME):
    """Request 2: Firearms 1→2, as a `Skill` (the first dot was a `New Skill`)."""
    _submit_any(app, 'Skill', 'Firearms', 1, 2, name=name)
    assert b'Approved Firearms spend' in _approve(app, row_id=2, cost=6).data


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
@pytest.mark.parametrize('new_name', ['Éva', 'Ivan Prime', 'ÉVA ÅNGSTRÖM'])
def test_a_character_renamed_after_its_approvals_still_has_its_order_checked(
        tmp_path, monkeypatch, mirror, backend, new_name):
    """SQLite and libsql lower() only ASCII, so a stored "Éva" never equalled Python's "éva",
    the later approval was not found and the earlier one was refunded under it."""
    app = _backend_app(backend, tmp_path, monkeypatch)
    _approved_firearms(app)
    _raise_firearms(app)
    with app.app_context():
        app_module.db_service.rename_character(NAME, new_name)
    before = _state_for(app, new_name)
    mirror.reset_mock()

    resp = _reverse(app, row_id=1)

    assert 'approved after it that must be reversed first' in _text(resp)
    assert 'request #2' in _text(resp)
    assert _state_for(app, new_name) == before
    assert before['statuses'] == ['Approved', 'Approved'] and before['xp_spent'] == 9
    mirror.sync_reverse_spend.assert_not_called()
    _reverse(app, row_id=2)                                  # newest first still works
    assert _state_for(app, new_name)['statuses'] == ['Approved', 'Pending']


def _state_for(app, name):
    with app.app_context():
        return {
            'statuses': [r.status for r in DbSpendRequest.query.order_by(DbSpendRequest.id)],
            'xp_spent': sum(r.verified_cost or 0 for r in DbSpendRequest.query
                            if (r.status or '').lower() == 'approved'),
            'reversals': DbAuditLog.query.filter_by(action_type='reverse_spend').count(),
        }


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
def test_a_spelling_of_the_name_in_another_case_still_counts_as_the_same_character(
        tmp_path, monkeypatch, mirror, backend):
    """The player form stores the name as it was typed in the URL."""
    app = _backend_app(backend, tmp_path, monkeypatch)
    _approved_firearms(app)
    _raise_firearms(app, name=NAME.upper())
    with app.app_context():
        assert db.session.get(DbSpendRequest, 2).character_name == NAME.upper()

    assert 'request #2' in _text(_reverse(app, row_id=1))
    assert _state(app)['statuses'] == ['Approved', 'Approved']


def test_the_name_comparison_is_unicode_aware_and_ignores_case_and_edge_spaces():
    from app.db_service import _name_key
    assert _name_key('Éva') == _name_key('éva') == _name_key('ÉVA') == _name_key('  Éva ')
    assert _name_key('E\u0301va') == _name_key('Éva')                      # combining accent
    assert _name_key('Ｉron Ivan') == _name_key('iron ivan')               # full-width letter
    assert _name_key('Straße') == _name_key('STRASSE')
    assert _name_key(None) == '' and _name_key('Iron Ivan') != _name_key('Iron Ivanson')


def test_the_refusal_says_so_when_what_blocks_it_cannot_be_reversed_either(monkeypatch, mirror):
    """An older untagged approval is blocked by two same-second untagged ones that cannot be
    reversed: "reverse them first" would be no way out, so the message says that."""
    app = _app()
    _seed(app)
    _submit_skill(app)
    _submit_any(app, 'New Skill', 'Medicine', 0, 1)
    _submit_any(app, 'New Skill', 'Stealth', 0, 1)
    for rid in (1, 2, 3):
        _approve(app, row_id=rid, cost=3)
    with app.app_context():
        for rid, when in {1: '20261227 11:00:00', 2: '20261227 12:00:00',
                          3: '20261227 12:00:00'}.items():
            db.session.get(DbSpendRequest, rid).review_date = when
        db.session.commit()
    for rid in (1, 2, 3):
        _strip_approval_tags(app, rid)
    before = _state(app)

    older = _text(_reverse(app, row_id=1))

    assert 'request #2' in older and 'request #3' in older
    assert 'Request #2, #3 cannot be reversed here' in older
    assert 'So this one cannot be reversed either' in older and 'Ask a developer' in older
    tied = _text(_reverse(app, row_id=2))
    assert 'Request #3 cannot be reversed here' in tied and 'Neither can this one' in tied
    assert _state(app) == before


# ── The same-second reapproval race (the review's P2) ────────────────────────

def _once_before(monkeypatch, target, name, action):
    """Run `action()` once, just before the first call of target.name."""
    original = getattr(target, name)
    ran = []

    def wrapper(*args, **kwargs):
        if not ran:
            ran.append(True)
            action()
        return original(*args, **kwargs)

    monkeypatch.setattr(target, name, wrapper)


def _frozen_clock(monkeypatch):
    monkeypatch.setattr(sys.modules['app.db_service'], '_now_str', lambda: '20261227 12:00:00')


def _reversed_and_approved_again(app, mirror):
    def action():
        with app.app_context():
            assert 'XP restored' in _text(_reverse(app))
            assert b'Approved Firearms spend' in _approve(app).data
        mirror.reset_mock()
    return action


def _assert_new_approval_stands(app, mirror, resp):
    assert 'Cannot reverse' in _text(resp)
    state = _state(app)
    assert state['statuses'] == ['Approved'] and state['xp_spent'] == 3, 'the new approval stands'
    assert json.loads(state['sheet'])['skills']['firearms'] == 1
    assert state['reversals'] == 1, 'only the first reversal wrote an audit row'
    mirror.sync_reverse_spend.assert_not_called()
    mirror.sync_log_action.assert_not_called()


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
def test_a_stale_reversal_cannot_reverse_a_same_second_reapproval_at_the_lock(
        tmp_path, monkeypatch, mirror, backend):
    _frozen_clock(monkeypatch)
    app = _backend_app(backend, tmp_path, monkeypatch)
    _approved_firearms(app)
    undo = _interleave_at_the_lock(monkeypatch, _reversed_and_approved_again(app, mirror))
    try:
        resp = _reverse(app)
    finally:
        undo()
    _assert_new_approval_stands(app, mirror, resp)


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
def test_a_stale_reversal_cannot_reverse_a_same_second_reapproval_between_the_first_reads(
        tmp_path, monkeypatch, mirror, backend):
    """After the route took its generation but before it read the spend (the window the
    review's second round reproduced with the token read after the snapshot)."""
    _frozen_clock(monkeypatch)
    app = _backend_app(backend, tmp_path, monkeypatch)
    _approved_firearms(app)
    _once_before(monkeypatch, app_module.db_service, 'get_spend_by_row',
                 _reversed_and_approved_again(app, mirror))
    resp = _reverse(app)
    _assert_new_approval_stands(app, mirror, resp)


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
def test_a_reversal_that_starts_after_a_reapproval_reverses_that_approval_coherently(
        tmp_path, monkeypatch, mirror, backend):
    """Before the route has read anything there is nothing stale: it is simply a reversal of
    the spend as it now stands, and everything it writes describes that approval."""
    _frozen_clock(monkeypatch)
    app = _backend_app(backend, tmp_path, monkeypatch)
    _approved_firearms(app)
    _once_before(monkeypatch, app_module.db_service, 'approval_generation',
                 _reversed_and_approved_again(app, mirror))
    mirror.reset_mock()
    resp = _reverse(app)

    assert 'XP restored, character sheet rolled back' in _text(resp)
    state = _state(app)
    assert state['statuses'] == ['Pending'] and state['xp_spent'] == 0
    assert json.loads(state['sheet'])['skills'].get('firearms', 0) == 0
    assert state['reversals'] == 2
    mirror.sync_reverse_spend.assert_called_once()


# ── The Sheets audit mirror matches the database text (code review round 3) ─────────

def _mirrored_audit(mirror):
    from app.models import AuditEntry
    return [AuditEntry(timestamp='', staff_user=c.kwargs['staff_user'],
                       action_type=c.kwargs['action_type'], target_character=c.kwargs['target'],
                       details=c.kwargs['details'])
            for c in mirror.sync_log_action.call_args_list]


def _reconcile_audit_appended(app, mirror):
    """Run the real reconcile against a Sheets holding exactly what the mirror was sent."""
    from app.sheets_sync import SheetsSyncWorker
    from tests.test_sheets_reconcile_pairing import FakeSheets
    with app.app_context():
        # Every other kind of entry (a player's submission) is taken as already mirrored, so
        # only what the approval and reversal routes send is under test.
        others = [e for e in app_module.db_service.get_all_audit_entries()
                  if e.action_type not in ('approve_spend', 'reverse_spend')]
    sheets = FakeSheets(audit=others + _mirrored_audit(mirror))
    with app.app_context():
        summary = SheetsSyncWorker(sheets).reconcile(app_module.db_service)
    return summary, sheets


def test_the_mirrored_audit_text_is_the_text_the_database_holds(mirror):
    """Single approval, bulk approval and reversal each send the mirror the stored text, so the
    reconciliation (it matches on the first 80 characters) appends nothing."""
    app = _app()
    _seed(app)
    _submit_skill(app)
    _submit_any(app, 'New Skill', 'Medicine', 0, 1)
    _approve(app, row_id=1, cost=3)
    assert b'Approved 1 spend request' in _staff(app).post(
        '/spends/bulk-approve', data={'spend_ids': ['2']}, follow_redirects=True).data
    _reverse(app, row_id=2)

    summary, sheets = _reconcile_audit_appended(app, mirror)

    assert summary['audit_appended'] == 0, [e.details for e in sheets.appended_audit]
    assert summary['errors'] == []
    sent = _mirrored_audit(mirror)
    assert [e.action_type for e in sent] == ['approve_spend', 'approve_spend', 'reverse_spend']
    with app.app_context():
        stored = [(e.action_type, e.details) for e in DbAuditLog.query.order_by(DbAuditLog.id)
                  if e.action_type in ('approve_spend', 'reverse_spend')]
    assert [(e.action_type, e.details) for e in sent] == stored
    assert stored[0][1].endswith(' [spend #1]') and stored[1][1].endswith(' [spend #2]')


def test_a_renamed_approval_is_mirrored_with_the_text_the_database_holds(mirror):
    app = _app()
    _seed(app)
    _submit_skill(app)
    resp = _approve(app, row_id=1, cost=3, trait_name='Firearm')
    with app.app_context():
        assert db.session.get(DbSpendRequest, 1).status == 'Approved', _text(resp)[-800:]

    summary, _sheets = _reconcile_audit_appended(app, mirror)

    assert summary['audit_appended'] == 0
    assert 'renamed from' in _mirrored_audit(mirror)[0].details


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


# ── The sheet lookups compare names in Python too (round 6) ──────────────────────────

def _sheet_and_state(app):
    """Everything a reversal writes, for a character whose name is no longer NAME."""
    with app.app_context():
        from app.db import CharacterDraft
        return {
            'statuses': [r.status for r in DbSpendRequest.query.order_by(DbSpendRequest.id)],
            'xp_spent': sum(r.verified_cost or 0 for r in DbSpendRequest.query
                            if (r.status or '').lower() == 'approved'),
            'sheet': CharacterDraft.query.filter_by(status='approved').one().character_data,
            'reversals': DbAuditLog.query.filter_by(action_type='reverse_spend').count(),
        }


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
@pytest.mark.parametrize('new_name', ['Éva', 'ÉVA ÅNGSTRÖM'])
def test_a_renamed_character_with_a_non_ascii_capital_has_its_sheet_entry_removed(
        tmp_path, monkeypatch, mirror, backend, new_name):
    """SQL lower() missed "Éva": the XP was refunded and the Firearms dot stayed on the sheet."""
    app = _backend_app(backend, tmp_path, monkeypatch)
    _approved_firearms(app)
    with app.app_context():
        app_module.db_service.rename_character(NAME, new_name)
    assert json.loads(_sheet_and_state(app)['sheet'])['skills']['firearms'] == 1

    resp = _reverse(app, row_id=1)

    assert 'XP restored, character sheet rolled back' in _text(resp)
    state = _sheet_and_state(app)
    assert state['statuses'] == ['Pending'] and state['xp_spent'] == 0 and state['reversals'] == 1
    assert not json.loads(state['sheet'])['skills'].get('firearms')


@pytest.mark.parametrize('backend', ['sqlite', 'turso'])
def test_a_name_that_matches_two_sheets_refuses_before_any_refund(
        tmp_path, monkeypatch, mirror, backend):
    """Which sheet's entry to remove cannot be told, so nothing is refunded or committed."""
    app = _backend_app(backend, tmp_path, monkeypatch)
    _approved_firearms(app)
    with app.app_context():
        from app.db import DbCharacter
        app_module.db_service.rename_character(NAME, 'Éva')
        db.session.add(DbCharacter(character_name='éva', player_discord='222', active=True,
                                   status='active', creation_xp=100))
        db.session.get(DbSpendRequest, 1).character_name = 'ÉVA'    # as typed in the player URL
        db.session.commit()
    before = _sheet_and_state(app)
    mirror.reset_mock()

    resp = _reverse(app, row_id=1)

    assert 'matches more than one character sheet' in _text(resp)
    assert 'Ask a developer' in _text(resp)
    assert _sheet_and_state(app) == before
    assert before['statuses'] == ['Approved'] and before['xp_spent'] == 3 and before['reversals'] == 0
    mirror.sync_reverse_spend.assert_not_called()
    mirror.sync_log_action.assert_not_called()
