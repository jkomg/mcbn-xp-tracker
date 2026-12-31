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
atomically with the change. While the coterie is SUBMITTED (awaiting sign-off) the removal
is refused, under the same lock, changing nothing: staff send it back to formation first
(owner ruling). Rows without the marker, and active coteries, behave as before (the
pool is untouched) except that the deletion now commits an audit row with it (review
P1). Everything is driven through the real routes.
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
UNMARKED_ACTION = 'coterie_advantage_removed'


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
def test_an_unmarked_row_is_removed_with_no_pool_change_and_one_audit_row(kind):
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
    assert _rows(app, ACTION) == [], 'the creation action is for creation rows'
    assert _rows(app, UNMARKED_ACTION) == [(
        UNMARKED_ACTION, 'Staff Tester', 'The Midnight Accord',
        f'Removed a {kind} (2 dot(s)) added by staff: pool unchanged.')]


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
    rows = _rows(app, UNMARKED_ACTION)
    assert len(rows) == 1
    assert rows[0][3] == 'Removed a merit (1 dot(s)) added by Fiora: pool unchanged.'


@pytest.mark.parametrize('kind', ['flaw', 'merit'])
def test_a_marked_row_on_an_active_coterie_is_deleted_audited_and_leaves_the_pool(kind):
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    with app.app_context():
        db.session.add(CoterieAdvantage(
            coterie_id=coterie_id, name='Marked', dots=1, advantage_type=kind,
            notes='__creation__', added_by='Fiora'))
        coterie = db.session.get(Coterie, coterie_id)
        coterie.creation_state, coterie.status = 'active', 'active'
        db.session.commit()
    adv_id = _adv(app, coterie_id, 'Marked')

    staff, resp = _staff_remove(app, adv_id)

    assert resp.status_code == 302
    assert not _exists(app, adv_id)
    assert _pool(app, coterie_id) == 2, 'pool untouched, as before'
    # the deletion is audited (actor, coterie, kind, outcome), never the typed name
    assert _rows(app) == [(
        ACTION, 'Staff Tester', 'The Midnight Accord',
        f'Removed a creation {kind} (1 dot(s)) added by Fiora: pool unchanged.')]
    assert any('Removed Marked from pool' in m for m in _flashes(staff))


@pytest.mark.parametrize('marked', [True, False])
def test_an_audit_failure_keeps_an_active_coteries_row(marked, monkeypatch):
    """The deletion and its audit row are one commit: if the audit row cannot be
    written the row is still there and no audit row exists."""
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    with app.app_context():
        db.session.add(CoterieAdvantage(
            coterie_id=coterie_id, name='Keepsake', dots=1, advantage_type='merit',
            notes='__creation__' if marked else 'staff note', added_by='Fiora'))
        coterie = db.session.get(Coterie, coterie_id)
        coterie.creation_state, coterie.status = 'active', 'active'
        db.session.commit()
    adv_id = _adv(app, coterie_id, 'Keepsake')

    def boom(self, *a, **k):
        raise RuntimeError('injected audit failure')
    monkeypatch.setattr(DBService, 'stage_audit_row', boom)

    staff, _ = _staff_remove(app, adv_id)
    monkeypatch.undo()

    assert _exists(app, adv_id)
    assert _pool(app, coterie_id) == 2
    assert _rows(app) == []
    assert any('nothing was changed' in m for m in _flashes(staff))
    assert not any('Removed' in m for m in _flashes(staff))


def test_a_refused_or_missing_row_writes_no_audit_row_on_any_path():
    """A row of another coterie is a 404 and a repeat removal is refused: neither
    leaves an audit row."""
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    staff = _client(app, STAFF_ID)
    assert staff.post(f'/coteries/{SLUG}/advantages/987654/remove').status_code == 404
    _flaw(_client(app, '111'), 1)
    adv_id = _adv(app, coterie_id, 'Adversary')
    staff.post(f'/coteries/{SLUG}/advantages/{adv_id}/remove')
    again = staff.post(f'/coteries/{SLUG}/advantages/{adv_id}/remove')
    assert again.status_code == 404
    assert [r[0] for r in _rows(app)] == [ACTION], 'only the one real removal'


