"""A damaged ``sheet_review`` row must not 500 the import review page (#592).

A stored import can be damaged by a hand edit of the database. (Before #599 a player's own
upload could damage it too: the import route copied an export's ratings across as sent. It now
refuses wrong-typed values, so only an edit reaches here.) The fixtures build a real import
through the player's route, then damage the stored text the way a hand edit would, and read the
staff review page through its real route.

The contract: an import is damaged if and only if building the review page for its stored
sheet raises. The page and the approval guard call the same function, so whatever the page
draws can be approved and whatever it cannot is refused. The shapes below are sorted by what
the page did before this change: drew them (still drawn and approvable) or raised (now the
damaged notice, or drawn where the only fault was a sort that could not compare levels).
"""
import json

import pytest

from app.db import CharacterDraft, DbAuditLog, db
from tests.test_ingrained_powers import NAME, _app, _player, _seed, _staff

_ROD = {
    'attributes': {'strength': 2},
    'merits': [{'name': 'Linguistics', 'rating': 1}],
    'backgrounds': [{'name': 'Resources', 'rating': 2}],
}

DAMAGED = 'data-testid="import-data-damaged"'

# Stored text the page cannot read as a sheet, however it got that way.
_UNREADABLE = [
    pytest.param('{not json', id='not-json'),
    pytest.param('[1, 2, 3]', id='json-list'),
    pytest.param('"a string"', id='json-string'),
    pytest.param('42', id='json-number'),
    pytest.param('null', id='json-null'),
    pytest.param('{"attributes": "x"', id='truncated-json'),
]

# Valid JSON object whose fields have the types the page cannot draw: what a hand edit of the
# database leaves (the player's route refuses these uploads since #599).
_WRONG_TYPED = [
    pytest.param({'attributes': 'strong'}, id='attributes-string'),
    pytest.param({'attributes': None}, id='attributes-null'),
    pytest.param({'skills': None}, id='skills-null'),
    pytest.param({'flaws': [{'name': 'Enemy', 'level': ' 1 '}]}, id='flaw-level-padded-text'),
    pytest.param({'attributes': ['strength']}, id='attributes-list'),
    pytest.param({'attributes': {'strength': 'x'}}, id='attribute-value-string'),
    pytest.param({'attributes': {'strength': None}}, id='attribute-value-null'),
    pytest.param({'skills': [1, 2]}, id='skills-list'),
    pytest.param({'skills': {'brawl': 'x'}}, id='skill-value-string'),
    pytest.param({'disciplines': 'dominate'}, id='disciplines-string'),
    pytest.param({'disciplines': 7}, id='disciplines-number'),
    pytest.param({'disciplines': ['dominate', 3]}, id='disciplines-non-dict'),
    pytest.param({'merits': 'x'}, id='merits-string'),
    pytest.param({'merits': [1, 'two']}, id='merits-non-dict'),
    pytest.param({'merits': [{'name': 'Linguistics', 'level': 'one'}]}, id='merit-level-string'),
    pytest.param({'flaws': 7}, id='flaws-number'),
    pytest.param({'flaws': {'a': 1}}, id='flaws-dict'),
    pytest.param({'flaws': [None]}, id='flaws-null-entry'),
    pytest.param({'flaws': [{'name': 'Enemy', 'level': None}]}, id='flaw-level-null'),
    pytest.param({'backgrounds': [{'name': 'Resources', 'level': 'two'}]}, id='background-level-string'),
    pytest.param({'skillSpecialties': [{'skill': 'brawl', 'name': 7}]}, id='cc-specialty-name-number'),
]

