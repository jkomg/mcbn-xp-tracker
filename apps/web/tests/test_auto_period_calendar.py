"""Automatic play-period creation follows the Server Time calendar (#501
follow-up): each night's period runs from its start to the next entry, so the
nights either side of a downtime come out right without staff edits."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from flask import Flask

from app import game_calendar
from app.blueprints import api as api_module
from app.blueprints.api import bp as api_bp
from app.db import DbPlayPeriod, db
from app.db_service import DBService

CT = ZoneInfo('America/Chicago')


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


def test_due_is_judged_on_the_central_date_not_the_servers_utc_date(svc, shipped_calendar):
    """00:05 UTC on Jan 3 is still Jan 2 in Central: not due yet."""
    utc = datetime(2027, 1, 3, 0, 5, tzinfo=timezone.utc)
    assert _create(svc, utc.isoformat())['reason'] == 'not_due_yet'
    assert _create(svc, utc.astimezone(CT).isoformat())['reason'] == 'not_due_yet'
    assert _create(svc, '2027-01-03T00:05:00-06:00')['created'] is True


def test_the_due_boundary_holds_across_daylight_saving(svc, shipped_calendar):
    """Night 6 opens Mar 15 (CDT from Mar 14): due from Mar 14 00:00 Central."""
    _add(5, '20270301', '20270315')
    assert _create(svc, '2027-03-14T05:59:00+00:00')['reason'] == 'not_due_yet'  # Mar 13 23:59 CST
    assert _create(svc, '2027-03-14T06:00:00+00:00')['period'].night_number == 6  # Mar 14 00:00 CST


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


def test_an_old_period_with_the_same_label_asks_for_the_archive_instead_of_failing(svc, shipped_calendar):
    _add(1, '20210104', '20210118')
    db.session.query(DbPlayPeriod).update({'period_label': 'Night 1 - 1/4 - 1/18'})
    db.session.commit()
    assert _create(svc, '2027-01-03T12:00:00')['reason'] == 'label_taken_run_archive'
    assert _periods() == [(1, '20210104', '20210118')]


def test_each_night_is_closed_the_day_after_it_ends_though_the_next_is_already_open(svc, shipped_calendar):
    _create(svc, '2027-01-03T12:00:00')
    _create(svc, '2027-01-17T12:00:00')
    assert svc.auto_close_period_if_due(now=datetime(2027, 1, 18, 12))['reason'] == 'not_due_yet'
    closed = svc.auto_close_period_if_due(now=datetime(2027, 1, 19, 12))
    assert closed['closed'] is True and closed['period'].night_number == 1
    assert svc.auto_close_period_if_due(now=datetime(2027, 1, 19, 13))['reason'] == 'not_due_yet'
    still_open = [p.night_number for p in DbPlayPeriod.query.filter_by(submissions_open=True)]
    assert still_open == [2]


def test_through_the_api_with_the_default_clock(svc, shipped_calendar, monkeypatch):
    """The real route, taking its clock from game_calendar._now (stubbed here
    to a fixed UTC instant): Jan 3 00:05 UTC is too early, Jan 3 06:05 UTC
    (00:05 Central) creates Night 1."""
    app = Flask('api')
    app.config.update(TESTING=True, WEB_APP_API_TOKEN='t', WEB_APP_API_READ_TOKEN='', WEB_APP_API_WRITE_TOKEN='',
                      BOT_API_REPLAY_PROTECTION_ENABLED=False, AUTO_CREATE_PERIODS_ENABLED=True,
                      AUTO_CREATE_PERIODS_OPEN_LEAD_DAYS=1,
                      SQLALCHEMY_DATABASE_URI=db.engine.url.render_as_string(hide_password=False))
    db.init_app(app)
    app.register_blueprint(api_bp, url_prefix='/api')
    monkeypatch.setattr(api_module, 'db_service', svc)
    monkeypatch.setattr(api_module, 'sheets_sync', None)
    monkeypatch.setattr(api_module, 'limiter', None)
    clock = {'now': datetime(2027, 1, 3, 0, 5, tzinfo=timezone.utc)}
    monkeypatch.setattr(game_calendar, '_now', lambda: clock['now'].astimezone(CT))
    with app.app_context(), app.test_client() as client:
        res = client.post('/api/periods/auto-create', headers={'Authorization': 'Bearer t'})
        assert (res.status_code, res.get_json()['reason']) == (200, 'not_due_yet')
        clock['now'] = datetime(2027, 1, 3, 6, 5, tzinfo=timezone.utc)
        res = client.post('/api/periods/auto-create', headers={'Authorization': 'Bearer t'})
        assert res.status_code == 201
        assert res.get_json()['periodLabel'] == 'Night 1 - 1/4 - 1/18'


def test_old_game_periods_left_open_are_never_closed_or_reminded_about(svc, shipped_calendar):
    for night, start, end in ((75, '20261117', '20261201'), (76, '20261201', '20261215'),
                              (77, '20261215', '20261229')):
        _add(night, start, end)
    assert svc.auto_close_period_if_due(now=datetime(2027, 1, 2, 12))['reason'] == 'no_open_period'
    _create(svc, '2027-01-03T12:00:00')
    assert svc.auto_close_period_if_due(now=datetime(2027, 1, 10, 12))['reason'] == 'not_due_yet'
    closed = svc.auto_close_period_if_due(now=datetime(2027, 1, 19, 12))
    assert closed['period'].night_number == 1
    still_open = sorted(p.night_number for p in DbPlayPeriod.query.filter_by(submissions_open=True))
    assert still_open == [75, 76, 77]


def test_closing_goes_by_the_central_date(svc, shipped_calendar):
    """Night 1 ends Jan 18; 01:00 UTC on Jan 19 is still Jan 18 in Central."""
    _create(svc, '2027-01-03T12:00:00')
    early = datetime(2027, 1, 19, 1, 0, tzinfo=timezone.utc)
    assert svc.auto_close_period_if_due(now=early)['reason'] == 'not_due_yet'
    assert svc.auto_close_period_if_due(now=datetime(2027, 1, 19, 6, 0, tzinfo=timezone.utc))['closed'] is True


def test_without_a_cutover_closing_still_checks_only_the_latest_open_period(svc):
    _add(76, '20261201', '20261215')
    _add(77, '20261215', '20261229')
    assert svc.auto_close_period_if_due(now=datetime(2026, 12, 20, 12))['reason'] == 'not_due_yet'
    assert svc.auto_close_period_if_due(now=datetime(2026, 12, 30, 12))['period'].night_number == 77