# ---------------------------------------------------------------------------
# A submitted coterie (awaiting sign-off): refused, send it back first
# ---------------------------------------------------------------------------

def _submitted(kind):
    """A coterie awaiting sign-off whose only creation row is a `kind` named 'Row'.

    Built through the real routes: a flaw (1 dot) with all 3 dots in Chasse, or a merit
    or background (2 dots) that spends the member's whole pool.
    """
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    if kind == 'flaw':
        _flaw(fiora, 1, name='Row')
        _allocate(fiora, 'chasse', 3)
    else:
        _allocate(fiora, kind, 2, name='Row')
    fiora.post(f'/coteries/{SLUG}/submit-for-review')
    with app.app_context():
        assert db.session.get(Coterie, coterie_id).creation_state == 'submitted'
    return app, coterie_id, fiora


@pytest.mark.parametrize('kind', ['flaw', 'merit', 'background'])
def test_a_creation_row_cannot_be_removed_while_the_coterie_is_submitted(kind):
    app, coterie_id, _ = _submitted(kind)
    adv_id = _adv(app, coterie_id, 'Row')
    pool_before, domains_before = _pool(app, coterie_id), _domains(app, coterie_id)
    audit_before = _rows(app)
    with app.app_context():
        updated_before = db.session.get(Coterie, coterie_id).updated_at

    staff, resp = _staff_remove(app, adv_id)

    assert resp.status_code == 302
    assert _exists(app, adv_id), 'the row is still there'
    assert _pool(app, coterie_id) == pool_before
    assert _domains(app, coterie_id) == domains_before
    assert _rows(app) == audit_before, 'a refusal writes no audit row'
    assert _rows(app, ACTION) == []
    with app.app_context():
        c = db.session.get(Coterie, coterie_id)
        assert c.creation_state == 'submitted'
        assert c.updated_at == updated_before
    assert any('Cannot remove "Row"' in m and 'awaiting sign-off' in m
               and 'Send it back to formation first' in m for m in _flashes(staff))
    assert not any('Removed' in m for m in _flashes(staff))


def test_an_unmarked_row_is_still_removed_while_the_coterie_is_submitted():
    app, coterie_id, _ = _submitted('merit')
    staff = _client(app, STAFF_ID)
    staff.post(f'/coteries/{SLUG}/advantages',
               data={'name': 'Added by staff', 'dots': 1, 'advantage_type': 'merit',
                     'notes': 'Chosen by staff'})
    adv_id = _adv(app, coterie_id, 'Added by staff')
    pool_before = _pool(app, coterie_id)

    _, resp = _staff_remove(app, adv_id, staff)

    assert resp.status_code == 302
    assert not _exists(app, adv_id)
    assert _pool(app, coterie_id) == pool_before
    assert _rows(app, ACTION) == []
    assert [r[0] for r in _rows(app, UNMARKED_ACTION)] == [UNMARKED_ACTION]
    assert _exists(app, _adv(app, coterie_id, 'Row')), 'the marked row is untouched'