# Odd, but the page draws them, so they are not reported as damage.
_TOLERATED = [
    pytest.param({}, id='no-keys'),
    pytest.param({'disciplines': None, 'merits': None, 'flaws': None, 'backgrounds': None}, id='null-lists'),
    # Drawn before this change too: labels the page prints, and specialties it never reads.
    pytest.param({'disciplines': [{'name': 'Compel', 'discipline': 'dominate', 'level': 'two'}]}, id='discipline-level-words'),
    pytest.param({'disciplines': [{'name': 'Compel', 'discipline': 'dominate', 'level': None}]}, id='discipline-level-null'),
    pytest.param({'disciplines': [{'name': 'Compel', 'discipline': 'dominate', 'level': 'two'},
                                  {'name': 'Mesmerize', 'discipline': 'dominate', 'level': '2'}]}, id='discipline-levels-text-pair'),
    pytest.param({'skill_specialties': 'x'}, id='specialties-string-unread'),
    pytest.param({'skill_specialties': {'brawl': 7}}, id='specialties-int-unread'),
    pytest.param({'skills': {'brawl': None, 'occult': '', 'craft': 0, 'melee': [], 'drive': {}}}, id='unrated-skills'),
    pytest.param({'backgrounds': 'x'}, id='backgrounds-string'),
    pytest.param({'backgrounds': {'a': 1}}, id='backgrounds-object'),
    # Keys the page does not draw are not judged (a real upload can carry them).
    pytest.param({'attributes': {'strength': 2, 'notes': 'strong'}}, id='extra-attribute-text'),
    pytest.param({'attributes': {'strength': 2, 'future_trait': None}}, id='extra-attribute-null'),
    pytest.param({'skills': {'brawl': 1, 'underwater_basketry': 'x'}}, id='extra-skill-text'),
    # Readable representations of a level.
    pytest.param({'disciplines': [{'name': 'Compel', 'discipline': 'dominate', 'level': '1'}]}, id='discipline-level-digits'),
    pytest.param({'merits': [{'name': 'Linguistics', 'level': 2.0}]}, id='float-level'),
    pytest.param({'disciplines': [{'name': 'Compel', 'discipline': 'dominate'}]}, id='discipline-without-level'),
    pytest.param({'merits': [{'name': 'Linguistics'}], 'flaws': [{'name': 'Enemy'}],
                  'backgrounds': [{'name': 'Resources'}]}, id='entries-without-level'),
    pytest.param({'backgrounds': [{'name': 'Resources', 'level': 1}, 'junk', 7]}, id='background-non-dict-entries'),
    pytest.param({'touchstones': 'x'}, id='touchstones-string'),
    pytest.param({'touchstones': [7]}, id='touchstones-non-dict'),
    pytest.param({'convictions': 'x'}, id='convictions-string'),
    pytest.param({'skillSpecialties': 'x'}, id='cc-specialties-string'),
    pytest.param({'skillSpecialties': [7, {'skill': 'brawl', 'name': 'Boxing'}]}, id='cc-specialties-non-dict'),
    pytest.param({'humanity': [1]}, id='humanity-list'),
    pytest.param({'clan': {'a': 1}}, id='clan-dict'),
    pytest.param({'generation': ['x']}, id='generation-list'),
]


def _import(app):
    resp = _player(app).post(f'/player/{NAME}/import-sheet', data={'sheet_json': json.dumps(_ROD)})
    assert resp.status_code in (200, 302)
    with app.app_context():
        return CharacterDraft.query.filter_by(character_name=NAME, status='sheet_review').first().id


def _store(app, draft_id, raw, *, status=None):
    """Overwrite a draft's stored sheet text, as a hand edit of the database would."""
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        draft.character_data = raw
        if status:
            draft.status = status
        db.session.commit()


def _snapshot(app):
    with app.app_context():
        return (
            [(d.id, d.status, d.character_name, d.character_data, d.revision_notes)
             for d in CharacterDraft.query.order_by(CharacterDraft.id).all()],
            DbAuditLog.query.count(),
        )


def _page(app, draft_id):
    return _staff(app).get(f'/cc-admin/sheet-imports/{draft_id}')


def _setup(raw):
    app = _app()
    _seed(app)
    draft_id = _import(app)
    _store(app, draft_id, raw)
    return app, draft_id


def _assert_damaged_page(resp):
    body = resp.data.decode()
    assert resp.status_code == 200, body[:300]
    assert DAMAGED in body
    assert "saved review data is damaged" in body
    assert 'for a re-import' in body
    return body


def _assert_no_approve_form(body, draft_id):
    # A damaged import offers nothing to approve: the form posts a fingerprint of
    # the damaged text and would put the sheet on the character.
    assert f'/cc-admin/sheet-imports/{draft_id}/approve' not in body


@pytest.mark.parametrize('raw', _UNREADABLE)
def test_unreadable_stored_text_shows_a_message_not_a_500(raw):
    app, draft_id = _setup(raw)
    before = _snapshot(app)
    body = _assert_damaged_page(_page(app, draft_id))
    _assert_no_approve_form(body, draft_id)
    assert _snapshot(app) == before


