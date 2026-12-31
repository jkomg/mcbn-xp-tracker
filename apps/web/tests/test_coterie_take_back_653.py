"""While a coterie is forming, a member can take a creation dot back out of a rating (#653).

`creation_allocate` adds dots straight onto Chasse, Lien or Portillon and takes them
from the pool, writing no `CoterieAdvantage` row, so `creation_remove` (which only
deletes rows) could never undo it. `creation_take_back` is the undo, one dot per call.

The hard part is staff: `update_domain` rewrites a rating without touching the pool, so
a rating on a forming coterie is not "what creation spent". Nothing records how much of a
rating creation paid for (and there is no column to), so the undo is bounded by the pool
itself: the dots drained from it that no advantage row explains (`used` minus every
non-flaw advantage row, whoever added it: `added_by` is never trusted, so a staff-added
advantage only shrinks the allowance). A take-back is refused when that is 0, so the pool can
never be refilled past what the members were given, whatever staff did to the ratings.

Everything is driven through the real routes.
"""
import pytest

from app.db import Coterie, CoterieAdvantage, DbCharacter, db
from tests.test_coteries import (STAFF_ID, _app, _client, _forming_coterie, _pool)

SLUG = 'midnight-accord'
RATINGS = ('chasse', 'lien', 'portillon')


def _take_back(client, rating):
    return client.post(f'/coteries/{SLUG}/creation/take-back/{rating}')


def _allocate(client, kind, dots, name=''):
    return client.post(f'/coteries/{SLUG}/creation/allocate',
                       data={'target_kind': kind, 'target_name': name, 'dots': dots})


def _staff_sets(app, **ratings):
    """Staff set the ratings through the real route (it leaves the pool alone)."""
    with app.app_context():
        c = Coterie.query.filter_by(slug=SLUG).one()
        values = {'chasse': c.chasse, 'lien': c.lien, 'portillon': c.portillon}
    values.update(ratings)
    resp = _client(app, STAFF_ID).post(f'/coteries/{SLUG}/domain', data=values)
    assert resp.status_code == 302


def _rating(app, rating):
    with app.app_context():
        return getattr(Coterie.query.filter_by(slug=SLUG).one(), rating)


def _flashes(client):
    with client.session_transaction() as sess:
        return [m for _, m in sess.get('_flashes', [])]


ACTION = 'coterie_creation_dot_taken_back'


def _taken_back_audit(app):
    from app.db import DbAuditLog
    with app.app_context():
        return [(r.staff_user, r.target_character, r.details)
                for r in DbAuditLog.query.filter_by(action_type=ACTION).all()]


def _two_members(app):
    return _forming_coterie(app, [('Fiora', '111'), ('Marcus', '222')])


@pytest.mark.parametrize('rating', RATINGS)
def test_a_member_can_take_a_dot_back_and_it_returns_to_the_pool(rating):
    app = _app()
    coterie_id = _two_members(app)
    fiora = _client(app, '111')
    _allocate(fiora, rating, 2)
    assert (_rating(app, rating), _pool(app, coterie_id)) == (2, 2)

    resp = _take_back(fiora, rating)

    assert resp.status_code == 302
    assert (_rating(app, rating), _pool(app, coterie_id)) == (1, 3)
    # The other two ratings were not touched.
    assert [_rating(app, r) for r in RATINGS if r != rating] == [0, 0]

    _take_back(fiora, rating)
    assert (_rating(app, rating), _pool(app, coterie_id)) == (0, 4)


def test_any_member_can_take_back_a_dot_a_teammate_allocated():
    """The pool is shared: the same member checks as creation_remove, no ownership."""
    app = _app()
    coterie_id = _two_members(app)
    _allocate(_client(app, '111'), 'lien', 1)

    _take_back(_client(app, '222'), 'lien')

    assert (_rating(app, 'lien'), _pool(app, coterie_id)) == (0, 4)


