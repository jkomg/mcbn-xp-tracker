"""Reversing a spend is one commit: refund, sheet undo and audit row together (#589).

Before, the sheet undo was committed first, the refund (XP is derived from approved
spend rows) second and the audit entry third, so a crash in between could take the dot
off the sheet and leave its XP spent. And when the sheet entry could not be found, the
refund stood with only a passing warning (#600): now the request carries a note.

Driven through the real routes; failures are injected with monkeypatch.
"""
import json

import pytest
from sqlalchemy.exc import OperationalError

import app as app_module
from app import character_sheet
from app.blueprints import spends as spends_module
from app.db import CharacterDraft, DbAuditLog, DbSpendRequest, WikiPage, db
from tests.fake_turso import FakeTurso
from tests.test_spend_approval_atomic import (  # noqa: F401  (fixtures)
    NAME, _app, _approve, _boom, _catalogue, _player, _seed, _staff, _submit_ingrained,
    _submit_skill, _turso_app, mirror,
)

NOTE = 'Sheet not updated by this reversal'


def _reverse(app, row_id=1, notes='Bought by mistake'):
    return _staff(app).post(f'/spends/{row_id}/reverse', data={'notes': notes},
                            follow_redirects=True)


def _state(app):
    with app.app_context():
        page = WikiPage.query.first()
        return {
            'rows': [(r.status, r.verified_cost, r.reviewed_by, r.st_notes)
                     for r in DbSpendRequest.query.order_by(DbSpendRequest.id)],
            'xp_spent': app_module.db_service.get_xp_totals(NAME)['total_spends'],
            'sheet': json.loads(CharacterDraft.query.one().character_data),
            'wiki': page.body_markdown if page else None,
            'audits': [a.details for a in DbAuditLog.query.filter_by(action_type='reverse_spend')],
        }


def _approved_skill(wiki=False):
    app = _app()
    _seed(app, wiki=wiki)
    _submit_skill(app)
    _approve(app)
    state = _state(app)
    assert state['rows'][0][0] == 'Approved' and state['xp_spent'] == 3
    assert state['sheet']['skills']['firearms'] == 1
    return app, state


def _edit_sheet(app, change):
    with app.app_context():
        draft = CharacterDraft.query.one()
        data = json.loads(draft.character_data)
        change(data)
        draft.character_data = json.dumps(data)
        db.session.commit()


def _later_approved(app, category, trait, current, new, power=''):
    """Another approved request, placed directly: only that it exists matters here."""
    with app.app_context():
        db.session.add(DbSpendRequest(
            timestamp='2026-12-30 12:00:00', character_name=NAME, spend_category=category,
            trait_name=trait, power_name=power, current_dots=current, new_dots=new,
            xp_cost=3, status='Approved', verified_cost=3))
        db.session.commit()


# ── Success ──────────────────────────────────────────────────────────────────

def test_a_reversal_refunds_undoes_the_sheet_and_audits_in_one_commit(mirror, monkeypatch):  # noqa: F811
    app, _ = _approved_skill(wiki=True)
    mirror.reset_mock()
    commits = []
    real = db.session.commit
    monkeypatch.setattr(db.session, 'commit', lambda: (commits.append(None), real())[1])

    resp = _reverse(app)

    assert b'XP restored, character sheet rolled back' in resp.data
    assert len(commits) == 1
    state = _state(app)
    assert state['rows'] == [('Pending', 0, '', 'Bought by mistake')]
    assert state['xp_spent'] == 0
    assert state['sheet']['skills'].get('firearms', 0) == 0
    assert len(state['audits']) == 1 and 'restoring 3 XP' in state['audits'][0]
    assert 'approved by Tester' in state['audits'][0]
    mirror.sync_reverse_spend.assert_called_once()
    assert mirror.sync_log_action.call_args.kwargs['details'] == state['audits'][0]


# ── Failure: nothing is saved ────────────────────────────────────────────────

def _break_wiki(m):
    m.setattr(character_sheet, '_update_wiki_stats_section', _boom)


def _break_audit(m):
    m.setattr(app_module.db_service, 'stage_audit_row', _boom)


@pytest.mark.parametrize('breaks', [_break_wiki, _break_audit])
def test_a_failure_part_way_leaves_the_spend_approved_and_the_sheet_alone(
        mirror, monkeypatch, breaks):  # noqa: F811
    app, before = _approved_skill(wiki=True)
    mirror.reset_mock()
    with monkeypatch.context() as m:
        breaks(m)
        resp = _reverse(app)

    assert b'Not reversed' in resp.data and b'no XP was restored' in resp.data
    assert _state(app) == before
    mirror.sync_reverse_spend.assert_not_called()
    mirror.sync_log_action.assert_not_called()
    # and it can be reversed once the cause is gone
    assert b'character sheet rolled back' in _reverse(app).data


@pytest.mark.parametrize('failing_commit', [1, 2])
def test_no_commit_can_fail_and_leave_the_reversal_half_done(mirror, monkeypatch, failing_commit):  # noqa: F811
    """The #589 crash: whichever commit fails, the dot and its XP go together."""
    app, before = _approved_skill()
    real = db.session.commit
    calls = []

    def flaky():
        calls.append(None)
        if len(calls) == failing_commit:
            raise RuntimeError('database went away')
        return real()

    with monkeypatch.context() as m:
        m.setattr(db.session, 'commit', flaky)
        try:
            _reverse(app)
        except RuntimeError:
            pass
    state = _state(app)
    has_dot = state['sheet']['skills'].get('firearms', 0) == 1
    assert has_dot == (state['xp_spent'] == 3)
    if failing_commit == 1:
        assert state == before


