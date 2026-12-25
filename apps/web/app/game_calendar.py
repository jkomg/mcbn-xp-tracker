"""The MCbN server calendar: which IC night it is, and when each one opens.

Two parts, joined at a cutover instant (#501):

* Before the cutover, the hand-written entries in ``_RAW`` below (two-week
  nights opening on Tuesdays, a short downtime after every four).
* From the cutover on, a generated schedule from
  ``packages/rules/server_calendar.json``:
  - A session (one IC night) runs from Monday 12 PM Central until the second
    Sunday at 12 PM Central.
  - Daytime follows, until the next Monday noon.
  - Six sessions make a story. One out-of-character downtime week follows,
    Monday noon to Monday noon, and then the next story starts.
  - Four stories make a chronicle.
  The schedule has no end date.

``cutover`` in that file is the first Monday of the generated schedule
(2027-01-04). It is a restart: the game begins again at Night 1, and the
hand-written calendar below is kept only for history and for a null cutover.
Set to null, this module behaves as the hand-written calendar
alone, and nights past its end stay unknown (``None``) rather than counting as
started.

All boundaries are exact instants in America/Chicago, so noon stays noon
across daylight-saving changes whatever the server's own timezone is.

The web app is the authority. The bot asks ``/api/calendar/state``
rather than keeping a calendar of its own.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from app.shared_contract import load_json


_RAW = [
    # type, label, start, end, note
    ('downtime', 'Downtime',  date(2025, 11, 30), date(2025, 12,  2), None),
    ('night',    'Night 49',  date(2025, 12,  2), date(2025, 12, 14), None),
    ('night',    'Night 50',  date(2025, 12, 16), date(2025, 12, 28), None),
    ('night',    'Night 51',  date(2025, 12, 30), date(2026,  1, 11), 'New Year\'s'),
    ('night',    'Night 52',  date(2026,  1, 13), date(2026,  1, 25), None),
    ('downtime', 'Downtime',  date(2026,  1, 25), date(2026,  1, 27), None),
    ('night',    'Night 53',  date(2026,  1, 27), date(2026,  2,  8), None),
    ('night',    'Night 54',  date(2026,  2, 10), date(2026,  2, 22), None),
    ('night',    'Night 55',  date(2026,  2, 24), date(2026,  3,  8), None),
    ('night',    'Night 56',  date(2026,  3, 10), date(2026,  3, 22), None),
    ('downtime', 'Downtime',  date(2026,  3, 22), date(2026,  3, 24), None),
    ('night',    'Night 57',  date(2026,  3, 24), date(2026,  4,  5), None),
    ('night',    'Night 58',  date(2026,  4,  7), date(2026,  4, 19), None),
    ('night',    'Night 59',  date(2026,  4, 21), date(2026,  5,  3), None),
    ('night',    'Night 60',  date(2026,  5,  5), date(2026,  5, 17), None),
    ('downtime', 'Downtime',  date(2026,  5, 17), date(2026,  5, 19), None),
    ('night',    'Night 61',  date(2026,  5, 19), date(2026,  5, 31), None),
    ('night',    'Night 62',  date(2026,  6,  2), date(2026,  6, 14), None),
    ('night',    'Night 63',  date(2026,  6, 16), date(2026,  6, 28), None),
    ('night',    'Night 64',  date(2026,  6, 30), date(2026,  7, 12), None),
    ('downtime', 'Downtime',  date(2026,  7, 12), date(2026,  7, 14), None),
    ('night',    'Night 65',  date(2026,  7, 14), date(2026,  7, 26), None),
    ('night',    'Night 66',  date(2026,  7, 28), date(2026,  8,  9), None),
    ('night',    'Night 67',  date(2026,  8, 11), date(2026,  8, 23), None),
    ('night',    'Night 68',  date(2026,  8, 25), date(2026,  9,  6), None),
    ('downtime', 'Downtime',  date(2026,  9,  6), date(2026,  9,  8), None),
    ('night',    'Night 69',  date(2026,  9,  8), date(2026,  9, 20), None),
    ('night',    'Night 70',  date(2026,  9, 22), date(2026, 10,  4), None),
    ('night',    'Night 71',  date(2026, 10,  6), date(2026, 10, 18), None),
    ('night',    'Night 72',  date(2026, 10, 20), date(2026, 11,  1), None),
    ('downtime', 'Downtime',  date(2026, 11,  1), date(2026, 11,  3), None),
    ('night',    'Night 73',  date(2026, 11,  3), date(2026, 11, 15), None),
    ('night',    'Night 74',  date(2026, 11, 17), date(2026, 11, 29), None),
    ('night',    'Night 75',  date(2026, 12,  1), date(2026, 12, 13), None),
    ('night',    'Night 76',  date(2026, 12, 15), date(2026, 12, 27), None),
    ('downtime', 'Downtime',  date(2026, 12, 27), date(2026, 12, 29), None),
    ('night',    'Night 77',  date(2026, 12, 29), date(2027,  1, 10), None),
]

# How far ahead the player calendar lists generated entries.
_DISPLAY_HORIZON = timedelta(days=200)


@dataclass(frozen=True)
class Entry:
    kind: str                 # 'night' or 'downtime'
    label: str
    start: datetime           # the night (or downtime) begins
    end: datetime             # a night's session ends (Sunday noon); a downtime ends
    until: datetime           # the next entry begins; after `end` a night is in daytime
    note: str | None = None
    night_number: int | None = None
    session_in_story: int | None = None     # 1..sessions_per_story, generated nights only
    story_in_chronicle: int | None = None   # 1..stories_per_chronicle, generated entries only
    chronicle_ends: bool = False            # a downtime that closes the chronicle's year
    generated: bool = False


@dataclass(frozen=True)
class Cutover:
    start: date               # a Monday; the first generated night opens at noon that day
    first_night: int
    session_in_story: int
    story_in_chronicle: int
    # A new game: the hand-written calendar is set aside entirely and night
    # numbers start again at first_night. Otherwise it is kept up to the cutover
    # and the numbering continues from it.
    restart: bool = False


@dataclass(frozen=True)
class Rules:
    tz: ZoneInfo
    boundary_hour: int
    session_active_days: int
    session_days: int
    sessions_per_story: int
    downtime_days: int
    stories_per_chronicle: int
    cutover: Cutover | None

    @property
    def story_days(self) -> int:
        return self.sessions_per_story * self.session_days + self.downtime_days


def _night_number_from_label(label: str) -> int | None:
    """Parse the night number from a label like 'Night 62'. Returns None if not a night label."""
    parts = label.split()
    if len(parts) == 2 and parts[0].lower() == 'night':
        try:
            return int(parts[1])
        except ValueError:
            pass
    return None


def parse_rules(raw: dict) -> Rules:
    """Validate the calendar rules. Raises ValueError on anything inconsistent,
    so a bad edit fails the test suite and the deploy rather than quietly
    shifting nights."""
    def positive(key):
        value = raw.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ValueError(f'server_calendar.{key} must be a positive integer')
        return value

    tz = ZoneInfo(str(raw.get('timezone') or 'America/Chicago'))
    hour = raw.get('boundary_hour')
    if not isinstance(hour, int) or isinstance(hour, bool) or not 0 <= hour <= 23:
        raise ValueError('server_calendar.boundary_hour must be 0-23')
    active = positive('session_active_days')
    session = positive('session_days')
    if active >= session:
        raise ValueError('server_calendar.session_active_days must be shorter than session_days')
    per_story = positive('sessions_per_story')
    per_chronicle = positive('stories_per_chronicle')
    downtime = positive('downtime_days')

    cutover = None
    raw_cut = raw.get('cutover')
    if raw_cut is not None:
        if not isinstance(raw_cut, dict):
            raise ValueError('server_calendar.cutover must be null or an object')
        try:
            start = date.fromisoformat(str(raw_cut.get('start')))
        except ValueError as exc:
            raise ValueError('server_calendar.cutover.start must be a YYYY-MM-DD date') from exc
        if start.weekday() != 0:
            raise ValueError(f'server_calendar.cutover.start {start} is not a Monday')
        first = raw_cut.get('first_night')
        session_pos = raw_cut.get('session_in_story', 1)
        story_pos = raw_cut.get('story_in_chronicle', 1)
        for name, value, top in (
            ('first_night', first, None),
            ('session_in_story', session_pos, per_story),
            ('story_in_chronicle', story_pos, per_chronicle),
        ):
            if not isinstance(value, int) or isinstance(value, bool) or value < 1 or (top and value > top):
                raise ValueError(f'server_calendar.cutover.{name} is out of range')
        restart = raw_cut.get('restart', False)
        if not isinstance(restart, bool):
            raise ValueError('server_calendar.cutover.restart must be true or false')
        cutover = Cutover(start, first, session_pos, story_pos, restart)

    return Rules(tz, hour, active, session, per_story, downtime, per_chronicle, cutover)


class ServerCalendar:
    """The joined calendar for one set of rules. Immutable; build a new one to
    change the rules (tests do)."""

    def __init__(self, rules: Rules, raw_entries=None):
        self.rules = rules
        self._legacy = self._build_legacy(raw_entries if raw_entries is not None else _RAW)
        if rules.cutover is not None:
            legacy_nights = [e.night_number for e in self._legacy if e.night_number is not None]
            if legacy_nights and rules.cutover.first_night <= max(legacy_nights):
                raise ValueError(
                    f'server_calendar.cutover.first_night {rules.cutover.first_night} must come after '
                    f'Night {max(legacy_nights)}, the last hand-written night before the cutover'
                )

    # -- instants -------------------------------------------------------

    def at_boundary(self, day: date) -> datetime:
        return datetime.combine(day, time(self.rules.boundary_hour), tzinfo=self.rules.tz)

    @property
    def cutover_at(self) -> datetime | None:
        cut = self.rules.cutover
        return self.at_boundary(cut.start) if cut else None

    def _build_legacy(self, raw_entries) -> list[Entry]:
        entries = [
            Entry(kind, label, self.at_boundary(start), self.at_boundary(end), self.at_boundary(end),
                  note, _night_number_from_label(label) if kind == 'night' else None)
            for kind, label, start, end, note in raw_entries
        ]
        # A night's daytime lasts until whatever comes next.
        for i in range(len(entries) - 1):
            entries[i] = replace(entries[i], until=max(entries[i].end, entries[i + 1].start))
        cutover_at = self.cutover_at
        if cutover_at is None:
            return entries
        if self.rules.cutover.restart:
            return []
        # Entries that would have begun at or after the cutover never happen.
        # One running across it stops there; with a Monday cutover that is the
        # night spanning it, cut short.
        kept = []
        for entry in entries:
            if entry.start >= cutover_at:
                break
            kept.append(replace(entry, end=min(entry.end, cutover_at), until=cutover_at)
                        if entry.until > cutover_at or entry is entries[-1] else entry)
        return kept

    # -- generated schedule ----------------------------------------------

    def _story_start(self, story_index: int) -> date:
        """Local date of session 1 of the story `story_index` stories after the
        cutover's (0 is the cutover's own story, even when the cutover joins it
        part-way)."""
        r = self.rules
        cut = r.cutover
        return cut.start + timedelta(days=story_index * r.story_days
                                     - (cut.session_in_story - 1) * r.session_days)

    def _story_in_chronicle(self, story_index: int) -> tuple[int, bool]:
        r = self.rules
        position = (r.cutover.story_in_chronicle - 1 + story_index) % r.stories_per_chronicle
        return position + 1, position + 1 == r.stories_per_chronicle

    def _generated_night(self, night_number: int) -> Entry:
        r = self.rules
        cut = r.cutover
        position = cut.session_in_story - 1 + (night_number - cut.first_night)
        story_index, within = divmod(position, r.sessions_per_story)
        start = self._story_start(story_index) + timedelta(days=within * r.session_days)
        story, _ = self._story_in_chronicle(story_index)
        return Entry(
            'night', f'Night {night_number}',
            self.at_boundary(start),
            self.at_boundary(start + timedelta(days=r.session_active_days)),
            self.at_boundary(start + timedelta(days=r.session_days)),
            night_number=night_number, session_in_story=within + 1,
            story_in_chronicle=story, generated=True,
        )

    def _generated_downtime(self, story_index: int) -> Entry:
        r = self.rules
        start = self._story_start(story_index) + timedelta(days=r.sessions_per_story * r.session_days)
        end = self.at_boundary(start + timedelta(days=r.downtime_days))
        story, chronicle_ends = self._story_in_chronicle(story_index)
        return Entry(
            'downtime', 'Downtime', self.at_boundary(start), end, end,
            note=f'After Story {story} of {r.stories_per_chronicle}'
                 + (' · the chronicle year ends' if chronicle_ends else ''),
            story_in_chronicle=story, chronicle_ends=chronicle_ends, generated=True,
        )

    def _generated(self, until: datetime):
        """Generated entries in order, from the cutover, while they start before `until`."""
        cut = self.rules.cutover
        if cut is None:
            return
        night = cut.first_night
        story_index = 0
        while True:
            while True:
                entry = self._generated_night(night)
                if entry.start >= until:
                    return
                yield entry
                night += 1
                if entry.session_in_story == self.rules.sessions_per_story:
                    break
            downtime = self._generated_downtime(story_index)
            if downtime.start >= until:
                return
            yield downtime
            story_index += 1

    # -- queries ----------------------------------------------------------

    def entries(self, until: datetime) -> list[Entry]:
        return [*self._legacy, *self._generated(until)]

    def night(self, night_number: int) -> Entry | None:
        cut = self.rules.cutover
        if cut is not None and night_number >= cut.first_night:
            return self._generated_night(night_number)
        for entry in self._legacy:
            if entry.night_number == night_number:
                return entry
        return None

    def next_night_after_downtime(
        self, current_night_number: int, when: datetime | None = None,
    ) -> int | None:
        """The first night after the next downtime following `current_night_number`.

        `when` is the moment the number was read, and matters only for a
        restart (#431). A restart reuses numbers 1-77, so before the cutover
        "Night 77" is the old game's and the generated schedule cannot tell it
        from the new game's Night 77, two years away. Whatever old number a blank
        is taken on, the next downtime is the first one of the new game, so it
        returns with the first night after it (Night 7).
        """
        cut = self.rules.cutover
        if cut is not None and cut.restart and when is not None and when < self.cutover_at:
            return cut.first_night + self.rules.sessions_per_story - (cut.session_in_story - 1)
        if cut is not None and current_night_number >= cut.first_night:
            position = cut.session_in_story - 1 + (current_night_number - cut.first_night)
            story_index = position // self.rules.sessions_per_story
            return cut.first_night + (story_index + 1) * self.rules.sessions_per_story - (cut.session_in_story - 1)
        found_current = past_downtime = False
        for entry in self._legacy:
            if not found_current:
                found_current = entry.night_number == current_night_number
                continue
            if not past_downtime:
                past_downtime = entry.kind == 'downtime'
                continue
            if entry.night_number is not None:
                return entry.night_number
        if found_current and cut is not None:
            # No hand-written downtime after it: the first downtime is the one
            # ending the cutover's story.
            return cut.first_night + self.rules.sessions_per_story - (cut.session_in_story - 1)
        return None

    def release_night_at(self, when: datetime, fallback_night: int | None = None) -> int | None:
        """The night blanked dots return on, for a blank taken at `when` (#431).

        Judged by the calendar at that moment, never by which play period staff
        have open: periods are flags, opened early or left open, and the old
        game's numbers repeat the new game's. The night in effect is the one
        that contains `when`, or the most recent to have started if `when` is in
        daytime or a downtime week; the dots return with the first night after
        the next downtime after it. A blank taken during a downtime therefore
        returns with the night that ends it.

        Before a restart's cutover the new game's first downtime is the next
        one. With no night begun yet and no restart (the hand-written calendar
        has not reached `when`), `fallback_night` is used as the night in effect.
        """
        cut = self.rules.cutover
        if cut is not None and cut.restart and when < self.cutover_at:
            return cut.first_night + self.rules.sessions_per_story - (cut.session_in_story - 1)
        latest = self.latest_night(when)
        if latest is not None:
            return self.next_night_after_downtime(latest.night_number)
        if fallback_night is not None:
            return self.next_night_after_downtime(fallback_night)
        return None

    def current(self, now: datetime) -> Entry | None:
        """The entry whose window [start, until) holds `now`."""
        for entry in self.entries(now + timedelta(days=1)):
            if entry.start <= now < entry.until:
                return entry
        return None

    def latest_night(self, now: datetime) -> Entry | None:
        """The most recent night that has begun, daytime or downtime included."""
        latest = None
        for entry in self.entries(now + timedelta(days=1)):
            if entry.kind == 'night' and entry.start <= now:
                latest = entry
        return latest

    def transitions(self, after: datetime, until: datetime) -> list[dict]:
        """Generated-schedule events in (after, until], oldest first, for the bot.

        Only the generated schedule's events: before the cutover the bot keeps
        posting from its own settings.
        """
        cutover_at = self.cutover_at
        if cutover_at is None or until < cutover_at:
            return []
        events = []
        previous = None
        for entry in self.entries(until + timedelta(seconds=1)):
            if entry.generated:
                if after < entry.start <= until:
                    events.append(self._start_event(entry, previous))
                if entry.kind == 'night' and after < entry.end <= until:
                    events.append({
                        'kind': 'session_end',
                        'at': entry.end.isoformat(),
                        'nightNumber': entry.night_number,
                        'sessionInStory': entry.session_in_story,
                        'storyInChronicle': entry.story_in_chronicle,
                        'daytimeUntil': entry.until.isoformat(),
                        'nextIsDowntime': entry.session_in_story == self.rules.sessions_per_story,
                    })
            previous = entry
        events.sort(key=lambda e: e['at'])
        return events

    def _start_event(self, entry: Entry, previous: Entry | None) -> dict:
        sunrise_for = previous.night_number if previous is not None and previous.kind == 'night' else None
        if entry.kind == 'night':
            return {
                'kind': 'session_start',
                'at': entry.start.isoformat(),
                'nightNumber': entry.night_number,
                'sessionInStory': entry.session_in_story,
                'sessionsPerStory': self.rules.sessions_per_story,
                'storyInChronicle': entry.story_in_chronicle,
                'storiesPerChronicle': self.rules.stories_per_chronicle,
                'sessionEndsAt': entry.end.isoformat(),
                'sunriseForNight': sunrise_for,
            }
        return {
            'kind': 'downtime_start',
            'at': entry.start.isoformat(),
            'endsAt': entry.end.isoformat(),
            'storyInChronicle': entry.story_in_chronicle,
            'storiesPerChronicle': self.rules.stories_per_chronicle,
            'chronicleEnds': entry.chronicle_ends,
            'sunriseForNight': sunrise_for,
        }


@lru_cache(maxsize=1)
def server_calendar() -> ServerCalendar:
    return ServerCalendar(parse_rules(load_json('packages/rules/server_calendar.json')))


def _now() -> datetime:
    return datetime.now(server_calendar().rules.tz)


def _as_instant(when: datetime | date | None) -> datetime:
    """A datetime as given (naive ones are read as Central), a bare date as the
    start of that day in Central, and None as now."""
    tz = server_calendar().rules.tz
    if when is None:
        return _now()
    if isinstance(when, datetime):
        return when if when.tzinfo else when.replace(tzinfo=tz)
    return datetime.combine(when, time(0), tzinfo=tz)


# -- module API (unchanged names for existing callers) -----------------------

def next_night_after_downtime(
    current_night_number: int, when: datetime | date | None = None,
) -> int | None:
    """Return the night_number of the first IC night after the next downtime.

    This is the standard blank release point: a background blanked on any night
    stays blanked until the opening of the first night after the subsequent downtime.
    Returns None if no future downtime is known (caller should fall back).

    `when` (default now) says whether the number is the old game's: before a
    restart's cutover it is, and the answer is the new game's first release
    night whatever the old number was.
    """
    return server_calendar().next_night_after_downtime(current_night_number, _as_instant(when))


def release_night_at(
    when: datetime | date | None = None, fallback_night: int | None = None,
) -> int | None:
    """The night a blank taken at `when` (default now) returns on; see
    ServerCalendar.release_night_at."""
    return server_calendar().release_night_at(_as_instant(when), fallback_night)


def night_start(night_number: int) -> datetime | None:
    """The instant a night opens (noon Central), or None if the calendar has no entry."""
    entry = server_calendar().night(night_number)
    return entry.start if entry else None


def night_start_date(night_number: int) -> date | None:
    """The calendar start date of a night, or None if the calendar has no entry."""
    start = night_start(night_number)
    return start.date() if start else None


def night_has_started(night_number: int, today: datetime | date | None = None) -> bool | None:
    """Whether a night has opened yet, by the calendar rather than by a flag.

    Returns None when the calendar has no entry for that night, so a caller can
    tell "not yet" apart from "no idea" — the two warrant different handling.
    A night opens at noon Central on its start date. A bare date is read as the
    start of that day, so on a night's first day it has not opened yet.

    This exists because "the current night" has two different meanings that
    diverge: DbPlayPeriod.submissions_open is a staff flag, routinely switched on
    days before the night it names begins, while blank release is a statement
    about game time the player experiences. Releasing on the flag returns dots
    early.
    """
    start = night_start(night_number)
    if start is None:
        return None
    return _as_instant(today) >= start


def _fmt_day(when: datetime) -> str:
    return when.strftime('%b %-d')


def _fmt_moment(when: datetime) -> str:
    hour = when.strftime('%-I %p')
    return f"{when.strftime('%a %b %-d')}, {hour} CT"


def get_calendar(now: datetime | None = None) -> list[dict]:
    """Calendar entries with status computed for now, for the player page.

    'current' covers an entry's whole window, a night's daytime included
    (`phase` says which). Generated entries run to about six months ahead.
    """
    cal = server_calendar()
    now = now or _now()
    rules = cal.rules
    entries = []
    for entry in cal.entries(now + _DISPLAY_HORIZON):
        if entry.until <= now:
            status = 'past'
        elif entry.start <= now:
            status = 'current'
        else:
            status = 'upcoming'
        phase = None
        if status == 'current':
            if entry.kind == 'downtime':
                phase = 'downtime'
            else:
                phase = 'active' if now < entry.end else 'daytime'

        start_day, end_day = entry.start.date(), entry.end.date()
        today = now.astimezone(rules.tz).date()
        position = None
        if entry.session_in_story:
            position = (f'Story {entry.story_in_chronicle} of {rules.stories_per_chronicle} · '
                        f'session {entry.session_in_story} of {rules.sessions_per_story}')
        entries.append({
            'type':       entry.kind,
            'label':      entry.label,
            'note':       entry.note,
            'start':      start_day,
            'end':        end_day,
            'start_fmt':  _fmt_day(entry.start),
            'end_fmt':    _fmt_day(entry.end),
            'start_at':   entry.start,
            'end_at':     entry.end,
            'until_at':   entry.until,
            'start_moment': _fmt_moment(entry.start),
            'end_moment':   _fmt_moment(entry.end),
            'until_moment': _fmt_moment(entry.until),
            'generated':  entry.generated,
            'position':   position,
            'chronicle_ends': entry.chronicle_ends,
            'status':     status,
            'phase':      phase,
            'days_until': (start_day - today).days if status == 'upcoming' else None,
            'days_left':  max((end_day - today).days, 0) if status == 'current' else None,
        })
    return entries


def calendar_state(after: datetime, until: datetime) -> dict:
    """What the bot needs each tick: whether the generated schedule is on, the
    current night's key, and the transitions in (after, until]."""
    cal = server_calendar()
    cutover_at = cal.cutover_at
    latest = cal.latest_night(until)
    current = cal.current(until)
    # When the next night opens, the key changes: the bot must not reuse this
    # one past then without asking again.
    next_night = next((e for e in cal.entries(until + timedelta(days=cal.rules.story_days + 1))
                       if e.kind == 'night' and e.start > until), None)
    return {
        'scheduleActive': cutover_at is not None and until >= cutover_at,
        'cutoverAt': cutover_at.isoformat() if cutover_at else None,
        # A new game from the cutover: the old cadence has no nights to
        # announce before it, so the bot stays quiet until then.
        'restart': cal.rules.cutover is not None and cal.rules.cutover.restart,
        'nightKey': latest.start.date().isoformat() if latest else None,
        'nightKeyUntil': next_night.start.isoformat() if next_night else None,
        'current': None if current is None else {
            'kind': current.kind,
            'label': current.label,
            'nightNumber': current.night_number,
            'phase': ('downtime' if current.kind == 'downtime'
                      else 'active' if until < current.end else 'daytime'),
            'startsAt': current.start.isoformat(),
            'endsAt': current.end.isoformat(),
            'untilAt': current.until.isoformat(),
        },
        'transitions': cal.transitions(after, until),
    }
