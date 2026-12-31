"""Reversing a spend is one commit: refund, sheet undo and audit row together (#589).

Before, the sheet undo was committed first, the refund (XP is derived from approved
spend rows) second and the audit entry third, so a crash in between could take the dot
off the sheet and leave its XP spent. And a refund went ahead while the sheet still
showed the purchase (#600): now staff are shown it first. What the confirm page lists is
tested in test_spend_reversal_plan.py.

Driven through the real routes; failures are injected with monkeypatch.
"""
import json
import re

import pytest
from sqlalchemy.exc import OperationalError

import app as app_module
from app import character_sheet
from app.blueprints import spends as spends_module
from app.db import CharacterDraft, DbAuditLog, DbSpendRequest, WikiPage, db
from tests.fake_turso import FakeTurso
from tests.test_spend_approval_atomic import (  # noqa: F401  (fixtures)
    NAME, _app, _approve, _boom, _catalogue, _seed, _staff,
    _submit_skill, _turso_app, mirror,
)


def _reverse(app, row_id=1, notes='Bought by mistake'):
    return _staff(app).post(f'/spends/{row_id}/reverse', data={'notes': notes},
                            follow_redirects=True)


def _confirm(app, page, row_id=1, notes='Bought by mistake', **answers):
    """Answer the confirm page `page`, as its form would."""
    fingerprint = re.search(rb'name="fingerprint" value="(\w+)"', page.data).group(1).decode()
    return _staff(app).post(f'/spends/{row_id}/reverse', follow_redirects=True,
                            data={'notes': notes, 'fingerprint': fingerprint, **answers})


def _refund_missing(app, row_id=1):
    """Reverse a purchase the sheet does not show: nothing happens until staff choose."""
    before = _state(app)
    page = _reverse(app, row_id)
    assert b'was not found on this sheet' in page.data
    assert _state(app) == before
    return _confirm(app, page, row_id, missing='refund')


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
    m.setattr(character_sheet, '_find_character_wiki_page', _boom)   # a database read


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


def test_an_ingrained_power_is_not_mistaken_for_a_later_dot(mirror):  # noqa: F811
    app, _ = _approved_skill()
    _later_approved(app, 'Ingrained Discipline power', 'Firearms', 1, 2, 'Compel')
    assert b'character sheet rolled back' in _reverse(app).data


# ── The sheet no longer holds exactly what the approval wrote (#600) ─────────

def _assert_refused(app, before, words):
    resp = _reverse(app)
    assert b'Cannot reverse' in resp.data and words in resp.data
    assert _state(app) == before


@pytest.mark.parametrize('category,trait,power,sheet', [
    ('Discipline (In-Clan)', 'Potence', 'Prowess',
     {'disciplines': [{'name': 'Prowess', 'discipline': 'potence', 'level': 4}]}),
    ('Ingrained Discipline power', 'Dominate', 'Compel',
     {'disciplines': [{'name': 'Compel', 'discipline': 'dominate', 'level': 3, 'source': 'ingrained'}]}),
    ('Blood Sorcery Ritual', 'Ward', '', {'rituals': [{'name': 'Ward', 'level': 4}]}),
    ('Skill Specialty', 'Animal Ken', 'Dogs', {'skill_specialties': {'Animal Ken': ['Dogs ']}}),
    ('Thin-Blood Alchemy Formula', 'Far Reach', '', {'rituals': [{'name': 'Far Reach', 'level': 2}]}),
    ('Loresheet', 'The Bahari', '', {'loresheet_purchases': [{'loresheet_id': 'Bahari', 'dot': 1}]}),
])
def test_each_kind_of_named_item_held_in_another_form_is_refused_and_one_already_gone_is_refunded(
        mirror, category, trait, power, sheet):  # noqa: F811
    app = _app()
    _seed(app, data=sheet)
    _later_approved(app, category, trait, 0, 1, power)
    _assert_refused(app, _state(app), b'still shows ' + trait.encode())
    _edit_sheet(app, lambda d: d.clear())
    assert b'sheet was not changed' in _refund_missing(app).data
    assert _state(app)['xp_spent'] == 0