def test_after_sending_it_back_the_flaw_is_taken_out_and_the_member_resubmits():
    """Submitted -> refused -> sent back -> still refused while its dots are spent ->
    the member takes a dot back -> the flaw goes, its bonus dot taken back -> the
    member cannot spend a dot the flaw no longer pays for -> resubmits cleanly."""
    app, coterie_id, fiora = _submitted('flaw')
    flaw_id = _adv(app, coterie_id, 'Row')
    staff = _client(app, STAFF_ID)

    _staff_remove(app, flaw_id, staff)
    assert _exists(app, flaw_id), 'refused while submitted'

    staff.post(f'/coteries/{SLUG}/sendback-formation', data={'notes': 'fix the flaw'})
    with app.app_context():
        assert db.session.get(Coterie, coterie_id).creation_state == 'forming'

    _staff_remove(app, flaw_id, staff)
    assert _exists(app, flaw_id), 'forming: refused, its bonus dot is spent in Chasse'
    assert any('already been spent' in m for m in _flashes(staff))
    assert _rows(app, ACTION) == []

    fiora.post(f'/coteries/{SLUG}/creation/take-back/chasse')
    assert _domains(app, coterie_id) == (2, 0, 0)
    _staff_remove(app, flaw_id, staff)
    assert not _exists(app, flaw_id)
    assert _pool(app, coterie_id) == 0, 'the bonus dot was taken back'
    assert len(_rows(app, ACTION)) == 1

    refused = _allocate(fiora, 'chasse', 1)           # the dot the flaw paid for
    assert refused.status_code == 302
    assert _domains(app, coterie_id) == (2, 0, 0)
    fiora.post(f'/coteries/{SLUG}/submit-for-review')
    with app.app_context():
        c = db.session.get(Coterie, coterie_id)
        assert (c.creation_state, c.chasse) == ('submitted', 2)
        assert CoterieAdvantage.query.filter_by(coterie_id=coterie_id).count() == 0


def test_with_the_dots_spent_and_the_flaw_gone_the_member_cannot_submit():
    """Were the flaw gone while its dots were still spent, sign-off would be reached
    with more rating than the coterie has dots for. The pool cannot go negative and
    submission re-checks the budget, so the two together cannot be had."""
    app, coterie_id, fiora = _submitted('flaw')
    _client(app, STAFF_ID).post(f'/coteries/{SLUG}/sendback-formation')
    flaw_id = _adv(app, coterie_id, 'Row')
    _staff_remove(app, flaw_id)                           # refused: spent
    assert _exists(app, flaw_id)

    fiora.post(f'/coteries/{SLUG}/submit-for-review')      # still valid with the flaw
    with app.app_context():
        c = db.session.get(Coterie, coterie_id)
        assert (c.creation_state, c.chasse) == ('submitted', 3)
        assert CoterieAdvantage.query.filter_by(coterie_id=coterie_id).count() == 1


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
# Refunds can never mint a dot: owner still a member, and only what is unaccounted for
# ---------------------------------------------------------------------------

def _drop_member(app, name):
    """Staff remove a member from the coterie through the real route."""
    with app.app_context():
        member_id = CoterieMember.query.join(
            CoterieMember.character).filter_by(character_name=name).one().id
    _client(app, STAFF_ID).post(f'/coteries/{SLUG}/members/{member_id}/remove')


def _ledger(app, coterie_id):
    """(free + spent on rows + domain ratings, budget): the first may never exceed the second."""
    with app.app_context():
        c = db.session.get(Coterie, coterie_id)
        flaws = sum(a.dots for a in c.advantages if a.advantage_type == 'flaw')
        rows = sum(a.dots for a in c.advantages if a.advantage_type != 'flaw')
        free = sum(m.free_dots_remaining for m in c.members)
        return (free + rows + c.chasse + c.lien + c.portillon,
                2 * len(c.members) + flaws)


def test_the_codex_repro_a_departed_owners_merit_cannot_fund_a_second_domain_spend():
    """Fiora and Marcus give 2 dots each. Fiora buys a 2-dot merit, Marcus puts 2 in
    Chasse. Staff remove Fiora, then her merit. Marcus must not get 2 dots back and
    spend them on Lien: that is 4 domain dots against a 2-dot budget."""
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    marcus = _client(app, '222')
    _allocate(_client(app, '111'), 'merit', 2, name='Haven')
    _allocate(marcus, 'chasse', 2)
    _drop_member(app, 'Fiora')

    _client_, response = _staff_remove(app, _adv(app, coterie_id, 'Haven'))

    assert response.status_code == 302
    assert _by_member(app, coterie_id) == {'Marcus': 0}, 'nothing was refunded'
    refused = _allocate(marcus, 'lien', 2)
    assert refused.status_code == 302
    assert _domains(app, coterie_id) == (2, 0, 0)
    marcus.post(f'/coteries/{SLUG}/submit-for-review')
    with app.app_context():
        c = db.session.get(Coterie, coterie_id)
        assert c.chasse + c.lien + c.portillon <= 2 * len(c.members)
    rows = _rows(app, ACTION)
    assert len(rows) == 1
    assert rows[0][3] == ('Removed a creation merit (2 dot(s)) added by Fiora: '
                          '0 dot(s) returned, 2 not returned: Fiora is no longer an '
                          'active member of the coterie.')