def test_a_commit_that_may_have_been_saved_does_not_claim_nothing_changed(mirror, monkeypatch):  # noqa: F811
    app, _ = _approved_skill()
    mirror.reset_mock()
    lost = OperationalError('COMMIT', {}, Exception('reply lost'))
    lost.orig.may_have_applied = True

    def commit():
        raise lost

    client = _staff(app)
    with monkeypatch.context() as m:
        m.setattr(db.session, 'commit', commit)
        m.setitem(app.config, 'PROPAGATE_EXCEPTIONS', False)     # as in production
        assert client.post('/spends/1/reverse', data={}).status_code == 500
    page = client.get('/spends/history').data
    assert b'The reversal may have been saved' in page and b'Not reversed' not in page
    mirror.sync_reverse_spend.assert_not_called()


def test_on_turso_a_failure_after_the_first_write_saves_nothing(tmp_path, monkeypatch, mirror):  # noqa: F811
    server = FakeTurso(tmp_path / 'turso.sqlite')
    server.install(monkeypatch)
    app = _turso_app(server)
    _seed(app)
    _submit_skill(app)
    _approve(app)
    before = _state(app)
    server.calls.clear()
    with monkeypatch.context() as m:
        _break_audit(m)
        _reverse(app)

    assert any(sql.startswith('UPDATE spend_requests') for sql in server.sql_sent())
    assert _state(app) == before
    assert server.open_streams == 0
    assert b'character sheet rolled back' in _reverse(app).data
    assert _state(app)['xp_spent'] == 0


# ── Refusals ─────────────────────────────────────────────────────────────────

def test_a_second_reversal_that_arrives_late_changes_nothing(mirror, monkeypatch):  # noqa: F811
    """Another staff member reverses it after this request has started."""
    app, _ = _approved_skill()
    original = spends_module._reverse_in_one_commit
    ran = []

    def interleaved(*args):
        if not ran:
            ran.append(True)
            _reverse(app, notes='first')
        return original(*args)

    monkeypatch.setattr(spends_module, '_reverse_in_one_commit', interleaved)
    resp = _reverse(app, notes='second')

    assert b'Only an approved spend request can be reversed' in resp.data
    state = _state(app)
    assert state['rows'] == [('Pending', 0, '', 'first')] and len(state['audits']) == 1


@pytest.mark.parametrize('category', ['Skill', 'New Skill'])
def test_a_dot_a_later_approved_skill_dot_stands_on_is_not_refunded(mirror, category):  # noqa: F811
    app, _ = _approved_skill()          # New Skill 0→1
    _later_approved(app, category, 'Firearms', 1, 2)
    before = _state(app)

    resp = _reverse(app)

    assert b'reverse it first' in resp.data
    assert _state(app) == before


def test_a_later_dot_under_another_discipline_category_blocks_too(mirror):  # noqa: F811
    app = _app()
    _seed(app)
    _later_approved(app, 'Ghoul Discipline', 'Potence', 0, 1, 'Lethal Body')
    _later_approved(app, 'Discipline (In-Clan)', 'Potence', 1, 2, 'Prowess')
    before = _state(app)
    assert b'reverse it first' in _reverse(app).data
    assert _state(app) == before


def test_a_later_specialty_or_ingrained_power_is_not_mistaken_for_a_later_dot(mirror):  # noqa: F811
    """They share the trait name but are other things on the sheet, not the next dot."""
    app, _ = _approved_skill()
    _later_approved(app, 'Skill Specialty', 'Firearms', 1, 1, 'Pistols')
    _later_approved(app, 'Ingrained Discipline power', 'Firearms', 1, 2, 'Compel')
    assert b'character sheet rolled back' in _reverse(app).data


# ── The sheet entry cannot be undone (#600) ──────────────────────────────────

def _assert_refunded_with_a_note(app, resp):
    assert b'character sheet was NOT changed' in resp.data
    assert b'may be refused' in resp.data
    state = _state(app)
    status, _cost, _by, note = state['rows'][0]
    assert status == 'Pending' and state['xp_spent'] == 0
    assert note.startswith('Bought by mistake') and NOTE in note
    assert NOTE in state['audits'][0]
    assert NOTE in _staff(app).get('/spends/1').get_data(as_text=True)
    return state


def test_a_hand_edited_entry_is_left_alone_and_the_request_says_so(mirror):  # noqa: F811
    app, _ = _approved_skill()
    mirror.reset_mock()
    _edit_sheet(app, lambda d: d['skills'].update(firearms=3))

    state = _assert_refunded_with_a_note(app, _reverse(app))

    assert state['sheet']['skills']['firearms'] == 3
    assert NOTE in mirror.sync_reverse_spend.call_args.kwargs['notes']


def test_a_malformed_sheet_does_not_block_the_refund(mirror):  # noqa: F811
    app = _app()
    _seed(app)
    _submit_ingrained(app)
    _approve(app, cost=3)
    assert _state(app)['rows'][0][0] == 'Approved'
    _edit_sheet(app, lambda d: d.update(disciplines=5))

    state = _assert_refunded_with_a_note(app, _reverse(app))
    assert state['sheet']['disciplines'] == 5


def test_an_ordinary_reversal_leaves_no_sheet_note(mirror):  # noqa: F811
    app, _ = _approved_skill()
    _reverse(app)
    assert NOTE not in _state(app)['rows'][0][3]


def test_a_player_page_still_works_after_a_noted_reversal(mirror):  # noqa: F811
    app, _ = _approved_skill()
    _edit_sheet(app, lambda d: d['skills'].pop('firearms'))
    _reverse(app)
    assert _player(app).get(f'/player/{NAME}').status_code == 200
