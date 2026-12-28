"""Server Time (#501): the generated schedule that takes over from the
hand-written calendar at a cutover Monday.

Every case builds its own calendar from explicit rules, so none of them
depend on what the shipped cutover is set to, or on today's date.
"""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app import game_calendar
from app.game_calendar import ServerCalendar, parse_rules
from app.shared_contract import load_json
from tests.test_roster_blanks_view import _staff
from tests.test_roster_blanks_view import app as api_app  # noqa: F401  (pytest fixture)

CT = ZoneInfo('America/Chicago')


def _rules(cutover=None, **overrides):
    raw = dict(load_json('packages/rules/server_calendar.json'))
    raw['cutover'] = cutover
    raw.update(overrides)
    return parse_rules(raw)


def _cal(start='2027-01-11', first_night=78, session=1, story=1):
    return ServerCalendar(_rules({
        'start': start, 'first_night': first_night,
        'session_in_story': session, 'story_in_chronicle': story,
    }))


def ct(*args):
    return datetime(*args, tzinfo=CT)


@pytest.fixture()
def use(monkeypatch):
    """Make `cal` the calendar the module API answers from."""
    def _use(cal):
        monkeypatch.setattr(game_calendar, 'server_calendar', lambda: cal)
        return cal
    return _use


# -- the shipped rules ----------------------------------------------------------

def test_the_shipped_rules_go_live_on_january_4_2027_as_a_new_game():
    rules = parse_rules(load_json('packages/rules/server_calendar.json'))
    assert rules.cutover is not None
    assert rules.cutover.start.isoformat() == '2027-01-04'
    assert (rules.cutover.first_night, rules.cutover.session_in_story,
            rules.cutover.story_in_chronicle, rules.cutover.restart) == (1, 1, 1, True)
    assert (rules.sessions_per_story, rules.stories_per_chronicle) == (6, 4)
    assert (rules.session_active_days, rules.session_days, rules.downtime_days) == (13, 14, 7)
    # Six two-week sessions and a downtime week: 13 weeks, a quarter of a year.
    assert rules.story_days == 91


def test_the_shipped_calendar_starts_at_night_1_on_january_4(shipped_calendar):
    cal = shipped_calendar
    n1 = cal.night(1)
    assert (n1.start, n1.end, n1.until) == (ct(2027, 1, 4, 12), ct(2027, 1, 17, 12), ct(2027, 1, 18, 12))
    assert cal.night(6).start == ct(2027, 3, 15, 12)
    assert cal.night(7).start == ct(2027, 4, 5, 12)
    assert cal.next_night_after_downtime(1) == 7
    # The hand-written calendar is set aside: nothing before the cutover.
    assert cal.current(ct(2026, 12, 30, 12)) is None
    assert [e for e in cal.entries(ct(2027, 1, 4)) if e.start < ct(2027, 1, 4, 12)] == []
    # Night 1 opens with no sunrise line: there is no previous night.
    starts = [(t['kind'], t['nightNumber'], t['sunriseForNight'])
              for t in cal.transitions(ct(2027, 1, 4, 11), ct(2027, 1, 4, 13))]
    assert starts == [('session_start', 1, None)]
    downtime = cal.transitions(ct(2027, 3, 29, 11), ct(2027, 3, 29, 13))
    assert [(t['kind'], t['endsAt']) for t in downtime] == [
        ('downtime_start', ct(2027, 4, 5, 12).isoformat())]


def test_a_restart_may_reuse_hand_written_night_numbers_but_a_continuation_may_not():
    restart = ServerCalendar(_rules({'start': '2027-01-04', 'first_night': 1, 'restart': True}))
    assert restart.night(1).start == ct(2027, 1, 4, 12)
    assert restart.night(77).start > ct(2029, 1, 1)
    with pytest.raises(ValueError, match='must come after Night'):
        ServerCalendar(_rules({'start': '2027-01-04', 'first_night': 1}))


def test_with_no_cutover_the_hand_written_calendar_is_unchanged():
    cal = ServerCalendar(_rules())
    assert cal.night(77).start == ct(2026, 12, 29, 12)
    assert cal.night(78) is None
    assert cal.next_night_after_downtime(76) == 77
    assert cal.next_night_after_downtime(77) is None
    assert cal.transitions(ct(2027, 1, 1), ct(2027, 1, 20)) == []