def test_the_p2_repro_a_departed_backgrounds_dots_are_not_refunded_so_marcus_cannot_overspend():
    """Review P2 ('subtract surviving allocations when capping refunds'): Fiora buys a
    2-dot background, Marcus a 2-dot merit. Staff remove Fiora, then her background.
    Nothing may be refunded, so Marcus cannot then put 2 dots in Chasse and submit
    a sheet worth more than the 4 dots the coterie was given."""
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    marcus = _client(app, '222')
    _allocate(_client(app, '111'), 'background', 2, name='Haven')
    _allocate(marcus, 'merit', 2, name='Contacts')
    _drop_member(app, 'Fiora')

    _, response = _staff_remove(app, _adv(app, coterie_id, 'Haven'))

    assert response.status_code == 302
    assert _by_member(app, coterie_id) == {'Marcus': 0}, 'nothing was refunded'
    refused = _allocate(marcus, 'chasse', 2)
    assert refused.status_code == 302
    assert _domains(app, coterie_id) == (0, 0, 0)
    marcus.post(f'/coteries/{SLUG}/submit-for-review')
    with app.app_context():
        c = db.session.get(Coterie, coterie_id)
        assert c.chasse + c.lien + c.portillon == 0, 'no Chasse dots were bought'
    spent, budget = _ledger(app, coterie_id)
    assert spent <= budget, 'whatever was submitted is within the dots given'
    rows = _rows(app, ACTION)
    assert len(rows) == 1
    assert '0 dot(s) returned, 2 not returned' in rows[0][3]


def test_an_owner_who_is_still_a_member_gets_exactly_their_dots_back():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    _allocate(_client(app, '111'), 'merit', 2, name='Haven')
    _allocate(_client(app, '222'), 'chasse', 2)
    assert _by_member(app, coterie_id) == {'Fiora': 0, 'Marcus': 0}

    _, response = _staff_remove(app, _adv(app, coterie_id, 'Haven'))

    assert _by_member(app, coterie_id) == {'Fiora': 2, 'Marcus': 0}
    assert _domains(app, coterie_id) == (2, 0, 0)
    assert _ledger(app, coterie_id) == (4, 4)
    assert [r[3] for r in _rows(app, ACTION)] == [
        'Removed a creation merit (2 dot(s)) added by Fiora: 2 dot(s) returned to Fiora.']


def test_when_a_different_member_left_the_dots_that_left_with_them_are_not_refunded():
    """Marcus put 2 into Chasse and then left: Fiora (who is still here) must not be
    refunded her merit's 2 dots, because the sheet already holds Marcus's 2 in Chasse
    against a budget of only her own 2."""
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    _allocate(_client(app, '111'), 'merit', 2, name='Haven')
    _allocate(_client(app, '222'), 'chasse', 2)
    _drop_member(app, 'Marcus')

    _staff_remove(app, _adv(app, coterie_id, 'Haven'))

    assert _by_member(app, coterie_id) == {'Fiora': 0}
    assert [r[3] for r in _rows(app, ACTION)] == [
        'Removed a creation merit (2 dot(s)) added by Fiora: 0 dot(s) returned, 2 not '
        'returned: the rest is already spent elsewhere on the sheet, so returning it '
        'would give the coterie more dots than its members were given.']


