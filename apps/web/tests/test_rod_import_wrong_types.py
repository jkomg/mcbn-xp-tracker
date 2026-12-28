"""The player's sheet import refuses wrong-typed values instead of storing them (#599).

The import route used to copy an export's attribute values and merit/flaw/background/loresheet
ratings across as sent, so ``"rating": "two"`` was stored and the staff review page then read
the import as damaged (#592/#603) while the player was never told. The upload is now refused,
with a message naming where the value is, and nothing is stored: no pending import, no change
to a pending one already waiting, no audit entry.

Two layers, tested separately. A readable check names the values the export maps (so the player
is told what to fix); behind it the upload is held to the staff page's own rule, so *anything*
staff would see as damaged is refused too, whatever shape it has. What the page draws, such as
extra export keys or an unrated skill, is still accepted.
"""
import json

import pytest

from app.db import CharacterDraft, DbAuditLog, db
from tests.test_ingrained_powers import NAME, _app, _player, _seed, _staff

_GOOD = {
    'attributes': {'strength': 2, 'dexterity': 3},
    'skills': {'brawl': {'value': 2, 'spec': ['Boxing']}},
    'merits': [{'name': 'Linguistics', 'rating': 1}],
    'backgrounds': [{'name': 'Resources', 'rating': 2}],
    'flaws': [{'name': 'Enemy', 'rating': 1}],
    'loresheets': [{'name': 'The Nictuku', 'rating': 1}],
    'humanity': 7,
    'blood_potency': 2,
}


def _rod(**over):
    rod = json.loads(json.dumps(_GOOD))
    rod.update(over)
    return rod


def _post(app, rod, client=None):
    return (client or _player(app)).post(f'/player/{NAME}/import-sheet', data={'sheet_json': json.dumps(rod)})


def _state(app):
    with app.app_context():
        return (
            [(d.id, d.status, d.character_data) for d in CharacterDraft.query.order_by(CharacterDraft.id).all()],
            DbAuditLog.query.count(),
        )


# Each of these was accepted and stored as sent. (The nested value, the wrong value.)
_WRONG = [
    pytest.param({'attributes': {'strength': 'strong'}}, 'attributes.strength', id='attribute-text'),
    pytest.param({'attributes': {'strength': None}}, 'attributes.strength', id='attribute-null'),
    pytest.param({'attributes': {'strength': [2]}}, 'attributes.strength', id='attribute-list'),
    pytest.param({'attributes': {'strength': True}}, 'attributes.strength', id='attribute-bool'),
    pytest.param({'attributes': {'strength': '2'}}, 'attributes.strength', id='attribute-digit-text'),
    pytest.param({'attributes': 'strong'}, 'attributes', id='attributes-text'),
    pytest.param({'attributes': None}, 'attributes', id='attributes-null'),
    pytest.param({'attributes': [2, 3]}, 'attributes', id='attributes-list'),
    pytest.param({'merits': [{'name': 'Linguistics', 'rating': 'two'}]}, 'merits[0]', id='merit-rating-text'),
    pytest.param({'merits': [{'name': 'Linguistics', 'rating': None}]}, 'merits[0]', id='merit-rating-null'),
    pytest.param({'merits': [{'name': 'Linguistics', 'rating': [1]}]}, 'merits[0]', id='merit-rating-list'),
    pytest.param({'merits': [{'name': 'Linguistics', 'rating': 1}, {'name': 'Resources', 'rating': '3'}]},
                 'merits[1]', id='second-merit-rating-digit-text'),
    pytest.param({'backgrounds': [{'name': 'Resources', 'rating': 'two'}]}, 'backgrounds[0]', id='background-rating-text'),
    pytest.param({'flaws': [{'name': 'Enemy', 'rating': {'a': 1}}]}, 'flaws[0]', id='flaw-rating-object'),
    pytest.param({'loresheets': [{'name': 'The Nictuku', 'rating': 'one'}]}, 'loresheets[0]', id='loresheet-rating-text'),
    pytest.param({'skills': {'brawl': 'x'}}, 'skills.brawl', id='skill-text'),
    pytest.param({'skills': {'brawl': {'value': 'x'}}}, 'skills.brawl', id='skill-value-text'),
    pytest.param({'skills': {'brawl': {'value': [1]}}}, 'skills.brawl', id='skill-value-list'),
    # str.isdigit() is true for these, int() rejects them: a refusal with the usual message, never a 500.
    pytest.param({'skills': {'brawl': '²'}}, 'skills.brawl', id='skill-superscript-two'),
    pytest.param({'skills': {'brawl': '³'}}, 'skills.brawl', id='skill-superscript-three'),
    pytest.param({'skills': {'brawl': '①'}}, 'skills.brawl', id='skill-circled-one'),
    pytest.param({'skills': {'brawl': '２'}}, 'skills.brawl', id='skill-fullwidth-two'),
    pytest.param({'skills': {'brawl': '٣'}}, 'skills.brawl', id='skill-arabic-indic-three'),
    pytest.param({'skills': {'brawl': {'value': '²'}}}, 'skills.brawl', id='skill-value-superscript'),
    pytest.param({'skills': {'brawl': '-1'}}, 'skills.brawl', id='skill-negative-text'),
    pytest.param({'skills': {'brawl': '9' * 5000}}, 'skills.brawl', id='skill-more-digits-than-int-parses'),
    pytest.param({'humanity': 'seven'}, 'humanity', id='humanity-text'),
    pytest.param({'blood_potency': [2]}, 'blood_potency', id='blood-potency-list'),
    pytest.param({'merits': 'x'}, 'merits', id='merits-text'),
    pytest.param({'merits': [1, 'two']}, 'merits[0]', id='merits-non-object-entries'),
    pytest.param({'skills': [1, 2]}, 'skills', id='skills-list'),
    pytest.param({'skills': None}, 'skills', id='skills-null'),      # refused before (it could not be parsed): now with a reason
    pytest.param({'disciplines': ['dominate']}, 'disciplines', id='disciplines-list'),
]


