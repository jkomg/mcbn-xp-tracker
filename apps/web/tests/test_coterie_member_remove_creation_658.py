"""A member removing a creation merit or background never mints a dot (#658).

``/creation/remove`` used to credit the row's dots to whoever clicked when the member who
spent them had left the coterie. A departed member takes their own 2 dots out of the
budget while what they spent stays on the sheet, so the others could spend those dots a
second time. It now follows the staff removal's rule (#656), and writes an audit row with
the change. Every action under test goes through the real routes.
"""
import pytest

from app.db import Coterie, CoterieAdvantage, CoterieMember, DbCharacter, db
from app.db_service import DBService
from tests.test_coterie_audit_395 import _flashes, _rows
from tests.test_coterie_staff_remove_creation_656 import (ACTION, SLUG, _adv, _allocate,
                                                          _by_member, _domains, _exists,
                                                          _flaw)
from tests.test_coteries import _app, _client, _forming_coterie, _pool, STAFF_ID

TWO = [('Fiora', '111'), ('Marcus', '222')]


def _leave(app, name):
    """Staff take a member out of the coterie, through the real route."""
    with app.app_context():
        member_id = CoterieMember.query.join(CoterieMember.character).filter_by(
            character_name=name).one().id
    _client(app, STAFF_ID).post(f'/coteries/{SLUG}/members/{member_id}/remove')


def _remove(client, adv_id):
    return client.post(f'/coteries/{SLUG}/creation/remove/{adv_id}')


def _ledger(app, coterie_id):
    """(dots accounted for: free + rows + ratings, dots the members were given)."""
    with app.app_context():
        c = db.session.get(Coterie, coterie_id)
        flaws = sum(a.dots for a in c.advantages if a.advantage_type == 'flaw')
        rows = sum(a.dots for a in c.advantages if a.advantage_type != 'flaw')
        free = sum(m.free_dots_remaining for m in c.members)
        return (free + rows + c.chasse + c.lien + c.portillon, 2 * len(c.members) + flaws)


@pytest.mark.parametrize('kind', ['merit', 'background'])
def test_a_departed_members_dots_do_not_go_to_whoever_removes_the_row(kind):
    app = _app()
    coterie_id = _forming_coterie(app, TWO)
    _allocate(_client(app, '111'), kind, 2, name='Haven')
    _leave(app, 'Fiora')
    marcus = _client(app, '222')
    haven = _adv(app, coterie_id, 'Haven')

    _remove(marcus, haven)

    assert not _exists(app, haven)
    assert _by_member(app, coterie_id) == {'Marcus': 2}, 'only the 2 Marcus was given'
    assert any('0 creation dot(s) returned, 2 not returned' in m
               and 'Fiora is no longer an active member' in m for m in _flashes(marcus))
    _allocate(marcus, 'chasse', 2)
    _allocate(marcus, 'lien', 2)
    assert _domains(app, coterie_id) == (2, 0, 0)


def test_an_owner_who_retired_gets_nothing_back_and_neither_does_the_remover():
    app = _app()
    coterie_id = _forming_coterie(app, TWO)
    _allocate(_client(app, '111'), 'merit', 2, name='Haven')
    with app.app_context():
        DbCharacter.query.filter_by(character_name='Fiora').one().active = False
        db.session.commit()

    _remove(_client(app, '222'), _adv(app, coterie_id, 'Haven'))

    assert _by_member(app, coterie_id) == {'Fiora': 0, 'Marcus': 2}


def test_a_renamed_owner_is_not_matched_so_nothing_is_returned():
    """The row records its owner by name only: the known limit, shared with staff removal."""
    app = _app()
    coterie_id = _forming_coterie(app, TWO)
    fiora = _client(app, '111')
    _allocate(fiora, 'merit', 2, name='Haven')
    with app.app_context():
        DbCharacter.query.filter_by(character_name='Fiora').one().character_name = 'Fiora Vale'
        db.session.commit()

    _remove(fiora, _adv(app, coterie_id, 'Haven'))

    assert _by_member(app, coterie_id) == {'Fiora Vale': 0, 'Marcus': 2}


def test_an_advantage_staff_added_by_hand_makes_the_refund_smaller_never_larger():
    app = _app()
    coterie_id = _forming_coterie(app, TWO)
    marcus = _client(app, '222')
    _allocate(marcus, 'merit', 2, name='Haven')
    _client(app, STAFF_ID).post(f'/coteries/{SLUG}/advantages', data={
        'name': 'Gift', 'dots': 1, 'advantage_type': 'merit'})

    _remove(marcus, _adv(app, coterie_id, 'Haven'))

    assert _by_member(app, coterie_id) == {'Fiora': 2, 'Marcus': 1}


