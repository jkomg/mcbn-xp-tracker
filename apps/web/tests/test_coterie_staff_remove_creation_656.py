"""Staff removing a creation flaw / merit / background keeps the pool honest (#656).

While a coterie is forming, a member's flaw (``/creation/flaw``) credits bonus dots to
the pool and a member's merit or background (``/creation/allocate``) spends dots from
it; every such row carries the ``__creation__`` marker. The member's own undo
(``/creation/remove``) settles the pool. The STAFF route
(``/<slug>/advantages/<id>/remove``) used to delete the row and touch nothing else, so:

* a removed flaw kept its bonus dots, and the coterie could spend them and submit with
  no flaw (more rating than its dots allow);
* a removed merit or background lost the dots that were spent on it.

Now, for a row carrying the marker while the coterie is forming, staff removal follows
the member route's pool rules, under the same write lock, with one audit row written
atomically with the change. Rows without the marker, and coteries that are no longer
forming, behave as before. Everything is driven through the real routes.
"""
import pytest

from app.db import Coterie, CoterieAdvantage, CoterieMember, db
from app.db_service import DBService
from tests.fake_turso import FakeTurso
from tests.test_coterie_audit_395 import (_before_the_first_write, _file_app, _flashes,
                                          _rows, _turso_app)
from tests.test_coteries import (_app, _client, _forming_coterie, _pool,
                                 STAFF_ID)

SLUG = 'midnight-accord'


@pytest.fixture(params=['sqlite-file', 'turso'])
def make_app(request, tmp_path, monkeypatch):
    """A second request is a second writer: a SQLite file, and the fake Turso transport."""
    def build():
        if request.param == 'sqlite-file':
            return _file_app(tmp_path / 'race-file.sqlite')
        server = FakeTurso(tmp_path / 'race.sqlite')
        server.install(monkeypatch)
        return _turso_app(server)
    return build


ACTION = 'coterie_creation_advantage_removed'


def _by_member(app, coterie_id):
    with app.app_context():
        return {m.character.character_name: m.free_dots_remaining
                for m in CoterieMember.query.filter_by(coterie_id=coterie_id)}


def _adv(app, coterie_id, name):
    with app.app_context():
        return CoterieAdvantage.query.filter_by(coterie_id=coterie_id, name=name).one().id


def _exists(app, adv_id):
    with app.app_context():
        return db.session.get(CoterieAdvantage, adv_id) is not None


def _domains(app, coterie_id):
    with app.app_context():
        c = db.session.get(Coterie, coterie_id)
        return (c.chasse, c.lien, c.portillon)


def _flaw(client, dots=1, name='Adversary'):
    client.post(f'/coteries/{SLUG}/creation/flaw',
                data={'flaw_name': name, 'dots': dots})


def _allocate(client, kind, dots, name=None):
    data = {'target_kind': kind, 'dots': dots}
    if name:
        data['target_name'] = name
    return client.post(f'/coteries/{SLUG}/creation/allocate', data=data)


def _staff_remove(app, adv_id, client=None):
    client = client or _client(app, STAFF_ID)
    return client, client.post(f'/coteries/{SLUG}/advantages/{adv_id}/remove')


# ---------------------------------------------------------------------------
# The reported case, through the real routes
# ---------------------------------------------------------------------------

def test_the_reported_case_a_removed_flaw_cannot_fund_a_submission():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    _flaw(fiora, 1)
    flaw_id = _adv(app, coterie_id, 'Adversary')
    assert _pool(app, coterie_id) == 3

    staff, _ = _staff_remove(app, flaw_id)

    assert not _exists(app, flaw_id)
    assert _pool(app, coterie_id) == 2, 'the flaw\'s bonus dot was taken back'
    _allocate(fiora, 'chasse', 2)
    refused = _allocate(fiora, 'chasse', 1)
    assert refused.status_code == 302
    assert _domains(app, coterie_id) == (2, 0, 0), 'only the 2 dots the member has'
    assert any('Only 0 creation dot(s) remaining' in m for m in _flashes(fiora))
    fiora.post(f'/coteries/{SLUG}/submit-for-review')
    with app.app_context():
        c = db.session.get(Coterie, coterie_id)
        assert (c.creation_state, c.chasse) == ('submitted', 2)
        assert CoterieAdvantage.query.filter_by(coterie_id=coterie_id).count() == 0
    assert [r[0] for r in _rows(app, ACTION)] == [ACTION]
    assert any('1 bonus dot' in m for m in _flashes(staff))