@pytest.mark.parametrize('cutover, message', [
    ({'start': '2027-01-01', 'first_night': 78}, 'not a Monday'),
    ({'start': 'January', 'first_night': 78}, 'YYYY-MM-DD'),
    ({'start': '2027-01-11', 'first_night': 0}, 'first_night'),
    ({'start': '2027-01-11', 'first_night': 78, 'session_in_story': 7}, 'session_in_story'),
    ({'start': '2027-01-11', 'first_night': 78, 'story_in_chronicle': 5}, 'story_in_chronicle'),
    ({'start': '2027-01-11', 'first_night': 78, 'restart': 'yes'}, 'restart'),
])
def test_bad_cutovers_are_refused(cutover, message):
    """January 1, 2027, the tentative target, is a Friday: refused, not rounded."""
    with pytest.raises(ValueError, match=message):
        _rules(cutover)


def test_a_cutover_reusing_a_hand_written_night_number_is_refused():
    with pytest.raises(ValueError, match='must come after Night 77'):
        _cal(first_night=77)


def test_bad_rule_values_are_refused():
    with pytest.raises(ValueError, match='shorter than session_days'):
        _rules(session_active_days=14)
    with pytest.raises(ValueError, match='positive integer'):
        _rules(sessions_per_story=0)


# -- sessions, daytime, stories, downtime, chronicle --------------------------

def test_a_session_runs_monday_noon_to_the_second_sunday_noon_then_daytime():
    night = _cal().night(78)
    assert night.start == ct(2027, 1, 11, 12)   # Monday
    assert night.end == ct(2027, 1, 24, 12)     # second Sunday
    assert night.end.weekday() == 6
    assert night.until == ct(2027, 1, 25, 12)   # daytime until the next Monday noon
    assert (night.session_in_story, night.story_in_chronicle) == (1, 1)


def test_six_sessions_then_one_downtime_week_then_the_next_story():
    cal = _cal()
    assert cal.night(83).session_in_story == 6
    assert cal.night(83).start == ct(2027, 3, 22, 12)
    downtime = [e for e in cal.entries(ct(2027, 5, 1)) if e.generated and e.kind == 'downtime']
    assert len(downtime) == 1
    assert downtime[0].start == ct(2027, 4, 5, 12)
    assert downtime[0].end == ct(2027, 4, 12, 12)
    assert cal.night(84).start == ct(2027, 4, 12, 12)
    assert (cal.night(84).session_in_story, cal.night(84).story_in_chronicle) == (1, 2)


def test_four_stories_make_a_chronicle_year():
    cal = _cal()
    downtimes = [e for e in cal.entries(ct(2028, 4, 1)) if e.generated and e.kind == 'downtime']
    assert [d.story_in_chronicle for d in downtimes] == [1, 2, 3, 4]
    assert [d.chronicle_ends for d in downtimes] == [False, False, False, True]
    assert downtimes[3].end == ct(2028, 1, 10, 12)   # 364 days after the cutover
    assert cal.night(78 + 24).story_in_chronicle == 1
    assert cal.night(78 + 24).start == ct(2028, 1, 10, 12)


def test_noon_stays_noon_central_across_daylight_saving():
    """Spring forward is 2027-03-14, fall back 2027-11-07."""
    cal = _cal()
    winter, summer = cal.night(82).start, cal.night(83).start
    assert (winter.hour, summer.hour) == (12, 12)
    assert winter.astimezone(timezone.utc).hour == 18   # CST
    assert summer.astimezone(timezone.utc).hour == 17   # CDT
    for n in range(78, 78 + 30):
        entry = cal.night(n)
        for moment in (entry.start, entry.end, entry.until):
            assert moment.astimezone(CT).hour == 12, (n, moment)


def test_the_schedule_has_no_end_date():
    night = _cal().night(1000)
    assert night is not None and night.start.weekday() == 0 and night.start.hour == 12


def test_a_cutover_part_way_through_a_story_counts_from_that_session():
    cal = _cal(session=3, story=4)
    assert (cal.night(78).session_in_story, cal.night(78).story_in_chronicle) == (3, 4)
    assert cal.night(81).session_in_story == 6
    assert cal.night(82).start == cal.night(81).until + timedelta(days=7)
    assert (cal.night(82).session_in_story, cal.night(82).story_in_chronicle) == (1, 1)
    assert cal.next_night_after_downtime(78) == 82


