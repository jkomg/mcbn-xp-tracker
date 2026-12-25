from datetime import timedelta

import pytest

from app import game_calendar
from app.game_calendar import ServerCalendar, parse_rules
from app.shared_contract import load_json


def pytest_configure(config):
    config.addinivalue_line(
        'markers', 'real_clock: do not move the clock to the night a blank names (see conftest)')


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


@pytest.fixture(autouse=True)
def _blank_is_taken_during_the_night_it_names(request, monkeypatch):
    """Older blanking tests say "blank on Night N" by passing N to the service.
    A blank's release now comes from the calendar at the moment of blanking
    (#431), so while such a call runs the clock sits mid-way through Night N on
    the calendar in force (a night the calendar lacks keeps the real clock).
    Tests of the clock-based release itself mark `real_clock` and get no help."""
    if request.node.get_closest_marker('real_clock'):
        return
    from app.db_service import DBService
    original = DBService.blank_character_background

    def wrapper(self, character_name, background_name, dots_to_blank, current_night_number, updated_by):
        entry = game_calendar.server_calendar().night(current_night_number)
        if entry is None:
            return original(self, character_name, background_name, dots_to_blank,
                            current_night_number, updated_by)
        with monkeypatch.context() as m:
            m.setattr(game_calendar, '_now', lambda: entry.start + timedelta(days=1))
            return original(self, character_name, background_name, dots_to_blank,
                            current_night_number, updated_by)

    monkeypatch.setattr(DBService, 'blank_character_background', wrapper)


@pytest.fixture()
def shipped_calendar(monkeypatch):
    """The calendar exactly as packages/rules/server_calendar.json ships it."""
    cal = ServerCalendar(parse_rules(load_json('packages/rules/server_calendar.json')))
    monkeypatch.setattr(game_calendar, 'server_calendar', lambda: cal)
    return cal


# Loresheet effects come from loresheet-catalog.json, which the creator's build
# writes into app/static (gitignored: present on some machines, absent in CI).
# Every test gets this stand-in instead, so results never depend on the
# machine. It lists the loresheet picks other tests' drafts hold (XP tests use
# made-up ids such as "a"); submission and approval refuse a pick the
# catalogue doesn't list. Tests about effects point cc_admin._CATALOG_JSON at
# their own catalogue.
def _stand_in(ls_id, *dots):
    return {
        'id': ls_id, 'name': f'Stand-in {ls_id}', 'source': 'core', 'clanRestriction': None,
        'status': None, 'bloodline': False,
        'dots': [{'dot': n, 'name': f'Dot {n}', 'clanRestriction': None, 'status': None, 'effects': []}
                 for n in dots],
    }


_STAND_IN_CATALOG = [
    _stand_in('a', 1, 2, 3, 4, 5),
    _stand_in('b', 1, 2, 3, 4, 5),
    _stand_in('descendant-of', 1, 2, 3, 4, 5),
]


@pytest.fixture(autouse=True)
def _stand_in_loresheet_catalog(tmp_path, monkeypatch):
    import json

    import app.blueprints.cc_admin as cc_admin

    path = tmp_path / 'stand-in-loresheet-catalog.json'
    path.write_text(json.dumps(_STAND_IN_CATALOG), encoding='utf-8')
    monkeypatch.setattr(cc_admin, '_CATALOG_JSON', str(path))
    cc_admin._read_loresheet_catalog.cache_clear()
    yield
    cc_admin._read_loresheet_catalog.cache_clear()
