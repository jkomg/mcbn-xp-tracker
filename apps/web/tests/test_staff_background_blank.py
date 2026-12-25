"""Staff blank a background by hand from the Blanks dashboard (#431).

Everything goes through the real routes: the player sets the background on
their sheet, staff post the form, and the dashboard is read back. The calendar's
clock is pinned (as in test_roster_blanks_view) so release nights do not drift.
"""

import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app import game_calendar
from app.db import DbAuditLog, DbCharacter, DbCharacterBackground, DbCharacterBackgroundBlank, db
from tests.test_roster_blanks_view import _PLAYERS, _open_night, _staff
from tests.test_roster_blanks_view import app as _blanks_app  # noqa: F401  (pytest fixture)

# These tests pin the clock themselves: the release comes from the calendar at
# the moment of blanking, whatever period staff have open (#431).
pytestmark = pytest.mark.real_clock

CT = ZoneInfo('America/Chicago')


@pytest.fixture()
def app(request):
    return request.getfixturevalue('_blanks_app')


def _setup(app, name='Aludra', background='Allies', rating=3, night=69):
    """A character with a tracked background, set through the player's own route."""
    if not DbCharacter.query.filter_by(character_name=name).first():
        db.session.add(DbCharacter(character_name=name, player_discord=_PLAYERS[name],
                                   active=True, status='active'))
        db.session.commit()
    if night is not None:
        _open_night(night)
    player = app.test_client()
    with player.session_transaction() as sess:
        sess['discord_id'] = _PLAYERS[name]
        sess['discord_name'] = name.lower()
    res = player.post(f'/player/{name}/backgrounds/set',
                      data={'background_name': background, 'dots_total': rating})
    assert res.status_code == 302
    return DbCharacterBackground.query.filter_by(character_name=name).one().id


def _staff_client(app):
    client = app.test_client()
    _staff(client)
    return client


def _form(bg_id, dots=1, reason='messy_critical', note=''):
    return {'background_id': bg_id, 'dots': dots, 'reason': reason, 'note': note}


def _lots():
    return DbCharacterBackgroundBlank.query.order_by(DbCharacterBackgroundBlank.id).all()


def test_staff_blank_records_a_lot_that_returns_at_the_next_downtime(app):
    bg_id = _setup(app, night=69)    # pinned clock: Sep 16 2026, Night 69; downtime Nov 1
    client = _staff_client(app)

    res = client.post('/roster/blanks/blank', data=_form(bg_id, 2, 'bestial_failure', 'frenzy at Elysium'))

    assert res.status_code == 302
    [lot] = _lots()
    assert (lot.dots, lot.blanked_at_night_number, lot.release_night_number) == (2, 69, 73)
    assert lot.created_by == 'staff:Tester'
    assert lot.released_at is None
    body = client.get('/roster/blanks').get_data(as_text=True)
    assert 'Night 73' in body and '1 / 3' not in body and '2 / 3' in body


def test_the_action_is_audited_with_its_reason_and_note(app):
    bg_id = _setup(app)
    client = _staff_client(app)
    client.post('/roster/blanks/blank', data=_form(bg_id, 1, 'messy_critical', 'torn from her'))

    [entry] = DbAuditLog.query.filter_by(action_type='staff_background_blank').all()
    assert entry.staff_user == 'Tester'
    assert entry.target_character == 'Aludra'
    assert 'Allies' in entry.details and 'Messy critical' in entry.details
    assert 'release night 73' in entry.details and 'torn from her' in entry.details
    body = client.get('/roster/blanks').get_data(as_text=True)
    assert 'Recent staff blanks' in body and 'Messy critical' in body


def test_a_note_is_escaped_on_the_dashboard(app):
    bg_id = _setup(app)
    client = _staff_client(app)
    client.post('/roster/blanks/blank', data=_form(bg_id, 1, 'other', '<script>alert(1)</script>'))
    body = client.get('/roster/blanks').get_data(as_text=True)
    assert '<script>alert(1)</script>' not in body
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in body


def test_non_staff_cannot_blank_and_nothing_is_written(app):
    bg_id = _setup(app)
    player = app.test_client()
    with player.session_transaction() as sess:
        sess['discord_id'] = _PLAYERS['Aludra']      # a signed-in player, not staff
    res = player.post('/roster/blanks/blank', data=_form(bg_id))
    anonymous = app.test_client().post('/roster/blanks/blank', data=_form(bg_id))

    for r in (res, anonymous):
        assert r.status_code == 302 and '/login' in r.headers['Location']
    assert _lots() == []
    assert DbAuditLog.query.filter_by(action_type='staff_background_blank').count() == 0


@pytest.mark.parametrize('overrides', [
    {'dots': 0}, {'dots': -1}, {'dots': 4}, {'dots': 'x'}, {'dots': ''},
    {'reason': 'because'}, {'reason': ''}, {'background_id': 'nope'}, {'background_id': 99999},
    {'note': 'n' * 201},
])
def test_invalid_input_changes_nothing(app, overrides):
    bg_id = _setup(app, rating=3)
    client = _staff_client(app)
    data = {**_form(bg_id), **overrides}

    res = client.post('/roster/blanks/blank', data=data)

    assert res.status_code == 302
    assert _lots() == []
    assert DbAuditLog.query.filter_by(action_type='staff_background_blank').count() == 0


def test_a_note_at_the_limit_is_accepted(app):
    bg_id = _setup(app)
    _staff_client(app).post('/roster/blanks/blank', data=_form(bg_id, note='n' * 200))
    assert len(_lots()) == 1


