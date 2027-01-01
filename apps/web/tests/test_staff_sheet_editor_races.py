"""The staff living-sheet editor: creating a sheet by hand (#643) and not overwriting
newer changes (#644).

#643: ``edit_sheet`` built the new ``CharacterDraft`` with ``player_discord_id=None``,
but the column is NOT NULL, so Save on a character with no sheet raised IntegrityError.

#644: the POST looked the approved draft up again and the form carried no draft id or
fingerprint, so Save overwrote a dot added (or a newly approved import) while the editor
was open. Every form on the page now carries the draft id and a fingerprint of the sheet it
was drawn from (like ``reviewed_fingerprint`` on the approval pages); a POST for a sheet that
is not the one stored now is refused with a 409 and changes nothing, and a change landing
between that check and the write is caught by the write itself.

Driven through the real routes and the real template, as a browser would: the page is
fetched and the hidden fields are read back out of it.
"""
import json
import os

import pytest
from flask import Blueprint, Flask
from flask_wtf.csrf import CSRFProtect

import app as app_module
from app.blueprints import roster as roster_module
from app.db import CharacterDraft, DbAuditLog, DbCharacter, db
from app.db_service import DBService
from tests.sheet_editor_helpers import page_fields, textarea_text

_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')
_STATIC_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'static')

NAME = 'Sam Sheet'
URL = f'/roster/{NAME}/edit-sheet'
OLD = {'attributes': {'strength': 2}, 'skill_specialties': {'athletics': ['Jump']}, 'note': 'original'}
NEWER = {**OLD, 'attributes': {'strength': 3}, 'note': 'someone added a dot'}

_fake_dashboard_bp = Blueprint('dashboard', __name__)


@_fake_dashboard_bp.route('/login')
def login():
    return 'login', 200


@_fake_dashboard_bp.route('/')
def index():
    return 'home', 200


def _app():
    app = Flask(__name__, template_folder=_TEMPLATES_DIR, static_folder=_STATIC_DIR)
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
                      SQLALCHEMY_TRACK_MODIFICATIONS=False, SECRET_KEY='test',
                      ALLOWED_DISCORD_IDS=set(), WTF_CSRF_ENABLED=False)
    db.init_app(app)
    CSRFProtect().init_app(app)
    service = DBService()
    app_module.db_service = service
    roster_module.db_service = service
    roster_module.sheets_sync = None
    app.register_blueprint(roster_module.bp, url_prefix='/roster')
    app.register_blueprint(_fake_dashboard_bp)
    app.url_build_error_handlers.append(lambda error, endpoint, values: '#')
    with app.app_context():
        db.create_all()
    return app


def _character(app, player='111', name=NAME):
    with app.app_context():
        row = DbCharacter(character_name=name, player_discord=player, active=True, status='active')
        db.session.add(row)
        db.session.commit()
        return row.id


def _sheet(app, data, char_id=None, name=NAME, draft_id=None):
    """Store an approved sheet (``char_id`` defaults to the character with ``name``)."""
    with app.app_context():
        if char_id is None:
            char_id = DbCharacter.query.filter_by(character_name=name).one().id
        draft = CharacterDraft(player_discord_id='111', character_name=name, status='approved',
                               roster_character_id=char_id, character_data=json.dumps(data))
        if draft_id:
            draft.id = draft_id
        db.session.add(draft)
        db.session.commit()
        return draft.id


def _seed(app, data=None, **kwargs):
    _character(app, **kwargs)
    if data is not None:
        _sheet(app, data, name=kwargs.get('name', NAME))


def _staff(app):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['staff_user'] = 'Tester'
    return client


def _open(app):
    """Open the editor as a browser does: (client, page, hidden fields, textarea text)."""
    client = _staff(app)
    page = client.get(URL).get_data(as_text=True)
    return client, page, page_fields(page), textarea_text(page)


def _stored(app, name=NAME):
    with app.app_context():
        rows = (CharacterDraft.query.filter_by(character_name=name, status='approved')
                .order_by(CharacterDraft.created_at).all())
        return [(r.id, json.loads(r.character_data)) for r in rows]