@pytest.mark.parametrize('field', _WRONG_TYPED)
def test_wrong_typed_fields_show_a_message_not_a_500(field):
    app, draft_id = _setup(json.dumps(field))
    before = _snapshot(app)
    body = _assert_damaged_page(_page(app, draft_id))
    _assert_no_approve_form(body, draft_id)
    assert _snapshot(app) == before


@pytest.mark.parametrize('field', _TOLERATED)
def test_odd_but_drawable_sheets_still_render_without_the_message(field):
    app, draft_id = _setup(json.dumps(field))
    resp = _page(app, draft_id)
    assert resp.status_code == 200
    assert DAMAGED not in resp.data.decode()


def test_the_damaged_page_still_lets_staff_deny_the_import():
    app, draft_id = _setup('[1, 2, 3]')
    body = _assert_damaged_page(_page(app, draft_id))
    assert f'/cc-admin/sheet-imports/{draft_id}/deny' in body
    resp = _staff(app).post(f'/cc-admin/sheet-imports/{draft_id}/deny', data={'deny_notes': 'please re-import'})
    assert resp.status_code == 302
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'denied' and draft.revision_notes == 'please re-import'


@pytest.mark.parametrize('raw', ['[1, 2, 3]', '{not json', '', json.dumps({'attributes': {'strength': 'x'}})])
def test_a_damaged_import_cannot_be_approved_over_the_live_sheet(raw):
    """A hand-built or stale Approve post (the page shows no form) is refused: the live sheet stays."""
    from app.blueprints.cc_admin import review_fingerprint
    app, draft_id = _setup(raw)
    with app.app_context():
        fingerprint = review_fingerprint(db.session.get(CharacterDraft, draft_id))
    before = _snapshot(app)
    resp = _staff(app).post(f'/cc-admin/sheet-imports/{draft_id}/approve',
                            data={'reviewed_fingerprint': fingerprint}, follow_redirects=True)
    body = resp.data.decode()
    assert resp.status_code == 200
    assert 'Approval aborted' in body and DAMAGED in body
    assert _snapshot(app) == before
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'sheet_review'
        assert CharacterDraft.query.filter_by(character_name=NAME, status='approved').count() == 1


def test_an_upload_with_a_string_rating_is_refused_at_the_player_route_and_never_reaches_review():
    """Through the real player route. It used to be stored as sent and read as damaged here (#592);
    since #599 the player is told, and no import is created (test_rod_import_wrong_types.py)."""
    app = _app()
    _seed(app)
    before = _snapshot(app)
    rod = {'attributes': {'strength': 'x'}, 'merits': [{'name': 'Linguistics', 'rating': 'two'}]}
    resp = _player(app).post(f'/player/{NAME}/import-sheet', data={'sheet_json': json.dumps(rod)})
    assert resp.status_code == 200 and b'could not be imported' in resp.data
    assert _snapshot(app) == before


def test_a_sheet_missing_every_key_still_renders():
    app, draft_id = _setup('{}')
    resp = _page(app, draft_id)
    assert resp.status_code == 200
    assert DAMAGED not in resp.data.decode()


def test_an_empty_stored_sheet_reads_as_damaged_not_as_a_blank_import():
    for raw in ('', None):
        app, draft_id = _setup(raw)
        _assert_damaged_page(_page(app, draft_id))


@pytest.mark.parametrize('raw', _UNREADABLE)
def test_a_damaged_current_sheet_does_not_500_the_page(raw):
    """The character's live approved sheet is damaged: the import beside it still shows."""
    app = _app()
    _seed(app)
    draft_id = _import(app)
    with app.app_context():
        approved = CharacterDraft.query.filter_by(character_name=NAME, status='approved').first()
        approved.character_data = raw
        db.session.commit()
    before = _snapshot(app)
    resp = _page(app, draft_id)
    body = resp.data.decode()
    assert resp.status_code == 200, body[:300]
    assert 'data-testid="current-sheet-damaged"' in body
    assert 'first-time import' not in body
    assert DAMAGED not in body
    assert f'/cc-admin/sheet-imports/{draft_id}/approve' in body
    assert _snapshot(app) == before


def _approve(app, draft_id):
    """Post Approve as the page for the stored sheet would: with its fingerprint."""
    from app.blueprints.cc_admin import review_fingerprint
    with app.app_context():
        fingerprint = review_fingerprint(db.session.get(CharacterDraft, draft_id))
    return _staff(app).post(f'/cc-admin/sheet-imports/{draft_id}/approve',
                            data={'reviewed_fingerprint': fingerprint}, follow_redirects=True)