def test_taking_back_never_goes_below_zero_and_does_not_touch_the_pool():
    app = _app()
    coterie_id = _two_members(app)
    fiora = _client(app, '111')
    # A creation Background explains 1 spent dot, so only the rating floor can refuse.
    _allocate(fiora, 'background', 1, 'Haven')
    pool_before = _pool(app, coterie_id)

    resp = _take_back(fiora, 'chasse')

    assert resp.status_code == 302
    assert _rating(app, 'chasse') == 0
    assert _pool(app, coterie_id) == pool_before
    assert any('nothing to take back' in m.lower() for m in _flashes(fiora))


def test_an_unknown_rating_is_a_404():
    app = _app()
    _two_members(app)
    assert _take_back(_client(app, '111'), 'haven').status_code == 404


def test_staff_raising_a_rating_cannot_be_turned_into_pool_dots():
    """Fiora spends 1 dot on Chasse; staff then set Chasse to 3 for free.

    Only that 1 dot was ever drained from the pool, so only 1 can come back: the other
    2 pips are staff's and were never paid for. A second take-back is refused with the
    rating still above 0, and the pool is exactly what the members were given.
    """
    app = _app()
    coterie_id = _two_members(app)
    fiora = _client(app, '111')
    _allocate(fiora, 'chasse', 1)
    _staff_sets(app, chasse=3)
    assert _pool(app, coterie_id) == 3

    _take_back(fiora, 'chasse')
    assert (_rating(app, 'chasse'), _pool(app, coterie_id)) == (2, 4)

    _take_back(fiora, 'chasse')
    assert (_rating(app, 'chasse'), _pool(app, coterie_id)) == (2, 4)
    assert _pool(app, coterie_id) <= 4, 'the pool is over what the members were given'


def test_a_rating_staff_set_when_nothing_was_spent_on_domains_cannot_be_taken_back():
    """The members spent everything on a Background and staff gave Chasse 3 on top."""
    app = _app()
    coterie_id = _two_members(app)
    fiora = _client(app, '111')
    _allocate(fiora, 'background', 4, 'Haven')
    _staff_sets(app, chasse=3)
    assert _pool(app, coterie_id) == 0

    _take_back(fiora, 'chasse')

    assert (_rating(app, 'chasse'), _pool(app, coterie_id)) == (3, 0)


def test_staff_lowering_a_rating_to_zero_leaves_nothing_to_take_back_there():
    app = _app()
    coterie_id = _two_members(app)
    fiora = _client(app, '111')
    _allocate(fiora, 'chasse', 2)
    _staff_sets(app, chasse=0)

    _take_back(fiora, 'chasse')

    assert (_rating(app, 'chasse'), _pool(app, coterie_id)) == (0, 2)


def test_dots_staff_moved_to_another_rating_still_come_back_only_once():
    """Chasse 2 was paid for; staff move it to Lien. The 2 spent dots are still the
    most the members can recover, from wherever the dots now sit, never 3."""
    app = _app()
    coterie_id = _two_members(app)
    fiora = _client(app, '111')
    _allocate(fiora, 'chasse', 2)
    _staff_sets(app, chasse=0, lien=3)

    for _ in range(4):
        _take_back(fiora, 'lien')

    assert _rating(app, 'lien') == 1
    assert _pool(app, coterie_id) == 4


def test_pool_advantages_a_member_bought_are_not_counted_as_domain_spend():
    """A member's own pool advantage (`add_advantage`, unmarked) drained the pool too.
    Those dots are explained by a row, so they are not available to take back."""
    app = _app()
    coterie_id = _two_members(app)
    fiora = _client(app, '111')
    fiora.post(f'/coteries/{SLUG}/advantages',
               data={'name': 'Contacts', 'dots': 2, 'advantage_type': 'merit'})
    _staff_sets(app, portillon=2)
    assert _pool(app, coterie_id) == 2

    _take_back(fiora, 'portillon')

    assert (_rating(app, 'portillon'), _pool(app, coterie_id)) == (2, 2)


