import pytest

from app import game_calendar
from app.game_calendar import ServerCalendar, parse_rules
from app.shared_contract import load_json


def _calendar(cutover):
    raw = dict(load_json('packages/rules/server_calendar.json'))
    raw['cutover'] = cutover
    return ServerCalendar(parse_rules(raw))


@pytest.fixture(autouse=True)
def _hand_written_calendar(monkeypatch):
    """Every test sees the hand-written calendar alone (Nights 1-77, no cutover)
    unless it asks for another, so the suite doesn't change meaning when the
    shipped cutover does (#501). Tests about the shipped rules use
    `shipped_calendar`; test_server_calendar builds its own."""
    cal = _calendar(None)
    monkeypatch.setattr(game_calendar, 'server_calendar', lambda: cal)
    return cal


@pytest.fixture()
def shipped_calendar(monkeypatch):
    """The calendar exactly as packages/rules/server_calendar.json ships it."""
    cal = ServerCalendar(parse_rules(load_json('packages/rules/server_calendar.json')))
    monkeypatch.setattr(game_calendar, 'server_calendar', lambda: cal)
    return cal