def _statuses(app):
    with app.app_context():
        return sorted(d.status for d in CharacterDraft.query.all())


@pytest.mark.parametrize('field', _TOLERATED)
def test_what_the_page_can_draw_can_be_approved(field):
    """Approval is refused only for what the page calls damaged: the two cannot disagree."""
    app, draft_id = _setup(json.dumps(field))
    resp = _approve(app, draft_id)
    assert resp.status_code == 200
    assert b'Approval aborted' not in resp.data
    assert _statuses(app) == ['approved', 'superseded']


# The three shapes the code review of #592 found the first version got wrong, verbatim.
_BASE = {'attributes': {'strength': 2}, 'skills': {}, 'disciplines': [], 'merits': [], 'backgrounds': [], 'flaws': []}
_REVIEW_CASES = {
    'mixed-missing-level': {**_BASE, 'disciplines': [
        {'name': 'Compel', 'discipline': 'dominate'},
        {'name': 'Mesmerize', 'discipline': 'dominate', 'level': 2}]},
    'unused-attribute': {**_BASE, 'attributes': {'strength': 2, 'notes': 'strong'}},
    'string-discipline-levels': {**_BASE, 'disciplines': [
        {'name': 'Compel', 'discipline': 'dominate', 'level': '1'},
        {'name': 'Mesmerize', 'discipline': 'dominate', 'level': '2'}]},
}


@pytest.mark.parametrize('name', list(_REVIEW_CASES))
def test_reviewed_shapes_draw_and_approve_instead_of_500_or_refusal(name):
    app, draft_id = _setup(json.dumps(_REVIEW_CASES[name]))
    before = _snapshot(app)
    resp = _page(app, draft_id)
    body = resp.data.decode()
    assert resp.status_code == 200 and DAMAGED not in body
    assert f'/cc-admin/sheet-imports/{draft_id}/approve' in body
    assert _snapshot(app) == before
    resp = _approve(app, draft_id)
    assert b'Approval aborted' not in resp.data
    assert _statuses(app) == ['approved', 'superseded']
    with app.app_context():  # the stored sheet is approved as it was, not the display copy
        approved = CharacterDraft.query.filter_by(id=draft_id).one()
        assert approved.status == 'approved'
        assert json.loads(approved.character_data)['disciplines'] == _REVIEW_CASES[name]['disciplines']


@pytest.mark.parametrize('name', list(_REVIEW_CASES))
def test_reviewed_shapes_on_the_current_sheet_draw_in_its_card(name):
    app = _app()
    _seed(app)
    draft_id = _import(app)
    with app.app_context():
        approved = CharacterDraft.query.filter_by(character_name=NAME, status='approved').first()
        approved.character_data = json.dumps(_REVIEW_CASES[name])
        db.session.commit()
    body = _page(app, draft_id).data.decode()
    assert 'data-testid="current-sheet-damaged"' not in body and DAMAGED not in body
    assert 'first-time import' not in body


def test_missing_levels_do_not_break_the_current_card_when_mixed():
    app = _app()
    _seed(app)
    draft_id = _import(app)
    with app.app_context():
        approved = CharacterDraft.query.filter_by(character_name=NAME, status='approved').first()
        approved.character_data = json.dumps({'disciplines': [{}, {'level': 2}]})
        db.session.commit()
    resp = _page(app, draft_id)
    assert resp.status_code == 200 and b'current-sheet-damaged' not in resp.data


def test_an_upload_with_an_extra_attribute_key_is_reviewed_and_approved():
    """Through the real player route: an export key the page does not draw is no damage."""
    app = _app()
    _seed(app)
    rod = {'attributes': {'strength': 2, 'notes': 'strong', 'future_trait': None}, 'skills': {'brawl': '2'}}
    assert _player(app).post(f'/player/{NAME}/import-sheet', data={'sheet_json': json.dumps(rod)}).status_code == 302
    with app.app_context():
        draft_id = CharacterDraft.query.filter_by(status='sheet_review').one().id
    assert DAMAGED not in _page(app, draft_id).data.decode()
    assert b'Approval aborted' not in _approve(app, draft_id).data
    assert _statuses(app) == ['approved', 'superseded']


def _upload(app, rod):
    """Upload a Realm of Darkness export through the player's route; the pending import's id."""
    resp = _player(app).post(f'/player/{NAME}/import-sheet', data={'sheet_json': json.dumps(rod)})
    assert resp.status_code == 302, resp.data.decode()[:300]
    with app.app_context():
        return CharacterDraft.query.filter_by(status='sheet_review').one().id


