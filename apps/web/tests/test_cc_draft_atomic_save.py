"""Conditional (expected-status) saves on PUT /api/cc/characters/<id>.

The landing page's "Save and start new" reads a stored draft, sees it is still
`draft` or `revision_requested`, and then PUTs over it. A submission landing
between those two requests used to be overwritten, because the PUT had no
status precondition. The PUT now accepts an optional top-level
`expected_status`; when present, the write is a single UPDATE whose WHERE clause
includes that status, so the database decides.

Fixtures are built by calling the real routes (create, submit, request-revision,
approve) rather than inserting rows in the intended state. The race tests move
the row's status *after* the route has loaded and checked the draft and *before*
its UPDATE runs, so a Python pre-check cannot satisfy them: only the UPDATE
predicate can.

Every successful save through this route is also audited exactly once (one row
per autosave included); rejected saves leave no row.

These run on in-memory SQLite. Turso is not exercised here.
"""

import json

import pytest
from flask import Blueprint, Flask
from sqlalchemy import event

import app.blueprints.cc_admin as cc_admin_module
from app.blueprints.cc_admin import bp as cc_admin_bp
from app.blueprints.character_creator import bp as character_creator_bp
from app.db import CcRestriction, CharacterDraft, DbAuditLog, db
from app.db_service import DBService
from tests.approve_helpers import approve_post

_fake_dashboard_bp = Blueprint('dashboard', __name__)


@_fake_dashboard_bp.route('/login')
def login():
    return 'login', 200


STANDARD = {'age_category': 'ancilla', 'in_memoriam': {'use_standard': True}, 'sect': 'Camarilla'}
CLOSED_PATH = {'age_category': 'ancilla', 'in_memoriam': {'use_standard': False}, 'sect': 'Camarilla'}
BASE_DATA = {'clan': 'Toreador', 'age_category': 'neonate', 'cc_xp_budget': 60, 'sect': 'Camarilla'}
PUT_AUDIT = 'cc_draft_save'


def _app():
    app = Flask(__name__)
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SECRET_KEY'] = 'test'
    app.config['CHARACTER_CREATION_MODE'] = 'everyone'
    app.config['ALLOWED_DISCORD_IDS'] = set()
    db.init_app(app)
    app.register_blueprint(cc_admin_bp)
    app.register_blueprint(character_creator_bp)
    app.register_blueprint(_fake_dashboard_bp)
    with app.app_context():
        db.create_all()
        cc_admin_module.db_service = DBService()
    return app


def _player(app, discord_id='111', name='testplayer'):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['discord_id'] = discord_id
        sess['discord_name'] = name
    return client


def _staff(app):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['discord_id'] = '999'
        sess['discord_name'] = 'teststaff'
    return client


def _create(app, status='draft', data=None, name='Fiona Vale', discord_id='111'):
    """A draft in the requested status, reached only through real routes."""
    player = _player(app, discord_id)
    res = player.post('/api/cc/characters', json={
        'character_name': name,
        'character_data': BASE_DATA if data is None else data,
    })
    assert res.status_code == 201
    draft_id = res.get_json()['id']
    if status in ('submitted', 'revision_requested', 'approved'):
        assert player.post(f'/api/cc/characters/{draft_id}/submit').status_code == 200
    if status == 'revision_requested':
        res = _staff(app).post(f'/cc-admin/drafts/{draft_id}/request-revision',
                               data={'revision_notes': 'again'})
        assert res.status_code in (200, 302)
    if status == 'approved':
        res = approve_post(_staff(app), f'/cc-admin/drafts/{draft_id}/approve')
        assert res.status_code in (200, 302)
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == status
    return draft_id


def _row(app, draft_id):
    with app.app_context():
        d = db.session.get(CharacterDraft, draft_id)
        db.session.refresh(d)
        return {'status': d.status, 'name': d.character_name,
                'data': d.character_data, 'updated_at': d.updated_at}


