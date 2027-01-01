"""Deleting a character from the roster when a coterie still refers to it."""
import pytest

from app.db import Coterie, CoterieInvitation, CoterieMember, DbCharacter, db
from tests.test_background_owners import _roster_app
from tests.test_looks import _sheet
from tests.test_spend_approval_atomic import NAME, _catalogue, _staff  # noqa: F401  (fixture)


@pytest.fixture
def app(monkeypatch):
    app = _roster_app(_sheet(), monkeypatch)
    with app.app_context():
        DbCharacter.query.one().active = False
        db.session.add(Coterie(name='The Accord', slug='accord', status='active'))
        db.session.commit()
    return app


def _add(app, model, **more):
    with app.app_context():
        db.session.add(model(coterie_id=Coterie.query.one().id, roster_character_id=DbCharacter.query.one().id, **more))
        db.session.commit()


def _delete(app):
    page = _staff(app).post(f'/roster/{NAME}/delete', data={'confirm_name': NAME}, follow_redirects=True)
    with app.app_context():
        return page, DbCharacter.query.count()


def test_a_coterie_member_is_kept_and_staff_are_told_why(app):
    _add(app, CoterieMember)
    page, left = _delete(app)
    assert page.status_code == 200 and left == 1
    assert 'is still in The Accord' in page.get_data(as_text=True)
    with app.app_context():
        db.session.delete(CoterieMember.query.one())
        db.session.commit()
    assert _delete(app)[1] == 0


@pytest.mark.parametrize('status', ['pending', 'declined'])
def test_an_invitation_goes_with_the_character(app, status):
    _add(app, CoterieInvitation, status=status)
    page, left = _delete(app)
    assert page.status_code == 200 and left == 0
    with app.app_context():
        assert CoterieInvitation.query.count() == 0


def test_an_active_characters_page_says_how_to_delete_them(app):
    page = _staff(app).get(f'/roster/{NAME}').get_data(as_text=True)
    assert 'Delete Forever' in page and 'delete-hint' not in page
    with app.app_context():
        DbCharacter.query.one().active = True
        db.session.commit()
    page = _staff(app).get(f'/roster/{NAME}').get_data(as_text=True)
    assert 'Delete Forever' not in page and 'first set their status' in page
    assert f'{NAME} stays on the roster' in _staff(app).get(f'/roster/{NAME}/edit-sheet').get_data(as_text=True)