@pytest.mark.parametrize('over,where', _WRONG)
def test_a_wrong_typed_upload_is_refused_with_a_message_and_stores_nothing(over, where):
    app = _app()
    _seed(app)
    before = _state(app)
    resp = _post(app, _rod(**over))
    body = resp.data.decode()
    assert resp.status_code == 200                       # the form again, not a redirect
    assert 'could not be imported' in body and where in body
    assert _state(app) == before                         # no pending import, no audit entry


def test_a_refused_upload_leaves_the_pending_import_waiting_for_review_alone():
    app = _app()
    _seed(app)
    assert _post(app, _GOOD).status_code == 302
    before = _state(app)
    assert _post(app, _rod(merits=[{'name': 'Linguistics', 'rating': 'two'}])).status_code == 200
    assert _state(app) == before
    with app.app_context():
        assert CharacterDraft.query.filter_by(status='sheet_review').count() == 1


def test_every_wrong_value_is_named_up_to_a_few():
    app = _app()
    _seed(app)
    body = _post(app, _rod(attributes={'strength': 'x', 'dexterity': None},
                           merits=[{'name': 'A', 'rating': 'one'}, {'name': 'B', 'rating': 'two'}],
                           humanity='high', flaws=[{'name': 'C', 'rating': 'one'}])).data.decode()
    for where in ('attributes.strength', 'attributes.dexterity', 'merits[0]', 'merits[1]', 'humanity'):
        assert where in body
    assert 'more' in body                                 # six wrong values: five named, the rest counted


def test_the_message_names_the_value_the_wrong_way_round():
    from app.blueprints.player import _rod_wrong_typed
    assert _rod_wrong_typed(_rod(merits=[{'name': 'Linguistics', 'rating': 'two'}])) == [
        'merits[0] "Linguistics": rating is text ("two"), not a number']
    assert _rod_wrong_typed(_rod(attributes={'strength': None})) == [
        'attributes.strength is empty, not a number']


# What a real export carries is still accepted, and staff review and approve it as before.
_STILL_ACCEPTED = [
    pytest.param({}, id='the-good-export'),
    pytest.param({'attributes': {'strength': 2, 'notes': 'strong', 'future_trait': None}}, id='extra-attribute-keys'),
    pytest.param({'attributes': {}}, id='no-attribute-values'),
    pytest.param({'attributes': {'strength': 2.0}}, id='whole-float'),
    pytest.param({'skills': {'brawl': '2'}}, id='skill-digit-text'),
    pytest.param({'skills': {'brawl': {'value': None}}}, id='skill-null'),
    pytest.param({'skills': {'brawl': {'value': ''}}}, id='skill-empty-text'),
    pytest.param({'skills': {'brawl': {'value': 0, 'spec': 7}}}, id='unread-specialty'),
    pytest.param({'skills': {'brawl': 0, 'occult': None, 'craft': ''}}, id='unrated-skills'),
    pytest.param({'disciplines': None, 'merits': None, 'backgrounds': None, 'flaws': None,
                  'loresheets': None}, id='null-sections'),
    pytest.param({'merits': [{'name': 'Linguistics'}], 'flaws': [{'name': 'Enemy'}],
                  'backgrounds': [{'name': 'Resources'}]}, id='entries-without-rating'),
    pytest.param({'humanity': None, 'blood_potency': None}, id='vitals-null'),
    pytest.param({'disciplines': [], 'merits': {}, 'backgrounds': '', 'flaws': 0, 'loresheets': False},
                 id='empty-sections-of-the-other-kind'),
    pytest.param({'touchstones': 'a\n\nb', 'convictions': 'x\n\ny'}, id='text-touchstones-and-convictions'),
    pytest.param({'generation': '13th'}, id='generation-text'),
]


