import pytest

from app import game_calendar
from app.game_calendar import ServerCalendar, parse_rules
from app.shared_contract import load_json


@pytest.fixture()
def no_cutover(monkeypatch):
    """The hand-written calendar alone, as before Server Time went live (#501),
    so "a night the calendar doesn't list" still exists to test."""
    raw = dict(load_json('packages/rules/server_calendar.json'))
    raw['cutover'] = None
    cal = ServerCalendar(parse_rules(raw))
    monkeypatch.setattr(game_calendar, 'server_calendar', lambda: cal)
    return cal