def test_the_refund_is_partial_when_only_some_of_it_is_unaccounted_for():
    """A 3-dot merit by Fiora, 2 in Chasse by Marcus; Marcus leaves. One dot of budget
    is left once his 2 are counted, so one dot is refunded."""
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    fiora = _client(app, '111')
    _flaw(fiora, 1)
    _allocate(fiora, 'merit', 3, name='Haven')
    _allocate(_client(app, '222'), 'chasse', 2)
    _drop_member(app, 'Marcus')

    _staff_remove(app, _adv(app, coterie_id, 'Haven'))

    assert _by_member(app, coterie_id) == {'Fiora': 1}, 'one of the 3 dots comes back'
    assert _ledger(app, coterie_id) == (3, 3)


def test_a_retired_owner_is_not_refunded():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    _allocate(_client(app, '111'), 'merit', 2, name='Haven')
    with app.app_context():
        from app.db import DbCharacter
        char = DbCharacter.query.filter_by(character_name='Fiora').one()
        char.active, char.status = False, 'retired'
        db.session.commit()

    _staff_remove(app, _adv(app, coterie_id, 'Haven'))

    assert _by_member(app, coterie_id) == {'Fiora': 0, 'Marcus': 2}
    assert _ledger(app, coterie_id)[0] <= _ledger(app, coterie_id)[1]


def test_a_renamed_owner_is_not_refunded():
    """The row holds the name it was added under; once the character is renamed nobody
    matches it, so nobody is refunded."""
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    _allocate(_client(app, '111'), 'merit', 2, name='Haven')
    with app.app_context():
        from app.db import DbCharacter
        DbCharacter.query.filter_by(character_name='Fiora').one().character_name = \
            'Fiora Vane'
        db.session.commit()

    _staff_remove(app, _adv(app, coterie_id, 'Haven'))

    assert _by_member(app, coterie_id) == {'Fiora Vane': 0, 'Marcus': 2}


def test_a_name_reused_after_a_rename_still_cannot_mint_a_dot():
    """A new character takes the departed owner's old name and joins. The name is all
    the row records, so the dots go to that name's holder; the headroom bound still
    guarantees the coterie never holds more than it was given."""
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    _allocate(_client(app, '111'), 'merit', 2, name='Haven')
    _allocate(_client(app, '222'), 'chasse', 2)
    with app.app_context():
        from app.db import DbCharacter
        DbCharacter.query.filter_by(character_name='Fiora').one().character_name = \
            'Fiora Vane'
        newcomer = DbCharacter(character_name='Fiora', player_discord='333',
                               active=True, status='active')
        db.session.add(newcomer)
        db.session.flush()
        db.session.add(CoterieMember(coterie_id=coterie_id,
                                     roster_character_id=newcomer.id,
                                     free_dots_remaining=2, role='member'))
        db.session.commit()
    _drop_member(app, 'Fiora Vane')

    _staff_remove(app, _adv(app, coterie_id, 'Haven'))

    spent, budget = _ledger(app, coterie_id)
    assert spent <= budget


def test_two_removals_in_a_row_each_refund_only_what_is_left_unaccounted_for():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    fiora, marcus = _client(app, '111'), _client(app, '222')
    _allocate(fiora, 'merit', 1, name='Haven')
    _allocate(fiora, 'background', 1, name='Contacts')
    _allocate(marcus, 'chasse', 2)
    staff = _client(app, STAFF_ID)

    _staff_remove(app, _adv(app, coterie_id, 'Haven'), staff)
    assert _by_member(app, coterie_id) == {'Fiora': 1, 'Marcus': 0}
    assert _ledger(app, coterie_id) == (4, 4)
    _staff_remove(app, _adv(app, coterie_id, 'Contacts'), staff)
    assert _by_member(app, coterie_id) == {'Fiora': 2, 'Marcus': 0}
    assert _ledger(app, coterie_id) == (4, 4)
    assert len(_rows(app, ACTION)) == 2


def test_two_removals_after_the_owner_left_refund_nothing_either_time():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    _allocate(_client(app, '111'), 'merit', 1, name='Haven')
    _allocate(_client(app, '111'), 'background', 1, name='Contacts')
    _allocate(_client(app, '222'), 'chasse', 2)
    _drop_member(app, 'Fiora')
    staff = _client(app, STAFF_ID)

    _staff_remove(app, _adv(app, coterie_id, 'Haven'), staff)
    _staff_remove(app, _adv(app, coterie_id, 'Contacts'), staff)

    assert _by_member(app, coterie_id) == {'Marcus': 0}