def test_the_hand_written_night_spanning_the_cutover_is_cut_short():
    cal = _cal(start='2027-01-04')
    night = cal.night(77)
    assert night.start == ct(2026, 12, 29, 12)
    assert night.end == night.until == ct(2027, 1, 4, 12)
    assert cal.night(78).start == ct(2027, 1, 4, 12)


# -- current state at the boundaries -----------------------------------------

@pytest.mark.parametrize('moment, label, phase', [
    (ct(2027, 1, 11, 11, 59, 59), 'Night 77', 'daytime'),
    (ct(2027, 1, 11, 12), 'Night 78', 'active'),
    (ct(2027, 1, 11, 12, 0, 1), 'Night 78', 'active'),
    (ct(2027, 1, 24, 11, 59, 59), 'Night 78', 'active'),
    (ct(2027, 1, 24, 12), 'Night 78', 'daytime'),
    (ct(2027, 1, 25, 11, 59, 59), 'Night 78', 'daytime'),
    (ct(2027, 1, 25, 12), 'Night 79', 'active'),
    (ct(2027, 4, 5, 12), 'Downtime', 'downtime'),
    (ct(2027, 4, 12, 11, 59), 'Downtime', 'downtime'),
    (ct(2027, 4, 12, 12), 'Night 84', 'active'),
])
def test_state_at_each_boundary(use, moment, label, phase):
    use(_cal())
    state = game_calendar.calendar_state(moment - timedelta(seconds=1), moment)
    assert state['scheduleActive'] is (moment >= ct(2027, 1, 11, 12))
    assert (state['current']['label'], state['current']['phase']) == (label, phase)


def test_the_night_key_holds_through_daytime_and_downtime(use):
    use(_cal())
    key = lambda m: game_calendar.calendar_state(m - timedelta(seconds=1), m)['nightKey']  # noqa: E731
    assert key(ct(2027, 1, 24, 13)) == '2027-01-11'
    assert key(ct(2027, 1, 25, 12)) == '2027-01-25'
    assert key(ct(2027, 4, 8, 12)) == '2027-03-22'    # downtime: still Night 83
    assert key(ct(2027, 4, 12, 12)) == '2027-04-12'


# -- transitions the bot announces ---------------------------------------------

def test_nothing_is_announced_from_the_schedule_before_the_cutover():
    cal = _cal()
    assert cal.transitions(ct(2027, 1, 1), ct(2027, 1, 11, 11, 59)) == []


def test_the_cutover_opens_night_78_with_sunrise_for_night_77():
    [event] = _cal().transitions(ct(2027, 1, 11, 11, 55), ct(2027, 1, 11, 12))
    assert event['kind'] == 'session_start'
    assert (event['nightNumber'], event['sessionInStory'], event['storyInChronicle']) == (78, 1, 1)
    assert event['sunriseForNight'] == 77
    assert event['sessionEndsAt'] == ct(2027, 1, 24, 12).isoformat()


def test_sunday_noon_ends_the_session_and_monday_noon_brings_sunrise():
    """The session ending (Sunday) and sunrise for its open scenes (Monday) are
    different events, a day apart."""
    cal = _cal()
    [end] = cal.transitions(ct(2027, 1, 24, 11, 55), ct(2027, 1, 24, 12))
    assert (end['kind'], end['nightNumber'], end['nextIsDowntime']) == ('session_end', 78, False)
    assert end['daytimeUntil'] == ct(2027, 1, 25, 12).isoformat()
    [start] = cal.transitions(ct(2027, 1, 25, 11, 55), ct(2027, 1, 25, 12))
    assert (start['kind'], start['nightNumber'], start['sunriseForNight']) == ('session_start', 79, 78)


def test_downtime_week_has_one_announcement_and_no_new_night():
    cal = _cal()
    events = cal.transitions(ct(2027, 4, 4, 12), ct(2027, 4, 12, 11, 59))  # after Night 83 ends
    assert [e['kind'] for e in events] == ['downtime_start']
    assert events[0]['sunriseForNight'] == 83
    assert events[0]['endsAt'] == ct(2027, 4, 12, 12).isoformat()
    [after] = cal.transitions(ct(2027, 4, 12, 11, 59), ct(2027, 4, 12, 12))
    assert (after['kind'], after['nightNumber'], after['sunriseForNight']) == ('session_start', 84, None)