def test_a_member_whose_character_is_named_staff_cannot_inflate_the_pool():
    """`add_advantage` stores the member's character name in `added_by`, so a character
    literally named `staff` looks exactly like the staff marker. Marcus (`staff`) buys
    Contacts 2 from the pool, then staff set Chasse 2 for free. Taking back Chasse twice
    must not return the 2 dots Contacts cost (that would put the pool at 4 while Contacts
    stays): `added_by` is never trusted, so Contacts counts as paid-for spend."""
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111'), ('staff', '222')])
    marcus = _client(app, '222')
    marcus.post(f'/coteries/{SLUG}/advantages',
                data={'name': 'Contacts', 'dots': 2, 'advantage_type': 'merit'})
    assert _pool(app, coterie_id) == 2
    _staff_sets(app, chasse=2)

    for _ in range(2):
        _take_back(_client(app, '111'), 'chasse')

    assert _rating(app, 'chasse') == 2
    assert _pool(app, coterie_id) == 2
    with app.app_context():
        assert [a.dots for a in CoterieAdvantage.query.filter_by(coterie_id=coterie_id)] == [2]


def test_a_staff_added_advantage_also_reduces_what_members_can_take_back():
    """Documented consequence of never trusting `added_by`: an advantage staff add (it
    costs the pool nothing) is counted as explained spend like any other, so it only ever
    shrinks the allowance. Fiora spends 2 on Chasse; staff add Contacts 1 for free; only
    1 of Fiora's 2 dots can then be taken back (never more than the pool was given)."""
    app = _app()
    coterie_id = _two_members(app)
    fiora = _client(app, '111')
    _allocate(fiora, 'chasse', 2)
    resp = _client(app, STAFF_ID).post(
        f'/coteries/{SLUG}/advantages',
        data={'name': 'Contacts', 'dots': 1, 'advantage_type': 'merit'})
    assert resp.status_code == 302
    with app.app_context():
        assert CoterieAdvantage.query.filter_by(coterie_id=coterie_id).count() == 1
    assert _pool(app, coterie_id) == 2

    _take_back(fiora, 'chasse')
    _take_back(fiora, 'chasse')

    assert (_rating(app, 'chasse'), _pool(app, coterie_id)) == (1, 3)
    assert any('no creation dot was spent' in m.lower() for m in _flashes(fiora))


def test_a_dot_cannot_be_taken_back_once_submitted():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    _allocate(fiora, 'chasse', 2)
    fiora.post(f'/coteries/{SLUG}/submit-for-review')
    with app.app_context():
        assert Coterie.query.one().creation_state == 'submitted'

    resp = _take_back(fiora, 'chasse')

    assert resp.status_code == 302
    assert (_rating(app, 'chasse'), _pool(app, coterie_id)) == (2, 0)
    assert any('after sign-off' in m for m in _flashes(fiora))


def test_a_dot_cannot_be_taken_back_once_approved():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    _allocate(fiora, 'chasse', 2)
    fiora.post(f'/coteries/{SLUG}/submit-for-review')
    assert _client(app, STAFF_ID).post(f'/coteries/{SLUG}/approve-formation').status_code == 302
    with app.app_context():
        assert Coterie.query.one().creation_state == 'active'

    _take_back(fiora, 'chasse')

    assert (_rating(app, 'chasse'), _pool(app, coterie_id)) == (2, 0)


def test_a_non_member_cannot_take_a_dot_back():
    app = _app()
    coterie_id = _two_members(app)
    _allocate(_client(app, '111'), 'chasse', 1)
    with app.app_context():
        db.session.add(DbCharacter(character_name='Outsider', player_discord='333',
                                   active=True, status='active'))
        db.session.commit()

    assert _take_back(_client(app, '333'), 'chasse').status_code == 403
    assert (_rating(app, 'chasse'), _pool(app, coterie_id)) == (1, 3)