# ---------------------------------------------------------------------------
# The reverse case: a removed merit or background loses the player's dots
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('kind', ['merit', 'background'])
def test_a_removed_creation_merit_or_background_returns_its_dots(kind):
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    _allocate(fiora, kind, 2, name='Haven')
    assert _pool(app, coterie_id) == 0
    adv_id = _adv(app, coterie_id, 'Haven')

    _staff_remove(app, adv_id)

    assert not _exists(app, adv_id)
    assert _pool(app, coterie_id) == 2, 'the dots spent on it are given back'
    rows = _rows(app, ACTION)
    assert len(rows) == 1
    assert rows[0][1:3] == ('Staff Tester', 'The Midnight Accord')
    # kind, dots, owner and outcome; never the free-text name a member typed
    assert rows[0][3] == (f'Removed a creation {kind} (2 dot(s)) added by Fiora: '
                          '2 dot(s) returned to Fiora.')
    # and the player can spend them again
    _allocate(fiora, 'lien', 2)
    assert _domains(app, coterie_id) == (0, 2, 0)


def test_the_dots_go_back_to_whoever_spent_them_not_to_another_member():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    _allocate(_client(app, '222'), 'background', 2, name='Haven')
    assert _by_member(app, coterie_id) == {'Fiora': 2, 'Marcus': 0}

    _staff_remove(app, _adv(app, coterie_id, 'Haven'))

    assert _by_member(app, coterie_id) == {'Fiora': 2, 'Marcus': 2}


def test_a_removed_flaw_is_taken_back_from_its_owner_first():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    _flaw(_client(app, '111'), 2)
    assert _by_member(app, coterie_id) == {'Fiora': 4, 'Marcus': 2}

    _staff_remove(app, _adv(app, coterie_id, 'Adversary'))

    assert _by_member(app, coterie_id) == {'Fiora': 2, 'Marcus': 2}


def test_flaw_removal_is_judged_on_the_pool_total_not_the_owners_balance():
    """Fiora's flaw bonus is in the pool, but she spent her own dots; Marcus's 2
    still repay it, so staff can remove the flaw (the member route's rule)."""
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    fiora = _client(app, '111')
    _flaw(fiora, 2)
    _allocate(fiora, 'background', 4, name='Haven')
    assert _by_member(app, coterie_id) == {'Fiora': 0, 'Marcus': 2}

    _staff_remove(app, _adv(app, coterie_id, 'Adversary'))

    assert _by_member(app, coterie_id) == {'Fiora': 0, 'Marcus': 0}
    assert _adv(app, coterie_id, 'Haven')


# ---------------------------------------------------------------------------
# Refused while the flaw's dots are spent: nothing changes, no audit row
# ---------------------------------------------------------------------------

def test_a_flaw_whose_dots_are_spent_is_not_removed_and_nothing_is_written():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    _flaw(fiora, 2)
    _allocate(fiora, 'background', 4, name='Haven')
    assert _pool(app, coterie_id) == 0
    flaw_id = _adv(app, coterie_id, 'Adversary')
    with app.app_context():
        before = db.session.get(Coterie, coterie_id).updated_at

    staff, resp = _staff_remove(app, flaw_id)

    assert resp.status_code == 302
    assert _exists(app, flaw_id), 'the flaw is still there'
    assert _pool(app, coterie_id) == 0
    assert _adv(app, coterie_id, 'Haven')
    assert _rows(app) == [], 'a refusal writes no audit row'
    assert any('already been spent' in m and 'Adversary' in m for m in _flashes(staff))
    # the same refusal as the member's own undo
    assert any('Remove an allocation first' in m for m in _flashes(staff))
    with app.app_context():
        assert db.session.get(Coterie, coterie_id).updated_at == before


