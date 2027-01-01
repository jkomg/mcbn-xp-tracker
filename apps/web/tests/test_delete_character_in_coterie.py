"""Deleting a character from the roster when a coterie still refers to it."""
import pytest

from app.blueprints import cc_admin, roster
from app.db import CharacterDraft, Coterie, CoterieInvitation, CoterieMember, DbCharacter, db
from tests.test_background_owners import _roster_app
from tests.test_followups_562 import _send
from tests.test_looks import _sheet
from tests.test_plot_scenes_api import app_ctx  # noqa: F401  (fixture)
from tests.test_spend_approval_atomic import NAME, _catalogue, _staff  # noqa: F401  (fixture)


@pytest.fixture
def app(monkeypatch):
    app = _roster_app(_sheet(), monkeypatch)
    monkeypatch.setattr(cc_admin, 'db_service', roster.db_service)
    if 'cc_admin' not in app.blueprints:
        app.register_blueprint(cc_admin.bp)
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


def _draft_delete(app):
    with app.app_context():
        draft = CharacterDraft.query.one().id
    page = _staff(app).post(f'/cc-admin/drafts/{draft}/delete', follow_redirects=True,
                            data={'delete_roster': '1', 'confirm_name': NAME})
    with app.app_context():
        return page, DbCharacter.query.count(), CharacterDraft.query.count()


def test_cc_admin_keeps_a_coterie_member_and_their_draft(app):
    _add(app, CoterieMember)
    page, characters, drafts = _draft_delete(app)
    assert (page.status_code, characters, drafts) == (200, 1, 1)
    assert 'is still in The Accord' in page.get_data(as_text=True)


def test_cc_admin_deletes_an_invited_character_with_their_draft(app):
    _add(app, CoterieInvitation)
    page, characters, drafts = _draft_delete(app)
    assert (page.status_code, characters, drafts) == (200, 0, 0)


@pytest.mark.parametrize('model, status, left', [(CoterieMember, 422, 1), (CoterieInvitation, 200, 0)])
def test_the_bots_delete_does_the_same(app_ctx, model, status, left):  # noqa: F811
    db.session.add_all([DbCharacter(character_name='Éva', active=True), Coterie(name='The Accord', slug='accord')])
    db.session.flush()
    db.session.add(model(coterie_id=Coterie.query.one().id, roster_character_id=DbCharacter.query.one().id))
    db.session.commit()
    with app_ctx.test_client() as client:
        res = _send(client, '/api/roster/character/éva', {}, method='delete')
    assert (res.status_code, DbCharacter.query.count()) == (status, left)
    if left:
        # The bot shows staff the first 160 characters of the body.
        assert 'still in The Accord, so they were NOT deleted' in res.get_data(as_text=True)[:160]
