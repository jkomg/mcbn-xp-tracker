"""The Night 1 restart against the owner's rule, and blank release across it (#431).

Night N starts at noon Central on Jan 4 2027 + 14*(N-1) + 7*floor((N-1)/6)
days; a 7-day downtime follows every sixth night. The expected dates here are
computed from that sentence, independently of the generator.
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app import game_calendar
from app.game_calendar import ServerCalendar, parse_rules
from app.shared_contract import load_json

CT = ZoneInfo('America/Chicago')
FIRST = date(2027, 1, 4)


def ct(*args):
    return datetime(*args, tzinfo=CT)


def owner_start(n: int) -> date:
    return FIRST + timedelta(days=14 * (n - 1) + 7 * ((n - 1) // 6))


@pytest.fixture()
def cal():
    return ServerCalendar(parse_rules(load_json('packages/rules/server_calendar.json')))


def test_every_night_of_four_chronicles_matches_the_owners_rule(cal):
    for n in range(1, 97):
        entry = cal.night(n)
        assert entry.start == ct(owner_start(n).year, owner_start(n).month, owner_start(n).day, 12), n
        # Wall-clock noon on both ends, so DST never shifts a boundary.
        assert entry.start.hour == entry.end.hour == entry.until.hour == 12
        assert entry.start.weekday() == 0 and entry.end.weekday() == 6, n
        assert entry.end - entry.start >= timedelta(days=12, hours=22)


def test_the_first_story_and_its_downtime_land_where_the_owner_said(cal):
    assert cal.night(1).start == ct(2027, 1, 4, 12)
    assert cal.night(1).end == ct(2027, 1, 17, 12)
    assert cal.night(6).end == ct(2027, 3, 28, 12)     # Sunday
    assert cal.night(7).start == ct(2027, 4, 5, 12)    # Monday
    downtimes = [e for e in cal.entries(ct(2027, 12, 31)) if e.kind == 'downtime']
    assert downtimes[0].start == ct(2027, 3, 29, 12)
    assert downtimes[0].end == ct(2027, 4, 5, 12)
    assert len(downtimes) == 4     # one per story in the first year
    assert [d.chronicle_ends for d in downtimes] == [False, False, False, True]


def test_a_downtime_follows_every_sixth_night_and_nothing_else(cal):
    entries = cal.entries(ct(2029, 1, 1))
    kinds = [e.kind for e in entries]
    for i, kind in enumerate(kinds):
        assert (kind == 'downtime') == (i % 7 == 6), i


def test_the_hand_written_calendar_is_set_aside_not_deleted(cal):
    assert cal.entries(ct(2027, 1, 3))[:1] == []          # nothing before Night 1
    assert game_calendar._RAW[-1][1] == 'Night 77'         # history kept in the source
    assert game_calendar._RAW[-1][3] == date(2027, 1, 10)  # old end is superseded by the cutover


@pytest.mark.parametrize('night', [1, 40, 76, 77])
def test_before_the_cutover_any_old_night_releases_with_night_7(cal, night):
    assert cal.next_night_after_downtime(night, ct(2026, 12, 30, 9)) == 7
    assert cal.next_night_after_downtime(night, ct(2027, 1, 4, 11, 59)) == 7


@pytest.mark.parametrize('night,expected', [(1, 7), (6, 7), (7, 13), (12, 13), (13, 19)])
def test_from_the_cutover_new_game_numbers_count_as_themselves(cal, night, expected):
    assert cal.next_night_after_downtime(night, ct(2027, 1, 4, 12)) == expected
    assert cal.next_night_after_downtime(night, ct(2027, 6, 1)) == expected


def test_night_7_opens_at_noon_on_april_5(cal, monkeypatch):
    monkeypatch.setattr(game_calendar, 'server_calendar', lambda: cal)
    assert game_calendar.night_has_started(7, ct(2027, 4, 5, 11, 59)) is False
    assert game_calendar.night_has_started(7, ct(2027, 4, 5, 12)) is True


def test_module_function_reads_the_clock_when_not_told(cal, monkeypatch):
    monkeypatch.setattr(game_calendar, 'server_calendar', lambda: cal)
    monkeypatch.setattr(game_calendar, '_now', lambda: ct(2026, 12, 30, 15))
    assert game_calendar.next_night_after_downtime(77) == 7
    monkeypatch.setattr(game_calendar, '_now', lambda: ct(2027, 1, 20, 15))
    assert game_calendar.next_night_after_downtime(77) == 79   # a new-game number now


@pytest.mark.parametrize('when,expected', [
    (ct(2026, 12, 30, 9), 7),          # the old game
    (ct(2027, 1, 4, 11, 59), 7),       # a minute before Night 1
    (ct(2027, 1, 4, 12), 7),           # Night 1 opens
    (ct(2027, 1, 17, 12), 7),          # daytime after Night 1
    (ct(2027, 3, 28, 13), 7),          # Night 6 daytime
    (ct(2027, 4, 4, 23), 7),           # downtime: the night that ends it
    (ct(2027, 4, 5, 11, 59), 7),
    (ct(2027, 4, 5, 12), 13),          # Night 7 opens: next story's downtime
])
def test_release_night_comes_from_the_moment_of_blanking(cal, when, expected):
    assert cal.release_night_at(when, fallback_night=999) == expected