def test_a_removal_after_a_take_back_cannot_return_more_than_before():
    """#655's take-back returns a dot spent on a rating. After staff remove a merit the
    pool plus the sheet still add up, so no further dot can be taken back than the
    rating holds, and the ledger never exceeds the budget."""
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    fiora, marcus = _client(app, '111'), _client(app, '222')
    _allocate(fiora, 'merit', 2, name='Haven')
    _allocate(marcus, 'chasse', 2)
    marcus.post(f'/coteries/{SLUG}/creation/take-back/chasse')
    assert _domains(app, coterie_id) == (1, 0, 0)
    assert _ledger(app, coterie_id) == (4, 4)

    _staff_remove(app, _adv(app, coterie_id, 'Haven'))

    assert _ledger(app, coterie_id) == (4, 4)
    assert _by_member(app, coterie_id) == {'Fiora': 2, 'Marcus': 1}
    taken = 0
    for _ in range(4):
        marcus.post(f'/coteries/{SLUG}/creation/take-back/chasse')
        assert _ledger(app, coterie_id)[0] <= _ledger(app, coterie_id)[1]
        taken = 1 - _domains(app, coterie_id)[0]
    assert taken == 1, 'only the one dot left in Chasse can come back'
    assert _ledger(app, coterie_id) == (4, 4)


def test_a_take_back_after_a_departed_owners_removal_cannot_exceed_the_budget():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
    marcus = _client(app, '222')
    _allocate(_client(app, '111'), 'merit', 2, name='Haven')
    _allocate(marcus, 'chasse', 2)
    _drop_member(app, 'Fiora')
    _staff_remove(app, _adv(app, coterie_id, 'Haven'))

    for _ in range(4):
        marcus.post(f'/coteries/{SLUG}/creation/take-back/chasse')
        assert _ledger(app, coterie_id)[0] <= _ledger(app, coterie_id)[1]
    _allocate(marcus, 'lien', 2)
    _allocate(marcus, 'portillon', 2)
    assert _ledger(app, coterie_id)[0] <= _ledger(app, coterie_id)[1]


def _free(app, coterie_id):
    return sum(_by_member(app, coterie_id).values())


@pytest.mark.parametrize('drop', [(), ('Fiora',), ('Marcus',), ('Fiora', 'Marcus'),
                                  ('Cato',)])
@pytest.mark.parametrize('order', [('Haven', 'Contacts', 'Flaw'),
                                   ('Flaw', 'Contacts', 'Haven'),
                                   ('Contacts', 'Flaw', 'Haven')])
def test_a_staff_removal_never_makes_free_dots_the_sheet_cannot_pay_for(drop, order):
    """Invariant. Members leaving can by themselves push the sheet past its budget
    (their spent dots stay while their 2 go); that is not what staff removal may make
    worse. So: a removal that puts dots into the pool leaves free dots + dots on rows +
    domain ratings within 2 per member + flaw dots, and no removal ever raises the total
    of free dots + dots on rows + ratings."""
    app = _app()
    coterie_id = _forming_coterie(
        app, [('Fiora', '111'), ('Marcus', '222'), ('Cato', '333')])
    fiora, marcus, cato = (_client(app, d) for d in ('111', '222', '333'))
    _flaw(cato, 2, name='Flaw')
    _allocate(fiora, 'merit', 3, name='Haven')
    _allocate(marcus, 'background', 2, name='Contacts')
    _allocate(marcus, 'chasse', 2)
    _allocate(cato, 'lien', 1)
    spent, budget = _ledger(app, coterie_id)
    assert spent <= budget
    ids = {n: _adv(app, coterie_id, n) for n in ('Haven', 'Contacts', 'Flaw')}
    staff = _client(app, STAFF_ID)

    for leaving in drop:
        _drop_member(app, leaving)
    for name in order:
        spent_before, _ = _ledger(app, coterie_id)
        free_before = _free(app, coterie_id)
        _staff_remove(app, ids[name], staff)
        spent, budget = _ledger(app, coterie_id)
        assert spent <= spent_before, (drop, order, name)
        if _free(app, coterie_id) > free_before:
            assert spent <= budget, (drop, order, name, spent, budget)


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