def _audits(app, *kinds):
    with app.app_context():
        return [(r.action_type, r.details) for r in DbAuditLog.query.order_by(DbAuditLog.id)
                if not kinds or r.action_type in kinds]


def _change_behind_the_editor(app, data):
    """Another staff member saves a different sheet while the editor is open."""
    with app.app_context():
        draft = CharacterDraft.query.filter_by(character_name=NAME, status='approved').one()
        draft.character_data = json.dumps(data)
        db.session.commit()


def _replace_behind_the_editor(app, data):
    """The sheet is deleted and a freshly approved import takes its place (new draft id)."""
    with app.app_context():
        draft = CharacterDraft.query.filter_by(character_name=NAME, status='approved').one()
        db.session.delete(draft)
        db.session.commit()
    return _sheet(app, data)


# ── #643: creating a sheet for a character with no linked player ─────────────

@pytest.mark.parametrize('player, expected', [
    ('', ''), (None, ''), ('222333444555666777', '222333444555666777')])
def test_staff_can_create_a_sheet_for_a_character_with_no_linked_player(player, expected):
    app = _app()
    _seed(app, player=player)
    client, page, fields, _text = _open(app)
    assert 'No living sheet exists' in page

    res = client.post(URL, data={'action': 'save', 'sheet_json': json.dumps(OLD), **fields})

    assert res.status_code == 302
    with app.app_context():
        draft = CharacterDraft.query.filter_by(character_name=NAME).one()
        assert draft.player_discord_id == expected
        assert draft.status == 'approved'
        assert draft.roster_character_id == DbCharacter.query.filter_by(character_name=NAME).one().id
        assert json.loads(draft.character_data) == OLD
        assert draft.approved_by == 'staff:Tester (manual create)'
    assert [kind for kind, _ in _audits(app)] == ['staff_sheet_edit']
    # The page for the new sheet carries the new sheet's id and fingerprint.
    assert page_fields(client.get(URL).get_data(as_text=True))['draft_id'] != ''


def test_a_sheet_created_by_hand_is_not_listed_as_anyones_pending_draft():
    """player_discord_id '' must not make the draft surface for a player with an empty id."""
    app = _app()
    _seed(app, player='')
    client, _page, fields, _text = _open(app)
    client.post(URL, data={'action': 'save', 'sheet_json': json.dumps(OLD), **fields})
    with app.app_context():
        pending = (CharacterDraft.query.filter_by(player_discord_id='')
                   .filter(CharacterDraft.status.in_(['draft', 'revision_requested'])).all())
        assert pending == []


# ── #644: save ───────────────────────────────────────────────────────────────

def test_save_matching_the_sheet_that_was_loaded_works_and_is_audited():
    app = _app()
    _seed(app, OLD)
    client, _page, fields, _text = _open(app)

    res = client.post(URL, data={'action': 'save', 'sheet_json': json.dumps(NEWER), **fields})

    assert res.status_code == 302
    assert [data for _id, data in _stored(app)] == [NEWER]
    assert [kind for kind, _ in _audits(app)] == ['staff_sheet_edit']


def test_save_is_refused_when_a_dot_was_added_while_the_editor_was_open():
    app = _app()
    _seed(app, OLD)
    client, _page, fields, text = _open(app)
    typed = json.loads(text)
    typed['note'] = 'what staff typed'
    _change_behind_the_editor(app, NEWER)

    res = client.post(URL, data={'action': 'save', 'sheet_json': json.dumps(typed), **fields})

    assert res.status_code == 409
    body = res.get_data(as_text=True)
    assert 'changed since you opened the editor' in body
    assert 'Nothing was saved' in body
    # What staff typed is still in the textarea, and the page shows the sheet as it is now.
    assert json.loads(textarea_text(body)) == typed
    assert 'someone added a dot' in body
    assert [data for _id, data in _stored(app)] == [NEWER]
    assert _audits(app) == []


