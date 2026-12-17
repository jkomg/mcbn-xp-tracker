"""Automatic play-period creation follows the Server Time calendar (#501
follow-up): each night's period runs from its start to the next entry, so the
nights either side of a downtime come out right without staff edits."""

from datetime import datetime, timedelta

import pytest
from flask import Flask

from app.db import DbPlayPeriod, db
from app.db_service import DBService


@pytest.fixture()
def svc(tmp_path):
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI=f'sqlite:///{tmp_path / "t.db"}',
                      SQLALCHEMY_TRACK_MODIFICATIONS=False)
    db.init_app(app)
    with app.app_context():
        db.create_all()
        yield DBService()


def _add(night, start, end):
    db.session.add(DbPlayPeriod(period_label=f'Night {night} - {start} - {end}', night_number=night,
                                start_date=start, end_date=end, session_number=night))
    db.session.commit()


def _create(svc, when):
    return svc.auto_create_next_period_if_due(open_lead_days=1, now=datetime.fromisoformat(when))


def _periods():
    return [(p.night_number, p.start_date, p.end_date)
            for p in DbPlayPeriod.query.order_by(DbPlayPeriod.id).all()]


def test_night_1_is_created_the_day_before_go_live_with_no_periods_at_all(svc, shipped_calendar):
    assert _create(svc, '2027-01-02T23:00:00')['reason'] == 'not_due_yet'
    result = _create(svc, '2027-01-03T00:05:00')
    assert result['created'] is True
    assert result['period'].period_label == 'Night 1 - 1/4 - 1/18'
    assert _periods() == [(1, '20270104', '20270118')]


def test_old_game_periods_are_ignored_so_the_new_game_still_starts_at_night_1(svc, shipped_calendar):
    _add(77, '20261215', '20261229')
    result = _create(svc, '2027-01-03T12:00:00')
    assert result['created'] is True
    assert result['period'].night_number == 1
    assert _periods()[-1] == (1, '20270104', '20270118')


def test_run_daily_for_half_a_year_every_period_matches_the_calendar(svc, shipped_calendar):
    """Night 6 ends at the downtime, Night 7 starts after it, Night 8 follows;
    the same at the second story boundary (Nights 12 and 13)."""
    day = datetime(2027, 1, 1, 9)
    while day < datetime(2027, 7, 10):
        _create(svc, day.isoformat())
        day += timedelta(days=1)
    periods = {night: (start, end) for night, start, end in _periods()}
    assert sorted(periods) == list(range(1, 14))
    assert periods[1] == ('20270104', '20270118')
    assert periods[2] == ('20270118', '20270201')
    assert periods[6] == ('20270315', '20270329')
    assert periods[7] == ('20270405', '20270419')
    assert periods[8] == ('20270419', '20270503')
    assert periods[12] == ('20270614', '20270628')
    assert periods[13] == ('20270705', '20270719')


def test_during_downtime_night_7_waits_until_the_day_before_it_opens(svc, shipped_calendar):
    _add(6, '20270315', '20270329')
    assert _create(svc, '2027-03-28T12:00:00')['reason'] == 'not_due_yet'
    assert _create(svc, '2027-04-03T12:00:00')['reason'] == 'not_due_yet'
    result = _create(svc, '2027-04-04T00:01:00')
    assert result['period'].period_label == 'Night 7 - 4/5 - 4/19'


def test_it_does_not_create_a_night_twice(svc, shipped_calendar):
    _add(1, '20270104', '20270118')
    _add(2, '20270118', '20270201')
    assert _create(svc, '2027-01-17T12:00:00')['created'] is False
    assert _create(svc, '2027-01-31T12:00:00')['period'].night_number == 3
    assert _create(svc, '2027-01-31T12:00:00')['reason'] == 'not_due_yet'


def test_without_a_cutover_it_keeps_copying_the_last_period(svc):
    """The autouse fixture is the hand-written calendar, no cutover."""
    _add(76, '20261201', '20261215')
    _add(77, '20261215', '20261229')
    result = _create(svc, '2026-12-28T12:00:00')
    assert result['period'].period_label == 'Night 78 - 12/29 - 1/12'