def _save_audits(app):
    with app.app_context():
        return [
            {'actor': r.staff_user, 'type': r.action_type,
             'target': r.target_character, 'details': r.details}
            for r in DbAuditLog.query.filter_by(action_type=PUT_AUDIT)
                                      .order_by(DbAuditLog.id).all()
        ]


def _audit_total(app):
    with app.app_context():
        return DbAuditLog.query.count()


EDIT = {'character_name': 'Edited', 'character_data': {**BASE_DATA, 'clan': 'Nosferatu'}}


def _put(client, draft_id, **body):
    return client.put(f'/api/cc/characters/{draft_id}', json=body)


# ── Successful conditional saves ────────────────────────────────────────────

@pytest.mark.parametrize('status', ['draft', 'revision_requested'])
def test_conditional_save_succeeds_when_status_matches(status):
    app = _app()
    draft_id = _create(app, status=status)
    res = _put(_player(app), draft_id, expected_status=status, **EDIT)
    assert res.status_code == 200
    body = res.get_json()
    assert body['status'] == status
    assert body['character_name'] == 'Edited'
    assert body['character_data']['clan'] == 'Nosferatu'
    row = _row(app, draft_id)
    assert row['name'] == 'Edited'
    assert json.loads(row['data'])['clan'] == 'Nosferatu'
    assert row['status'] == status


def test_conditional_save_never_stores_the_condition_in_the_character():
    app = _app()
    draft_id = _create(app)
    res = _put(_player(app), draft_id, expected_status='draft', **EDIT)
    assert res.status_code == 200
    assert 'expected_status' not in json.loads(_row(app, draft_id)['data'])
    assert 'expected_status' not in res.get_json()['character_data']


def test_conditional_save_can_update_only_the_name_or_only_the_data():
    app = _app()
    draft_id = _create(app)
    client = _player(app)
    assert _put(client, draft_id, expected_status='draft',
                character_name='Only Name').status_code == 200
    row = _row(app, draft_id)
    assert row['name'] == 'Only Name'
    assert json.loads(row['data']) == BASE_DATA
    assert _put(client, draft_id, expected_status='draft',
                character_data={'clan': 'Ventrue'}).status_code == 200
    row = _row(app, draft_id)
    assert row['name'] == 'Only Name'
    assert json.loads(row['data']) == {'clan': 'Ventrue'}


def test_conditional_save_stamps_updated_at():
    app = _app()
    draft_id = _create(app)
    before = _row(app, draft_id)['updated_at']
    assert _put(_player(app), draft_id, expected_status='draft', **EDIT).status_code == 200
    after = _row(app, draft_id)['updated_at']
    assert after is not None and after != before


# ── Conflicts ───────────────────────────────────────────────────────────────

def test_stale_expected_status_conflicts_and_changes_nothing():
    app = _app()
    draft_id = _create(app, status='submitted')
    before = _row(app, draft_id)
    audits_before = _audit_total(app)
    res = _put(_player(app), draft_id, expected_status='draft', **EDIT)
    assert res.status_code == 409
    body = res.get_json()
    assert body['code'] == 'draft_status_conflict'
    assert body['status'] == 'submitted'
    assert body['error']
    assert _row(app, draft_id) == before
    assert _audit_total(app) == audits_before


def test_stale_conflict_when_revision_requested_became_submitted():
    app = _app()
    draft_id = _create(app, status='submitted')
    before = _row(app, draft_id)
    res = _put(_player(app), draft_id, expected_status='revision_requested', **EDIT)
    assert res.status_code == 409
    assert res.get_json()['status'] == 'submitted'
    assert _row(app, draft_id) == before