def test_save_is_refused_when_a_newly_approved_import_replaced_the_sheet():
    app = _app()
    _seed(app, OLD)
    client, _page, fields, text = _open(app)
    imported = {**OLD, 'note': 'the new import', 'attributes': {'strength': 5}}
    new_id = _replace_behind_the_editor(app, imported)

    res = client.post(URL, data={'action': 'save', 'sheet_json': text, **fields})

    assert res.status_code == 409
    assert _stored(app) == [(new_id, imported)]
    assert _audits(app) == []


def test_save_is_refused_when_the_import_that_replaced_the_sheet_has_the_same_contents():
    app = _app()
    _seed(app, OLD)
    client, _page, fields, text = _open(app)
    new_id = _replace_behind_the_editor(app, OLD)

    res = client.post(URL, data={'action': 'save', 'sheet_json': text, **fields})

    assert res.status_code == 409
    assert _stored(app) == [(new_id, OLD)]


@pytest.mark.parametrize('text', ['', json.dumps('\ud800')])
def test_an_empty_or_unencodable_save_keeps_the_version_the_editor_was_opened_on(text, monkeypatch):
    """The page drawn again must not carry a sheet the staff member has not seen, here one
    saved between the check and the page being drawn."""
    app = _app()
    _seed(app, OLD)
    client, _page, fields, _text = _open(app)
    real = roster_module._sheet_is_stale

    def then_changed(draft):
        stale = real(draft)
        draft.character_data = json.dumps(NEWER)
        return stale
    monkeypatch.setattr(roster_module, '_sheet_is_stale', then_changed)
    page = client.post(URL, data={'action': 'save', 'sheet_json': text, **fields})
    assert page_fields(page.get_data(as_text=True)) == {k: str(v) for k, v in fields.items()}


def test_save_is_refused_when_the_sheet_was_deleted_while_the_editor_was_open():
    app = _app()
    _seed(app, OLD)
    client, _page, fields, text = _open(app)
    with app.app_context():
        db.session.delete(CharacterDraft.query.filter_by(character_name=NAME).one())
        db.session.commit()

    res = client.post(URL, data={'action': 'save', 'sheet_json': text, **fields})

    assert res.status_code == 409
    assert _stored(app) == []          # the deleted sheet is not quietly re-created
    assert _audits(app) == []


def test_creating_is_refused_when_someone_else_created_the_sheet_while_the_editor_was_open():
    app = _app()
    _seed(app)
    client, _page, fields, _text = _open(app)
    other = _sheet(app, NEWER)

    res = client.post(URL, data={'action': 'save', 'sheet_json': json.dumps(OLD), **fields})

    assert res.status_code == 409
    assert _stored(app) == [(other, NEWER)]
    assert _audits(app) == []
    assert json.loads(textarea_text(res.get_data(as_text=True))) == OLD


def test_a_save_refused_twice_over_the_same_page_never_lands():
    """A page that was refused keeps the sheet it was drawn from, so pressing Save again
    over the newer sheet is refused again until the editor is reloaded."""
    app = _app()
    _seed(app, OLD)
    client, _page, fields, text = _open(app)
    _change_behind_the_editor(app, NEWER)
    first = client.post(URL, data={'action': 'save', 'sheet_json': text, **fields})
    assert first.status_code == 409
    again = page_fields(first.get_data(as_text=True))
    second = client.post(URL, data={'action': 'save', 'sheet_json': text, **again})
    assert second.status_code == 409
    assert [data for _id, data in _stored(app)] == [NEWER]


def test_a_stale_page_cannot_be_replayed_after_its_own_save():
    app = _app()
    _seed(app, OLD)
    client, _page, fields, _text = _open(app)
    ok = client.post(URL, data={'action': 'save', 'sheet_json': json.dumps(NEWER), **fields})
    assert ok.status_code == 302
    replay = client.post(URL, data={'action': 'save', 'sheet_json': json.dumps(OLD), **fields})
    assert replay.status_code == 409
    assert [data for _id, data in _stored(app)] == [NEWER]