@pytest.mark.parametrize('category,trait,power,sheet', [
    ('Attribute', 'Strength', '', {'attributes': {'strength': 'two'}}),
    ('Skill', 'Firearms', '', {'skills': 5}),
    ('Skill', 'Firearms', '', {'skills': {'firearms': 'two'}}),
    ('Humanity', 'Humanity', '', {'humanity': 'seven'}),
    ('Advantage (Merit/Background)', 'Resources', '', {'backgrounds': {'name': 'Resources', 'level': 1}}),
    ('Advantage (Merit/Background)', 'Resources', '', {'merits': [{'name': 'Resources', 'level': 'x'}]}),
    ('Skill Specialty', 'Firearms', 'Pistols', {'skillSpecialties': 5}),
    ('Discipline (In-Clan)', 'Potence', 'Prowess', {'disciplines': {'name': 'Prowess'}}),
    ('Blood Sorcery Ritual', 'Ward', '', {'rituals': 5}),
    ('Loresheet', 'Bahari', '', {'loresheet_purchases': {'dot': 1}}),
    ('Loresheet', 'Bahari', '', {'loresheet_purchases': [{'loresheet_id': 'bahari', 'dot': '1'}]}),
    ('Loresheet', 'Bahari', '', {'loresheet_purchases': [{'loresheet_id': 'bahari'}]}),
    ('Skill Specialty', 'Firearms', 'Pistols', {'skill_specialties': {'firearms': 'Pistols'}}),
    ('Skill Specialty', 'Firearms', 'Pistols', {'skillSpecialties': {'skill': 'Firearms', 'name': 'Pistols'}}),
    ('Skill Specialty', 'Firearms', 'Pistols', {'skillSpecialties': ['Pistols']}),
    ('Skill Specialty', 'Firearms', 'Pistols', {'skillSpecialties': [{'name': 'Pistols'}]}),
    ('Skill Specialty', 'Firearms', 'Pistols', {'predatorType': {'pickedSpecialties': ['Pistols']}}),
    ('Skill Specialty', 'Animal Ken', 'Dogs', {'skill_specialties': {'Animal Ken': [{'name': 'Dogs'}]}}),
    ('Ingrained Discipline power', 'Dominate', 'Compel', {'disciplines': ['Compel']}),
    ('Ingrained Discipline power', 'Dominate', 'Compel',
     {'disciplines': [{'name': 'Compel', 'source': 'ingrained', 'level': 1}]}),
    ('Discipline (In-Clan)', 'Potence', 'Prowess', {'disciplines': [{'discipline': 'potence', 'level': 1}]}),
    ('Blood Sorcery Ritual', 'Ward', '', {'rituals': [{'level': 1}]}),
    ('Advantage (Merit/Background)', 'Resources', '', {'merits': [{'level': 1}]}),
    ('Loresheet', 'Bahari', '', {'loresheet_purchases': [{'dot': 1}]}),
])
def test_a_damaged_part_is_refused_and_named_not_taken_for_gone(
        mirror, category, trait, power, sheet):  # noqa: F811
    app = _app()
    _seed(app, data=sheet)
    _later_approved(app, category, trait, 0, 1, power)
    _assert_refused(app, _state(app), f'holds {trait} ({category}) is damaged'.encode())


@pytest.mark.parametrize('sheet', ['[1]', '{not json'])
def test_a_sheet_that_cannot_be_read_at_all_is_refused(mirror, sheet):  # noqa: F811
    app, _ = _approved_skill()
    with app.app_context():
        CharacterDraft.query.one().character_data = sheet
        db.session.commit()
    assert b'cannot be read at all' in _reverse(app).data
    with app.app_context():
        assert DbSpendRequest.query.one().status == 'Approved'


@pytest.mark.parametrize('damage', [{'merits': ['oops']}, {'disciplines': 5}, {'humanity': 'seven'},
                                    {'skillSpecialties': 5}])
def test_damage_elsewhere_on_the_sheet_does_not_block_the_reversal(mirror, damage):  # noqa: F811
    app, _ = _approved_skill(wiki=True)
    wiki = _state(app)['wiki']
    _edit_sheet(app, lambda d: d.update(damage))
    assert b'character sheet rolled back' in _reverse(app).data
    state = _state(app)
    assert state['xp_spent'] == 0 and state['sheet']['skills'].get('firearms', 0) == 0
    if damage == {'merits': ['oops']}:
        assert state['wiki'] == wiki, 'the stats block could not be rebuilt, so it is left as it was'


def test_a_character_with_no_sheet_can_still_be_refunded(mirror):  # noqa: F811
    app = _app()
    _seed(app, draft=False)
    _submit_skill(app)
    _approve(app)
    page = _reverse(app)
    assert b'has no approved sheet on this site' in page.data
    assert b'sheet was not changed' in _confirm(app, page, missing='refund').data
    with app.app_context():
        assert DbSpendRequest.query.one().status == 'Pending'


def test_another_dot_of_the_same_loresheet_does_not_block_a_refund(mirror):  # noqa: F811
    app = _app()
    _seed(app, data={'loresheet_purchases': [{'loresheet_id': 'Bahari', 'dot': 1},
                                             {'name': 'Something imported'}]})
    _later_approved(app, 'Loresheet', 'Bahari', 0, 2)
    assert b'sheet was not changed' in _refund_missing(app).data


@pytest.mark.parametrize('predator', ['Siren', None])
def test_a_specialty_already_off_an_imported_sheet_is_refunded(mirror, predator):  # noqa: F811
    """A Realm of Darkness import stores the predator type as text: that is not damage."""
    from app.blueprints.player import _map_rod_to_cc
    sheet = _map_rod_to_cc({'name': NAME, 'predator_type': predator} if predator else {'name': NAME})
    assert isinstance(sheet['predatorType'], str)
    app = _app()
    _seed(app, data=sheet)
    _later_approved(app, 'Skill Specialty', 'Firearms', 0, 1, 'Pistols')
    assert b'sheet was not changed' in _refund_missing(app).data
    assert _state(app)['xp_spent'] == 0


def test_a_specialty_not_named_yet_does_not_block_a_refund(mirror):  # noqa: F811
    app = _app()
    _seed(app, data={'skillSpecialties': [{'skill': 'brawl', 'name': ''}]})
    _later_approved(app, 'Skill Specialty', 'Firearms', 0, 1, 'Pistols')
    assert b'sheet was not changed' in _refund_missing(app).data


def test_a_loresheet_entry_with_a_null_id_does_not_block_another(mirror):  # noqa: F811
    app = _app()
    _seed(app, data={'loresheet_purchases': [{'loresheet_id': None, 'name': 'Other', 'dot': 1},
                                             {'loresheet_id': 'Bahari', 'dot': 1}]})
    _later_approved(app, 'Loresheet', 'Bahari', 0, 1)
    assert b'character sheet rolled back' in _reverse(app).data
