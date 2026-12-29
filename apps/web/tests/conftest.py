import os
import sys
from datetime import timedelta

import pytest
from flask import Flask
from jinja2 import BytecodeCache

from app import game_calendar
from app.game_calendar import ServerCalendar, parse_rules
from app.shared_contract import load_json


class _SharedBytecodeCache(BytecodeCache):
    """Compiled-template cache shared by every Flask app the suite builds.

    Most tests build their own `Flask` app, and each app has its own Jinja
    environment, so without this every one of them re-parses and re-compiles the
    big templates (character, staff review) from scratch: about half the suite's
    wall time. The cache is keyed on template name and a checksum of its source,
    so an edited template is never served stale, and it lives in memory for one
    pytest process only. Tests only: production builds one app per process.
    """

    def __init__(self):
        self._store = {}

    def load_bytecode(self, bucket):
        data = self._store.get(bucket.key)
        if data is not None:
            bucket.bytecode_from_string(data)

    def dump_bytecode(self, bucket):
        self._store[bucket.key] = bucket.bytecode_to_string()


Flask.jinja_options = {**Flask.jinja_options, 'bytecode_cache': _SharedBytecodeCache()}


_UNSET = object()


@pytest.fixture(autouse=True)
def _restore_app_module_globals():
    """Undo whatever a test assigned to a module-level name in `app`.

    Many tests wire the code under test by assignment (`api_module.db_service =
    ...`, `spends_module.sheets_sync = None`) rather than monkeypatch, so the
    assignment outlived the test and the next one ran against it. Which tests
    share a process is not fixed under pytest-xdist (and not under a shuffled
    order either), so a test that passed only because of what an earlier one
    left behind failed intermittently. This puts every name back to what it was
    when the test began. Names a test adds are left alone.
    """
    saved = [(module, dict(vars(module))) for name, module in list(sys.modules.items())
             if module is not None and (name == 'app' or name.startswith('app.'))]
    yield
    for module, before in saved:
        now = vars(module)
        for name, value in before.items():
            if now.get(name, _UNSET) is not value:
                now[name] = value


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
def blank_clock_follows_period(monkeypatch):
    """Opt-in for older blanking tests that say "blank on Night N" by passing N
    to the service. A blank's release comes from the calendar at the moment of
    blanking (#431), so while such a call runs this moves the clock to mid-way
    through Night N on the calendar in force (a night the calendar lacks keeps
    the clock as it is). It overrides any clock the test pinned, so a test that
    pins its own clock must not request it (#550)."""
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


# Mystic of the Void reads the Oblivion powers from discipline-power-catalog.json,
# which the creator's build writes into app/static (gitignored: present on some
# machines, absent in CI until `npm run catalog`). A test that needs the real
# powers asks for this fixture: CI sets REQUIRE_LORESHEET_CATALOG so a missing
# catalogue fails there, and locally the test skips. (#545 item 4)
BUILT_POWER_CATALOG = os.path.join(os.path.dirname(__file__), '..', 'app', 'static', 'character-app',
                                   'discipline-power-catalog.json')


def require_built_power_catalog():
    """Fail under REQUIRE_LORESHEET_CATALOG, skip otherwise, when the catalogue was not built."""
    if os.path.exists(BUILT_POWER_CATALOG):
        return
    if os.environ.get('REQUIRE_LORESHEET_CATALOG') == '1':
        pytest.fail(f'no catalogue at {BUILT_POWER_CATALOG}: run npm run catalog in apps/character-app')
    pytest.skip('needs the catalogue (npm run catalog in apps/character-app)')


@pytest.fixture()
def oblivion_catalogue():
    from app import cc_mystic_of_the_void as mystic
    require_built_power_catalog()
    mystic._cached_table.cache_clear()
    yield
    mystic._cached_table.cache_clear()
