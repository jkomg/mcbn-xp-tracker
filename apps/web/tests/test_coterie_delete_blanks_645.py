"""Deleting a coterie hands its donated backgrounds back whole (#645).

`undonate_background` and `remove_member` end a donation with
`discard_outstanding_blanks`: the coterie's blanks are cancelled, so the owner gets
the background back at full rating. `delete` cleared `donated_coterie_id` and did
not, so every dot the coterie had blanked stayed blanked on a background nobody was
spending from, until its release night, and an owner who had already got the
background back saw a rating they could not use.

Everything here is driven through the real routes: donate, blank, then delete.
"""
import importlib

import pytest

from app.db import (Coterie, CoterieMember, DbAuditLog, DbCharacter,
                    DbCharacterBackground, DbCharacterBackgroundBlank, DbPlayPeriod, db)
from app.db_service import DBService
from tests.test_coterie_donation_blanking import STAFF_ID, _app, _client

pytestmark = pytest.mark.usefixtures('blank_clock_follows_period')


def _world(app):
    """Two active coteries, each member with backgrounds donated (via the approve
    route) to their coterie. Returns {(character, background): background id}."""
    with app.app_context():
        accord = Coterie(name='The Accord', slug='accord', status='active',
                         creation_state='active')
        other = Coterie(name='The Other', slug='other', status='active',
                        creation_state='active')
        db.session.add_all([accord, other])
        chars = {}
        for name, discord_id in (('Fiora', '111'), ('Gabriel', '222'), ('Hana', '333')):
            char = DbCharacter(character_name=name, player_discord=discord_id,
                               active=True, status='active')
            db.session.add(char)
            chars[name] = char
        db.session.add(DbPlayPeriod(period_label='Night 68', night_number=68,
                                    active=True, submissions_open=True))
        db.session.flush()
        for coterie, names in ((accord, ('Fiora', 'Gabriel')), (other, ('Hana',))):
            for i, name in enumerate(names):
                db.session.add(CoterieMember(
                    coterie_id=coterie.id, roster_character_id=chars[name].id,
                    free_dots_remaining=2, role='leader' if i == 0 else 'member'))
        db.session.commit()
        service = DBService()
        for character, background, dots in (
                ('Fiora', 'Haven', 3), ('Fiora', 'Contacts', 3),
                ('Gabriel', 'Resources', 4), ('Hana', 'Haven', 3)):
            service.set_character_background(character, background, dots, 'test')
        ids = {(r.character_name, r.background_name): r.id
               for r in DbCharacterBackground.query.all()}
        for key, coterie in ((('Fiora', 'Haven'), accord), (('Fiora', 'Contacts'), accord),
                             (('Gabriel', 'Resources'), accord), (('Hana', 'Haven'), other)):
            db.session.get(DbCharacterBackground, ids[key]).donation_pending_coterie_id = \
                coterie.id
        db.session.commit()
    staff = _client(app, STAFF_ID)
    for (character, _), bg_id in ids.items():
        slug = 'other' if character == 'Hana' else 'accord'
        staff.post(f'/coteries/{slug}/donate/{bg_id}/approve')
    return ids


def _blank(app, slug, discord_id, bg_id, dots):
    _client(app, discord_id).post(f'/coteries/{slug}/blank/{bg_id}', data={'dots': dots})


def _release(app, night):
    """Bring back every lot due by `night`, as the scheduled release does."""
    with app.app_context():
        module = importlib.import_module('app.db_service')
        original = module.night_has_started
        module.night_has_started = lambda n, today=None: True
        try:
            DBService().release_due_background_blanks(night)
        finally:
            module.night_has_started = original


def _background(app, bg_id):
    """(donated to, dots blanked, dots available, outstanding lots) for a background."""
    with app.app_context():
        row = db.session.get(DbCharacterBackground, bg_id)
        return (row.donated_coterie_id, row.dots_blanked, row.dots_available,
                [lot.dots for lot in row.outstanding_blanks])


def _all_lots(app, bg_id):
    with app.app_context():
        return [(lot.dots, lot.released_at is not None)
                for lot in DbCharacterBackgroundBlank.query.filter_by(
                    character_background_id=bg_id).order_by(DbCharacterBackgroundBlank.id)]


def _audit(app, action_type='coterie_deleted'):
    with app.app_context():
        return [(r.staff_user, r.target_character, r.details)
                for r in DbAuditLog.query.filter_by(action_type=action_type)]


def _delete(app, slug='accord'):
    return _client(app, STAFF_ID).post(f'/coteries/{slug}/delete')


def test_deleting_a_coterie_cancels_the_blanks_on_its_donated_background():
    app = _app()
    ids = _world(app)
    haven = ids[('Fiora', 'Haven')]
    _blank(app, 'accord', '111', haven, 2)
    assert _background(app, haven) == (_background(app, haven)[0], 2, 1, [2])

    _delete(app)

    assert _background(app, haven) == (None, 0, 3, [])
    assert _all_lots(app, haven) == []
    with app.app_context():
        assert Coterie.query.filter_by(slug='accord').count() == 0


def test_every_donated_background_is_handed_back_whole_whoever_owns_it():
    app = _app()
    ids = _world(app)
    _blank(app, 'accord', '111', ids[('Fiora', 'Haven')], 2)
    _blank(app, 'accord', '111', ids[('Fiora', 'Contacts')], 1)
    _blank(app, 'accord', '222', ids[('Gabriel', 'Resources')], 4)

    _delete(app)

    assert _background(app, ids[('Fiora', 'Haven')]) == (None, 0, 3, [])
    assert _background(app, ids[('Fiora', 'Contacts')]) == (None, 0, 3, [])
    assert _background(app, ids[('Gabriel', 'Resources')]) == (None, 0, 4, [])


