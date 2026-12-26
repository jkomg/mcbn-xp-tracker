# ruff: noqa: F811  (the merit-restriction `app` fixture is imported, then named as an argument)
"""A successful submit is audited, atomically with the status change (#545).

``cc_draft_submitted`` records the actor, the draft id and the from/to status
(so a resubmit from revision_requested shows). It is staged in the same commit
as the status change; a refusal writes no row. Log-only: drafts have no Sheets
representation.
"""

from app.db import CharacterDraft, DbAuditLog, db
from app.db_service import DBService
from tests.test_cc_draft_lifecycle import _real_player
from tests.test_cc_loresheet_bans import HELD_A, _ban
from tests.test_cc_merit_restrictions import (  # noqa: F401  (app is a pytest fixture)
    _draft,
    _sheet,
    _staff,
    _status,
    _stored,
    app,
)

ACTION = 'cc_draft_submitted'


def _rows(app):
    with app.app_context():
        return [(r.action_type, r.staff_user, r.target_character, r.details)
                for r in DbAuditLog.query.filter_by(action_type=ACTION)]


def _post(app, draft_id):
    return _real_player(app).post(f'/api/cc/characters/{draft_id}/submit')


def test_a_submit_writes_exactly_one_audit_row(app):
    draft_id = _draft(app, _sheet())
    assert _post(app, draft_id).status_code == 200
    assert _rows(app) == [(
        ACTION, 'testplayer', 'Fiona Vale',
        f'Submitted character creation draft {draft_id}; status draft -> submitted')]
    assert _status(app, draft_id) == 'submitted'


def test_a_resubmit_from_revision_requested_records_the_from_status(app):
    draft_id = _draft(app, _sheet(), status='revision_requested')
    assert _post(app, draft_id).status_code == 200
    rows = _rows(app)
    assert len(rows) == 1
    assert rows[0][3] == (f'Submitted character creation draft {draft_id}; '
                          'status revision_requested -> submitted')


def test_a_ceremony_refusal_writes_no_audit_row(app):
    sheet = _sheet(disciplines=[], ceremonies=[{'name': 'The Gift of False Life'}])
    draft_id = _draft(app, sheet)
    res = _post(app, draft_id)
    assert res.status_code == 422 and res.get_json()['code'] == 'ceremony_prerequisite_missing'
    assert _rows(app) == [] and _status(app, draft_id) == 'draft'


def test_a_loresheet_ban_refusal_writes_no_audit_row(app):
    _ban(_staff(app), 'a')
    draft_id = _draft(app, _sheet(**HELD_A))
    res = _post(app, draft_id)
    assert res.status_code == 422 and res.get_json()['code'] == 'loresheet_banned'
    assert _rows(app) == [] and _status(app, draft_id) == 'draft'


def test_a_wrong_status_refusal_writes_no_audit_row(app):
    draft_id = _draft(app, _sheet(), status='submitted')
    assert _post(app, draft_id).status_code == 422
    assert _rows(app) == []


def test_a_failing_audit_insert_rolls_back_the_status_change(app, monkeypatch):
    draft_id = _draft(app, _sheet())

    def boom(self, *args, **kwargs):
        raise RuntimeError('audit insert failed')

    monkeypatch.setattr(DBService, 'stage_audit_row', boom)
    app.config['PROPAGATE_EXCEPTIONS'] = False
    res = _post(app, draft_id)
    assert res.status_code == 500
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'draft' and draft.submitted_at is None
        assert DbAuditLog.query.filter_by(action_type=ACTION).count() == 0
    assert _stored(app, draft_id) == _sheet()
