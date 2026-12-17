"""`night_has_started` is the calendar's answer to "has this night opened yet",
as distinct from DbPlayPeriod.submissions_open, which is a staff flag that runs
ahead of the calendar. Blank release depends on the former.

Every case injects `today` so these stay deterministic as real time passes.
"""

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from app.game_calendar import night_has_started, night_start_date


def test_night_start_date_comes_from_the_calendar():
    assert night_start_date(49) == date(2025, 12, 2)
    assert night_start_date(69) == date(2026, 9, 8)
    assert night_start_date(77) == date(2026, 12, 29)


def test_a_night_the_calendar_does_not_list_has_no_start_date():
    assert night_start_date(101) is None


def test_a_night_whose_start_has_passed_has_started():
    assert night_has_started(69, today=date(2026, 9, 12)) is True


def test_a_night_opens_at_noon_central_on_its_start_date():
    """A night opens at noon Central on its start date, when the bot announces
    it (#501). Before, it opened at the start of the server's (UTC) day, about
    18 hours earlier; the change only ever makes a release later."""
    ct = ZoneInfo('America/Chicago')
    assert night_has_started(69, today=date(2026, 9, 8)) is False
    assert night_has_started(69, today=datetime(2026, 9, 8, 11, 59, 59, tzinfo=ct)) is False
    assert night_has_started(69, today=datetime(2026, 9, 8, 12, tzinfo=ct)) is True
    # 17:00 UTC is 12:00 CDT.
    assert night_has_started(69, today=datetime(2026, 9, 8, 16, 59, tzinfo=timezone.utc)) is False
    assert night_has_started(69, today=datetime(2026, 9, 8, 17, 0, tzinfo=timezone.utc)) is True


def test_a_night_starting_tomorrow_has_not_started():
    assert night_has_started(69, today=date(2026, 9, 7)) is False


def test_the_early_release_case_from_issue_431():
    """Night 69 opens 9/8. On 9/4 its period was already open for submissions,
    which is why 3 dots of Mawla were returned four days early."""
    assert night_has_started(69, today=date(2026, 9, 4)) is False


def test_an_unknown_night_is_neither_started_nor_not_started():
    """None, not False, so a caller can tell "not yet" from "no idea" — the
    release path holds an unknown night rather than dropping or releasing it."""
    assert night_has_started(101, today=date(2026, 9, 12)) is None
    assert night_has_started(9999, today=date(2030, 1, 1)) is None


def test_beyond_the_end_of_the_calendar_is_unknown_not_started():
    """Without a cutover the calendar ends at Night 77 (2027-01-10). Nights past
    it are unknown even on a date long after, which is the safe direction: held,
    and visible to staff, rather than silently released."""
    assert night_has_started(78, today=date(2027, 6, 1)) is None


def test_with_the_shipped_cutover_the_game_restarts_at_night_1_on_january_4(shipped_calendar):
    """Server Time goes live Monday 2027-01-04 as a new game (#501): Night 1
    opens at noon, and the hand-written Nights 1-77 are set aside."""
    ct = ZoneInfo('America/Chicago')
    assert night_start_date(1) == date(2027, 1, 4)
    assert night_has_started(1, today=datetime(2027, 1, 4, 11, 59, tzinfo=ct)) is False
    assert night_has_started(1, today=datetime(2027, 1, 4, 12, tzinfo=ct)) is True
    assert night_start_date(7) == date(2027, 4, 5)