def test_each_transition_is_reported_once_across_consecutive_ticks():
    cal = _cal()
    start = ct(2027, 1, 10)
    ticks = [start + timedelta(minutes=5 * i) for i in range(0, 12 * 24 * 100)]
    seen = []
    for a, b in zip(ticks, ticks[1:]):
        seen.extend(cal.transitions(a, b))
    keys = [(e['kind'], e['at']) for e in seen]
    assert len(keys) == len(set(keys))
    assert sum(1 for k, _ in keys if k == 'downtime_start') == 1
    assert sum(1 for k, _ in keys if k == 'session_start') == 7     # Nights 78-84
    assert sum(1 for k, _ in keys if k == 'session_end') == 6       # 78-83 (84 ends after day 100)


# -- release of blanked backgrounds --------------------------------------------

def test_blank_release_follows_the_generated_schedule(use):
    use(_cal())
    assert game_calendar.next_night_after_downtime(78) == 84
    assert game_calendar.next_night_after_downtime(83) == 84
    assert game_calendar.next_night_after_downtime(84) == 90
    # Night 77 has no hand-written downtime after it: the first is the one
    # closing the cutover's story.
    assert game_calendar.next_night_after_downtime(77) == 84
    assert game_calendar.next_night_after_downtime(76) == 77


def test_a_release_night_opens_at_noon_not_before(use):
    use(_cal())
    assert game_calendar.night_has_started(84, ct(2027, 4, 12, 11, 59, 59)) is False
    assert game_calendar.night_has_started(84, ct(2027, 4, 12, 12)) is True
    assert game_calendar.night_has_started(84, datetime(2027, 4, 12, 16, 59, tzinfo=timezone.utc)) is False
    assert game_calendar.night_has_started(84, datetime(2027, 4, 12, 17, 0, tzinfo=timezone.utc)) is True
    assert game_calendar.night_start_date(84).isoformat() == '2027-04-12'


# -- the player calendar --------------------------------------------------------

def test_the_player_calendar_shows_position_phase_and_times(use):
    use(_cal())
    entries = game_calendar.get_calendar(ct(2027, 1, 24, 15))
    [current] = [e for e in entries if e['status'] == 'current']
    assert current['label'] == 'Night 78'
    assert current['phase'] == 'daytime'
    assert current['position'] == 'Story 1 of 4 · session 1 of 6'
    assert current['end_moment'] == 'Sun Jan 24, 12 PM CT'
    assert current['until_moment'] == 'Mon Jan 25, 12 PM CT'
    downtime = next(e for e in entries if e['type'] == 'downtime' and e['generated'])
    assert downtime['note'] == 'After Story 1 of 4'
    # About six months of entries ahead, not stopping in January.
    assert entries[-1]['start_at'] > ct(2027, 7, 1)


# -- the bot's endpoint ---------------------------------------------------------

def _bot_get(flask_app, query):
    return flask_app.test_client().get(f'/api/calendar/state?{query}', headers={
        'Authorization': 'Bearer write-token',
    })


def test_the_endpoint_reports_transitions_for_the_window(api_app, use):  # noqa: F811
    use(_cal())
    res = _bot_get(api_app, 'after=2027-01-11T17:55:00Z&until=2027-01-11T18:00:00Z')
    assert res.status_code == 200
    body = res.get_json()
    assert body['scheduleActive'] is True
    assert body['cutoverAt'] == ct(2027, 1, 11, 12).isoformat()
    assert body['nightKey'] == '2027-01-11'
    assert [t['kind'] for t in body['transitions']] == ['session_start']
    assert body['clamped'] is False


def test_the_endpoint_says_off_while_no_cutover_is_set(api_app, use):  # noqa: F811
    use(ServerCalendar(_rules()))
    body = _bot_get(api_app, 'after=2027-01-11T17:55:00Z&until=2027-01-11T18:00:00Z').get_json()
    assert body['scheduleActive'] is False
    assert body['cutoverAt'] is None
    assert body['transitions'] == []