def test_after_freeing_the_dots_the_flaw_can_be_removed():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    _flaw(fiora, 2)
    _allocate(fiora, 'background', 4, name='Haven')
    flaw_id = _adv(app, coterie_id, 'Adversary')
    _staff_remove(app, flaw_id)
    assert _exists(app, flaw_id)

    _staff_remove(app, _adv(app, coterie_id, 'Haven'))      # frees 4 (pool 4)
    _staff_remove(app, flaw_id)                              # takes 2 back (pool 2)

    assert not _exists(app, flaw_id)
    assert _pool(app, coterie_id) == 2
    assert len(_rows(app, ACTION)) == 2


# ---------------------------------------------------------------------------
# Rows without the marker, and coteries no longer forming, behave as before
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('kind', ['flaw', 'merit', 'background'])
def test_an_unmarked_row_is_removed_with_no_pool_change_and_no_audit_row(kind):
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    staff = _client(app, STAFF_ID)
    staff.post(f'/coteries/{SLUG}/advantages',
               data={'name': 'Added by staff', 'dots': 2, 'advantage_type': kind,
                     'notes': 'Chosen by staff'})
    adv_id = _adv(app, coterie_id, 'Added by staff')

    _staff_remove(app, adv_id)

    assert not _exists(app, adv_id)
    assert _pool(app, coterie_id) == 2
    assert _rows(app, ACTION) == []


def test_a_member_pool_advantage_after_formation_is_unmarked_and_unchanged():
    """A member's pool advantage on an active coterie is a different row (no marker):
    staff removal still just deletes it."""
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    with app.app_context():
        coterie = db.session.get(Coterie, coterie_id)
        coterie.creation_state, coterie.status = 'active', 'active'
        db.session.commit()
    _client(app, '111').post(
        f'/coteries/{SLUG}/advantages',
        data={'name': 'Contacts', 'dots': 1, 'advantage_type': 'merit'})
    adv_id = _adv(app, coterie_id, 'Contacts')
    pool_before = _pool(app, coterie_id)

    _staff_remove(app, adv_id)

    assert not _exists(app, adv_id)
    assert _pool(app, coterie_id) == pool_before
    assert _rows(app, ACTION) == []


@pytest.mark.parametrize('state', ['submitted', 'active'])
@pytest.mark.parametrize('kind', ['flaw', 'merit'])
def test_a_marked_row_on_a_coterie_that_is_no_longer_forming_behaves_as_before(state, kind):
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    with app.app_context():
        db.session.add(CoterieAdvantage(
            coterie_id=coterie_id, name='Marked', dots=1, advantage_type=kind,
            notes='__creation__', added_by='Fiora'))
        coterie = db.session.get(Coterie, coterie_id)
        coterie.creation_state = state
        coterie.status = 'active' if state == 'active' else 'pending'
        db.session.commit()
    adv_id = _adv(app, coterie_id, 'Marked')

    staff, resp = _staff_remove(app, adv_id)

    assert resp.status_code == 302
    assert not _exists(app, adv_id)
    assert _pool(app, coterie_id) == 2, 'pool untouched, as before'
    assert _rows(app) == []
    assert any('Removed Marked from pool' in m for m in _flashes(staff))


# ---------------------------------------------------------------------------
# Who may call it
# ---------------------------------------------------------------------------

def test_a_player_cannot_use_the_staff_route():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    _flaw(fiora, 1)
    flaw_id = _adv(app, coterie_id, 'Adversary')

    resp = fiora.post(f'/coteries/{SLUG}/advantages/{flaw_id}/remove')

    assert resp.status_code in (302, 403)
    assert _exists(app, flaw_id)
    assert _pool(app, coterie_id) == 3
    assert _rows(app) == []