def test_a_current_owners_refund_stops_at_the_dots_the_members_were_given():
    """Fiora's 4-dot merit used Marcus's 2 dots, and Marcus then left with the budget
    for them: only Fiora's own 2 can come back."""
    app = _app()
    coterie_id = _forming_coterie(app, TWO)
    fiora = _client(app, '111')
    _allocate(fiora, 'merit', 4, name='Haven')
    _leave(app, 'Marcus')

    _remove(fiora, _adv(app, coterie_id, 'Haven'))

    assert _by_member(app, coterie_id) == {'Fiora': 2}
    given = _ledger(app, coterie_id)
    assert given[0] == given[1]
    assert any('2 creation dot(s) returned, 2 not returned' in m for m in _flashes(fiora))


@pytest.mark.parametrize('remover', ['111', '222'])
def test_a_current_owner_gets_every_dot_back_whoever_removes_the_row(remover):
    app = _app()
    coterie_id = _forming_coterie(app, TWO)
    _allocate(_client(app, '111'), 'background', 2, name='Haven')
    client = _client(app, remover)

    _remove(client, _adv(app, coterie_id, 'Haven'))

    assert _by_member(app, coterie_id) == {'Fiora': 2, 'Marcus': 2}
    actor = {'111': 'Fiora', '222': 'Marcus'}[remover]
    assert _rows(app, ACTION) == [(
        ACTION, f'player:{actor}', 'The Midnight Accord',
        'Removed a creation background (2 dot(s)) added by Fiora: '
        '2 dot(s) returned to Fiora.')]
    assert any('2 creation dot(s) returned.' in m for m in _flashes(client))


@pytest.mark.parametrize('order', [('Haven', 'Adversary'), ('Adversary', 'Haven')])
def test_no_removal_adds_dots_after_a_member_leaves(order):
    app = _app()
    coterie_id = _forming_coterie(app, TWO)
    fiora, marcus = _client(app, '111'), _client(app, '222')
    _flaw(fiora, 1)
    _allocate(fiora, 'merit', 3, name='Haven')
    _leave(app, 'Fiora')
    for name in order:
        before = _pool(app, coterie_id)
        _remove(marcus, _adv(app, coterie_id, name))
        assert _pool(app, coterie_id) <= before
    used, given = _ledger(app, coterie_id)
    assert used <= given


def test_removing_a_flaw_takes_its_dots_back_and_is_audited():
    app = _app()
    coterie_id = _forming_coterie(app, TWO)
    fiora = _client(app, '111')
    _flaw(fiora, 2)

    _remove(fiora, _adv(app, coterie_id, 'Adversary'))

    assert _by_member(app, coterie_id) == {'Fiora': 2, 'Marcus': 2}
    assert [r[1] for r in _rows(app, ACTION)] == ['player:Fiora']
    assert any('2 creation dot(s) forfeited' in m for m in _flashes(fiora))


def test_a_refused_flaw_removal_writes_nothing():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    _flaw(fiora, 1)
    _allocate(fiora, 'merit', 3, name='Haven')
    flaw = _adv(app, coterie_id, 'Adversary')

    _remove(fiora, flaw)

    assert _exists(app, flaw)
    assert _pool(app, coterie_id) == 0
    assert _rows(app) == []


@pytest.mark.parametrize('failure', ['audit', 'delete'])
def test_a_failed_removal_keeps_the_row_and_the_pool(failure, monkeypatch):
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    _allocate(fiora, 'merit', 2, name='Haven')
    haven = _adv(app, coterie_id, 'Haven')

    if failure == 'audit':
        def boom(self, *a, **k):
            raise RuntimeError('injected audit failure')
        monkeypatch.setattr(DBService, 'stage_audit_row', boom)
    else:
        def missed(adv_id, coterie_id):
            db.session.rollback()
            return False
        monkeypatch.setattr('app.blueprints.coteries._delete_advantage', missed)
    _remove(fiora, haven)
    monkeypatch.undo()

    assert _exists(app, haven)
    assert _pool(app, coterie_id) == 0
    assert _rows(app) == []
    assert not any('returned' in m for m in _flashes(fiora))
    with app.app_context():
        assert CoterieAdvantage.query.count() == 1