# Real uploads the second code review of #592 found refused although main drew and approved
# them: each goes upload -> staff review -> approve, through the real routes.
@pytest.mark.parametrize('rod', [
    pytest.param({'attributes': {'strength': 2}, 'skills': {'brawl': {'value': None}}}, id='skill-null'),
    pytest.param({'attributes': {'strength': 2}, 'skills': {'brawl': {'value': ''}}}, id='skill-empty-text'),
    pytest.param({'attributes': {'strength': 2}, 'skills': {'brawl': {'value': 0, 'spec': 7}}}, id='unread-specialty'),
    pytest.param({'attributes': {'strength': 2}, 'skills': {'brawl': {'value': 1, 'spec': {'Boxing': True}}}},
                 id='dict-specialty'),
])
def test_uploads_main_could_review_are_still_reviewed_and_approved(rod):
    app = _app()
    _seed(app)
    draft_id = _upload(app, rod)
    before = _snapshot(app)
    body = _page(app, draft_id).data.decode()
    assert DAMAGED not in body and f'/cc-admin/sheet-imports/{draft_id}/approve' in body
    assert _snapshot(app) == before
    assert b'Approval aborted' not in _approve(app, draft_id).data
    assert _statuses(app) == ['approved', 'superseded']
    if rod['skills']['brawl'].get('spec') == {'Boxing': True}:
        assert 'Boxing' in body  # the specialty is drawn, as it was


def test_discipline_levels_are_drawn_as_stored_not_rewritten():
    app, draft_id = _setup(json.dumps({'disciplines': [
        {'name': 'Compel', 'discipline': 'dominate', 'level': 'two'},
        {'name': 'Mesmerize', 'discipline': 'dominate', 'level': 3}]}))
    body = _page(app, draft_id).data.decode()
    assert 'Ltwo' in body and 'L3' in body and DAMAGED not in body


def test_a_missing_level_is_drawn_as_it_was_and_sorts_first():
    app, draft_id = _setup(json.dumps({'disciplines': [
        {'name': 'Mesmerize', 'discipline': 'dominate', 'level': 2}, {'name': 'Compel', 'discipline': 'dominate'}]}))
    body = _page(app, draft_id).data.decode()
    assert DAMAGED not in body and 'L?' in body
    assert body.index('Compel') < body.index('Mesmerize')


# ── an outage is not damage ──────────────────────────────────────────────────

def _healthy_import():
    app = _app()
    _seed(app, {'clan': 'Ventrue'})
    draft_id = _upload(app, {'attributes': {'strength': 2}})
    return app, draft_id


def _outage_then_recovery(app, draft_id, *, outage):
    """GET and a fresh-fingerprint Approve during an outage, then Approve once it is over.

    During it both must fail as ordinary errors: not the damaged notice, not the "Deny it"
    instruction, not an approval refused as damaged, and nothing written. Afterwards the same,
    untouched import approves.
    """
    from app.blueprints.cc_admin import review_fingerprint
    client = _staff(app)
    url = f'/cc-admin/sheet-imports/{draft_id}'
    assert DAMAGED not in client.get(url).data.decode()  # healthy first
    with app.app_context():
        fingerprint = review_fingerprint(db.session.get(CharacterDraft, draft_id))
    before = _snapshot(app)
    with outage():
        for send in (lambda: client.get(url),
                     lambda: client.post(url + '/approve', data={'reviewed_fingerprint': fingerprint})):
            with pytest.raises(Exception) as caught:
                send()
            assert 'damaged' not in str(caught.value).lower()
    assert _snapshot(app) == before
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'sheet_review'
    body = client.get(url).data.decode()
    assert DAMAGED not in body and f'{url}/approve' in body
    resp = client.post(url + '/approve', data={'reviewed_fingerprint': fingerprint}, follow_redirects=True)
    assert b'damaged' not in resp.data and b'Approval aborted' not in resp.data
    assert _statuses(app) == ['approved', 'superseded']


def test_a_database_error_reading_the_current_sheet_is_not_damage():
    from contextlib import contextmanager

    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError
    app, draft_id = _healthy_import()

    def fail(conn, cursor, statement, params, *args):
        if 'FROM character_drafts' in statement and 'character_drafts.status =' in statement:
            raise OperationalError(statement, params, RuntimeError('transient test failure'))

    @contextmanager
    def outage():
        with app.app_context():
            engine = db.engine
            event.listen(engine, 'before_cursor_execute', fail)
        try:
            yield
        finally:
            event.remove(engine, 'before_cursor_execute', fail)

    _outage_then_recovery(app, draft_id, outage=outage)