def test_dots_are_bounded_by_what_is_still_available(app):
    bg_id = _setup(app, rating=3)
    client = _staff_client(app)
    client.post('/roster/blanks/blank', data=_form(bg_id, 2))
    res = client.post('/roster/blanks/blank', data=_form(bg_id, 2), follow_redirects=True)

    assert [lot.dots for lot in _lots()] == [2]
    assert 'only 1 available' in res.get_data(as_text=True)
    assert DbAuditLog.query.filter_by(action_type='staff_background_blank').count() == 1
    client.post('/roster/blanks/blank', data=_form(bg_id, 1))
    assert sorted(lot.dots for lot in _lots()) == [1, 2]


def test_without_an_open_night_nothing_is_blanked(app):
    bg_id = _setup(app, night=None)
    res = _staff_client(app).post('/roster/blanks/blank', data=_form(bg_id), follow_redirects=True)
    assert 'without an active night' in res.get_data(as_text=True)
    assert _lots() == []


def test_a_donated_background_is_sent_to_the_coterie_page(app):
    bg_id = _setup(app)
    DbCharacterBackground.query.filter_by(id=bg_id).update({'donated_coterie_id': 1})
    db.session.commit()
    client = _staff_client(app)
    res = client.post('/roster/blanks/blank', data=_form(bg_id), follow_redirects=True)
    assert 'donated to a coterie' in res.get_data(as_text=True)
    assert _lots() == []
    assert f'value="{bg_id}"' not in client.get('/roster/blanks').get_data(as_text=True)


def test_the_form_lists_only_blankable_backgrounds(app):
    bg_id = _setup(app, rating=1)
    client = _staff_client(app)
    assert f'value="{bg_id}"' in client.get('/roster/blanks').get_data(as_text=True)
    client.post('/roster/blanks/blank', data=_form(bg_id, 1))
    assert f'value="{bg_id}"' not in client.get('/roster/blanks').get_data(as_text=True)


def test_the_form_post_needs_a_csrf_token(app):
    bg_id = _setup(app)
    app.config['WTF_CSRF_ENABLED'] = True
    client = _staff_client(app)

    refused = client.post('/roster/blanks/blank', data=_form(bg_id))
    assert refused.status_code == 400 and _lots() == []

    page = client.get('/roster/blanks').get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    ok = client.post('/roster/blanks/blank', data={**_form(bg_id), 'csrf_token': token})
    assert ok.status_code == 302 and len(_lots()) == 1


@pytest.fixture()
def warnings_logged(monkeypatch):
    """What db_service logs at WARNING (read off the logger, not caplog: another
    test's logging setup can stop records reaching the root handler)."""
    import importlib
    module = importlib.import_module('app.db_service')
    seen = []
    monkeypatch.setattr(module.logger, 'warning', lambda msg, *a, **k: seen.append(msg % a if a else msg))
    return seen


def _at(monkeypatch, *when):
    monkeypatch.setattr(game_calendar, '_now', lambda: datetime(*when, tzinfo=CT))


def _staff_release(app, night):
    bg_id = _setup(app, night=night)
    _staff_client(app).post('/roster/blanks/blank', data=_form(bg_id))
    [lot] = _lots()
    return lot.blanked_at_night_number, lot.release_night_number


def test_a_blank_taken_before_january_4_returns_with_night_7(app, shipped_calendar, monkeypatch):
    """The restart reuses numbers 1-77; the old Night 77 must not read as the new one."""
    _at(monkeypatch, 2026, 12, 30, 15)
    assert _staff_release(app, 77) == (77, 7)


def test_a_stale_night_77_left_open_at_noon_on_january_4_returns_with_night_7(
        app, shipped_calendar, monkeypatch, warnings_logged):
    _at(monkeypatch, 2027, 1, 4, 12)
    assert _staff_release(app, 77) == (77, 7)
    assert any('background_blank_night_mismatch' in m for m in warnings_logged)     # the disagreement is logged


def test_a_night_opened_early_does_not_pull_the_release_forward(app, shipped_calendar, monkeypatch):
    """April 4 is the downtime's last day; staff opened Night 7 a day early."""
    _at(monkeypatch, 2027, 4, 4, 15)
    assert _staff_release(app, 7) == (7, 7)


def test_the_normal_case_agrees_with_the_calendar_and_logs_nothing(
        app, shipped_calendar, monkeypatch, warnings_logged):
    _at(monkeypatch, 2027, 1, 20, 15)
    assert _staff_release(app, 2) == (2, 7)
    assert not any('background_blank_night_mismatch' in m for m in warnings_logged)


def test_a_blank_during_a_downtime_week_returns_with_the_night_that_ends_it(
        app, shipped_calendar, monkeypatch):
    """Night 12 closes the second story; July 1 is in its downtime (Jun 28 - Jul 5)."""
    _at(monkeypatch, 2027, 7, 1, 15)
    assert _staff_release(app, 12) == (12, 13)


def test_the_player_route_gets_the_same_release(app, shipped_calendar, monkeypatch):
    _at(monkeypatch, 2027, 4, 4, 15)
    _setup(app, night=7)
    player = app.test_client()
    with player.session_transaction() as sess:
        sess['discord_id'] = _PLAYERS['Aludra']
        sess['discord_name'] = 'aludra'
    res = player.post('/player/Aludra/backgrounds/blank', data={'background_name': 'Allies', 'dots': 1})
    assert res.status_code == 302
    [lot] = _lots()
    assert (lot.blanked_at_night_number, lot.release_night_number) == (7, 7)