def test_a_removal_that_checked_before_a_submission_is_refused_once_it_is_submitted(make_app):
    """The state is re-read under the lock. The removal request read a forming coterie,
    then a submission landed just before its first write: under the lock it finds the
    coterie submitted and is refused, changing nothing and writing no audit row."""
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
    assert _exists(app, flaw_id), 'refused: the flaw is still there'
    assert _pool(app, coterie_id) == 0
    assert _domains(app, coterie_id) == (3, 0, 0)
    assert _rows(app, ACTION) == []
    assert [r[0] for r in _rows(app)] == ['coterie_formation_submitted']
    assert any('awaiting sign-off' in m and 'Send it back' in m for m in _flashes(staff))


def test_a_submission_that_follows_a_removal_sees_the_settled_pool(make_app):
    """The other order: the removal lands just before the submission's first write. The
    flaw's unspent bonus dot is taken back, and the submission, validating under its own
    lock, sees a pool that is fully spent and goes through with no flaw."""
    app = make_app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    _flaw(fiora, 1)
    _allocate(fiora, 'chasse', 2)                 # pool 1: the flaw's dot, unspent
    flaw_id = _adv(app, coterie_id, 'Adversary')
    stop = _before_the_first_write(
        app, lambda: _client(app, STAFF_ID).post(
            f'/coteries/{SLUG}/advantages/{flaw_id}/remove'))

    fiora.post(f'/coteries/{SLUG}/submit-for-review')
    stop()

    with app.app_context():
        c = db.session.get(Coterie, coterie_id)
        assert (c.creation_state, c.chasse) == ('submitted', 2)
    assert not _exists(app, flaw_id)
    assert _pool(app, coterie_id) == 0
    assert sorted(r[0] for r in _rows(app)) == sorted(
        [ACTION, 'coterie_formation_submitted'])


# ---------------------------------------------------------------------------
# Repair round 3: no path audits a delete that matched nothing
# ---------------------------------------------------------------------------

_GONE = 'already removed'


def _unmarked(app, name='Added by staff', dots=2, kind='merit'):
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    _client(app, STAFF_ID).post(
        f'/coteries/{SLUG}/advantages',
        data={'name': name, 'dots': dots, 'advantage_type': kind, 'notes': 'Chosen'})
    return coterie_id, _adv(app, coterie_id, name)


def _activate(app, coterie_id):
    with app.app_context():
        coterie = db.session.get(Coterie, coterie_id)
        coterie.creation_state, coterie.status = 'active', 'active'
        db.session.commit()


def test_two_staff_removing_the_same_unmarked_row_act_once(make_app):
    app = make_app()
    coterie_id, adv_id = _unmarked(app)
    first, second = _client(app, STAFF_ID), _client(app, STAFF_ID)
    seen = []
    stop = _before_the_first_write(
        app, lambda: seen.append(second.post(f'/coteries/{SLUG}/advantages/{adv_id}/remove')))

    resp = first.post(f'/coteries/{SLUG}/advantages/{adv_id}/remove')
    stop()

    assert resp.status_code == 302 and seen[0].status_code == 302
    assert not _exists(app, adv_id)
    assert _pool(app, coterie_id) == 2, 'an unmarked row never touches the pool'
    assert len(_rows(app, UNMARKED_ACTION)) == 1, 'one deletion, one audit row'
    assert _rows(app, ACTION) == []
    # the winner (the second request, which ran first) reports success; the loser
    # says it was already removed and does not claim to have removed it
    assert any('Removed Added by staff' in m for m in _flashes(second))
    assert any(_GONE in m for m in _flashes(first))
    assert not any('Removed Added by staff' in m for m in _flashes(first))