@pytest.mark.parametrize('over', _STILL_ACCEPTED)
def test_what_a_real_export_carries_is_still_accepted_reviewed_and_approved(over):
    app = _app()
    _seed(app)
    assert _post(app, _rod(**over)).status_code == 302
    with app.app_context():
        draft_id = CharacterDraft.query.filter_by(status='sheet_review').one().id
    page = _staff(app).get(f'/cc-admin/sheet-imports/{draft_id}')
    assert page.status_code == 200 and b'import-data-damaged' not in page.data
    resp = _staff(app).post(f'/cc-admin/sheet-imports/{draft_id}/approve',
                            data={'reviewed_fingerprint': _fingerprint(app, draft_id)})
    assert resp.status_code == 302
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'


def _fingerprint(app, draft_id):
    from app.blueprints.cc_admin import review_fingerprint
    with app.app_context():
        return review_fingerprint(db.session.get(CharacterDraft, draft_id))


def test_a_skill_given_as_text_digits_is_stored_as_a_number():
    app = _app()
    _seed(app)
    assert _post(app, _rod(skills={'brawl': '2', 'occult': {'value': '3'}, 'craft': {'value': None}})).status_code == 302
    with app.app_context():
        skills = json.loads(CharacterDraft.query.filter_by(status='sheet_review').one().character_data)['skills']
    assert skills == {'brawl': 2, 'occult': 3, 'craft': 0}


# ── the backstop: whatever staff would see as damaged is refused, even where nothing names it ──

def test_the_backstop_refuses_what_the_review_page_cannot_build(monkeypatch):
    import app.blueprints.cc_admin as cc_admin

    def cannot_draw(*_a, **_k):
        raise TypeError('the page cannot draw this')

    app = _app()
    _seed(app)
    before = _state(app)
    monkeypatch.setattr(cc_admin, '_drawn_import_sheet', cannot_draw)
    resp = _post(app, _GOOD)
    assert resp.status_code == 200 and 'could not be read' in resp.data.decode()
    assert _state(app) == before


def test_an_outage_under_the_backstop_is_an_ordinary_error_not_a_refusal(monkeypatch):
    from sqlalchemy.exc import OperationalError

    import app.blueprints.cc_admin as cc_admin

    def down(*_a, **_k):
        raise OperationalError('SELECT 1', {}, Exception('database is locked'))

    app = _app()
    _seed(app)
    before = _state(app)
    monkeypatch.setattr(cc_admin, 'missing_bought_flags', down)
    with pytest.raises(OperationalError):
        _post(app, _GOOD)
    monkeypatch.undo()
    assert _state(app) == before
    assert _post(app, _GOOD).status_code == 302          # once it is over, the same upload goes through


# ── with #596 (a loresheet's whole rating is recorded, one row per dot) ───────

def test_a_loresheet_at_rating_three_imports_as_three_dots_and_is_reviewed_and_approved():
    app = _app()
    _seed(app)
    assert _post(app, _rod(loresheets=[{'name': 'The Nictuku', 'rating': 3}])).status_code == 302
    with app.app_context():
        draft = CharacterDraft.query.filter_by(status='sheet_review').one()
        draft_id = draft.id
        rows = json.loads(draft.character_data)['loresheet_purchases']
    assert [r['dot'] for r in rows] == [1, 2, 3] and len({r['name'] for r in rows}) == 1
    page = _staff(app).get(f'/cc-admin/sheet-imports/{draft_id}')
    assert page.status_code == 200 and b'import-data-damaged' not in page.data
    resp = _staff(app).post(f'/cc-admin/sheet-imports/{draft_id}/approve',
                            data={'reviewed_fingerprint': _fingerprint(app, draft_id)})
    assert resp.status_code == 302
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'


@pytest.mark.parametrize('rating', ['two', '3', None, 2.5, True, [3]])
def test_a_loresheet_rating_that_is_not_a_whole_number_is_refused_not_read_as_one_dot(rating):
    app = _app()
    _seed(app)
    before = _state(app)
    resp = _post(app, _rod(loresheets=[{'name': 'The Nictuku', 'rating': rating}]))
    assert resp.status_code == 200 and 'loresheets[0]' in resp.data.decode()
    assert _state(app) == before


def test_a_whole_float_loresheet_rating_still_means_that_many_dots():
    app = _app()
    _seed(app)
    assert _post(app, _rod(loresheets=[{'name': 'The Nictuku', 'rating': 3.0}])).status_code == 302
    with app.app_context():
        rows = json.loads(CharacterDraft.query.filter_by(status='sheet_review').one().character_data)['loresheet_purchases']
    assert [r['dot'] for r in rows] == [1, 2, 3]