def test_a_retired_member_cannot_take_a_dot_back():
    app = _app()
    coterie_id = _two_members(app)
    _allocate(_client(app, '111'), 'chasse', 1)
    with app.app_context():
        DbCharacter.query.filter_by(character_name='Marcus').one().active = False
        db.session.commit()

    assert _take_back(_client(app, '222'), 'chasse').status_code == 403
    assert (_rating(app, 'chasse'), _pool(app, coterie_id)) == (1, 3)


def test_staff_who_are_not_members_cannot_take_a_dot_back():
    """Same as creation_remove: formation edits belong to members; staff use /domain."""
    app = _app()
    coterie_id = _two_members(app)
    _allocate(_client(app, '111'), 'chasse', 1)

    assert _take_back(_client(app, STAFF_ID), 'chasse').status_code == 403
    assert (_rating(app, 'chasse'), _pool(app, coterie_id)) == (1, 3)


def test_logged_out_visitors_are_sent_to_log_in():
    app = _app()
    coterie_id = _two_members(app)
    _allocate(_client(app, '111'), 'chasse', 1)

    resp = _take_back(_client(app), 'chasse')

    assert resp.status_code == 302 and '/login' in resp.headers['Location']
    assert (_rating(app, 'chasse'), _pool(app, coterie_id)) == (1, 3)


def test_a_post_without_a_csrf_token_is_rejected():
    app = _app()
    coterie_id = _two_members(app)
    _allocate(_client(app, '111'), 'chasse', 1)
    app.config['WTF_CSRF_ENABLED'] = True

    resp = _take_back(_client(app, '111'), 'chasse')

    assert resp.status_code == 400
    assert (_rating(app, 'chasse'), _pool(app, coterie_id)) == (1, 3)


def test_a_double_submit_returns_the_dot_once():
    """Two posts for the one dot: the second finds the rating already lowered under the
    lock and is refused, so the pool is refilled once."""
    app = _app()
    coterie_id = _two_members(app)
    fiora = _client(app, '111')
    _allocate(fiora, 'chasse', 1)

    first = _take_back(fiora, 'chasse')
    second = _take_back(_client(app, '111'), 'chasse')

    assert first.status_code == second.status_code == 302
    assert (_rating(app, 'chasse'), _pool(app, coterie_id)) == (0, 4)
    assert len(_taken_back_audit(app)) == 1  # the refused second post wrote none


def test_two_members_racing_for_the_last_dot_return_it_once():
    """The take-back checks fresh state under the write lock, not what the page showed
    when it was drawn: Marcus, holding a stale page, cannot take back a dot Fiora already did."""
    app = _app()
    coterie_id = _two_members(app)
    _allocate(_client(app, '111'), 'chasse', 1)

    _take_back(_client(app, '111'), 'chasse')
    _take_back(_client(app, '222'), 'chasse')

    assert (_rating(app, 'chasse'), _pool(app, coterie_id)) == (0, 4)
    assert len(_taken_back_audit(app)) == 1


def test_the_taken_back_dot_can_be_spent_again_and_submission_still_balances():
    app = _app()
    coterie_id = _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    _allocate(fiora, 'chasse', 2)
    _take_back(fiora, 'chasse')
    _allocate(fiora, 'lien', 1)
    assert _pool(app, coterie_id) == 0

    fiora.post(f'/coteries/{SLUG}/submit-for-review')

    with app.app_context():
        c = Coterie.query.one()
        assert (c.creation_state, c.chasse, c.lien) == ('submitted', 1, 1)


def test_it_writes_no_marker_row_and_leaves_creation_advantages_alone():
    app = _app()
    coterie_id = _two_members(app)
    fiora = _client(app, '111')
    _allocate(fiora, 'background', 1, 'Haven')
    _allocate(fiora, 'chasse', 1)

    _take_back(fiora, 'chasse')

    with app.app_context():
        rows = CoterieAdvantage.query.filter_by(coterie_id=coterie_id).all()
        assert [(r.name, r.dots) for r in rows] == [('Haven', 1)]
    assert _pool(app, coterie_id) == 3