def test_two_staff_removing_the_same_marked_row_on_an_active_coterie_act_once(make_app):
    app = make_app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    with app.app_context():
        db.session.add(CoterieAdvantage(
            coterie_id=coterie_id, name='Marked', dots=1, advantage_type='merit',
            notes='__creation__', added_by='Fiora'))
        db.session.commit()
    _activate(app, coterie_id)
    adv_id = _adv(app, coterie_id, 'Marked')
    first, second = _client(app, STAFF_ID), _client(app, STAFF_ID)
    stop = _before_the_first_write(
        app, lambda: second.post(f'/coteries/{SLUG}/advantages/{adv_id}/remove'))

    first.post(f'/coteries/{SLUG}/advantages/{adv_id}/remove')
    stop()

    assert not _exists(app, adv_id)
    assert _pool(app, coterie_id) == 2
    assert len(_rows(app, ACTION)) == 1
    assert _rows(app, UNMARKED_ACTION) == []
    assert any(_GONE in m for m in _flashes(first))
    assert not any('Removed Marked' in m for m in _flashes(first))


@pytest.mark.parametrize('route', ['unmarked', 'marked-active', 'marked-forming'])
def test_a_removal_of_a_row_that_is_already_gone_writes_nothing(route, make_app):
    """Sequentially: removing a row twice audits once, refunds once, and says why."""
    app = make_app()
    if route == 'unmarked':
        coterie_id, adv_id = _unmarked(app)
    else:
        coterie_id = _forming_coterie(app, [('Fiora', '111')])
        _allocate(_client(app, '111'), 'merit', 2, name='Haven')
        adv_id = _adv(app, coterie_id, 'Haven')
        if route == 'marked-active':
            _activate(app, coterie_id)
    staff = _client(app, STAFF_ID)
    staff.post(f'/coteries/{SLUG}/advantages/{adv_id}/remove')
    pool, audits = _pool(app, coterie_id), len(_rows(app))

    resp = staff.post(f'/coteries/{SLUG}/advantages/{adv_id}/remove')

    assert resp.status_code in (302, 404)
    if resp.status_code == 302:
        assert any(_GONE in m for m in _flashes(staff))
    assert _pool(app, coterie_id) == pool, 'no second refund'
    assert len(_rows(app)) == audits == 1


@pytest.mark.parametrize('route', ['unmarked', 'marked-active', 'marked-forming-merit',
                                   'marked-forming-flaw'])
def test_a_delete_that_matches_no_row_rolls_back_and_writes_no_audit_row(
        route, make_app, monkeypatch):
    """Belt and braces: even if the row vanished after the re-read under the lock, the
    conditional DELETE matches nothing, so the request rolls back (no pool credit or
    take-back, no audit row, no success flash)."""
    from app.blueprints import coteries as module
    app = make_app()
    if route == 'unmarked':
        coterie_id, adv_id = _unmarked(app)
    else:
        coterie_id = _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])
        if route == 'marked-forming-flaw':
            _flaw(_client(app, '111'), 1)
            adv_id = _adv(app, coterie_id, 'Adversary')
        else:
            _allocate(_client(app, '111'), 'merit', 2, name='Haven')
            adv_id = _adv(app, coterie_id, 'Haven')
        if route == 'marked-active':
            _activate(app, coterie_id)
    pool_before = _pool(app, coterie_id)
    by_member_before = _by_member(app, coterie_id)
    real = module._delete_advantage

    def vanished(adv_id_, coterie_id_):
        real(adv_id_, coterie_id_)       # the row is removed under us ...
        return real(adv_id_, coterie_id_)    # ... so this delete matches nothing

    monkeypatch.setattr(module, '_delete_advantage', vanished)
    staff, resp = _staff_remove(app, adv_id)

    assert resp.status_code == 302
    assert _rows(app) == []
    assert _pool(app, coterie_id) == pool_before
    assert _by_member(app, coterie_id) == by_member_before
    assert any(_GONE in m for m in _flashes(staff))
    assert not any(m.startswith('Removed') for m in _flashes(staff))