def test_the_endpoint_caps_the_window_at_a_week(api_app, use):  # noqa: F811
    use(_cal())
    body = _bot_get(api_app, 'after=2027-01-01T00:00:00Z&until=2027-01-30T00:00:00Z').get_json()
    assert body['clamped'] is True
    # Only (Jan 23, Jan 30]: Night 78's end and Night 79's start.
    assert [(t['kind'], t['nightNumber']) for t in body['transitions']] == [
        ('session_end', 78), ('session_start', 79)]


@pytest.mark.parametrize('query', [
    'after=2027-01-11T12:00:00&until=2027-01-11T18:00:00Z',   # no offset
    'after=yesterday',
    'after=2027-01-12T00:00:00Z&until=2027-01-11T00:00:00Z',   # backwards
])
def test_the_endpoint_refuses_bad_windows(api_app, use, query):  # noqa: F811
    use(_cal())
    assert _bot_get(api_app, query).status_code == 400


def test_the_endpoint_needs_the_bot_token(api_app):  # noqa: F811
    assert api_app.test_client().get('/api/calendar/state').status_code in (401, 403)


def test_the_player_page_shows_daytime_and_when_sunrise_comes(api_app, use, monkeypatch):  # noqa: F811
    use(_cal())
    monkeypatch.setattr(game_calendar, '_now', lambda: ct(2027, 1, 24, 15))
    client = api_app.test_client()
    _staff(client)
    html = client.get('/player/').get_data(as_text=True)
    assert 'data-testid="calendar-phase"' in html and 'Daytime' in html
    assert 'Story 1 of 4 · session 1 of 6' in html
    assert 'No new scenes or hunts' in html
    assert 'Mon Jan 25, 12 PM CT' in html


def test_before_a_restart_the_player_page_shows_night_1_ahead(api_app, shipped_calendar, monkeypatch):  # noqa: F811
    monkeypatch.setattr(game_calendar, '_now', lambda: ct(2026, 12, 20, 15))
    entries = game_calendar.get_calendar()
    assert not [e for e in entries if e['status'] == 'current']
    assert entries[0]['label'] == 'Night 1' and entries[0]['status'] == 'upcoming'
    client = api_app.test_client()
    _staff(client)
    res = client.get('/player/')
    assert res.status_code == 200
    assert 'Night 1' in res.get_data(as_text=True)


def test_the_next_up_card_says_today_not_0_days_away_before_the_start_time(api_app, shipped_calendar, monkeypatch):  # noqa: F811
    client = api_app.test_client()
    _staff(client)
    monkeypatch.setattr(game_calendar, '_now', lambda: ct(2027, 1, 4, 11, 59, 59))
    entry = game_calendar.get_calendar()[0]
    assert entry['label'] == 'Night 1' and entry['status'] == 'upcoming' and entry['days_until'] == 0
    html = client.get('/player/').get_data(as_text=True)
    assert 'Next Up' in html and '<span class="cal-days-num">Today</span>' in html
    assert 'days away' not in html
    # The day before, the count is back to a number of days.
    monkeypatch.setattr(game_calendar, '_now', lambda: ct(2027, 1, 3, 15))
    html = client.get('/player/').get_data(as_text=True)
    assert '<span class="cal-days-num">1</span>' in html and '>day away<' in html


def test_the_night_key_says_when_it_stops_being_current(use):
    use(_cal())
    state = game_calendar.calendar_state(ct(2027, 1, 20, 12), ct(2027, 1, 20, 13))
    assert state['nightKey'] == '2027-01-11'
    assert state['nightKeyUntil'] == ct(2027, 1, 25, 12).isoformat()
    # Through a downtime the key stays the story's last night until the next opens.
    state = game_calendar.calendar_state(ct(2027, 4, 6, 12), ct(2027, 4, 6, 13))
    assert state['nightKey'] == '2027-03-22'
    assert state['nightKeyUntil'] == ct(2027, 4, 12, 12).isoformat()


def test_the_bot_is_told_the_game_restarts_so_it_stays_quiet_before_january_4(shipped_calendar):
    state = game_calendar.calendar_state(ct(2026, 12, 29, 11), ct(2026, 12, 29, 13))
    assert state['restart'] is True
    assert state['scheduleActive'] is False
    assert state['transitions'] == []


def test_a_continuation_does_not_silence_the_old_cadence(use):
    use(_cal())
    assert game_calendar.calendar_state(ct(2027, 1, 20, 12), ct(2027, 1, 20, 13))['restart'] is False
