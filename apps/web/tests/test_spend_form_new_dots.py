"""The spend form starts New Dots one above Current Dots and keeps it there.

The behaviour is the page's script, so it was checked in a browser; this pins the wiring.
"""
from tests.test_spend_approval_atomic import NAME, _app, _player, _seed


def test_new_dots_follows_every_way_current_dots_changes():
    app = _app()
    _seed(app)
    page = _player(app).get(f'/player/{NAME}').get_data(as_text=True)
    assert "currentDots.addEventListener('input', raiseNewDots);" in page, 'typed by the player'
    autofill = page.split('function autofillCurrentDots() {')[1].split('if (traitNameInput) {')[0]
    assert 'raiseNewDots();' in autofill, 'read off the sheet, or cleared'
    assert 'function raiseNewDots() {' in page