@pytest.mark.parametrize('drop', ['draft_id', 'reviewed_fingerprint', 'both'])
@pytest.mark.parametrize('action', ['save', 'delete'])
def test_a_request_without_the_sheet_it_was_drawn_from_is_refused(drop, action):
    app = _app()
    _seed(app, OLD)
    client, _page, fields, _text = _open(app)
    for key in (['draft_id', 'reviewed_fingerprint'] if drop == 'both' else [drop]):
        del fields[key]

    res = client.post(URL, data={'action': action, 'sheet_json': json.dumps(NEWER), **fields})

    assert res.status_code == 409
    assert [data for _id, data in _stored(app)] == [OLD]
    assert _audits(app) == []


def _stored_and_audits(app):
    return _stored(app), _audits(app)


# Absent is not the same as empty: a no-sheet page posts draft_id="" and the fingerprint
# marker, so a request that leaves a field out must not pass for it (#644). Each form, with
# and without a stored sheet, with either field (and both) left out: 409, nothing written.
_DROPS = [('draft_id',), ('reviewed_fingerprint',), ('draft_id', 'reviewed_fingerprint')]


@pytest.mark.parametrize('drop', _DROPS, ids='+'.join)
@pytest.mark.parametrize('has_sheet', [True, False], ids=['sheet', 'no-sheet'])
@pytest.mark.parametrize('form', [
    {'action': 'save', 'sheet_json': json.dumps(NEWER)},
    {'action': 'delete'},
    {'action': 'add', 'skill': 'Firearms', 'specialty': 'Quickdraw'},
    {'action': 'remove', 'skill': 'athletics', 'specialty': 'Jump'},
], ids=['save', 'delete', 'specialty-add', 'specialty-remove'])
def test_every_form_is_refused_when_a_sheet_field_is_absent_not_just_wrong(form, has_sheet, drop):
    app = _app()
    _seed(app, OLD if has_sheet else None)
    client, _page, fields, _text = _open(app)
    before = _stored_and_audits(app)
    url = SPECIALTY_URL if form['action'] in ('add', 'remove') else URL
    posted = {key: value for key, value in fields.items() if key not in drop}

    res = client.post(url, data={**form, **posted})

    assert res.status_code == 409
    assert _stored_and_audits(app) == before


def test_a_no_sheet_save_without_draft_id_cannot_create_a_sheet():
    """The exact request that used to create one: valid JSON, the no-sheet fingerprint, no draft_id."""
    app = _app()
    _seed(app)
    client = _staff(app)
    res = client.post(URL, data={'action': 'save', 'sheet_json': json.dumps(NEWER),
                                  'reviewed_fingerprint': 'no-sheet'})
    assert res.status_code == 409
    assert _stored(app) == [] and _audits(app) == []
    # With the empty draft_id a no-sheet page posts, the same request creates the sheet.
    ok = client.post(URL, data={'action': 'save', 'sheet_json': json.dumps(NEWER),
                                 'draft_id': '', 'reviewed_fingerprint': 'no-sheet'})
    assert ok.status_code == 302
    assert [data for _id, data in _stored(app)] == [NEWER]


def test_the_no_sheet_page_posts_both_fields_with_draft_id_empty():
    app = _app()
    _seed(app)
    _client, page, fields, _text = _open(app)
    assert '<input type="hidden" name="draft_id" value="">' in page
    assert fields == {'draft_id': '', 'reviewed_fingerprint': 'no-sheet'}


def test_a_forged_fingerprint_is_refused():
    app = _app()
    _seed(app, OLD)
    client, _page, fields, _text = _open(app)
    fields['reviewed_fingerprint'] = '0' * 64
    res = client.post(URL, data={'action': 'save', 'sheet_json': json.dumps(NEWER), **fields})
    assert res.status_code == 409
    assert [data for _id, data in _stored(app)] == [OLD]


def test_the_other_refusals_keep_the_sheet_they_were_drawn_from():
    """Invalid JSON is refused as before (200) and the corrected text can be saved."""
    app = _app()
    _seed(app, OLD)
    client, _page, fields, _text = _open(app)
    bad = client.post(URL, data={'action': 'save', 'sheet_json': '{nope', **fields})
    assert bad.status_code == 200
    assert 'Invalid JSON' in bad.get_data(as_text=True)
    again = page_fields(bad.get_data(as_text=True))
    assert again == fields
    ok = client.post(URL, data={'action': 'save', 'sheet_json': json.dumps(NEWER), **again})
    assert ok.status_code == 302
    assert [data for _id, data in _stored(app)] == [NEWER]