def test_an_anonymous_request_cannot_use_the_staff_route():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    _flaw(_client(app, '111'), 1)
    flaw_id = _adv(app, coterie_id, 'Adversary')

    resp = _client(app).post(f'/coteries/{SLUG}/advantages/{flaw_id}/remove')

    assert resp.status_code in (302, 403)
    assert _exists(app, flaw_id)


def test_the_staff_route_requires_a_csrf_token():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    _flaw(_client(app, '111'), 1)
    flaw_id = _adv(app, coterie_id, 'Adversary')
    app.config['WTF_CSRF_ENABLED'] = True

    resp = _client(app, STAFF_ID).post(f'/coteries/{SLUG}/advantages/{flaw_id}/remove')

    assert resp.status_code == 400
    assert _exists(app, flaw_id)
    assert _pool(app, coterie_id) == 3


# ---------------------------------------------------------------------------
# The change and its audit row persist together, or not at all
# ---------------------------------------------------------------------------

def test_an_audit_failure_leaves_the_flaw_and_the_pool_unchanged(monkeypatch):
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    _flaw(_client(app, '111'), 1)
    flaw_id = _adv(app, coterie_id, 'Adversary')

    def boom(self, *a, **k):
        raise RuntimeError('injected audit failure')
    monkeypatch.setattr(DBService, 'stage_audit_row', boom)

    staff, _ = _staff_remove(app, flaw_id)
    monkeypatch.undo()

    assert _exists(app, flaw_id)
    assert _pool(app, coterie_id) == 3
    assert _rows(app) == []
    assert any('nothing was changed' in m for m in _flashes(staff))


def test_an_audit_failure_leaves_a_merit_and_the_pool_unchanged(monkeypatch):
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    _allocate(_client(app, '111'), 'merit', 2, name='Haven')
    adv_id = _adv(app, coterie_id, 'Haven')

    def boom(self, *a, **k):
        raise RuntimeError('injected audit failure')
    monkeypatch.setattr(DBService, 'stage_audit_row', boom)

    _staff_remove(app, adv_id)
    monkeypatch.undo()

    assert _exists(app, adv_id)
    assert _pool(app, coterie_id) == 0
    assert _rows(app) == []


# ---------------------------------------------------------------------------
# The pool never exceeds what the members were given
# ---------------------------------------------------------------------------

def test_a_merit_whose_owner_has_left_is_not_credited_beyond_the_pool_total():
    """Fiora spent her 2 dots on Haven and was then removed from the coterie, so the
    coterie is one member (2 dots). Removing Haven must not mint 2 more dots for
    Marcus: the pool may never exceed what the members were given."""
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    _allocate(_client(app, '111'), 'background', 2, name='Haven')
    with app.app_context():
        fiora = CoterieMember.query.join(
            CoterieMember.character).filter_by(character_name='Fiora').one()
        member_id = fiora.id
    _client(app, STAFF_ID).post(f'/coteries/{SLUG}/members/{member_id}/remove')
    assert _by_member(app, coterie_id) == {'Marcus': 2}

    _staff_remove(app, _adv(app, coterie_id, 'Haven'))

    assert _by_member(app, coterie_id) == {'Marcus': 2}
    assert len(_rows(app, ACTION)) == 1


@pytest.mark.parametrize('order', [('merit', 'flaw'), ('flaw', 'merit')])
def test_whatever_staff_remove_the_pool_never_exceeds_the_dots_given(order):
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    fiora, marcus = _client(app, '111'), _client(app, '222')
    _flaw(fiora, 2)
    _allocate(marcus, 'merit', 3, name='Contacts')
    _allocate(fiora, 'background', 1, name='Haven')
    ids = {'flaw': _adv(app, coterie_id, 'Adversary'),
           'merit': _adv(app, coterie_id, 'Contacts')}

    for kind in order:
        _staff_remove(app, ids[kind])
        with app.app_context():
            c = db.session.get(Coterie, coterie_id)
            flaws = sum(a.dots for a in c.advantages if a.advantage_type == 'flaw')
            spent = sum(a.dots for a in c.advantages if a.advantage_type != 'flaw') \
                + c.chasse + c.lien + c.portillon
            assert _pool(app, coterie_id) == 2 * len(c.members) + flaws - spent


