"""A test that pins the clock gets exactly that clock (#550), and the bot and
coterie blanking routes take their release night from the calendar (#431).

The scenario throughout: April 4 2027 is the last day of the downtime before
Night 7 (opens April 5), and staff have opened Night 7 a day early. The period
says 7, the calendar still says Night 6, and the lot returns with Night 7.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from app import game_calendar
from app.db import DbCharacter, DbCharacterBackgroundBlank, DbPlayPeriod, db
from app.db_service import DBService
from tests.test_background_blanking import _write_headers
from tests.test_background_blanking import app_ctx  # noqa: F401  (pytest fixture)
from tests.test_coterie_donation_blanking import STAFF_ID, _app, _client, _setup

CT = ZoneInfo('America/Chicago')


def _april_4_2027(monkeypatch):
    monkeypatch.setattr(game_calendar, '_now', lambda: datetime(2027, 4, 4, 15, tzinfo=CT))


def _lots():
    return DbCharacterBackgroundBlank.query.all()


def test_a_test_that_pins_its_own_clock_keeps_it(app_ctx, shipped_calendar, monkeypatch):  # noqa: F811
    """No blank_clock_follows_period here: had it been autouse, the clock would
    move to Night 7's own day (April 6) and the release would come out as 8."""
    _april_4_2027(monkeypatch)
    db.session.add(DbCharacter(character_name='Aludra', player_discord='111', active=True, status='active'))
    db.session.commit()
    svc = DBService()
    svc.set_character_background('Aludra', 'Allies', 3, 'test')

    result = svc.blank_character_background('Aludra', 'Allies', 1, 7, 'test')

    assert result['release_night_number'] == 7
    assert game_calendar._now() == datetime(2027, 4, 4, 15, tzinfo=CT)


def test_the_bot_route_releases_by_the_calendar(app_ctx, shipped_calendar, monkeypatch):  # noqa: F811
    _april_4_2027(monkeypatch)
    db.session.add(DbCharacter(character_name='Aludra', player_discord='111111111111111111', active=True, status='active'))
    db.session.add(DbPlayPeriod(period_label='Night 7', night_number=7, submissions_open=True, active=True))
    db.session.commit()
    DBService().set_character_background('Aludra', 'Allies', 3, 'test')

    res = app_ctx.test_client().post(
        '/api/backgrounds/blank',
        headers=_write_headers(nonce='pin-1'),
        json={'requesterDiscordId': '111111111111111111', 'requesterDiscordName': 'player1',
              'characterName': 'Aludra', 'backgroundName': 'Allies', 'dots': 1},
    )

    assert res.status_code == 200
    assert res.get_json()['result']['release_night_number'] == 7
    [lot] = _lots()
    assert (lot.blanked_at_night_number, lot.release_night_number) == (7, 7)


def test_the_coterie_route_releases_by_the_calendar(shipped_calendar, monkeypatch):
    _april_4_2027(monkeypatch)
    app = _app()
    bg_id = _setup(app)
    with app.app_context():
        DbPlayPeriod.query.update({'night_number': 7, 'period_label': 'Night 7'})
        db.session.commit()
    _client(app, STAFF_ID).post(f'/coteries/accord/donate/{bg_id}/approve')

    res = _client(app, '111').post(f'/coteries/accord/blank/{bg_id}', data={'dots': 1})

    assert res.status_code == 302
    with app.app_context():
        [lot] = _lots()
        assert (lot.blanked_at_night_number, lot.release_night_number) == (7, 7)