def test_a_change_landing_between_the_check_and_the_write_is_not_overwritten(monkeypatch):
    app = _app()
    _seed(app, OLD)
    client, _page, fields, text = _open(app)
    real = roster_module._sheet_is_stale

    def late_change(draft):
        stale = real(draft)
        _change_behind_the_editor(app, NEWER)      # lands after the check, before the write
        return stale

    monkeypatch.setattr(roster_module, '_sheet_is_stale', late_change)

    res = client.post(URL, data={'action': 'save', 'sheet_json': text, **fields})

    assert res.status_code == 409
    assert [data for _id, data in _stored(app)] == [NEWER]
    assert _audits(app) == []


def test_a_sheet_created_between_the_check_and_the_write_is_not_overwritten(monkeypatch):
    app = _app()
    _seed(app)
    client, _page, fields, _text = _open(app)
    real = roster_module._sheet_is_stale
    made = {}

    def late_create(draft):
        stale = real(draft)
        made['id'] = _sheet(app, NEWER)
        return stale

    monkeypatch.setattr(roster_module, '_sheet_is_stale', late_create)

    res = client.post(URL, data={'action': 'save', 'sheet_json': json.dumps(OLD), **fields})

    assert res.status_code == 409
    assert _stored(app) == [(made['id'], NEWER)]
    assert _audits(app) == []


# ── #644: delete ─────────────────────────────────────────────────────────────

def test_delete_matching_the_sheet_that_was_loaded_works():
    app = _app()
    _seed(app, OLD)
    client, _page, fields, _text = _open(app)
    res = client.post(URL, data={'action': 'delete', **fields})
    assert res.status_code == 302
    assert _stored(app) == []
    assert [kind for kind, _ in _audits(app)] == ['staff_sheet_delete']


def test_delete_is_refused_when_the_sheet_changed_while_the_editor_was_open():
    app = _app()
    _seed(app, OLD)
    client, page, fields, _text = _open(app)
    assert 'Yes, delete it' in page
    _change_behind_the_editor(app, NEWER)

    res = client.post(URL, data={'action': 'delete', **fields})

    assert res.status_code == 409
    assert 'changed since you opened the editor' in res.get_data(as_text=True)
    assert [data for _id, data in _stored(app)] == [NEWER]
    assert _audits(app) == []


def test_delete_never_removes_a_newly_approved_import():
    app = _app()
    _seed(app, OLD)
    client, _page, fields, _text = _open(app)
    new_id = _replace_behind_the_editor(app, NEWER)

    res = client.post(URL, data={'action': 'delete', **fields})

    assert res.status_code == 409
    assert _stored(app) == [(new_id, NEWER)]
    assert _audits(app) == []


def test_delete_after_a_change_landing_mid_request_is_not_applied(monkeypatch):
    app = _app()
    _seed(app, OLD)
    client, _page, fields, _text = _open(app)
    real = roster_module._sheet_is_stale

    def late_change(draft):
        stale = real(draft)
        _change_behind_the_editor(app, NEWER)
        return stale

    monkeypatch.setattr(roster_module, '_sheet_is_stale', late_change)
    res = client.post(URL, data={'action': 'delete', **fields})
    assert res.status_code == 409
    assert [data for _id, data in _stored(app)] == [NEWER]
    assert _audits(app) == []


# ── #644: the specialty form on the same page ────────────────────────────────

SPECIALTY_URL = f'/roster/{NAME}/skill-specialty'


def test_specialty_forms_carry_the_sheet_they_were_drawn_from():
    app = _app()
    _seed(app, OLD)
    _client, page, fields, _text = _open(app)
    for marker in ('name="action" value="add"', 'name="action" value="remove"'):
        assert page_fields(page, marker) == fields