def test_the_audit_entry_records_the_cancelled_dots():
    app = _app()
    ids = _world(app)
    _blank(app, 'accord', '111', ids[('Fiora', 'Haven')], 2)
    _blank(app, 'accord', '222', ids[('Gabriel', 'Resources')], 3)

    _delete(app)

    assert _audit(app) == [(
        'Staff Tester', 'The Accord',
        'Deleted (status active, creation state active, 2 member(s)). '
        'Donations returned: Haven of Fiora (2 blanked dot(s) cancelled), '
        'Contacts of Fiora, Resources of Gabriel (3 blanked dot(s) cancelled). '
        '5 blanked dot(s) cancelled in all.')]


def test_a_coterie_whose_donations_were_never_blanked_still_deletes_cleanly():
    app = _app()
    ids = _world(app)

    _delete(app)

    assert _background(app, ids[('Fiora', 'Haven')]) == (None, 0, 3, [])
    (_, _, details), = _audit(app)
    assert details.startswith('Deleted (status active, creation state active, 2 member(s)). '
                              'Donations returned: ')
    assert 'blanked dot(s) cancelled' not in details


def test_a_coterie_with_no_donations_keeps_the_plain_entry():
    app = _app()
    _world(app)
    with app.app_context():
        DbCharacterBackground.query.update({'donated_coterie_id': None})
        db.session.commit()

    _delete(app)

    assert _audit(app) == [(
        'Staff Tester', 'The Accord',
        'Deleted (status active, creation state active, 2 member(s)).')]


def test_released_lots_stay_as_history_and_only_outstanding_ones_are_cancelled():
    app = _app()
    ids = _world(app)
    haven = ids[('Fiora', 'Haven')]
    _blank(app, 'accord', '111', haven, 1)
    _release(app, 69)
    _blank(app, 'accord', '111', haven, 1)
    assert _all_lots(app, haven) == [(1, True), (1, False)]

    _delete(app)

    assert _all_lots(app, haven) == [(1, True)]
    assert _background(app, haven) == (None, 0, 3, [])
    assert '1 blanked dot(s) cancelled' in _audit(app)[0][2]
    assert '2 blanked' not in _audit(app)[0][2]


def test_other_coteries_and_their_blanks_are_untouched():
    app = _app()
    ids = _world(app)
    hana_haven = ids[('Hana', 'Haven')]
    _blank(app, 'other', '333', hana_haven, 2)
    _blank(app, 'accord', '111', ids[('Fiora', 'Haven')], 1)
    other_id = None
    with app.app_context():
        other_id = Coterie.query.filter_by(slug='other').one().id

    _delete(app)

    assert _background(app, hana_haven) == (other_id, 2, 1, [2])
    with app.app_context():
        assert Coterie.query.filter_by(slug='other').count() == 1
        assert CoterieMember.query.count() == 1


def test_a_pending_donation_is_withdrawn_and_has_no_blanks_to_cancel():
    app = _app()
    ids = _world(app)
    with app.app_context():
        accord_id = Coterie.query.filter_by(slug='accord').one().id
        row = db.session.get(DbCharacterBackground, ids[('Fiora', 'Haven')])
        row.donated_coterie_id = None
        row.donation_pending_coterie_id = accord_id
        db.session.commit()

    _delete(app)

    with app.app_context():
        row = db.session.get(DbCharacterBackground, ids[('Fiora', 'Haven')])
        assert row.donation_pending_coterie_id is None
        assert row.donated_coterie_id is None


def test_an_audit_failure_rolls_back_the_blanks_with_the_delete(monkeypatch):
    app = _app()
    ids = _world(app)
    haven = ids[('Fiora', 'Haven')]
    resources = ids[('Gabriel', 'Resources')]
    _blank(app, 'accord', '111', haven, 2)
    _blank(app, 'accord', '222', resources, 1)
    before = (_background(app, haven), _background(app, resources))
    assert before[0][3] == [2] and before[1][3] == [1]

    def boom(self, *args, **kwargs):
        raise RuntimeError('injected audit failure')
    monkeypatch.setattr(DBService, 'stage_audit_row', boom)
    staff = _client(app, STAFF_ID)
    staff.post('/coteries/accord/delete')
    monkeypatch.undo()

    assert (_background(app, haven), _background(app, resources)) == before
    assert _all_lots(app, haven) == [(2, False)]
    with app.app_context():
        assert Coterie.query.filter_by(slug='accord').count() == 1
        assert CoterieMember.query.count() == 3
    assert _audit(app) == []


def test_a_failure_part_way_through_cancelling_changes_nothing(monkeypatch):
    app = _app()
    ids = _world(app)
    haven = ids[('Fiora', 'Haven')]
    resources = ids[('Gabriel', 'Resources')]
    _blank(app, 'accord', '111', haven, 2)
    _blank(app, 'accord', '222', resources, 1)
    before = (_background(app, haven), _background(app, resources))

    original = DBService.discard_outstanding_blanks
    calls = []

    def fail_on_the_second(self, row):
        calls.append(row.id)
        if len(calls) == 2:
            raise RuntimeError('injected failure part way through')
        return original(self, row)
    monkeypatch.setattr(DBService, 'discard_outstanding_blanks', fail_on_the_second)

    with pytest.raises(RuntimeError, match='part way'):
        _delete(app)
    monkeypatch.undo()

    assert len(calls) == 2, 'the first background had been handled when it failed'
    assert (_background(app, haven), _background(app, resources)) == before
    with app.app_context():
        assert Coterie.query.filter_by(slug='accord').count() == 1
    assert _audit(app) == []