def _change_row_before_the_update(app, draft_id, sql, params):
    """Run `sql` on the raw connection right before the route's own UPDATE runs.

    The route has by then loaded the draft and run every Python check, so a
    save that merely compared the loaded state would sail through. The change
    is committed, as another request's would be.
    Returns (fired_statements, remove_hook).
    """
    fired = []

    def hook(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith('UPDATE CHARACTER_DRAFTS') and not fired:
            fired.append(statement)
            cursor.connection.execute(sql, params)
            cursor.connection.commit()

    with app.app_context():
        engine = db.engine
    event.listen(engine, 'before_cursor_execute', hook)
    return fired, lambda: event.remove(engine, 'before_cursor_execute', hook)


def _flip_status_before_the_update(app, draft_id, new_status='submitted'):
    return _change_row_before_the_update(
        app, draft_id,
        'UPDATE character_drafts SET status = ? WHERE id = ?', (new_status, draft_id))


def test_status_changing_after_the_checks_but_before_the_update_conflicts():
    """The guard lives in the UPDATE's WHERE clause, not in a Python pre-check."""
    app = _app()
    draft_id = _create(app, status='draft')
    before = _row(app, draft_id)
    audits_before = _audit_total(app)
    fired, remove = _flip_status_before_the_update(app, draft_id)
    try:
        res = _put(_player(app), draft_id, expected_status='draft', **EDIT)
    finally:
        remove()
    assert fired, 'the route never issued its UPDATE'
    assert res.status_code == 409
    assert res.get_json()['code'] == 'draft_status_conflict'
    assert res.get_json()['status'] == 'submitted'
    after = _row(app, draft_id)
    assert after['status'] == 'submitted'
    assert after['name'] == before['name']
    assert after['data'] == before['data']
    assert after['updated_at'] == before['updated_at']
    assert _audit_total(app) == audits_before


def test_a_draft_deleted_after_the_checks_is_a_404_not_a_conflict():
    app = _app()
    draft_id = _create(app, status='draft')
    audits_before = _audit_total(app)
    fired, remove = _change_row_before_the_update(
        app, draft_id, 'DELETE FROM character_drafts WHERE id = ?', (draft_id,))
    try:
        res = _put(_player(app), draft_id, expected_status='draft', **EDIT)
    finally:
        remove()
    assert fired
    assert res.status_code == 404
    assert _audit_total(app) == audits_before


@pytest.mark.parametrize('initial,future', [('submitted', 'approved'), ('draft', 'submitted')])
def test_future_condition_cannot_bypass_rules_checked_for_loaded_status(initial, future):
    """A caller cannot predict the next status to evade checks for this one.

    The old conditional implementation reaches UPDATE and the hook makes the
    predicted status match. A correct implementation rejects the expectation
    before issuing UPDATE; the existing matching-status race test still proves
    that the SQL predicate protects transitions after that initial check.
    """
    app = _app()
    draft_id = _create(app, status=initial, data=STANDARD)
    before = _row(app, draft_id)
    audits_before = _audit_total(app)
    fired, remove = _flip_status_before_the_update(app, draft_id, future)
    payload = {'character_name': 'Must not overwrite'}
    if future == 'submitted':
        payload['character_data'] = CLOSED_PATH
    try:
        res = _put(_player(app), draft_id, expected_status=future, **payload)
    finally:
        remove()
    assert res.status_code == 409
    assert res.get_json()['code'] == 'draft_status_conflict'
    assert res.get_json()['status'] == initial
    assert not fired, 'future expectations must be rejected before UPDATE'
    assert _row(app, draft_id) == before
    assert _audit_total(app) == audits_before


def test_a_save_holding_ingrained_discipline_is_bound_to_the_status_it_was_checked_against():
    """#475: a player's save to a plain draft is not Ingrained-checked (autosave).
    If a submit lands before the write, that unchecked sheet must not end up
    submitted, so an unconditioned save carrying the flaw conflicts instead."""
    app = _app()
    draft_id = _create(app, status='draft')
    before = _row(app, draft_id)
    flaw = {'name': 'Ingrained Discipline', 'level': 0, 'summary': '', 'excludes': [],
            'type': 'flaw', 'detail': 'Potence'}
    fired, remove = _flip_status_before_the_update(app, draft_id)
    try:
        res = _put(_player(app), draft_id, character_data={**BASE_DATA, 'flaws': [flaw]})
    finally:
        remove()
    assert fired
    assert res.status_code == 409
    assert res.get_json()['code'] == 'draft_status_conflict'
    assert 'changed status since it was loaded' in res.get_json()['error']
    assert _row(app, draft_id)['data'] == before['data']


def _ban(app, name):
    """A staff ban as the CC Admin route stores it (test_cc_merit_restrictions.py drives that route)."""
    with app.app_context():
        db.session.add(CcRestriction(component_type='merit_ban', component_id=name, reason='', updated_by='staff'))
        db.session.commit()


# A merit that needs no detail, so the detail binding cannot be what holds the save.
_BANNED_MERIT = {'name': 'Beautiful', 'level': 1, 'summary': '', 'excludes': [], 'type': 'merit'}


def test_a_save_holding_a_banned_merit_is_bound_to_the_status_it_was_checked_against():
    """#485: a player's save to a plain draft is not restriction-checked (autosave). If a
    submit lands before the write, that sheet must not end up submitted, so an
    unconditioned save that breaks a ban or cap conflicts instead."""
    app, draft_id = _create_app_and_draft()
    _ban(app, 'Beautiful')
    before = _row(app, draft_id)
    fired, remove = _flip_status_before_the_update(app, draft_id)
    try:
        res = _put(_player(app), draft_id, character_data={**BASE_DATA, 'merits': [_BANNED_MERIT]})
    finally:
        remove()
    assert fired
    assert res.status_code == 409
    assert res.get_json()['code'] == 'draft_status_conflict'
    assert 'changed status since it was loaded' in res.get_json()['error']
    assert _row(app, draft_id)['data'] == before['data']


def test_a_save_within_the_rules_is_not_bound_by_the_merit_check_and_still_lands_in_the_race():
    """The binding is only for a sheet that breaks a rule: an ordinary autosave racing a
    submit keeps landing, as before."""
    app, draft_id = _create_app_and_draft()
    _ban(app, 'Beautiful')
    fired, remove = _flip_status_before_the_update(app, draft_id)
    # A flagged cult merit with no detail to ask for: restricted, but within the rules.
    ok = {'name': 'Gardener', 'level': 2, 'summary': '', 'excludes': [], 'type': 'merit'}
    try:
        res = _put(_player(app), draft_id, character_data={**BASE_DATA, 'merits': [ok]})
    finally:
        remove()
    assert fired
    assert res.status_code == 200
    assert json.loads(_row(app, draft_id)['data'])['merits'] == [ok]


def _ban_loresheet(app, loresheet_id):
    """A staff loresheet ban as /cc-admin/loresheets stores it (test_cc_loresheet_bans.py drives that route)."""
    with app.app_context():
        db.session.add(CcRestriction(component_type='loresheet', component_id=loresheet_id,
                                     reason='', updated_by='staff'))
        db.session.commit()


def test_a_save_holding_a_banned_loresheet_is_bound_to_the_status_it_was_checked_against():
    """#540: as for a banned merit, a plain draft's autosave is not ban-checked, so a submit
    landing before the write must conflict instead of leaving the sheet submitted."""
    app, draft_id = _create_app_and_draft()
    _ban_loresheet(app, 'a')
    before = _row(app, draft_id)
    fired, remove = _flip_status_before_the_update(app, draft_id)
    held = {**BASE_DATA, 'loresheet_purchases': [{'loresheet_id': 'a', 'dot': 1}]}
    try:
        res = _put(_player(app), draft_id, character_data=held)
    finally:
        remove()
    assert fired
    assert res.status_code == 409
    assert res.get_json()['code'] == 'draft_status_conflict'
    assert _row(app, draft_id)['data'] == before['data']


def test_a_save_with_only_an_allowed_loresheet_is_not_bound_and_still_lands_in_the_race():
    app, draft_id = _create_app_and_draft()
    _ban_loresheet(app, 'a')
    fired, remove = _flip_status_before_the_update(app, draft_id)
    ok = {**BASE_DATA, 'loresheet_purchases': [{'loresheet_id': 'b', 'dot': 1}]}
    try:
        res = _put(_player(app), draft_id, character_data=ok)
    finally:
        remove()
    assert fired
    assert res.status_code == 200
    assert json.loads(_row(app, draft_id)['data'])['loresheet_purchases'] == ok['loresheet_purchases']


def _create_app_and_draft():
    app = _app()
    return app, _create(app, status='draft')


def test_the_unconditioned_save_is_unchanged_by_the_same_race():
    """Without expected_status the old behaviour stands: staff and autosave
    saves are allowed on a submitted draft, so a status change is no conflict."""
    app = _app()
    draft_id = _create(app, status='draft')
    fired, remove = _flip_status_before_the_update(app, draft_id)
    try:
        res = _put(_player(app), draft_id, **EDIT)
    finally:
        remove()
    assert fired
    assert res.status_code == 200
    assert _row(app, draft_id)['name'] == 'Edited'


def test_the_audit_names_the_status_the_save_stored_when_a_submit_lands_first():
    """An unconditioned save accepted after a draft -> submitted move (#531): the
    row says what was stored, not what was loaded."""
    app = _app()
    draft_id = _create(app, status='draft')
    fired, remove = _flip_status_before_the_update(app, draft_id)
    try:
        res = _put(_player(app), draft_id, **EDIT)
    finally:
        remove()
    assert fired and res.status_code == 200
    assert _row(app, draft_id)['status'] == 'submitted'
    assert 'status=submitted' in _save_audits(app)[0]['details']


# ── Validation: 400 before any write, existing check order kept ─────────────

@pytest.mark.parametrize('bad', [None, 5, True, '', 'bogus', 'DRAFT', ['draft'], {'a': 1}])
def test_invalid_expected_status_is_a_400_and_writes_nothing(bad):
    app = _app()
    draft_id = _create(app)
    before = _row(app, draft_id)
    audits_before = _audit_total(app)
    res = _put(_player(app), draft_id, expected_status=bad, **EDIT)
    assert res.status_code == 400
    assert res.get_json()['code'] == 'invalid_expected_status'
    assert _row(app, draft_id) == before
    assert _audit_total(app) == audits_before


@pytest.mark.parametrize('known', ['draft', 'submitted', 'revision_requested', 'approved'])
def test_every_known_status_is_a_valid_condition(known):
    app = _app()
    draft_id = _create(app, status='draft')
    res = _put(_player(app), draft_id, expected_status=known, **EDIT)
    assert res.status_code == (200 if known == 'draft' else 409)


def test_unknown_draft_is_a_404_even_with_a_condition():
    app = _app()
    res = _put(_player(app), 'nope', expected_status='draft', **EDIT)
    assert res.status_code == 404


def test_another_players_draft_is_a_403_even_with_a_matching_condition():
    app = _app()
    draft_id = _create(app, discord_id='111')
    before = _row(app, draft_id)
    audits_before = _audit_total(app)
    res = _put(_player(app, discord_id='222'), draft_id, expected_status='draft', **EDIT)
    assert res.status_code == 403
    assert _row(app, draft_id) == before
    assert _audit_total(app) == audits_before


def test_a_forbidden_save_with_a_bad_condition_is_still_a_403():
    """Ownership is checked before the condition is even looked at."""
    app = _app()
    draft_id = _create(app, discord_id='111')
    res = _put(_player(app, discord_id='222'), draft_id, expected_status='bogus', **EDIT)
    assert res.status_code == 403


def test_approved_draft_is_still_not_editable_with_a_condition():
    app = _app()
    draft_id = _create(app, status='approved')
    before = _row(app, draft_id)
    audits_before = _audit_total(app)
    for expected in ('approved', 'draft'):
        res = _put(_player(app), draft_id, expected_status=expected, **EDIT)
        assert res.status_code == 422
    assert _row(app, draft_id) == before
    assert _audit_total(app) == audits_before


def test_a_not_editable_draft_with_a_bad_condition_is_the_422_not_the_400():
    app = _app()
    draft_id = _create(app, status='approved')
    res = _put(_player(app), draft_id, expected_status='bogus', **EDIT)
    assert res.status_code == 422


def test_closed_path_check_still_runs_before_a_conditional_write():
    app = _app()
    draft_id = _create(app, status='revision_requested', data=STANDARD)
    before = _row(app, draft_id)
    audits_before = _audit_total(app)
    res = _put(_player(app), draft_id, expected_status='revision_requested',
               character_name='Changed', character_data=CLOSED_PATH)
    assert res.status_code == 422
    assert res.get_json()['code'] == 'creation_path_closed'
    assert _row(app, draft_id) == before
    assert _audit_total(app) == audits_before


def test_a_bad_condition_is_reported_before_the_closed_path_check():
    app = _app()
    draft_id = _create(app, status='revision_requested', data=STANDARD)
    res = _put(_player(app), draft_id, expected_status='bogus',
               character_data=CLOSED_PATH)
    assert res.status_code == 400


# ── Saves without the condition behave as before ────────────────────────────

def test_unconditioned_save_still_works_on_a_draft_in_every_editable_status():
    app = _app()
    for status in ('draft', 'submitted', 'revision_requested'):
        draft_id = _create(app, status=status)
        res = _put(_player(app), draft_id, **EDIT)
        assert res.status_code == 200, status
        body = res.get_json()
        assert body['status'] == status
        assert body['character_name'] == 'Edited'
        assert set(body) >= {'id', 'status', 'character_name', 'character_data',
                             'updated_at', 'revision_notes'}


def test_staff_can_still_save_a_submitted_draft_without_the_condition():
    app = _app()
    draft_id = _create(app, status='submitted')
    res = _put(_staff(app), draft_id, **EDIT)
    assert res.status_code == 200
    assert res.get_json()['status'] == 'submitted'
    assert _row(app, draft_id)['name'] == 'Edited'


def test_staff_conditional_save_of_a_submitted_draft_checks_the_condition_too():
    app = _app()
    draft_id = _create(app, status='submitted')
    assert _put(_staff(app), draft_id, expected_status='submitted', **EDIT).status_code == 200
    assert _put(_staff(app), draft_id, expected_status='draft', **EDIT).status_code == 409


def test_unconditioned_closed_path_rule_for_players_is_unchanged():
    app = _app()
    draft_id = _create(app, status='submitted', data=STANDARD)
    before = _row(app, draft_id)
    res = _put(_player(app), draft_id, character_name='Changed', character_data=CLOSED_PATH)
    assert res.status_code == 422
    assert _row(app, draft_id) == before


# ── Audit log: one row per successful save, none for a rejected one ─────────

def test_unconditioned_autosave_writes_one_audit_row():
    app = _app()
    draft_id = _create(app)
    total = _audit_total(app)
    assert _put(_player(app), draft_id, **EDIT).status_code == 200
    audits = _save_audits(app)
    assert len(audits) == 1
    assert _audit_total(app) == total + 1
    row = audits[0]
    assert row['actor'] == 'testplayer'
    assert row['target'] == 'Edited'
    assert draft_id in row['details']
    assert 'draft' in row['details']
    # Never the character itself.
    assert 'Nosferatu' not in row['details']
    assert 'clan' not in row['details']
    assert len(row['details']) < 200


def test_every_successful_save_writes_exactly_one_audit_row():
    app = _app()
    draft_id = _create(app)
    client = _player(app)
    for i in range(3):
        assert _put(client, draft_id, character_name=f'Autosave {i}').status_code == 200
    assert _put(client, draft_id, expected_status='draft', character_name='Cond').status_code == 200
    assert len(_save_audits(app)) == 4


def test_conditional_save_audit_row_says_it_was_conditional():
    app = _app()
    draft_id = _create(app)
    assert _put(_player(app), draft_id, expected_status='draft', **EDIT).status_code == 200
    audits = _save_audits(app)
    assert len(audits) == 1
    assert 'expected_status=draft' in audits[0]['details']
    assert draft_id in audits[0]['details']


def test_staff_save_of_a_submitted_draft_writes_one_audit_row_for_the_staff_actor():
    app = _app()
    draft_id = _create(app, status='submitted')
    assert _put(_staff(app), draft_id, **EDIT).status_code == 200
    audits = _save_audits(app)
    assert len(audits) == 1
    assert audits[0]['actor'] == 'teststaff'
    assert 'submitted' in audits[0]['details']


def test_audit_actor_falls_back_to_the_discord_id():
    app = _app()
    draft_id = _create(app)
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['discord_id'] = '111'
    assert _put(client, draft_id, **EDIT).status_code == 200
    assert _save_audits(app)[0]['actor'] == '111'


def test_a_failed_audit_write_rolls_the_save_back():
    """The audit row is staged in the save's own commit (#531), so a failure
    there is a 500 with the draft unchanged, never a committed save behind an
    error response."""
    app = _app()
    draft_id = _create(app)
    before = _row(app, draft_id)
    # TESTING makes Flask re-raise; production answers an unhandled error with a 500.
    app.config['PROPAGATE_EXCEPTIONS'] = False
    original = DBService.stage_audit_row

    def boom(self, *args, **kwargs):
        raise RuntimeError('audit unavailable')

    DBService.stage_audit_row = boom
    try:
        res = _put(_player(app), draft_id, **EDIT)
    finally:
        DBService.stage_audit_row = original
    assert res.status_code == 500
    assert _row(app, draft_id) == before
    assert _save_audits(app) == []


@pytest.mark.parametrize('case', ['stale', 'bad', 'forbidden', 'missing', 'closed'])
def test_rejected_saves_write_no_audit_row(case):
    app = _app()
    if case == 'stale':
        draft_id = _create(app, status='submitted')
        res = _put(_player(app), draft_id, expected_status='draft', **EDIT)
        assert res.status_code == 409
    elif case == 'bad':
        draft_id = _create(app)
        res = _put(_player(app), draft_id, expected_status='x', **EDIT)
        assert res.status_code == 400
    elif case == 'forbidden':
        draft_id = _create(app)
        res = _put(_player(app, '222'), draft_id, **EDIT)
        assert res.status_code == 403
    elif case == 'missing':
        res = _put(_player(app), 'nope', **EDIT)
        assert res.status_code == 404
    else:
        draft_id = _create(app, status='submitted', data=STANDARD)
        res = _put(_player(app), draft_id, character_data=CLOSED_PATH)
        assert res.status_code == 422
    assert _save_audits(app) == []


_MYSTIC_SHEET = {
    **BASE_DATA, 'clan': 'Hecata',
    'disciplines': [{'name': n, 'level': 1, 'discipline': 'oblivion'} for n in ('Shadow Cloak',)],
    'merits': [{'name': 'Mystic of the Void', 'level': 1, 'summary': '', 'excludes': [], 'type': 'merit', 'powers': []}],
}


def test_a_save_holding_a_wrong_mystic_of_the_void_is_bound_to_the_status_it_was_checked_against():
    """#481: a player's save to a plain draft is not Mystic-checked (autosave). If a
    submit lands before the write, that sheet (no powers chosen) must not end up
    submitted, so an unconditioned save that breaks the rule conflicts instead."""
    app = _app()
    draft_id = _create(app, status='draft')
    before = _row(app, draft_id)
    fired, remove = _flip_status_before_the_update(app, draft_id)
    try:
        res = _put(_player(app), draft_id, character_data=_MYSTIC_SHEET)
    finally:
        remove()
    assert fired
    assert res.status_code == 409
    assert res.get_json()['code'] == 'draft_status_conflict'
    assert 'changed status since it was loaded' in res.get_json()['error']
    assert _row(app, draft_id)['data'] == before['data']


@pytest.mark.usefixtures('oblivion_catalogue')
def test_a_save_holding_a_valid_mystic_of_the_void_is_not_bound():
    """Only a sheet the submit check would refuse is bound; a valid one still lands
    when a submit slips in first, as any autosave does."""
    app = _app()
    draft_id = _create(app, status='draft')
    fired, remove = _flip_status_before_the_update(app, draft_id)
    valid = {**_MYSTIC_SHEET, 'merits': [{**_MYSTIC_SHEET['merits'][0], 'powers': ['Ashes to Ashes']}]}
    try:
        res = _put(_player(app), draft_id, character_data=valid)
    finally:
        remove()
    assert fired
    assert res.status_code == 200
    assert _row(app, draft_id)['status'] == 'submitted'


def test_a_save_holding_a_purchase_only_mystic_of_the_void_is_bound_to_its_status():
    """#481 repair: a Starting XP purchase with no merit entry is a problem too, so a
    plain-draft save carrying one conflicts if a submit lands first."""
    app = _app()
    draft_id = _create(app, status='draft')
    before = _row(app, draft_id)
    sheet = {**BASE_DATA, 'clan': 'Hecata', 'merits': [],
             'disciplines': _MYSTIC_SHEET['disciplines'],
             'cc_xp_purchases': [{'kind': 'merit', 'name': 'Mystic of the Void', 'dots': 1, 'powers': []}]}
    fired, remove = _flip_status_before_the_update(app, draft_id)
    try:
        res = _put(_player(app), draft_id, character_data=sheet)
    finally:
        remove()
    assert fired
    assert res.status_code == 409 and res.get_json()['code'] == 'draft_status_conflict'
    assert _row(app, draft_id)['data'] == before['data']


def test_a_save_holding_an_unqualified_ceremony_is_bound_to_the_status_it_was_checked_against():
    """#545: a player's save to a plain draft is not Ceremony-checked (autosave).

    If a submit lands before the write, that sheet (a Ceremony with no
    prerequisite power) must not end up submitted, so an unconditioned save
    that breaks the rule conflicts.
    """
    app = _app()
    draft_id = _create(app, status='draft')
    before = _row(app, draft_id)
    sheet = {**BASE_DATA, 'disciplines': [], 'ceremonies': [{'name': 'The Gift of False Life', 'level': 1}]}
    fired, remove = _flip_status_before_the_update(app, draft_id)
    try:
        res = _put(_player(app), draft_id, character_data=sheet)
    finally:
        remove()
    assert fired
    assert res.status_code == 409
    assert res.get_json()['code'] == 'draft_status_conflict'
    assert _row(app, draft_id)['data'] == before['data']


def test_a_save_holding_a_qualified_ceremony_is_not_bound():
    """Only a sheet the submit check would refuse is bound; a qualified one
    still lands when a submit slips in first, as any autosave does."""
    app = _app()
    draft_id = _create(app, status='draft')
    sheet = {**BASE_DATA, 'ceremonies': [{'name': 'The Gift of False Life', 'level': 1}],
             'disciplines': [{'name': 'Ashes to Ashes', 'level': 1, 'discipline': 'oblivion'}]}
    fired, remove = _flip_status_before_the_update(app, draft_id)
    try:
        res = _put(_player(app), draft_id, character_data=sheet)
    finally:
        remove()
    assert fired
    assert res.status_code == 200
    assert _row(app, draft_id)['status'] == 'submitted'