def test_a_database_error_in_a_warning_check_is_not_damage():
    from contextlib import contextmanager
    from unittest.mock import patch

    from sqlalchemy.exc import OperationalError

    from app.blueprints import cc_admin
    app, draft_id = _healthy_import()

    @contextmanager
    def outage():
        with patch.object(cc_admin, 'missing_bought_flags',
                          side_effect=OperationalError('select spends', {}, RuntimeError('transient test failure'))):
            yield

    _outage_then_recovery(app, draft_id, outage=outage)


def test_a_template_that_cannot_be_loaded_is_not_damage():
    from contextlib import contextmanager
    from unittest.mock import patch

    from jinja2 import TemplateNotFound

    from app.blueprints import cc_admin
    app, draft_id = _healthy_import()

    @contextmanager
    def outage():
        with patch.object(cc_admin, 'get_template_attribute',
                          side_effect=TemplateNotFound('cc_admin/_sheet_summary.html')):
            yield

    _outage_then_recovery(app, draft_id, outage=outage)


def test_a_data_shaped_failure_is_still_damage_while_the_database_is_healthy():
    app, draft_id = _setup('{"attributes": "strong"}')
    assert DAMAGED in _page(app, draft_id).data.decode()


def _exceptions():
    from jinja2 import TemplateNotFound, TemplateSyntaxError, UndefinedError
    from sqlalchemy.exc import NoSuchColumnError, OperationalError
    return [
        pytest.param(TypeError('x'), True, id='type'),
        pytest.param(ValueError('x'), True, id='value'),
        pytest.param(KeyError('x'), True, id='key'),
        pytest.param(AttributeError('x'), True, id='attribute'),
        pytest.param(IndexError('x'), True, id='index'),
        pytest.param(RecursionError('x'), True, id='recursion'),
        pytest.param(OverflowError('x'), True, id='arithmetic'),
        pytest.param(UnicodeEncodeError('utf-8', 'x', 0, 1, 'x'), True, id='unicode-is-a-value-error'),
        pytest.param(UndefinedError('x'), True, id='jinja-undefined'),
        pytest.param(OperationalError('s', {}, RuntimeError('x')), False, id='database'),
        pytest.param(NoSuchColumnError('x'), False, id='database-that-is-also-a-key-error'),
        pytest.param(TemplateNotFound('x'), False, id='template-not-found'),
        pytest.param(TemplateSyntaxError('x', 1), False, id='template-syntax'),
        pytest.param(OSError('x'), False, id='filesystem'),
        pytest.param(FileNotFoundError('x'), False, id='file-not-found'),
        pytest.param(MemoryError(), False, id='memory'),
        pytest.param(RuntimeError('x'), False, id='anything-else'),
    ]


@pytest.mark.parametrize('exc, damage', _exceptions())
def test_only_data_shaped_errors_count_as_damage(exc, damage):
    from app.blueprints.cc_admin import _is_data_damage
    assert _is_data_damage(exc) is damage


def test_a_failure_to_build_the_page_is_logged_with_its_traceback():
    from unittest.mock import patch

    from app.blueprints import cc_admin
    app, draft_id = _setup('{"attributes": "strong"}')
    with patch.object(cc_admin.logger, 'exception') as logged:
        assert DAMAGED in _page(app, draft_id).data.decode()
    assert logged.called and 'cannot be built' in logged.call_args.args[0]


def test_the_summary_partial_is_found_by_an_app_with_no_templates_of_its_own():
    """A minimal app that registers the blueprint (as several test apps do) must not read as damage."""
    from flask import Flask

    from app.blueprints.cc_admin import bp
    bare = Flask(__name__)
    bare.register_blueprint(bp)
    with bare.app_context():
        from flask import get_template_attribute
        summary = get_template_attribute('cc_admin/_sheet_summary.html', 'sheet_summary')
        assert 'No sheet data' in summary(None)


def test_an_undamaged_import_shows_no_damage_message():
    app = _app()
    _seed(app)
    draft_id = _import(app)
    body = _page(app, draft_id).data.decode()
    assert DAMAGED not in body
    assert f'/cc-admin/sheet-imports/{draft_id}/approve' in body