def test_specialty_add_and_remove_work_when_the_page_is_current():
    app = _app()
    _seed(app, OLD)
    client, _page, fields, _text = _open(app)
    ok = client.post(SPECIALTY_URL, data={'action': 'add', 'skill': 'Firearms',
                                           'specialty': 'Quickdraw', **fields})
    assert ok.status_code == 302
    _client2, _page2, fresh, _t = _open(app)
    gone = client.post(SPECIALTY_URL, data={'action': 'remove', 'skill': 'athletics',
                                             'specialty': 'Jump', **fresh})
    assert gone.status_code == 302
    [(_id, data)] = _stored(app)
    assert data['skill_specialties'] == {'athletics': [], 'firearms': ['Quickdraw']}


@pytest.mark.parametrize('action, skill, specialty', [
    ('add', 'Firearms', 'Quickdraw'), ('remove', 'athletics', 'Jump')])
def test_specialty_is_refused_when_the_sheet_changed_while_the_editor_was_open(action, skill, specialty):
    app = _app()
    _seed(app, OLD)
    client, _page, fields, _text = _open(app)
    _change_behind_the_editor(app, NEWER)

    res = client.post(SPECIALTY_URL, data={'action': action, 'skill': skill,
                                            'specialty': specialty, **fields})

    assert res.status_code == 409
    body = res.get_data(as_text=True)
    assert 'changed since you opened the editor' in body
    assert [data for _id, data in _stored(app)] == [NEWER]
    assert _audits(app) == []
    if action == 'add':    # what staff typed is still in the add form
        assert 'value="Quickdraw"' in body and 'value="Firearms"' in body


def test_specialty_is_refused_for_a_replaced_sheet_and_for_a_request_without_fields():
    app = _app()
    _seed(app, OLD)
    client, _page, fields, _text = _open(app)
    no_fields = client.post(SPECIALTY_URL, data={'action': 'add', 'skill': 'Firearms',
                                                  'specialty': 'Quickdraw'})
    assert no_fields.status_code == 409
    new_id = _replace_behind_the_editor(app, NEWER)
    replaced = client.post(SPECIALTY_URL, data={'action': 'add', 'skill': 'Firearms',
                                                 'specialty': 'Quickdraw', **fields})
    assert replaced.status_code == 409
    assert _stored(app) == [(new_id, NEWER)]


def test_specialty_save_does_not_overwrite_a_change_landing_mid_request(monkeypatch):
    app = _app()
    _seed(app, OLD)
    client, _page, fields, _text = _open(app)
    real = roster_module._sheet_is_stale

    def late_change(draft):
        stale = real(draft)
        _change_behind_the_editor(app, NEWER)
        return stale

    monkeypatch.setattr(roster_module, '_sheet_is_stale', late_change)
    res = client.post(SPECIALTY_URL, data={'action': 'add', 'skill': 'Firearms',
                                            'specialty': 'Quickdraw', **fields})
    assert res.status_code == 409
    assert [data for _id, data in _stored(app)] == [NEWER]
    assert _audits(app) == []


def test_a_specialty_post_for_a_character_with_no_sheet_still_says_so():
    app = _app()
    _seed(app)
    client, _page, fields, _text = _open(app)
    res = client.post(SPECIALTY_URL, data={'action': 'add', 'skill': 'Firearms',
                                            'specialty': 'Quickdraw', **fields})
    assert res.status_code == 302     # unchanged: the existing "no living sheet" refusal
    assert _stored(app) == []


def test_the_editor_without_a_sheet_offers_no_specialty_or_delete_forms():
    app = _app()
    _seed(app)
    _client, page, _fields, _text = _open(app)
    assert 'value="remove"' not in page and 'Yes, delete it' not in page
    # The one form is the save form, and it names the no-sheet state.
    assert page.count('name="reviewed_fingerprint"') == 1


# ── the route's own plumbing is untouched ────────────────────────────────────

def test_non_staff_are_still_turned_away():
    app = _app()
    _seed(app, OLD)
    res = app.test_client().post(URL, data={'action': 'save', 'sheet_json': json.dumps(NEWER)})
    assert res.status_code in (302, 401, 403)
    assert [data for _id, data in _stored(app)] == [OLD]


def test_a_missing_character_is_a_404():
    app = _app()
    assert _staff(app).get('/roster/Nobody/edit-sheet').status_code == 404