# ---------------------------------------------------------------------------
# Races: the pool is read, and the row re-read, under the write lock
# ---------------------------------------------------------------------------

def test_two_staff_removing_the_same_flaw_take_its_dots_back_once(make_app):
    app = make_app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    _flaw(_client(app, '111'), 1)
    flaw_id = _adv(app, coterie_id, 'Adversary')
    first, second = _client(app, STAFF_ID), _client(app, STAFF_ID)
    stop = _before_the_first_write(
        app, lambda: second.post(f'/coteries/{SLUG}/advantages/{flaw_id}/remove'))

    first.post(f'/coteries/{SLUG}/advantages/{flaw_id}/remove')
    stop()

    assert not _exists(app, flaw_id)
    assert _pool(app, coterie_id) == 4, 'one dot taken back, not two'
    assert len(_rows(app, ACTION)) == 1


def test_two_staff_removing_the_same_merit_refund_it_once(make_app):
    app = make_app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    _allocate(_client(app, '111'), 'merit', 2, name='Haven')
    adv_id = _adv(app, coterie_id, 'Haven')
    first, second = _client(app, STAFF_ID), _client(app, STAFF_ID)
    stop = _before_the_first_write(
        app, lambda: second.post(f'/coteries/{SLUG}/advantages/{adv_id}/remove'))

    first.post(f'/coteries/{SLUG}/advantages/{adv_id}/remove')
    stop()

    assert not _exists(app, adv_id)
    assert _pool(app, coterie_id) == 2, 'refunded once, not twice'
    assert len(_rows(app, ACTION)) == 1


def test_a_flaw_removal_judges_the_pool_after_a_simultaneous_spend(make_app):
    """Staff click Remove on a flaw whose bonus dot is still unspent; just before the
    request writes, the member spends it. The pool read under the lock is empty, so
    the removal is refused rather than leaving the sheet over-allocated."""
    app = make_app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    _flaw(fiora, 1)
    flaw_id = _adv(app, coterie_id, 'Adversary')
    _allocate(fiora, 'lien', 2)                  # pool 1: the flaw's dot is unspent
    staff = _client(app, STAFF_ID)
    stop = _before_the_first_write(app, lambda: _allocate(_client(app, '111'), 'lien', 1))

    staff.post(f'/coteries/{SLUG}/advantages/{flaw_id}/remove')
    stop()

    assert _domains(app, coterie_id) == (0, 3, 0)
    assert _exists(app, flaw_id), 'its dot is spent now: refused'
    assert _pool(app, coterie_id) == 0
    assert _rows(app) == []
    assert any('already been spent' in m for m in _flashes(staff))


def test_a_flaw_removal_cannot_land_after_the_coterie_was_submitted(make_app):
    """The state is re-read under the lock. A removal that raced a submission finds the
    coterie submitted and behaves as it does for any non-forming coterie (the row goes,
    the pool is untouched): it never reclaims dots from a pool the submission froze."""
    app = make_app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    _flaw(fiora, 1)
    _allocate(fiora, 'chasse', 3)
    flaw_id = _adv(app, coterie_id, 'Adversary')
    staff = _client(app, STAFF_ID)
    stop = _before_the_first_write(
        app, lambda: _client(app, '111').post(f'/coteries/{SLUG}/submit-for-review'))

    staff.post(f'/coteries/{SLUG}/advantages/{flaw_id}/remove')
    stop()

    with app.app_context():
        assert db.session.get(Coterie, coterie_id).creation_state == 'submitted'
    assert _pool(app, coterie_id) == 0
    assert _rows(app, ACTION) == []
    assert not _exists(app, flaw_id), 'removed as for any non-forming coterie'