# --- the page --------------------------------------------------------------

def _page(client):
    resp = client.get(f'/coteries/{SLUG}')
    assert resp.status_code == 200
    return resp.get_data(as_text=True)


def test_the_forming_page_offers_a_take_back_control_for_each_rating_with_dots():
    app = _app()
    _two_members(app)
    fiora = _client(app, '111')
    _allocate(fiora, 'chasse', 1)
    _allocate(fiora, 'portillon', 2)

    html = _page(fiora)

    assert f'/coteries/{SLUG}/creation/take-back/chasse' in html
    assert f'/coteries/{SLUG}/creation/take-back/portillon' in html
    # Lien has no dots, so there is nothing to take back.
    assert f'/coteries/{SLUG}/creation/take-back/lien' not in html


def test_the_page_offers_no_take_back_control_after_submission_or_to_staff():
    app = _app()
    _forming_coterie(app, [('Fiora', '111')])
    fiora = _client(app, '111')
    _allocate(fiora, 'chasse', 2)

    assert 'creation/take-back/' not in _page(_client(app, STAFF_ID))

    fiora.post(f'/coteries/{SLUG}/submit-for-review')
    assert 'creation/take-back/' not in _page(fiora)


def test_a_take_back_writes_one_actor_attributed_audit_row():
    app = _app()
    _two_members(app)
    _allocate(_client(app, '111'), 'lien', 2)

    _take_back(_client(app, '222'), 'lien')

    rows = _taken_back_audit(app)
    assert len(rows) == 1
    actor, target, details = rows[0]
    assert actor == 'player:Marcus'
    assert target == 'The Midnight Accord'
    assert 'Lien' in details and '2 -> 1' in details and 'pool 3' in details


def test_each_successful_take_back_is_audited_with_the_resulting_rating():
    app = _app()
    _two_members(app)
    fiora = _client(app, '111')
    _allocate(fiora, 'chasse', 2)

    _take_back(fiora, 'chasse')
    _take_back(fiora, 'chasse')

    details = [d for _, _, d in _taken_back_audit(app)]
    assert len(details) == 2
    assert any('2 -> 1' in d for d in details) and any('1 -> 0' in d for d in details)


def test_refused_take_backs_write_no_audit_row():
    app = _app()
    _two_members(app)
    fiora = _client(app, '111')
    # Nothing allocated yet: rating is 0.
    _take_back(fiora, 'chasse')
    # A creation Background explains the spent dot; the rating is still 0.
    _allocate(fiora, 'background', 1, 'Haven')
    _take_back(fiora, 'lien')
    # Unknown rating, non-member, staff non-member.
    _take_back(fiora, 'haven')
    _take_back(_client(app, STAFF_ID), 'chasse')
    # After sign-off.
    _allocate(fiora, 'chasse', 1)
    assert _taken_back_audit(app) == []
    with app.app_context():
        Coterie.query.one().creation_state = 'submitted'
        db.session.commit()
    _take_back(fiora, 'chasse')

    assert _taken_back_audit(app) == []
    assert _rating(app, 'chasse') == 1


def test_the_audit_row_and_the_change_commit_together(monkeypatch):
    """A failed commit leaves neither the lowered rating, the pool credit nor an audit row."""
    app = _app()
    coterie_id = _two_members(app)
    fiora = _client(app, '111')
    _allocate(fiora, 'chasse', 1)

    def boom():
        raise RuntimeError('commit failed')

    monkeypatch.setattr(db.session, 'commit', boom)
    _take_back(fiora, 'chasse')
    monkeypatch.undo()

    assert (_rating(app, 'chasse'), _pool(app, coterie_id)) == (1, 3)
    assert _taken_back_audit(app) == []
