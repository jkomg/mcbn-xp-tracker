"""My Characters keeps a very long unbroken name on screen (#630).

A draft or character named with one unbroken word of 40+ characters made the row's
name column as wide as the word, pushing the buttons off a 390 px screen. The name
columns now carry ``list-row-name`` (``min-width: 0``, ``overflow-wrap: anywhere``)
and the button groups ``flex-shrink-0``. A browser measurement at 390 px is in the
local e2e runner's ``phone-width`` spec; these tests hold the markup and the CSS rule.
"""

import os
import re

from tests.test_player_character_creation_entry_point import _app, _player_client
from app.db import CharacterDraft, DbCharacter, db

_STYLE_CSS = os.path.join(os.path.dirname(__file__), '..', 'app', 'static', 'css', 'style.css')
LONG = 'W' * 60


def _page():
    app = _app()
    with app.app_context():
        db.session.add(DbCharacter(character_name=LONG, player_discord='111', active=True, status='active'))
        db.session.add(CharacterDraft(player_discord_id='111', character_name=LONG, status='draft',
                                      character_data='{}'))
        db.session.commit()
    res = _player_client(app).get('/player/')
    assert res.status_code == 200
    return res.get_data(as_text=True)


def test_the_name_columns_can_shrink_and_the_buttons_cannot():
    body = _page()
    # The draft row and the character row each print the name once inside a shrinkable column.
    assert len(re.findall(rf'class="list-row-name">\s*<strong>{LONG}</strong>', body)) == 2
    # The character link is itself a flex child that must shrink too.
    assert re.search(r'<a href="[^"]*"\s+class="[^"]*\blist-row-name\b[^"]*"', body)
    # The delete button group and the sheet/chevron group keep their size.
    assert 'class="d-flex gap-2 align-items-center flex-shrink-0"' in body
    assert 'class="d-flex align-items-center gap-2 ms-2 flex-shrink-0"' in body


def test_the_stylesheet_lets_a_long_name_break():
    css = open(_STYLE_CSS, encoding='utf-8').read()
    rule = re.search(r'\.list-row-name\s*\{([^}]*)\}', css)
    assert rule, '.list-row-name is not defined'
    assert 'min-width: 0' in rule.group(1)
    assert 'overflow-wrap: anywhere' in rule.group(1)
